"""Planificateur : quelles requêtes faire, dans quel ordre, et reprise après redémarrage.

Trois sortes de tâches, par priorité :
1. **Flux global** (`global_feed`) : nouveautés toutes catégories, à intervalle fixe. Vinted
   le met en cache plusieurs minutes (docs/vinted-api.md) : complément, pas source principale.
2. **Nouveautés d'une catégorie** (`catalog_feed`, une par feuille) : pages triées par date
   jusqu'à retomber sur des annonces connues. Intervalle adaptatif : on vise ~40 nouvelles
   annonces par passage ; une page entièrement nouvelle (risque de trou) raccourcit l'intervalle.
3. **Rattrapage** (`backfill`) : pour chaque feuille, tranches de prix découpées en deux tant que
   la recherche atteint le plafond de 960 résultats (profondeur bornée), parcourues page à page.
   Vinted plafonne même les tranches fines : c'est un échantillon de l'historique, pas tout.

Tout l'état vit dans `scrape_cursors` (page courante, échéance, intervalle) : un redémarrage
reprend où on en était. Rien n'est « en cours » en base ; les réservations sont en mémoire.
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import asyncpg

from vscan.config import Settings
from vscan.logs import get_logger

log = get_logger("scheduler")

# Bandes de prix initiales du rattrapage (centimes, borne haute exclue, None = sans borne).
BANDS: list[tuple[int, int | None]] = [
    (0, 500),
    (500, 1000),
    (1000, 2000),
    (2000, 5000),
    (5000, 10000),
    (10000, None),
]
GLOBAL_KEY = "global"
TARGET_NEW_PER_POLL = 40
# Une tâche sur N revient au rattrapage même si des nouveautés sont dues : sinon, proxies
# saturés = rattrapage arrêté sans bruit.
BACKFILL_SHARE = 5
FEED_DEFAULT_INTERVAL_S = 900.0
FEED_MAX_INTERVAL_S = 6 * 3600.0
RETRY_DELAY_S = 60.0
RETRY_MAX_S = 3600.0


def split_range(
    lo: int, hi: int | None
) -> tuple[tuple[int, int | None], tuple[int, int | None]] | None:
    """Coupe [lo, hi) en deux tranches contiguës et non vides, ou None si impossible.

    Sans borne haute, on coupe à 2 x lo (au moins lo + 1 €) : les prix hauts sont rares.
    """
    if hi is None:
        mid = max(lo * 2, lo + 100)
        return (lo, mid), (mid, None)
    if hi - lo < 2:
        return None
    mid = lo + (hi - lo) // 2
    return (lo, mid), (mid, hi)


def retry_delay(failures: int) -> float:
    """60 s, 120 s, 240 s… plafonné à 1 h : une erreur persistante ne coûte pas une requête
    par minute pour toujours."""
    return float(min(RETRY_MAX_S, RETRY_DELAY_S * 2 ** max(0, failures - 1)))


def feed_key(catalog_id: int) -> str:
    return f"feed:{catalog_id}"


def backfill_key(catalog_id: int, lo: int, hi: int | None) -> str:
    return f"bf:{catalog_id}:{lo}:{'inf' if hi is None else hi}"


def next_interval(
    previous: float | None, new: int, elapsed_s: float | None, page_full_new: bool, min_s: float
) -> float:
    """Intervalle du prochain passage d'une catégorie (secondes)."""
    base = previous or FEED_DEFAULT_INTERVAL_S
    if page_full_new:
        target = base / 2  # tout était nouveau : on a peut-être raté des annonces
    elif new == 0:
        target = base * 1.5
    else:
        gap = elapsed_s if elapsed_s and elapsed_s > 0 else base
        target = gap * TARGET_NEW_PER_POLL / new
        target = 0.5 * base + 0.5 * target  # lissage
    return float(min(FEED_MAX_INTERVAL_S, max(min_s, target)))


@dataclass
class Cursor:
    key: str
    kind: str
    catalog_id: int | None
    price_from_cents: int | None = None
    price_to_cents: int | None = None
    parent_key: str | None = None
    page: int = 1
    state: str = "pending"
    depth: int = 0
    next_run_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    interval_s: float | None = None
    last_run_at: datetime | None = None
    last_new: int = 0
    items_seen: int = 0
    runs: int = 0
    cycle: int = 0
    failures: int = 0  # échecs consécutifs (mémoire seulement) : backoff par curseur


_COLUMNS = (
    "key, kind, catalog_id, price_from_cents, price_to_cents, parent_key, page, state, depth,"
    " next_run_at, interval_s, last_run_at, last_new, items_seen, runs, cycle"
)


