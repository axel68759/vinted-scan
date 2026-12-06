"""Budget de trafic des proxies : comptage, coupure, reprise après redémarrage."""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace

import asyncpg
import pytest
from curl_cffi.requests import AsyncSession
from curl_cffi.requests.exceptions import RequestException

from tests.fake_vinted.harness import fake_vinted
from tests.test_engine import settings_for
from vscan.config import Settings
from vscan.logs import setup_logging
from vscan.scraper.budget import BudgetExhausted, TrafficMeter
from vscan.scraper.client import SourceClient
from vscan.scraper.engine import Engine
from vscan.scraper.proxies import ProxyPool
from vscan.sources import make_source


def resp(**sizes: int) -> SimpleNamespace:
    return SimpleNamespace(**sizes)


def test_counts_every_byte_curl_reports_with_overhead() -> None:
    m = TrafficMeter(limit_bytes=10_000, overhead=1.5)
    n = m.add_response(resp(request_size=100, upload_size=0, header_size=400, download_size=500))
    assert n == 1500 and m.used == 1500
    assert not m.exhausted
    m.add_response(resp(request_size=0, header_size=0, download_size=5000))  # 9000 au cumul
    assert not m.exhausted
    m.add_response(resp(download_size=1000))  # 10 500 >= 10 000
    assert m.exhausted
    with pytest.raises(BudgetExhausted):
        m.check()


def test_no_limit_never_exhausts() -> None:
    m = TrafficMeter(limit_bytes=0)
    m.add(10**12)
    assert not m.exhausted
    m.check()


async def test_engine_stops_at_budget_and_stays_stopped_after_restart(
    clean: asyncpg.Pool,
) -> None:
    setup_logging("WARNING", persist=False)
    budget = 300_000
    async with fake_vinted(("p1", "p2"), initial=20000, rate=20) as h:
        s = settings_for(h.url, list(h.proxies.values()), proxy_budget_bytes=budget)
        status: dict[str, object] = {}
        engine = Engine(s, clean, status)
        task = asyncio.create_task(engine.run())
        try:
            await asyncio.wait_for(_until(lambda: status.get("state") == "budget_exhausted"), 30)
            sent = sum(sl.requests_total for sl in engine.proxies.slots)
            await asyncio.sleep(1.5)
            # Plus aucune requête une fois le budget atteint.
            assert sum(sl.requests_total for sl in engine.proxies.slots) == sent
            assert engine.meter.used >= budget
            # Dépassement borné par les requêtes déjà en vol (2 workers, une page chacun).
            assert engine.meter.used < budget * 1.5
            assert not task.done(), "le processus doit rester en vie (sinon Docker le relance)"
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        stored = await clean.fetchval("SELECT bytes FROM proxy_traffic WHERE platform = 'vinted'")
        assert stored == engine.meter.used

        # Redémarrage (plantage, mise à jour) : le compteur est relu, rien ne repart.
        status2: dict[str, object] = {}
        engine2 = Engine(s, clean, status2)
        task2 = asyncio.create_task(engine2.run())
        try:
            await asyncio.wait_for(_until(lambda: status2.get("state") == "budget_exhausted"), 15)
            await asyncio.sleep(1.0)
            assert sum(sl.requests_total for sl in engine2.proxies.slots) == 0
        finally:
            task2.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task2

        # Budget relevé : le scraping reprend.
        s3 = settings_for(h.url, list(h.proxies.values()), proxy_budget_bytes=budget * 100)
        engine3 = Engine(s3, clean, {})
        task3 = asyncio.create_task(engine3.run())
        try:
            await asyncio.wait_for(
                _until(lambda: sum(sl.ok_total for sl in engine3.proxies.slots) > 0), 15
            )
        finally:
            task3.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task3


async def _until(cond: object) -> None:
    assert callable(cond)
    while not cond():  # noqa: ASYNC110 (état d.un autre composant, sondé)
        await asyncio.sleep(0.05)


async def test_traffic_of_a_request_that_times_out_is_counted() -> None:
    """Revue PR #13 : un timeout ou une coupure en cours de transfert consomme quand même du
    trafic de proxy ; il doit entrer dans le budget."""
    body_sent = 200_000

    async def stall(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 10000000\r\n\r\n" + b"x" * body_sent)
        await writer.drain()
        await asyncio.sleep(30)  # puis plus rien : curl finit en timeout

    server = await asyncio.start_server(stall, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        url = f"http://127.0.0.1:{port}"
        s = Settings(vinted_web_url=url, vinted_api_url=url, request_timeout_s=1.0)
        meter = TrafficMeter(limit_bytes=10**9, overhead=1.0)
        slot = ProxyPool.from_settings(s).slots[0]
        client = SourceClient(s, make_source(s), slot, meter)
        session = AsyncSession(timeout=1.0)
        try:
            with pytest.raises(RequestException):
                await client._get(session, url + "/")
        finally:
            await session.close()
        assert meter.used >= body_sent
    finally:
        server.close()
