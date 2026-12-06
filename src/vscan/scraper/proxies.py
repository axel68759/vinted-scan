"""Pool de proxies : débit adaptatif par proxy, cooldown sur blocage, choix du plus disponible.

Règles (contrat : pas de relance sans backoff) :
- succès : l'intervalle entre deux requêtes du proxy baisse doucement (x0,9, plancher min) ;
- 429 / 403 : intervalle x2 (plafond max) et cooldown exponentiel (base x 2^(échecs-1), plafonné) ;
- erreur réseau : cooldown court à partir de 3 échecs consécutifs ;
- `acquire()` attend le premier proxy disponible ; il ne rend jamais un proxy en cooldown.

Le libellé d'un proxy (`p01-3fa2`) ne contient ni hôte ni identifiants : il sert aux logs,
aux métriques et au dashboard.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import time
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from urllib.parse import urlsplit

import asyncpg

from vscan.config import Settings
from vscan.logs import register_secrets


class Outcome(StrEnum):
    OK = "ok"
    RATE_LIMITED = "429"
    FORBIDDEN = "403"
    HTTP_ERROR = "http_error"
    NET_ERROR = "net_error"
    PARSE_ERROR = "parse_error"


def proxy_secrets(urls: list[str]) -> list[str]:
    """Tout ce qui identifie un proxy : URL, identifiants, hôte, hôte:port.

    Les messages d'erreur de curl citent l'hôte nu (« Could not resolve proxy: h »), que le
    masquage des URLs ne voit pas : on masque donc aussi ces morceaux.
    """
    out: list[str] = []
    for url in urls:
        out.append(url)
        try:
            parts = urlsplit(url if "://" in url else f"http://{url}")
            port = parts.port
        except ValueError:
            continue
        if parts.password:
            out.append(parts.password)
        if parts.hostname:
            out.append(parts.hostname)
            if port:
                out.append(f"{parts.hostname}:{port}")
    return out


def proxy_label(index: int, url: str | None) -> str:
    if url is None:
        return "direct"
    digest = hashlib.sha256(url.encode()).hexdigest()[:4]
    return f"p{index:02d}-{digest}"


@dataclass
class ProxySlot:
    label: str
    url: str | None = field(repr=False)
    interval_s: float
    interval_min_s: float
    interval_max_s: float
    cooldown_base_s: float
    cooldown_max_s: float
    next_at: float = 0.0
    cooldown_until: float = 0.0
    consecutive_failures: int = 0
    last_status: str | None = None
    requests_total: int = 0
    ok_total: int = 0
    in_flight: int = 0
    # Score de santé entre 0 et 1 (moyenne glissante des succès).
    score: float = 1.0
    # Incrémenté quand la session HTTP doit être recréée (403 : cookie probablement brûlé).
    session_generation: int = 0

    def available_at(self) -> float:
        return max(self.next_at, self.cooldown_until)

    def in_cooldown(self, now: float | None = None) -> bool:
        return self.cooldown_until > (time.monotonic() if now is None else now)

    def record(self, outcome: Outcome, now: float | None = None) -> float:
        """Met à jour l'état après une requête. Rend la durée de cooldown appliquée (0 sinon)."""
        now = time.monotonic() if now is None else now
        self.requests_total += 1
        self.last_status = outcome.value
        cooldown = 0.0
        if outcome is Outcome.OK:
            self.ok_total += 1
            self.consecutive_failures = 0
            self.interval_s = max(self.interval_min_s, self.interval_s * 0.9)
            self.score = self.score * 0.95 + 0.05
        elif outcome in (Outcome.RATE_LIMITED, Outcome.FORBIDDEN):
            self.consecutive_failures += 1
            self.interval_s = min(self.interval_max_s, self.interval_s * 2)
            cooldown = min(
                self.cooldown_max_s, self.cooldown_base_s * 2 ** (self.consecutive_failures - 1)
            )
            self.score *= 0.7
            if outcome is Outcome.FORBIDDEN:
                self.session_generation += 1
        elif outcome is Outcome.NET_ERROR:
            self.consecutive_failures += 1
            self.score *= 0.85
            if self.consecutive_failures >= 3:
                cooldown = min(
                    self.cooldown_max_s,
                    self.cooldown_base_s / 2 * 2 ** (self.consecutive_failures - 3),
                )
        else:  # erreur HTTP inattendue ou réponse illisible : pas la faute du proxy a priori
            self.score = self.score * 0.95
        if cooldown:
            self.cooldown_until = max(self.cooldown_until, now + cooldown)
        return cooldown