class Scheduler:
    def __init__(
        self,
        settings: Settings,
        db: asyncpg.Pool,
        *,
        global_feed: bool = True,
        platform: str = "vinted",
    ) -> None:
        self.settings = settings
        self.db = db
        self.global_feed = global_feed
        self.platform = platform
        self.cursors: dict[str, Cursor] = {}
        self.in_flight: set[str] = set()
        self._wake = asyncio.Event()
        self._picks = 0

    # --- chargement et création -------------------------------------------------------

    async def load(self) -> None:
        rows = await self.db.fetch(
            f"SELECT {_COLUMNS} FROM scrape_cursors WHERE platform = $1",  # noqa: S608
            self.platform,
        )
        self.cursors = {r["key"]: Cursor(**dict(r)) for r in rows}

    async def ensure_cursors(self, leaves: list[int]) -> int:
        """Crée les curseurs manquants (flux global, nouveautés et rattrapage par feuille) et
        retire ceux des catégories qui ne sont plus des feuilles de l'arbre."""
        now = datetime.now(UTC)
        keep = set(leaves)
        gone = [
            k
            for k, c in self.cursors.items()
            if k not in self.in_flight
            and (
                (c.catalog_id is not None and c.catalog_id not in keep)
                or (c.kind == "global_feed" and not self.global_feed)
            )
        ]
        if gone and leaves:
            # Retirés de la mémoire avant l'attente : aucun worker ne peut les prendre entre-temps.
            removed = {k: self.cursors.pop(k) for k in gone}
            try:
                await self.db.execute(
                    "DELETE FROM scrape_cursors WHERE platform = $2 AND key = ANY($1::text[])",
                    gone,
                    self.platform,
                )
            except BaseException:
                self.cursors.update(removed)
                raise
            log.info("scheduler.cursors_removed", removed=len(gone))
        new: list[Cursor] = []
        if self.global_feed and GLOBAL_KEY not in self.cursors:
            new.append(Cursor(GLOBAL_KEY, "global_feed", None, next_run_at=now))
        for i, cid in enumerate(leaves):
            if feed_key(cid) not in self.cursors:
                # Échelonnage du premier passage : pas 2 530 catégories dues au même instant.
                new.append(
                    Cursor(
                        feed_key(cid),
                        "catalog_feed",
                        cid,
                        next_run_at=now + timedelta(seconds=i * 0.5),
                    )
                )
            if self.settings.backfill_enabled and not any(
                self.cursors.get(backfill_key(cid, lo, hi)) for lo, hi in BANDS
            ):
                for lo, hi in BANDS:
                    if hi is not None and lo >= self.settings.backfill_max_price_cents:
                        continue
                    new.append(Cursor(backfill_key(cid, lo, hi), "backfill", cid, lo, hi))
        if new:
            await self._insert(new)
            for c in new:
                self.cursors[c.key] = c
        return len(new)

    async def _insert(self, cursors: list[Cursor]) -> None:
        await self.db.executemany(
            """
            INSERT INTO scrape_cursors (key, kind, catalog_id, price_from_cents, price_to_cents,
                parent_key, page, state, depth, next_run_at, interval_s, platform)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
            ON CONFLICT (platform, key) DO NOTHING
            """,
            [
                (
                    c.key,
                    c.kind,
                    c.catalog_id,
                    c.price_from_cents,
                    c.price_to_cents,
                    c.parent_key,
                    c.page,
                    c.state,
                    c.depth,
                    c.next_run_at,
                    c.interval_s,
                    self.platform,
                )
                for c in cursors
            ],
        )

    async def save(self, c: Cursor) -> None:
        await self.db.execute(
            """
            UPDATE scrape_cursors SET page = $2, state = $3, next_run_at = $4, interval_s = $5,
                last_run_at = $6, last_new = $7, items_seen = $8, runs = $9, cycle = $10,
                done_at = CASE WHEN $3 = 'done' THEN now() ELSE done_at END, updated_at = now()
            WHERE platform = $11 AND key = $1
            """,
            c.key,
            c.page,
            c.state,
            c.next_run_at,
            c.interval_s,
            c.last_run_at,
            c.last_new,
            c.items_seen,
            c.runs,
            c.cycle,
            self.platform,
        )

    async def split(self, parent: Cursor) -> list[Cursor]:
        """Remplace une tranche de rattrapage par ses deux moitiés (page 1 chacune)."""
        halves = split_range(parent.price_from_cents or 0, parent.price_to_cents)
        if halves is None or parent.depth >= self.settings.backfill_max_depth:
            return []
        children = [
            Cursor(
                backfill_key(parent.catalog_id or 0, lo, hi),
                "backfill",
                parent.catalog_id,
                lo,
                hi,
                parent_key=parent.key,
                depth=parent.depth + 1,
                cycle=parent.cycle,
            )
            for lo, hi in halves
        ]
        async with self.db.acquire() as conn, conn.transaction():
            await conn.executemany(
                """
                INSERT INTO scrape_cursors (key, kind, catalog_id, price_from_cents, price_to_cents,
                    parent_key, depth, cycle, platform)
                VALUES ($1, 'backfill', $2, $3, $4, $5, $6, $7, $8)
                ON CONFLICT (platform, key) DO UPDATE
                    SET state = 'pending', page = 1, next_run_at = now()
                """,
                [
                    (
                        c.key,
                        c.catalog_id,
                        c.price_from_cents,
                        c.price_to_cents,
                        c.parent_key,
                        c.depth,
                        c.cycle,
                        self.platform,
                    )
                    for c in children
                ],
            )
            await conn.execute(
                "UPDATE scrape_cursors SET state = 'split', runs = $2, last_run_at = $3,"
                " items_seen = $4, last_new = $5, updated_at = now()"
                " WHERE platform = $6 AND key = $1",
                parent.key,
                parent.runs,
                parent.last_run_at,
                parent.items_seen,
                parent.last_new,
                self.platform,
            )
        # Seulement après la transaction : un échec laisse le parent « pending », à refaire.
        parent.state = "split"
        for c in children:
            self.cursors[c.key] = c
        return children

    # --- choix de la prochaine tâche ----------------------------------------------------

    def _due(self, c: Cursor, now: datetime) -> bool:
        return c.key not in self.in_flight and c.next_run_at <= now

    def pick(self, now: datetime | None = None) -> Cursor | None:
        now = now or datetime.now(UTC)
        g = self.cursors.get(GLOBAL_KEY)
        if g is not None and self._due(g, now):
            return g
        self._picks += 1
        feeds = [c for c in self.cursors.values() if c.kind == "catalog_feed" and self._due(c, now)]
        backfill_turn = self._picks % BACKFILL_SHARE == 0
        if feeds and not backfill_turn:
            return min(feeds, key=lambda c: c.next_run_at)
        backfill = [
            c
            for c in self.cursors.values()
            if c.kind == "backfill" and c.state == "pending" and self._due(c, now)
        ]
        if backfill:
            # Finir d'abord les tranches entamées, puis les plus profondes (déjà découpées).
            return min(backfill, key=lambda c: (c.page == 1, -c.depth, c.next_run_at, c.key))
        if feeds:  # tour du rattrapage mais rien à rattraper
            return min(feeds, key=lambda c: c.next_run_at)
        return None

    def earliest(self) -> datetime | None:
        times = [
            c.next_run_at
            for c in self.cursors.values()
            if c.key not in self.in_flight and (c.kind != "backfill" or c.state == "pending")
        ]
        return min(times) if times else None

    async def next_task(self) -> Cursor:
        """Attend et réserve la prochaine tâche due."""
        while True:
            c = self.pick()
            if c is not None:
                self.in_flight.add(c.key)
                return c
            earliest = self.earliest()
            wait = 5.0
            if earliest is not None:
                wait = min(wait, max(0.05, (earliest - datetime.now(UTC)).total_seconds()))
            self._wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=wait)

    def done(self, c: Cursor) -> None:
        self.in_flight.discard(c.key)
        self._wake.set()

    async def maybe_new_cycle(self) -> bool:
        """Quand tout le rattrapage est fini (et après le délai), on le relance (cycle + 1)."""
        bf = [c for c in self.cursors.values() if c.kind == "backfill"]
        if not bf or any(c.state == "pending" for c in bf):
            return False
        last = max((c.last_run_at for c in bf if c.last_run_at), default=None)
        if last and datetime.now(UTC) - last < timedelta(seconds=self.settings.backfill_cycle_s):
            return False
        cycle = max(c.cycle for c in bf) + 1
        now = datetime.now(UTC)
        # Une seule instruction : un arrêt brutal ne laisse pas la moitié des tranches en arrière.
        await self.db.execute(
            "UPDATE scrape_cursors SET state = 'pending', page = 1, cycle = $1, next_run_at = $2,"
            " updated_at = now() WHERE platform = $3 AND kind = 'backfill' AND state = 'done'",
            cycle,
            now,
            self.platform,
        )
        for c in bf:
            if c.state == "done":
                c.state, c.page, c.cycle, c.next_run_at = "pending", 1, cycle, now
        log.info("backfill.cycle", cycle=cycle, cursors=sum(1 for c in bf if c.state == "pending"))
        self._wake.set()
        return True

    # --- résumé pour le heartbeat et le dashboard ---------------------------------------

    def lateness(self, grace_s: float, now: datetime | None = None) -> tuple[bool, bool]:
        """(nouveautés en retard de plus de grace_s, rattrapage des anciennes annonces à faire)."""
        now = now or datetime.now(UTC)
        late_before = now - timedelta(seconds=grace_s)
        late_feeds = late_backfill = False
        for c in self.cursors.values():
            if c.key in self.in_flight:
                continue
            if c.kind in ("global_feed", "catalog_feed"):
                late_feeds = late_feeds or c.next_run_at < late_before
            elif c.kind == "backfill" and c.state == "pending":
                late_backfill = late_backfill or c.next_run_at <= now
            if late_feeds and late_backfill:
                break
        return late_feeds, late_backfill

    def summary(self) -> dict[str, int]:
        now = datetime.now(UTC)
        out = {
            "feeds": 0,
            "feeds_due": 0,
            "backfill_pending": 0,
            "backfill_done": 0,
            "backfill_split": 0,
            "in_flight": len(self.in_flight),
        }
        for c in self.cursors.values():
            if c.kind == "catalog_feed":
                out["feeds"] += 1
                out["feeds_due"] += c.next_run_at <= now
            elif c.kind == "backfill":
                out[f"backfill_{c.state}"] = out.get(f"backfill_{c.state}", 0) + 1
        return out
