"""Moteur du scraper : workers, exécution des tâches du planificateur, tâches de fond."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg

from vscan.config import Settings
from vscan.db.repo import upsert_catalogs, upsert_items
from vscan.logs import SINK, get_logger
from vscan.scraper.budget import BudgetExhausted, TrafficMeter
from vscan.scraper.client import Fetcher, FetchResult
from vscan.scraper.governor import HALTED, RateGovernor, ScrapingHalted
from vscan.scraper.metrics import Metrics
from vscan.scraper.proxies import Outcome, ProxyPool, persist_state
from vscan.scraper.scheduler import (
    GLOBAL_KEY,
    Cursor,
    Scheduler,
    next_interval,
    retry_delay,
)
from vscan.sources import make_source
from vscan.sources.base import SearchQuery, iter_leaves
from vscan.stats import compute_market_stats, refresh_market_snapshot

log = get_logger("scheduler")

RETRY_OTHER_PROXY = 3
RETRYABLE = frozenset({Outcome.RATE_LIMITED, Outcome.FORBIDDEN, Outcome.NET_ERROR})
SOURCES = {"global_feed": "global_feed", "catalog_feed": "catalog_feed", "backfill": "backfill"}


class Engine:
    def __init__(self, settings: Settings, db: asyncpg.Pool, status: dict[str, Any]) -> None:
        self.settings = settings
        self.db = db
        self.status = status
        self.proxies = ProxyPool.from_settings(settings)
        self.metrics = Metrics()
        self.source = make_source(settings)
        self.platform = self.source.name
        self.meter = TrafficMeter(
            settings.proxy_budget_bytes, settings.proxy_traffic_overhead, self.platform
        )
        self.fetcher = Fetcher(settings, self.proxies, self.metrics, self.meter, self.source)
        self._budget_logged = False
        self._saved_level = 0
        self.governor: RateGovernor | None = None
        if settings.boost_min_interval_s > 0:
            self.governor = RateGovernor(
                base_floor=settings.proxy_interval_min_s,
                hard_floor=min(settings.boost_min_interval_s, settings.proxy_interval_min_s),
                step=settings.boost_step,
                threshold=settings.block_threshold,
                grace_s=settings.block_grace_s,
                proxies=len(self.proxies.slots),
            )
            gov = self.governor
            self.proxies.on_refusal = lambda label: gov.record_refusal(time.monotonic(), label)
            self.proxies.on_success = gov.record_success

            def gate() -> None:
                if gov.halted:
                    raise ScrapingHalted

            self.fetcher.gate = gate
        self.scheduler = Scheduler(
            settings, db, global_feed=self.source.has_global_feed, platform=self.platform
        )
        self.tasks_done = 0
        self.items_new = 0
        self.started = time.monotonic()

    # --- démarrage ----------------------------------------------------------------------

    async def leaves(self) -> list[int]:
        if self.settings.catalog_ids:
            return list(self.settings.catalog_ids)
        rows = await self.db.fetch(
            "SELECT id FROM catalogs WHERE platform = $1 AND is_leaf ORDER BY id", self.platform
        )
        return [r["id"] for r in rows]

    async def refresh_catalogs(self) -> int:
        cats = await self.fetcher.catalogs()
        n = await upsert_catalogs(self.db, cats, self.platform)
        leaves = sum(1 for _ in iter_leaves(cats))
        log.info("catalogs.refresh", component="catalogs", catalogs=n, leaves=leaves)
        return n

    async def bootstrap(self) -> None:
        """Arbre des catégories (avec backoff si la plateforme refuse), puis curseurs."""
        await self.meter.load(self.db)
        if self.governor is not None:
            level = await self.db.fetchval(
                "SELECT level FROM rate_control WHERE platform = $1", self.platform
            )
            self.governor.level = self._saved_level = min(int(level or 0), HALTED)
        delay = 10.0
        while not self._stopped():
            try:
                await self.refresh_catalogs()
                break
            except BudgetExhausted:
                break
            except Exception as exc:  # réseau, blocage, format changé : on réessaie plus tard
                known = await self.db.fetchval(
                    "SELECT count(*) FROM catalogs WHERE platform = $1 AND is_leaf", self.platform
                )
                log.warning(
                    "catalogs.refresh_failed",
                    component="catalogs",
                    error=repr(exc)[:300],
                    retry_in_s=delay,
                    known_leaves=known,
                )
                if known:
                    break  # on travaille avec l'arbre déjà en base
                await asyncio.sleep(delay)
                delay = min(delay * 2, 600.0)
        await self.meter.save(self.db)  # trafic de l'arbre des catégories, avant les workers
        await self.scheduler.load()
        created = await self.scheduler.ensure_cursors(await self.leaves())
        log.info(
            "scheduler.ready",
            cursors=len(self.scheduler.cursors),
            created=created,
            **self.scheduler.summary(),
        )

    # --- exécution ----------------------------------------------------------------------

    async def run(self) -> None:
        await self.bootstrap()
        n_workers = max(1, len(self.proxies.slots) * self.settings.workers_per_proxy)
        background = [
            self._every(10, self._flush, "flush"),
            self._every(3600, self._purge, "purge"),
            self._every(
                self.settings.catalog_refresh_interval_s,
                self._refresh_tree,
                "catalogs",
                first_delay=self.settings.catalog_refresh_interval_s,
            ),
            self._every(60, self.scheduler.maybe_new_cycle, "cycle"),
            self._every(self.settings.stats_interval_s, self._stats, "stats", first_delay=30),
        ]
        if self.governor is not None:
            background.append(self._every(self.settings.boost_tick_s, self._regulate, "regulate"))
        workers = [self._worker(i) for i in range(n_workers)]
        log.info(
            "engine.start",
            platform=self.platform,
            workers=n_workers,
            proxies=len(self.proxies.slots),
        )
        if self.platform == "leboncoin" and not self.settings.proxy_list():
            log.warning(
                "engine.no_proxy",
                component="client",
                hint="leboncoin sans proxy : connexion directe depuis l'IP du VPS, refusée par"
                " Datadome et risquée pour Vinted (docs/deploiement.md, section Leboncoin)",
            )
        try:
            await asyncio.gather(*background, *workers)
        finally:
            with contextlib.suppress(Exception):
                await self._flush()
            await self.fetcher.close()

    async def _every(
        self,
        period: float,
        fn: Callable[[], Awaitable[Any]],
        name: str,
        first_delay: float = 0.0,
    ) -> None:
        await asyncio.sleep(first_delay)
        while True:
            try:
                await fn()
            except Exception as exc:  # une tâche de fond ne doit pas arrêter le scraper
                log.error("background.failed", task=name, error=repr(exc)[:300])
            await asyncio.sleep(period)

    async def _refresh_tree(self) -> None:
        if self._stopped():
            return
        try:
            await self.refresh_catalogs()
        except (BudgetExhausted, ScrapingHalted):
            return
        created = await self.scheduler.ensure_cursors(await self.leaves())
        if created:
            log.info("scheduler.cursors_added", created=created)

    async def _worker(self, idx: int) -> None:
        while True:
            if self._stopped():
                await self._halt()
            cursor = await self.scheduler.next_task()
            try:
                await self.execute(cursor)
            except (BudgetExhausted, ScrapingHalted):
                pass  # curseur laissé tel quel ; le worker s'arrête au tour suivant
            except Exception as exc:  # jamais de crash du worker : on replanifie plus tard
                log.error("task.crash", key=cursor.key, error=repr(exc)[:300], worker=idx)
                cursor.failures += 1
                cursor.next_run_at = datetime.now(UTC) + timedelta(
                    seconds=retry_delay(cursor.failures)
                )
                with contextlib.suppress(Exception):
                    await self.scheduler.save(cursor)
            finally:
                self.scheduler.done(cursor)
                self.tasks_done += 1

    async def execute(self, c: Cursor) -> None:
        if c.kind in ("global_feed", "catalog_feed"):
            await self._feed(c)
        elif c.kind == "backfill":
            await self._backfill_page(c)

    async def _store(self, c: Cursor, proxy: str, items: list[Any]) -> tuple[int, int, int]:
        """Rend (nouvelles, mises à jour, nouvellement rattachées à la catégorie)."""
        res = await upsert_items(
            self.db,
            items,
            source=SOURCES[c.kind],
            catalog_id=c.catalog_id,
            platform=self.platform,
        )
        self.metrics.record_items(proxy, res.new, res.updated)
        self.items_new += res.new
        return res.new, res.updated, res.attributed

    async def _feed(self, c: Cursor) -> None:
        now = datetime.now(UTC)
        elapsed = (now - c.last_run_at).total_seconds() if c.last_run_at else None
        is_global = c.key == GLOBAL_KEY
        max_pages = (
            self.settings.global_feed_max_pages
            if is_global
            else self.settings.catalog_feed_max_pages
        )
        new_total = updated_total = pages = 0
        page_full_new = False
        failed = False
        for page in range(1, max_pages + 1):
            r = await self._fetch(
                SearchQuery(page=page, catalog_id=c.catalog_id),
                kind=c.kind,
                catalog_id=c.catalog_id,
            )
            if r.outcome is not Outcome.OK or r.page is None:
                failed = True
                break
            pages += 1
            new, updated, attributed = await self._store(c, r.proxy, r.page.items)
            # « Nouveau pour ce flux » : jamais vu, ou vu seulement par le flux global (sans
            # catégorie). Sinon le flux global, plus rapide, ferait s'arrêter ce flux à la page 1.
            fresh = new + attributed
            new_total += fresh
            updated_total += updated - attributed
            page_full_new = bool(r.page.items) and fresh == len(r.page.items)
            # On s'arrête dès qu'on retombe sur des annonces connues ou en fin de résultats.
            if not page_full_new or len(r.page.items) < self.source.per_page // 2:
                break
        c.runs += 1
        if failed and pages == 0:
            c.failures += 1
            c.next_run_at = datetime.now(UTC) + timedelta(seconds=retry_delay(c.failures))
        else:
            first = c.last_run_at is None  # premier passage réussi : tout est nouveau, normal
            c.failures = 0
            c.last_run_at = now
            c.last_new = new_total
            c.items_seen += new_total
            if is_global:
                c.interval_s = self.settings.global_feed_interval_s
            else:
                c.interval_s = next_interval(
                    c.interval_s,
                    new_total,
                    elapsed,
                    page_full_new and not first and pages >= max_pages,
                    self.settings.catalog_feed_min_interval_s,
                )
            c.next_run_at = datetime.now(UTC) + timedelta(seconds=c.interval_s)
        await self.scheduler.save(c)
        log.info(
            "feed.done",
            component="feed",
            kind=c.kind,
            catalog_id=c.catalog_id,
            pages=pages,
            new=new_total,
            updated=updated_total,
            interval_s=round(c.interval_s or 0, 1),
            failed=failed,
        )

    async def _fetch(self, query: SearchQuery, **ctx: Any) -> FetchResult:
        """Une page, relancée tout de suite sur un AUTRE proxy si celui-ci est bloqué (429/403)
        ou injoignable, tant qu'un proxy sain jamais essayé pour cette page existe (au plus
        RETRY_OTHER_PROXY essais).

        Pas de boucle sans backoff : chaque proxy n'est essayé qu'une fois par page (même une
        erreur réseau, qui ne met le proxy en cooldown qu'au 3e échec) et garde son propre
        intervalle ; sans autre proxy sain, on rend l'échec et le curseur prend son backoff.
        """
        attempts = min(RETRY_OTHER_PROXY, len(self.proxies.slots))
        tried: set[str] = set()
        r = await self.fetcher.items(query, **ctx)
        for attempt in range(2, attempts + 1):
            tried.add(r.proxy)
            if r.outcome not in RETRYABLE or self.proxies.healthy_count(exclude=tried) == 0:
                break
            log.info("request.retry", component="client", attempt=attempt, after=r.proxy, **ctx)
            r = await self.fetcher.items(query, exclude=frozenset(tried), **ctx)
        return r

    async def _backfill_page(self, c: Cursor) -> None:
        r = await self._fetch(
            SearchQuery(
                page=c.page,
                catalog_id=c.catalog_id,
                price_from_cents=c.price_from_cents,
                price_to_cents=c.price_to_cents,
            ),
            kind="backfill",
            catalog_id=c.catalog_id,
        )
        c.runs += 1
        if r.outcome is not Outcome.OK or r.page is None:
            c.failures += 1
            c.next_run_at = datetime.now(UTC) + timedelta(seconds=retry_delay(c.failures))
            await self.scheduler.save(c)
            return
        c.failures = 0
        new, updated, _ = await self._store(c, r.proxy, r.page.items)
        c.last_run_at = datetime.now(UTC)
        c.items_seen += new
        c.last_new = new
        fields = dict(
            component="backfill",
            catalog_id=c.catalog_id,
            price_from=c.price_from_cents,
            price_to=c.price_to_cents,
            page=c.page,
            depth=c.depth,
            new=new,
            updated=updated,
            total=r.page.total_entries,
        )
        if c.page == 1 and r.page.total_entries >= self.source.pagination_cap:
            children = await self.scheduler.split(c)
            if children:
                log.info("backfill.split", children=[ch.key for ch in children], **fields)
                return
        c.page += 1
        if c.page > max(1, r.page.total_pages) or not r.page.items:
            c.state = "done"
            log.info("backfill.done", **fields)
        else:
            log.info("backfill.page", **fields)
        c.next_run_at = datetime.now(UTC)
        await self.scheduler.save(c)

    # --- tâches de fond -----------------------------------------------------------------

    def _stopped(self) -> bool:
        return self.meter.exhausted or (self.governor is not None and self.governor.halted)

    async def _halt(self) -> None:
        """Budget de trafic atteint ou blocages répétés : le worker ne prend plus de tâche, pour
        toujours (le processus reste en vie, sinon Docker le relancerait ; le heartbeat et l'API
        continuent)."""
        if not self._budget_logged:
            self._budget_logged = True
            if self.meter.exhausted:
                log.error(
                    "budget.exhausted",
                    component="budget",
                    used_bytes=self.meter.used,
                    budget_bytes=self.meter.limit,
                    hint="scraping arrêté ; relever VSCAN_PROXY_BUDGET_BYTES pour reprendre",
                )
            else:
                log.error(
                    "rate.halted",
                    component="regulator",
                    hint="scraping arrêté après deux blocages ; voir docs/deploiement.md",
                )
            with contextlib.suppress(Exception):
                await self._flush()
        await asyncio.Event().wait()

    async def _regulate(self) -> None:
        """Un tick du régulateur : niveau d'escalade, puis plancher des proxies."""
        gov = self.governor
        if gov is None or (gov.halted and gov.level == self._saved_level):
            return
        if not gov.halted:
            late_feeds, late_backfill = self.scheduler.lateness(self.settings.boost_overdue_grace_s)
            changed = gov.tick(time.monotonic(), late_feeds=late_feeds, late_backfill=late_backfill)
            for slot in self.proxies.slots:
                slot.interval_min_s = gov.floor
                slot.interval_s = max(slot.interval_s, gov.floor)
            if changed and gov.halted:
                log.error("rate.level", component="regulator", level=gov.level, action="arrêt")
            elif changed:
                log.warning(
                    "rate.level",
                    component="regulator",
                    level=gov.level,
                    action="le rattrapage des anciennes annonces ne fait plus accélérer",
                )
        if gov.level != self._saved_level:
            # Réessayé à chaque tick tant que l'écriture n'a pas réussi.
            await self.db.execute(
                """
                INSERT INTO rate_control (platform, level) VALUES ($2, $1)
                ON CONFLICT (platform) DO UPDATE SET level = EXCLUDED.level, updated_at = now()
                """,
                gov.level,
                self.platform,
            )
            self._saved_level = gov.level

    async def _flush(self) -> None:
        await self.meter.save(self.db)
        await self.metrics.flush(self.db, self.platform)
        await persist_state(self.db, self.proxies.slots, self.platform)
        self.status.update(
            state=(
                "budget_exhausted"
                if self.meter.exhausted
                else "halted_blocked"
                if self._stopped()
                else "running"
            ),
            rate_level=self.governor.level if self.governor else None,
            rate_floor_s=round(self.governor.floor, 3) if self.governor else None,
            proxy_traffic_bytes=self.meter.used,
            proxy_budget_bytes=self.meter.limit,
            uptime_s=int(time.monotonic() - self.started),
            tasks_done=self.tasks_done,
            items_new=self.items_new,
            proxies_healthy=self.proxies.healthy_count(),
            proxies_total=len(self.proxies.slots),
            events_dropped=SINK.dropped,
            **self.scheduler.summary(),
        )

    async def _stats(self) -> None:
        started = time.monotonic()
        days = self.settings.stats_window_days
        groups = await compute_market_stats(self.db, days, self.platform)
        await refresh_market_snapshot(self.db, days, self.platform)
        log.info(
            "stats.done",
            component="stats",
            groups=groups,
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    async def _purge(self) -> None:
        ev = await self.db.execute(
            "DELETE FROM scrape_events"
            " WHERE platform = $2 AND ts < now() - make_interval(days => $1)",
            self.settings.events_retention_days,
            self.platform,
        )
        mt = await self.db.execute(
            "DELETE FROM metrics_minute"
            " WHERE platform = $2 AND minute < now() - make_interval(days => $1)",
            self.settings.metrics_retention_days,
            self.platform,
        )
        log.info("retention.purge", events=ev, metrics=mt)
