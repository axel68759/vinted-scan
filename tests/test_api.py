from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime

import asyncpg
import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from pydantic import SecretStr

from tests.fake_vinted.harness import free_port
from tests.test_stats import seed
from vscan.api import events as sse_events
from vscan.api.main import create_app
from vscan.config import Settings
from vscan.logs import write_events
from vscan.scraper.metrics import Metrics
from vscan.scraper.proxies import Outcome
from vscan.stats import compute_market_stats


@pytest.fixture
async def seeded(clean: asyncpg.Pool) -> asyncpg.Pool:
    await seed(clean)
    await compute_market_stats(clean, 30)
    m = Metrics()
    for _ in range(9):
        m.record_request("p01-aaaa", Outcome.OK, 100)
    m.record_request("p01-aaaa", Outcome.RATE_LIMITED, 50)
    m.record_items("p01-aaaa", 12, 3)
    await m.flush(clean)
    await clean.execute(
        "INSERT INTO proxy_state (proxy, healthy, score, interval_s)"
        " VALUES ('p01-aaaa', true, 0.9, 1.5)"
    )
    await clean.execute(
        "INSERT INTO scraper_heartbeat (platform, started_at, last_beat_at, version, status)"
        " VALUES ('vinted', now(), now(), '0.1.0', '{\"state\": \"running\"}')"
    )
    await clean.execute(
        "INSERT INTO scrape_cursors (key, kind, catalog_id, last_run_at, items_seen)"
        " VALUES ('feed:10', 'catalog_feed', 10, now(), 31)"
    )
    return clean


@pytest.fixture
def client(db_dsn: str, seeded: asyncpg.Pool) -> Iterator[TestClient]:
    s = Settings(database_url=SecretStr(db_dsn), web_dist="/nonexistent")
    with TestClient(create_app(s)) as c:
        yield c