class ProxyPool:
    def __init__(self, slots: list[ProxySlot]) -> None:
        if not slots:
            raise ValueError("au moins un slot (direct ou proxy)")
        self.slots = slots
        self._lock = asyncio.Lock()
        self._changed = asyncio.Event()
        # Appelé (avec le libellé du proxy) quand un refus 429/403 fait ENTRER un proxy en
        # cooldown : les refus des requêtes déjà en vol sur ce proxy ne comptent qu'une fois.
        self.on_refusal: Callable[[str], None] | None = None
        # Appelé (avec le libellé du proxy) à chaque réponse OK.
        self.on_success: Callable[[str], None] | None = None

    @classmethod
    def from_settings(cls, settings: Settings) -> ProxyPool:
        urls: list[str | None] = list(settings.proxy_list()) or [None]
        register_secrets(proxy_secrets([u for u in urls if u]))
        slots = [
            ProxySlot(
                label=proxy_label(i + 1, url),
                url=url,
                interval_s=settings.proxy_interval_s,
                interval_min_s=settings.proxy_interval_min_s,
                interval_max_s=settings.proxy_interval_max_s,
                cooldown_base_s=settings.proxy_cooldown_base_s,
                cooldown_max_s=settings.proxy_cooldown_max_s,
            )
            for i, url in enumerate(urls)
        ]
        return cls(slots)

    def healthy_count(self, now: float | None = None, exclude: Collection[str] = ()) -> int:
        """Proxies hors cooldown, sans compter ceux dont le libellé est dans `exclude`."""
        now = time.monotonic() if now is None else now
        return sum(1 for s in self.slots if s.label not in exclude and not s.in_cooldown(now))

    async def acquire(self, exclude: Collection[str] = ()) -> ProxySlot:
        """Attend le proxy disponible le plus tôt et le réserve (son prochain créneau avance).
        Les libellés de `exclude` sont écartés, sauf s'ils couvrent tout le pool."""
        candidates = [s for s in self.slots if s.label not in exclude] or self.slots
        while True:
            async with self._lock:
                now = time.monotonic()
                slot = min(candidates, key=lambda s: (s.available_at(), s.in_flight))
                wait = slot.available_at() - now
                if wait <= 0:
                    slot.next_at = now + slot.interval_s
                    slot.in_flight += 1
                    return slot
                self._changed.clear()
            # Réveil au plus tôt à l'échéance, ou si un état change (cooldown levé à la main…).
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._changed.wait(), timeout=min(wait, 5.0))

    def unreserve(self, slot: ProxySlot) -> None:
        """Rend un proxy réservé sans qu'aucune requête soit partie (arrêt pendant l'attente)."""
        slot.in_flight = max(0, slot.in_flight - 1)
        self._changed.set()

    def release(self, slot: ProxySlot, outcome: Outcome) -> float:
        slot.in_flight = max(0, slot.in_flight - 1)
        was_cooling = slot.in_cooldown()
        cooldown = slot.record(outcome)
        refused = outcome in (Outcome.RATE_LIMITED, Outcome.FORBIDDEN)
        if self.on_refusal is not None and refused and cooldown and not was_cooling:
            self.on_refusal(slot.label)
        elif self.on_success is not None and outcome is Outcome.OK:
            self.on_success(slot.label)
        self._changed.set()
        return cooldown


async def persist_state(
    pool: asyncpg.Pool, slots: list[ProxySlot], platform: str = "vinted"
) -> None:
    """Copie l'état des proxies dans `proxy_state` pour le dashboard (libellés seulement)."""
    now_mono = time.monotonic()
    now = datetime.now(UTC)

    def wall(t: float) -> datetime | None:
        return now + timedelta(seconds=t - now_mono) if t > now_mono else None

    await pool.execute(
        """
        INSERT INTO proxy_state (platform, proxy, healthy, score, interval_s, cooldown_until,
            consecutive_failures, last_status, last_used_at, requests_total, ok_total, updated_at)
        SELECT $10, p, h, sc, i, cd, cf, ls, now(), rt, ok, now()
        FROM unnest($1::text[], $2::bool[], $3::real[], $4::real[], $5::timestamptz[],
                    $6::int[], $7::text[], $8::bigint[], $9::bigint[])
             AS t(p, h, sc, i, cd, cf, ls, rt, ok)
        ON CONFLICT (platform, proxy) DO UPDATE SET healthy = EXCLUDED.healthy,
            score = EXCLUDED.score, interval_s = EXCLUDED.interval_s,
            cooldown_until = EXCLUDED.cooldown_until,
            consecutive_failures = EXCLUDED.consecutive_failures,
            last_status = EXCLUDED.last_status, requests_total = EXCLUDED.requests_total,
            ok_total = EXCLUDED.ok_total, updated_at = now(),
            last_used_at = CASE WHEN EXCLUDED.requests_total <> proxy_state.requests_total
                                THEN now() ELSE proxy_state.last_used_at END
        """,
        [s.label for s in slots],
        [not s.in_cooldown(now_mono) for s in slots],
        [s.score for s in slots],
        [s.interval_s for s in slots],
        [wall(s.cooldown_until) for s in slots],
        [s.consecutive_failures for s in slots],
        [s.last_status for s in slots],
        [s.requests_total for s in slots],
        [s.ok_total for s in slots],
        platform,
    )
    # Les proxies retirés de la configuration disparaissent du dashboard.
    await pool.execute(
        "DELETE FROM proxy_state WHERE platform = $2 AND NOT (proxy = ANY($1::text[]))",
        [s.label for s in slots],
        platform,
    )
