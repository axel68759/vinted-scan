"""Compteur du trafic qui passe par les proxies, et coupure à un budget.

Les octets viennent de curl (requête, en-têtes et corps tels que transférés, donc compressés),
multipliés par `proxy_traffic_overhead` pour couvrir le CONNECT et l'enveloppe TLS que curl ne
voit pas. C'est une estimation prudente : comparer avec le compteur du fournisseur.
Le total est gardé en base (`proxy_traffic`) : un redémarrage ne remet pas le compteur à zéro.
"""

from __future__ import annotations

import asyncio
from typing import Any

import asyncpg

from vscan.logs import get_logger

log = get_logger("budget")


class BudgetExhausted(Exception):
    """Le budget de trafic est atteint : plus aucune requête ne part."""


class TrafficMeter:
    def __init__(
        self, limit_bytes: int = 0, overhead: float = 1.0, platform: str = "vinted"
    ) -> None:
        self.platform = platform  # un compteur par plateforme (une ligne de proxy_traffic)
        self.limit = max(0, limit_bytes)
        self.overhead = overhead
        self.used = 0
        self._saved = 0
        self._next_step = 1  # prochain palier de 10 % à journaliser
        self._save_lock = asyncio.Lock()

    @property
    def exhausted(self) -> bool:
        return self.limit > 0 and self.used >= self.limit

    def check(self) -> None:
        """Lève BudgetExhausted si plus aucune requête ne doit partir."""
        if self.exhausted:
            raise BudgetExhausted(f"budget de trafic atteint ({self.used} / {self.limit} octets)")

    def add_response(self, resp: Any) -> int:
        """Ajoute le trafic d'une réponse curl_cffi ; rend les octets comptés."""
        raw = sum(
            int(getattr(resp, name, 0) or 0)
            for name in ("request_size", "upload_size", "header_size", "download_size")
        )
        n = int(raw * self.overhead)
        self.add(n)
        return n

    def add(self, n: int) -> None:
        self.used += n
        if self.limit:
            while self._next_step <= 10 and self.used >= self.limit * self._next_step / 10:
                log.info(
                    "proxy.traffic",
                    component="budget",
                    percent=self._next_step * 10,
                    used_bytes=self.used,
                    budget_bytes=self.limit,
                )
                self._next_step += 1

    async def load(self, db: asyncpg.Pool) -> None:
        stored = await db.fetchval(
            "SELECT bytes FROM proxy_traffic WHERE platform = $1", self.platform
        )
        self.used = self._saved = int(stored or 0)
        if self.limit:
            self._next_step = min(11, int(self.used * 10 // self.limit) + 1)

    async def save(self, db: asyncpg.Pool) -> None:
        """Ajoute en base ce qui a été compté depuis la dernière sauvegarde (deux sauvegardes
        simultanées n'ajoutent pas deux fois le même delta)."""
        async with self._save_lock:
            await self._save(db)

    async def _save(self, db: asyncpg.Pool) -> None:
        delta = self.used - self._saved
        if delta <= 0:
            return
        await db.execute(
            """
            INSERT INTO proxy_traffic (platform, bytes) VALUES ($2, $1)
            ON CONFLICT (platform) DO UPDATE
                SET bytes = proxy_traffic.bytes + EXCLUDED.bytes, updated_at = now()
            """,
            delta,
            self.platform,
        )
        self._saved += delta
