from __future__ import annotations

import asyncio
import json

import asyncpg
from hypothesis import strategies as st

from vscan.db.migrate import migrate
from vscan.logs import NOTIFY_CHANNEL, SINK, get_logger, setup_logging

safe = st.text(alphabet=st.characters(categories=["L", "N"]), min_size=1, max_size=12)


async def test_events_persisted_and_notified(clean: asyncpg.Pool, db_dsn: str) -> None:
    listener = await asyncpg.connect(db_dsn)
    got: asyncio.Queue[str] = asyncio.Queue()
    await listener.add_listener(NOTIFY_CHANNEL, lambda *a: got.put_nowait(a[3]))
    setup_logging("INFO")
    SINK.start(clean, flush_interval=0.05)
    try:
        log = get_logger("test")
        log.info("hello.world", n=3, proxy="http://u:secret@h:1")
        log.debug("not.persisted")
        payload = json.loads(await asyncio.wait_for(got.get(), 5))
        assert payload["event"] == "hello.world" and payload["component"] == "test"
        assert payload["data"]["n"] == 3 and "secret" not in json.dumps(payload)
        await asyncio.sleep(0.2)
        assert await clean.fetchval("SELECT count(*) FROM scrape_events") == 1
    finally:
        await SINK.stop()
        await listener.close()


async def test_migrate_is_idempotent(db_dsn: str) -> None:
    conn = await asyncpg.connect(db_dsn)
    try:
        assert await migrate(conn) == []
    finally:
        await conn.close()


def test_module_level_logger_outputs_json(capsys: object) -> None:
    import vscan.scraper.main as m  # logger créé à l'import, avant setup_logging

    setup_logging("INFO", persist=False)
    m.log.info("json.check", x=1)
    out = capsys.readouterr().out.strip().splitlines()[-1]  # type: ignore[attr-defined]
    rec = json.loads(out)
    assert rec["event"] == "json.check" and rec["component"] == "scraper" and rec["level"] == "info"


async def test_sink_survives_nan_nul_and_db_errors(clean: asyncpg.Pool) -> None:
    from vscan.logs import write_events

    await write_events(
        clean,
        [
            {
                "ts": __import__("datetime").datetime.now(__import__("datetime").UTC),
                "level": "info",
                "component": "t",
                "event": "weird",
                "data": {"x": float("nan"), "s": "a\x00b"},
            }
        ],
    )
    row = await clean.fetchrow("SELECT data FROM scrape_events WHERE event = 'weird'")
    assert row is not None and json.loads(row["data"]) == {"x": "nan", "s": "ab"}


async def test_sink_survives_lone_surrogates(clean: asyncpg.Pool) -> None:
    import datetime as dt

    from vscan.logs import write_events

    await write_events(
        clean,
        [
            {
                "ts": dt.datetime.now(dt.UTC),
                "level": "info",
                "component": "t",
                "event": "sur",
                "data": {"s": "a\ud800b", "\udfffk": 1},
            }
        ],
    )
    assert await clean.fetchval("SELECT count(*) FROM scrape_events WHERE event = 'sur'") == 1
