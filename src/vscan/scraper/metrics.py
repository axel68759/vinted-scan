"""Compteurs par (minute, proxy), vidés périodiquement dans `metrics_minute` (addition)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, fields
from datetime import UTC, datetime

import asyncpg

from vscan.scraper.proxies import Outcome


@dataclass
class Counters:
    requests: int = 0
    ok: int = 0
    http_429: int = 0
    http_403: int = 0
    http_other: int = 0
    net_errors: int = 0
    items_new: int = 0
    items_updated: int = 0
    latency_ms_sum: int = 0


_COLS = [f.name for f in fields(Counters)]


def _minute(now: datetime | None = None) -> datetime:
    return (now or datetime.now(UTC)).replace(second=0, microsecond=0)


class Metrics:
    def __init__(self) -> None:
        self._data: dict[tuple[datetime, str], Counters] = defaultdict(Counters)

    def record_request(
        self, proxy: str, outcome: Outcome, latency_ms: int, now: datetime | None = None
    ) -> None:
        c = self._data[(_minute(now), proxy)]
        c.requests += 1
        c.latency_ms_sum += latency_ms
        if outcome is Outcome.OK:
            c.ok += 1
        elif outcome is Outcome.RATE_LIMITED:
            c.http_429 += 1
        elif outcome is Outcome.FORBIDDEN:
            c.http_403 += 1
        elif outcome is Outcome.NET_ERROR:
            c.net_errors += 1
        else:
            c.http_other += 1

    def record_items(self, proxy: str, new: int, updated: int, now: datetime | None = None) -> None:
        c = self._data[(_minute(now), proxy)]
        c.items_new += new
        c.items_updated += updated

    def pending(self) -> int:
        return len(self._data)

    async def flush(self, pool: asyncpg.Pool, platform: str = "vinted") -> int:
        if not self._data:
            return 0
        data, self._data = self._data, defaultdict(Counters)
        keys = list(data)
        cols = ", ".join(_COLS)
        updates = ", ".join(f"{c} = metrics_minute.{c} + EXCLUDED.{c}" for c in _COLS)
        try:
            await pool.execute(
                f"""
                INSERT INTO metrics_minute (minute, proxy, {cols}, platform)
                SELECT *, ${len(_COLS) + 3}::text FROM unnest($1::timestamptz[], $2::text[],
                    {", ".join(f"${i + 3}::bigint[]" for i in range(len(_COLS)))})
                ON CONFLICT (minute, platform, proxy) DO UPDATE SET {updates}
                """,  # noqa: S608  (noms de colonnes constants, valeurs paramétrées)
                [k[0] for k in keys],
                [k[1] for k in keys],
                *[[getattr(data[k], c) for k in keys] for c in _COLS],
                platform,
            )
        except (asyncpg.PostgresError, OSError):
            # Échec d'écriture : on remet les compteurs pour la prochaine tentative. (Une
            # annulation en plein INSERT n'est pas rejouée : mieux vaut perdre une minute de
            # compteurs que la compter deux fois.)
            for k, v in data.items():
                cur = self._data[k]
                for c in _COLS:
                    setattr(cur, c, getattr(cur, c) + getattr(v, c))
            raise
        return len(keys)