async def test_overview_on_a_large_table_reads_new_items_from_metrics(
    seeded: asyncpg.Pool, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Au-delà de EXACT_MAX annonces, les nouvelles annonces sur 1 h / 24 h viennent de
    `metrics_minute` (parcourir `items` prenait 50 s à 12 M d'annonces en production)."""
    from vscan.api import routes

    monkeypatch.setattr(routes, "EXACT_MAX", 0)
    await seeded.execute(
        "INSERT INTO metrics_minute (minute, platform, proxy, items_new) VALUES"
        " (date_trunc('minute', now()) - interval '3 hours', 'vinted', 'p01-aaaa', 5),"
        " (date_trunc('minute', now()) - interval '30 hours', 'vinted', 'p01-aaaa', 1000),"
        " (date_trunc('minute', now()), 'leboncoin', 'l1', 7)"
    )
    o = client.get("/api/overview").json()["items"]
    assert (o["last_hour"], o["last_24h"]) == (12 + 7, 12 + 5 + 7)
    v = client.get("/api/overview", params={"platform": "vinted"}).json()["items"]
    assert (v["last_hour"], v["last_24h"]) == (12, 12 + 5)


def test_rest_endpoints_shapes(client: TestClient) -> None:
    o = client.get("/api/overview").json()
    assert o["scraper"]["healthy"] is True and o["scraper"]["state"] == "running"
    assert o["items"]["total"] == 37 and o["items"]["last_hour"] == 37
    assert o["items"]["with_catalog"] == 37
    assert o["requests"]["outcomes_1h"] == {
        "ok": 9,
        "http_429": 1,
        "http_403": 0,
        "http_other": 0,
        "net_errors": 0,
    }
    assert o["requests"]["error_rate_1h"] == 0.1 and o["proxies"] == {"total": 1, "healthy": 1}

    m = client.get("/api/metrics", params={"window": "1h", "bucket": 5}).json()
    assert sum(x["requests"] for x in m) == 10 and m[0]["latency_ms_avg"] == 95

    p = client.get("/api/proxies").json()
    assert p[0]["proxy"] == "p01-aaaa" and p[0]["requests_1h"] == 10
    assert p[0]["success_rate_1h"] == 0.9

    cov = client.get("/api/coverage").json()
    assert cov["summary"]["leaves"] == 1 and cov["catalogs"][0]["path"] == "Hommes > Sneakers"

    deals = client.get("/api/deals").json()
    assert [d["id"] for d in deals] == [1] and deals[0]["url"].startswith("https://")

    mk = client.get("/api/market").json()  # pas d'instantané : calcul direct
    assert mk["top_catalogs"][0]["n"] == 31

    it = client.get("/api/items", params={"brand": "nike", "sort": "price_asc", "limit": 5}).json()
    assert it["total"] == 31 and it["items"][0]["price_cents"] == 1000 and len(it["items"]) == 5
    assert client.get("/api/items", params={"q": "t1"}).json()["total"] == 1
    assert client.get("/api/items", params={"sort": "nope"}).status_code == 422
    assert len(client.get("/api/catalogs").json()) == 3
    # Une catégorie parente couvre ses sous-catégories (comme /api/market).
    vinted_cat = {"catalog_id": 1, "platform": "vinted"}
    assert client.get("/api/items", params=vinted_cat).json()["total"] == 37
    assert [d["id"] for d in client.get("/api/deals", params=vinted_cat).json()] == [1]
    # Sans plateforme, une catégorie qui n'existe que dans une plateforme y est cherchée (le
    # dashboard d'avant le chantier n'envoie que catalog_id)…
    assert client.get("/api/items", params={"catalog_id": 1}).json()["total"] == 37


def test_ambiguous_catalog_needs_platform(client: TestClient, db_dsn: str) -> None:
    """Un id de catégorie présent dans deux plateformes : sans `platform`, 422."""

    async def add() -> None:
        conn = await asyncpg.connect(db_dsn)
        try:
            await conn.execute(
                "INSERT INTO catalogs (platform, id, title, depth, is_leaf, path)"
                " VALUES ('leboncoin', 1, 'Autre', 0, true, 'Autre')"
            )
        finally:
            await conn.close()

    asyncio.run(add())
    for path in ("/api/items", "/api/deals", "/api/market"):
        assert client.get(path, params={"catalog_id": 1}).status_code == 422
    vinted_cat = {"catalog_id": 1, "platform": "vinted"}
    assert client.get("/api/items", params=vinted_cat).json()["total"] == 37
    lbc_cat = {"catalog_id": 1, "platform": "leboncoin"}
    assert client.get("/api/items", params=lbc_cat).json()["total"] == 0


def test_overview_scraper_is_vinted_first_even_with_a_stale_leboncoin(
    client: TestClient, db_dsn: str
) -> None:
    """Revue #22 : sans filtre, `scraper` ne dépend pas de l'ordre alphabétique."""

    async def add() -> None:
        conn = await asyncpg.connect(db_dsn)
        try:
            await conn.execute(
                "INSERT INTO scraper_heartbeat (platform, started_at, last_beat_at, version)"
                " VALUES ('leboncoin', now() - interval '1 day', now() - interval '1 day', '0.1')"
            )
        finally:
            await conn.close()

    asyncio.run(add())
    o = client.get("/api/overview").json()
    assert o["scraper"]["platform"] == "vinted" and o["scraper"]["healthy"] is True
    assert [x["platform"] for x in o["scrapers"]] == ["vinted", "leboncoin"]
    lbc = client.get("/api/overview", params={"platform": "leboncoin"}).json()
    assert lbc["scraper"]["healthy"] is False and lbc["items"]["total"] == 0


def test_recent_sort_pages_without_duplicates(client: TestClient) -> None:
    """Toute une page insérée dans une transaction a le même first_seen_at : départage par id."""
    seen: list[int] = []
    for offset in range(0, 40, 7):
        page = client.get("/api/items", params={"limit": 7, "offset": offset}).json()["items"]
        seen += [i["id"] for i in page]
    assert len(seen) == 37 and len(set(seen)) == 37


async def test_events_rest_and_sse_under_5s(seeded: asyncpg.Pool, db_dsn: str) -> None:
    """Critère 6 : une ligne de log écrite arrive dans le flux live en moins de 5 s."""
    s = Settings(database_url=SecretStr(db_dsn), web_dist="/nonexistent")
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(s), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:  # noqa: ASYNC110  (serveur dans un autre thread)
        await asyncio.sleep(0.05)

    def ev(name: str, level: str = "info") -> dict[str, object]:
        return {
            "ts": datetime.now(UTC),
            "level": level,
            "component": "client",
            "event": name,
            "data": {"proxy": "p01-aaaa", "status": 200},
        }

    try:
        await write_events(seeded, [ev("before.connect")])
        first_id = await seeded.fetchval("SELECT max(id) FROM scrape_events")
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=10) as c:
            got: list[dict[str, object]] = []

            async def read() -> None:
                async with c.stream(
                    "GET", "/api/events/stream", params={"last_id": first_id - 1}
                ) as r:
                    assert r.headers["content-type"].startswith("text/event-stream")
                    event = None
                    async for line in r.aiter_lines():
                        if line.startswith("event: "):
                            event = line[7:]
                        elif line.startswith("data: ") and event == "log":
                            got.append(json.loads(line[6:]))
                            if len(got) == 2:
                                return

            reader = asyncio.create_task(read())
            await asyncio.sleep(0.5)
            t0 = time.monotonic()
            await write_events(seeded, [ev("live.line", "warning")])
            await asyncio.wait_for(reader, 5)
            assert time.monotonic() - t0 < 5
            assert [g["event"] for g in got] == ["before.connect", "live.line"]

            rest = (await c.get("/api/events", params={"level": "warning"})).json()
            assert [e["event"] for e in rest] == ["live.line"]
    finally:
        server.should_exit = True
        thread.join(5)


async def test_sse_catch_up_beyond_500_and_last_event_id(seeded: asyncpg.Pool, db_dsn: str) -> None:
    """Le rattrapage rejoue tout ce qui a été manqué, même au-delà de 500 lignes, et suit
    l'en-tête Last-Event-ID envoyé par le navigateur à la reconnexion."""
    s = Settings(database_url=SecretStr(db_dsn), web_dist="/nonexistent")
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(s), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:  # noqa: ASYNC110  (serveur dans un autre thread)
        await asyncio.sleep(0.05)
    now = datetime.now(UTC)
    rows = [
        {"ts": now, "level": "info", "component": "client", "event": f"e{i}", "data": {}}
        for i in range(1200)
    ]
    try:
        start = await seeded.fetchval("SELECT coalesce(max(id), 0) FROM scrape_events")
        await write_events(seeded, rows)
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=10) as c:
            for how in ("param", "header"):
                ids: list[int] = []
                kw: dict[str, object] = (
                    {"params": {"last_id": start}}
                    if how == "param"
                    else {"headers": {"Last-Event-ID": str(start)}}
                )
                async with c.stream("GET", "/api/events/stream", **kw) as r:  # type: ignore[arg-type]
                    last_seen_id = None
                    async for line in r.aiter_lines():
                        if line.startswith("id: "):
                            last_seen_id = int(line[4:])
                        elif line == "event: log" and last_seen_id is not None:
                            ids.append(last_seen_id)
                        elif line.startswith("event: ping"):
                            # Le ping porte l'id de reprise : le dernier envoyé.
                            assert last_seen_id == ids[-1]
                            break
                assert len(ids) == 1200, how
                assert ids == sorted(set(ids)) and ids[0] > start
    finally:
        server.should_exit = True
        thread.join(5)


