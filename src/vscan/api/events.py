"""Diffusion des logs en direct : une connexion `LISTEN vscan_events`, relayée en SSE.

Une seule connexion Postgres écoute pour toute l'API ; chaque client SSE a sa file bornée.
Un client trop lent perd des événements (il le saura : les ids sautent) plutôt que de
ralentir les autres ou de faire grossir la mémoire.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from typing import Any

import asyncpg

from vscan.logs import NOTIFY_CHANNEL, get_logger

log = get_logger("api")
PING_S = 15.0
QUEUE_MAX = 1000


class Broadcaster:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn
        self.subscribers: set[asyncio.Queue[str]] = set()
        self._conn: asyncpg.Connection | None = None
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="sse-listen")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        if self._conn is not None:
            with contextlib.suppress(Exception):
                await self._conn.close()

    def _on_notify(self, _conn: Any, _pid: int, _channel: str, payload: object) -> None:
        for q in list(self.subscribers):
            with contextlib.suppress(asyncio.QueueFull):
                q.put_nowait(str(payload))

    async def _run(self) -> None:
        delay = 1.0
        while True:
            try:
                closed = asyncio.Event()
                self._conn = await asyncpg.connect(self.dsn)
                self._conn.add_termination_listener(lambda _c, ev=closed: ev.set())
                await self._conn.add_listener(NOTIFY_CHANNEL, self._on_notify)
                delay = 1.0
                await closed.wait()  # connexion perdue : on se reconnecte
                log.warning("sse.listen_lost")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # Postgres redémarre : on se reconnecte avec backoff
                log.warning("sse.listen_failed", error=repr(exc)[:200], retry_in_s=delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30.0)

    @contextlib.asynccontextmanager
    async def subscribe(self) -> AsyncIterator[asyncio.Queue[str]]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=QUEUE_MAX)
        self.subscribers.add(q)
        try:
            yield q
        finally:
            self.subscribers.discard(q)


def sse(event: str, data: str, event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    lines = "".join(f"data: {line}\n" for line in data.splitlines() or [""])
    return f"{head}event: {event}\n{lines}\n"


def event_row(r: asyncpg.Record) -> dict[str, Any]:
    data = r["data"]
    return {
        "id": r["id"],
        "ts": r["ts"].isoformat(),
        "level": r["level"],
        "component": r["component"],
        "event": r["event"],
        "platform": r["platform"],
        "data": json.loads(data) if isinstance(data, str) else data,
    }
