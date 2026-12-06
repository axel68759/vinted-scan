from __future__ import annotations

import asyncpg

from tests.fake_vinted.harness import fake_vinted
from vscan.config import Settings
from vscan.scraper.client import Fetcher
from vscan.scraper.metrics import Metrics
from vscan.scraper.proxies import Outcome, ProxyPool
from vscan.sources.base import SearchQuery


def settings_for(url: str, proxies: list[str]) -> Settings:
    return Settings(
        vinted_web_url=url,
        vinted_api_url=url,
        proxy_urls=",".join(proxies),
        proxy_interval_s=0.05,
        proxy_interval_min_s=0.01,
        proxy_cooldown_base_s=30,
        request_timeout_s=5,
    )


async def test_fetch_items_through_proxies_and_cooldown(clean: asyncpg.Pool) -> None:
    async with fake_vinted(("p1", "p2", "p3")) as h:
        s = settings_for(h.url, list(h.proxies.values()))
        pool = ProxyPool.from_settings(s)
        metrics = Metrics()
        fetcher = Fetcher(s, pool, metrics)
        try:
            r = await fetcher.items(SearchQuery(page=1), kind="test")
            assert r.outcome is Outcome.OK and r.page is not None and len(r.page.items) == 96
            # Le proxy p2 est bloqué côté Vinted : il part en cooldown, les autres continuent.
            h.admin("/__admin/fail", proxy="p2", status=429, seconds=60)
            results = [await fetcher.items(SearchQuery(page=1), kind="test") for _ in range(12)]
            blocked = [x for x in results if x.outcome is Outcome.RATE_LIMITED]
            assert len(blocked) == 1
            assert sum(1 for x in results if x.outcome is Outcome.OK) == 11
            p2 = next(sl for sl in pool.slots if sl.label == blocked[0].proxy)
            assert p2.in_cooldown() and pool.healthy_count() == 2
            assert all(x.proxy != p2.label for x in results[results.index(blocked[0]) + 1 :])
            # Les requêtes sont bien passées par les faux proxies (identité vue côté serveur).
            assert set(h.fake.requests) >= {"p1", "p2", "p3"}
        finally:
            await fetcher.close()
        assert await metrics.flush(clean) >= 1
        row = await clean.fetchrow(
            "SELECT sum(requests) r, sum(ok) ok, sum(http_429) b FROM metrics_minute"
        )
        assert row is not None and (row["r"], row["ok"], row["b"]) == (13, 12, 1)


async def test_session_renewed_on_401_and_catalog_tree() -> None:
    async with fake_vinted() as h:
        s = settings_for(h.url, [])
        fetcher = Fetcher(s, ProxyPool.from_settings(s), Metrics())
        try:
            assert (await fetcher.items(SearchQuery(page=1))).outcome is Outcome.OK
            client = next(iter(fetcher._clients.values()))
            assert client._session is not None
            client._session.cookies.clear()  # jeton perdu -> 401 -> nouvelle session
            r = await fetcher.items(SearchQuery(page=2))
            assert r.outcome is Outcome.OK and r.page is not None and r.page.current_page == 2
            cats = await fetcher.catalogs()
            assert [c.title for c in cats.values() if c.parent_id is None] == ["Femmes", "Hommes"]
        finally:
            await fetcher.close()


async def test_network_error_is_classified_not_raised() -> None:
    s = settings_for("http://127.0.0.1:9", [])  # port fermé
    fetcher = Fetcher(s, ProxyPool.from_settings(s), Metrics())
    try:
        r = await fetcher.items(SearchQuery(page=1))
        assert r.outcome is Outcome.NET_ERROR and r.error
    finally:
        await fetcher.close()


async def test_persist_proxy_state(clean: asyncpg.Pool) -> None:
    from vscan.scraper.proxies import persist_state

    s = settings_for("http://x", ["http://u:p@h1:1", "http://u:p@h2:2"])
    pool = ProxyPool.from_settings(s)
    pool.release(pool.slots[1], Outcome.FORBIDDEN)
    await persist_state(clean, pool.slots)
    rows = await clean.fetch(
        "SELECT proxy, healthy, cooldown_until FROM proxy_state ORDER BY proxy"
    )
    assert [r["healthy"] for r in rows] == [True, False]
    assert rows[0]["cooldown_until"] is None and rows[1]["cooldown_until"] is not None
    # Jamais l'hôte ni les identifiants dans le libellé.
    assert all("h1" not in r["proxy"] and "u:p" not in r["proxy"] for r in rows)
    await persist_state(clean, pool.slots[:1])
    assert await clean.fetchval("SELECT count(*) FROM proxy_state") == 1


async def test_dead_proxy_host_never_logged(capsys: object) -> None:
    from vscan.logs import setup_logging

    setup_logging("INFO", persist=False)
    host = "proxy-secret-host.invalid"
    s = settings_for("http://127.0.0.1:9", [f"http://user:pw@{host}:3128"])
    fetcher = Fetcher(s, ProxyPool.from_settings(s), Metrics())
    try:
        r = await fetcher.items(SearchQuery(page=1), kind="test")
        assert r.outcome is Outcome.NET_ERROR and r.error and host not in r.error
        try:
            await fetcher.catalogs()
        except RuntimeError as exc:
            assert host not in str(exc)
    finally:
        await fetcher.close()
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "request.failed" in out and host not in out and "pw" not in out


async def test_ctx_cannot_clobber_measured_fields() -> None:
    async with fake_vinted() as h:
        s = settings_for(h.url, [])
        fetcher = Fetcher(s, ProxyPool.from_settings(s), Metrics())
        try:
            r = await fetcher.items(SearchQuery(page=2), page=99, proxy="x", kind="test")
            assert r.outcome is Outcome.OK and r.page is not None and r.page.current_page == 2
        finally:
            await fetcher.close()