async def test_sse_recovers_events_whose_notify_was_lost(seeded: asyncpg.Pool, db_dsn: str) -> None:
    """Un NOTIFY perdu (listener en reconnexion) : le trou d'ids est relu depuis la base."""
    s = Settings(database_url=SecretStr(db_dsn), web_dist="/nonexistent")
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(s), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:  # noqa: ASYNC110  (serveur dans un autre thread)
        await asyncio.sleep(0.05)
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=10) as c:
            got: list[str] = []

            async def read() -> None:
                async with c.stream("GET", "/api/events/stream") as r:
                    event = None
                    async for line in r.aiter_lines():
                        if line.startswith("event: "):
                            event = line[7:]
                        elif line.startswith("data: ") and event == "log":
                            got.append(json.loads(line[6:])["event"])
                            if len(got) == 2:
                                return

            reader = asyncio.create_task(read())
            await asyncio.sleep(0.5)
            # Écrit sans NOTIFY (comme pendant une coupure du listener)…
            await seeded.execute(
                "INSERT INTO scrape_events (ts, level, component, event, data)"
                " VALUES (now(), 'info', 'client', 'silent', '{}')"
            )
            # … puis un événement normal, notifié.
            await write_events(
                seeded,
                [
                    {
                        "ts": datetime.now(UTC),
                        "level": "info",
                        "component": "client",
                        "event": "loud",
                        "data": {},
                    }
                ],
            )
            await asyncio.wait_for(reader, 5)
            assert got == ["silent", "loud"]
    finally:
        server.should_exit = True
        thread.join(5)


async def test_catalog_filter_can_use_an_index(seeded: asyncpg.Pool) -> None:
    """Le filtre de sous-arbre ne doit pas forcer un parcours complet de `items`."""
    from vscan.stats import subtree_filter

    async with seeded.acquire() as conn:
        await conn.execute("SET enable_seqscan = off")
        plan = "\n".join(
            r[0]
            for r in await conn.fetch(
                f"EXPLAIN SELECT id FROM items i WHERE {subtree_filter('$1', '$2')}",
                1,
                "vinted",
            )
        )
        await conn.execute("RESET enable_seqscan")
    assert "Seq Scan on items" not in plan, plan


