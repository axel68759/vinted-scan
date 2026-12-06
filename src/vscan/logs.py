"""Logs structurés : JSON sur stdout, et copie des événements en base pour le flux live.

Chaque événement a un `component` (client, proxies, scheduler, feed, backfill, stats, api…),
un nom (`request.ok`, `proxy.cooldown`…) et des champs libres. Les événements de niveau
INFO et plus sont aussi écrits dans `scrape_events` et annoncés par `NOTIFY vscan_events`
pour que l'API les pousse en SSE au dashboard.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import re
import sys
from collections.abc import MutableMapping
from datetime import UTC, datetime
from typing import Any

import asyncpg
import structlog

from vscan.text import clean_text

NOTIFY_CHANNEL = "vscan_events"
_LEVELS = {"debug": 10, "info": 20, "warning": 30, "error": 40, "critical": 50}
# Tout ce qui précède le dernier « @ » après le schéma (identifiants avec « @ » ou « / » inclus).
# Peut masquer un « @ » de chemin sans identifiants : on préfère trop masquer que pas assez.
_CRED_RE = re.compile(r"(?P<scheme>[a-z][a-z0-9+.-]*://)(?:[^\s@]*@)+", re.IGNORECASE)
_SECRETS: set[str] = set()
_SECRET_RE: re.Pattern[str] | None = None
_NOTIFY_MAX = 7000  # limite Postgres : 8000 octets par payload


def register_secrets(values: list[str]) -> None:
    """Valeurs à masquer telles quelles partout (URLs de proxy complètes, mots de passe…)."""
    global _SECRET_RE
    _SECRETS.update(v for v in values if len(v) >= 4)
    if _SECRETS:
        # Insensible à la casse : curl réécrit parfois l'hôte en minuscules (ou l'inverse).
        pattern = "|".join(re.escape(x) for x in sorted(_SECRETS, key=len, reverse=True))
        _SECRET_RE = re.compile(pattern, re.IGNORECASE)


def scrub(value: Any) -> Any:
    """Retire les identifiants de toute URL (`http://user:pass@host` -> `http://***@host`).

    Les valeurs qui ne sont ni texte, ni conteneur, ni nombre (exceptions, objets) sont
    converties en texte puis nettoyées : leur `str()` peut contenir une URL de proxy.
    """
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [scrub(v) for v in value]
    text = value if isinstance(value, str) else str(value)
    if _SECRET_RE is not None:
        text = _SECRET_RE.sub("***", text)
    return _CRED_RE.sub(r"\g<scheme>***@", text)


def _scrub_processor(
    _: Any, __: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    for k, v in list(event_dict.items()):
        event_dict[k] = scrub(v)
    return event_dict


class EventSink:
    """File d'événements vers Postgres, vidée par lots. Ne bloque jamais l'appelant."""

    def __init__(self, maxsize: int = 10_000) -> None:
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=maxsize)
        self.dropped = 0
        self._task: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self.platform = "vinted"

    def push(self, event: dict[str, Any]) -> None:
        loop = self._loop
        if loop is None:
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            self._put(event)
        else:
            loop.call_soon_threadsafe(self._put, event)

    def _put(self, event: dict[str, Any]) -> None:
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            self.dropped += 1

    def start(
        self, pool: asyncpg.Pool, flush_interval: float = 0.5, platform: str = "vinted"
    ) -> None:
        """`platform` : plateforme du processus scraper, écrite avec chaque événement."""
        self.platform = platform
        self._loop = asyncio.get_running_loop()
        self._task = asyncio.create_task(self._run(pool, flush_interval), name="event-sink")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._loop = None

    async def _run(self, pool: asyncpg.Pool, flush_interval: float) -> None:
        while True:
            first = await self.queue.get()
            batch = [first]
            await asyncio.sleep(flush_interval)
            while not self.queue.empty() and len(batch) < 1000:
                batch.append(self.queue.get_nowait())
            try:
                await write_events(pool, batch, self.platform)
            except Exception as exc:  # la tâche de fond ne doit jamais mourir en silence
                # Pas de log structuré ici (boucle) : stderr seulement.
                print(
                    f"event-sink: écriture impossible ({exc!r}), {len(batch)} perdus",
                    file=sys.stderr,
                )


def _jsonable(value: Any) -> Any:
    """Valeur acceptée par `jsonb` : texte propre, pas de NaN ni d'infini."""
    if isinstance(value, str):
        return clean_text(value)
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, dict):
        return {clean_text(str(k)): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [_jsonable(v) for v in value]
    return clean_text(str(value))


def to_jsonb_text(data: Any) -> str:
    return json.dumps(_jsonable(data), allow_nan=False)


async def write_events(
    pool: asyncpg.Pool, batch: list[dict[str, Any]], platform: str = "vinted"
) -> None:
    async with pool.acquire() as conn, conn.transaction():
        rows = await conn.fetch(
            """
            INSERT INTO scrape_events (ts, level, component, event, data, platform)
            SELECT *, $6::text FROM unnest($1::timestamptz[], $2::text[], $3::text[], $4::text[],
                                           $5::jsonb[])
            RETURNING id, ts, level, component, event, data, platform
            """,
            [e["ts"] for e in batch],
            [e["level"] for e in batch],
            [e["component"] for e in batch],
            [e["event"] for e in batch],
            [to_jsonb_text(e["data"]) for e in batch],
            platform,
        )
        for r in rows:
            payload = json.dumps(
                {
                    "id": r["id"],
                    "ts": r["ts"].isoformat(),
                    "level": r["level"],
                    "component": r["component"],
                    "event": r["event"],
                    "platform": r["platform"],
                    "data": json.loads(r["data"]) if isinstance(r["data"], str) else r["data"],
                },
                default=str,
            )
            if len(payload.encode()) > _NOTIFY_MAX:
                payload = json.dumps({"id": r["id"], "platform": r["platform"], "truncated": True})
            await conn.execute("SELECT pg_notify($1, $2)", NOTIFY_CHANNEL, payload)


SINK = EventSink()


def _sink_processor(
    _: Any, method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    level = event_dict.get("level", method)
    if _LEVELS.get(str(level), 20) >= 20:
        data = {
            k: v
            for k, v in event_dict.items()
            if k not in {"event", "level", "timestamp", "component"}
        }
        SINK.push(
            {
                "ts": datetime.now(UTC),
                "level": str(level),
                "component": str(event_dict.get("component", "app")),
                "event": str(event_dict.get("event", "")),
                "data": data,
            }
        )
    return event_dict


def setup_logging(level: str = "INFO", *, persist: bool = True) -> None:
    lvl = logging.getLevelNamesMapping().get(level.upper(), logging.INFO)
    processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        # Les tracebacks sont mis en texte AVANT le nettoyage, pour être nettoyés aussi.
        structlog.processors.format_exc_info,
        _scrub_processor,
    ]
    if persist:
        processors.append(_sink_processor)
    processors.append(structlog.processors.JSONRenderer(default=str))
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(lvl),
        # sys.stdout relu à chaque fois (il peut être remplacé, par les tests notamment).
        logger_factory=lambda *_: structlog.PrintLogger(file=sys.stdout),
        cache_logger_on_first_use=False,
    )


def get_logger(component: str) -> Any:
    # Paresseux : la configuration est lue au premier appel, pas à l'import du module.
    return structlog.get_logger(component=component)