async def test_sse_platform_filter_skips_other_platforms(seeded: asyncpg.Pool, db_dsn: str) -> None:
    """`?platform=` : le rattrapage et le direct ne rendent que la plateforme demandée (revue
    n° 1 de #24 : une vue leboncoin vide ne doit pas rejouer tout l'historique Vinted)."""
    s = Settings(database_url=SecretStr(db_dsn), web_dist="/nonexistent")
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(s), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:  # noqa: ASYNC110  (serveur dans un autre thread)
        await asyncio.sleep(0.05)

    def ev(name: str) -> dict[str, object]:
        return {"ts": datetime.now(UTC), "level": "info", "component": "client", "event": name}

    try:
        start = await seeded.fetchval("SELECT coalesce(max(id), 0) FROM scrape_events")
        await write_events(seeded, [{**ev(f"v{i}"), "data": {}} for i in range(600)], "vinted")
        await write_events(seeded, [{**ev("l.old"), "data": {}}], "leboncoin")
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=10) as c:
            got: list[tuple[int, str, str]] = []

            async def read() -> None:
                params = {"last_id": start, "platform": "leboncoin"}
                async with c.stream("GET", "/api/events/stream", params=params) as r:
                    event, last_seen = None, 0
                    async for line in r.aiter_lines():
                        if line.startswith("id: "):
                            last_seen = int(line[4:])
                        elif line.startswith("event: "):
                            event = line[7:]
                        elif line.startswith("data: ") and event == "log":
                            e = json.loads(line[6:])
                            got.append((last_seen, e["platform"], e["event"]))
                            if e["event"] == "l.live":
                                return

            reader = asyncio.create_task(read())
            await asyncio.sleep(0.5)
            # En direct : des lignes Vinted (ignorées) puis une leboncoin.
            await write_events(seeded, [{**ev("v.live"), "data": {}}], "vinted")
            await write_events(seeded, [{**ev("l.live"), "data": {}}], "leboncoin")
            await asyncio.wait_for(reader, 5)
        assert [(p, n) for _, p, n in got] == [("leboncoin", "l.old"), ("leboncoin", "l.live")]
        assert got[0][0] < got[1][0]
    finally:
        server.should_exit = True
        thread.join(5)


async def test_sse_filtered_stream_pings_seen_id_and_reads_gaps(
    seeded: asyncpg.Pool, db_dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Flux filtré (revue n° 2 de #24) : pendant que l'autre plateforme écrit sans cesse, des
    pings partent avec l'id vu ; et une ligne de la plateforme demandée dont le NOTIFY s'est
    perdu est relue quand une ligne de l'autre plateforme révèle le trou."""
    monkeypatch.setattr(sse_events, "PING_S", 0.5)
    s = Settings(database_url=SecretStr(db_dsn), web_dist="/nonexistent")
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(s), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:  # noqa: ASYNC110  (serveur dans un autre thread)
        await asyncio.sleep(0.05)

    def ev(name: str) -> dict[str, object]:
        return {"ts": datetime.now(UTC), "level": "info", "component": "client", "event": name}

    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=10) as c:
            pings: list[int] = []
            logs: list[str] = []
            done = asyncio.Event()

            async def read() -> None:
                params = {"platform": "leboncoin"}
                async with c.stream("GET", "/api/events/stream", params=params) as r:
                    event, last_seen = None, 0
                    async for line in r.aiter_lines():
                        if line.startswith("id: "):
                            last_seen = int(line[4:])
                        elif line.startswith("event: "):
                            event = line[7:]
                            if event == "ping":
                                pings.append(last_seen)
                        elif line.startswith("data: ") and event == "log":
                            logs.append(json.loads(line[6:])["event"])
                        if done.is_set() and logs:
                            return

            reader = asyncio.create_task(read())
            await asyncio.sleep(0.3)
            # Vinted écrit toutes les 0,1 s pendant 1,5 s : jamais 0,5 s de silence.
            for i in range(15):
                await write_events(seeded, [{**ev(f"v{i}"), "data": {}}], "vinted")
                await asyncio.sleep(0.1)
            last_vinted = await seeded.fetchval("SELECT max(id) FROM scrape_events")
            assert len(pings) >= 2 and pings[0] < pings[-1] <= last_vinted, pings
            # Une ligne leboncoin sans NOTIFY, puis une ligne Vinted notifiée : le trou est relu.
            await seeded.execute(
                "INSERT INTO scrape_events (ts, level, component, event, data, platform)"
                " VALUES (now(), 'info', 'client', 'l.silent', '{}', 'leboncoin')"
            )
            done.set()
            await write_events(seeded, [{**ev("v.after"), "data": {}}], "vinted")
            await asyncio.wait_for(reader, 5)
        assert logs == ["l.silent"]
    finally:
        server.should_exit = True
        thread.join(5)
