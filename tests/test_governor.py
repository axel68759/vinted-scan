"""Régulateur de débit : accélération selon le retard, escalade et arrêt sur blocages."""

from __future__ import annotations

import asyncio
import contextlib
import time
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from tests.fake_vinted.harness import fake_vinted
from tests.test_engine import settings_for
from vscan.config import Settings
from vscan.logs import setup_logging
from vscan.scraper.engine import Engine
from vscan.scraper.governor import HALTED, RateGovernor
from vscan.scraper.proxies import Outcome, ProxyPool
from vscan.scraper.scheduler import Cursor, Scheduler


def gov(**kw: float) -> RateGovernor:
    base: dict[str, float] = dict(  # proxies=1 par défaut
        base_floor=1.0, hard_floor=0.25, step=0.1, threshold=3, grace_s=60
    )
    base.update(kw)
    return RateGovernor(**base)  # type: ignore[arg-type]


def test_floor_goes_down_to_the_hard_limit_while_late_and_back_up_when_not() -> None:
    g = gov()
    floors = []
    for t in range(40):
        g.tick(t, late_feeds=True, late_backfill=False)
        floors.append(g.floor)
    assert floors == sorted(floors, reverse=True), "le plancher ne descend que progressivement"
    assert floors[0] == pytest.approx(0.9)
    assert min(floors) == pytest.approx(0.25), "jamais sous la limite dure"
    for t in range(40, 80):
        g.tick(t, late_feeds=False, late_backfill=False)
    assert g.floor == pytest.approx(1.0), "sans retard, retour au rythme sage, pas au-delà"


def test_backfill_counts_as_late_until_the_first_block() -> None:
    g = gov()
    g.tick(0, late_feeds=False, late_backfill=True)
    assert g.floor < 1.0, "niveau 0 : le rattrapage fait accélérer"
    for t in (1, 2, 3):
        g.record_refusal(t)
    assert g.tick(4, late_feeds=False, late_backfill=True) is True
    assert g.level == 1 and g.floor == 1.0, "premier blocage : niveau 1, retour au rythme sage"
    for t in range(5, 20):
        g.tick(t, late_feeds=False, late_backfill=True)
    assert g.floor == 1.0, "niveau 1 : le rattrapage seul ne fait plus accélérer"
    g.tick(20, late_feeds=True, late_backfill=True)
    assert g.floor < 1.0, "niveau 1 : les nouveautés en retard font encore accélérer"


def test_second_block_halts_and_in_flight_refusals_do_not_count() -> None:
    g = gov(grace_s=60)
    for t in (1, 2, 3):
        g.record_refusal(t)
    g.tick(4, late_feeds=True, late_backfill=True)
    assert g.level == 1
    # Refus des requêtes déjà en vol (pendant la grâce) : ignorés.
    for t in (5, 6, 7):
        g.record_refusal(t)
    g.tick(8, late_feeds=True, late_backfill=True)
    assert g.level == 1
    # Des refus entrecoupés de réponses OK : le proxy n'est pas bloqué.
    for t in (100, 200, 300, 400):
        g.record_refusal(t)
        g.record_success()
        g.tick(t + 1, late_feeds=True, late_backfill=True)
    assert g.level == 1
    for t in (1000, 1001, 1002):
        g.record_refusal(t)
    assert g.tick(1003, late_feeds=True, late_backfill=True) is True
    assert g.halted and g.level == HALTED
    g.record_refusal(1004)
    assert g.tick(1005, late_feeds=True, late_backfill=True) is False
    assert g.level == HALTED, "l'arrêt est définitif jusqu'à intervention"


def test_a_persistent_block_on_the_single_direct_proxy_halts_despite_growing_cooldowns() -> None:
    """Revue n° 2 de la PR #17 : le cooldown double à chaque échec (30, 60, 120… 900 s). Avec
    une fenêtre de temps fixe, le niveau 2 n'arrivait jamais sur le seul proxy direct."""
    g = gov(grace_s=60)
    t, cooldown, halted_at = 0.0, 30.0, None
    while t < 3 * 3600:
        g.record_refusal(t)  # le proxy entre en cooldown, aucun OK entre-temps
        if g.tick(t + 1, late_feeds=True, late_backfill=True) and g.halted:
            halted_at = t
            break
        t += cooldown
        cooldown = min(900.0, cooldown * 2)
    assert halted_at is not None, "un blocage persistant doit finir par arrêter le scraper"
    assert halted_at < 3600


def test_one_struggling_proxy_among_healthy_ones_does_not_escalate() -> None:
    """Revue PR #17 : un seul proxy en difficulté parmi trois ne doit pas faire escalader."""
    g = gov(proxies=3)
    for t in (1, 2, 3, 4, 5):
        g.record_refusal(t, "p1")
    g.tick(6, late_feeds=True, late_backfill=True)
    assert g.level == 0, "p1 bloqué, mais p2 et p3 sains"
    for t in (7, 8):
        g.record_refusal(t, "p2")
    g.tick(9, late_feeds=True, late_backfill=True)
    assert g.level == 0, "p2 pas encore bloqué (2 entrées sur 3)"
    g.record_refusal(10, "p2")  # la moitié des proxies (2 sur 3) est bloquée : blocage
    assert g.tick(11, late_feeds=True, late_backfill=True) is True
    assert g.level == 1


def test_a_burst_of_in_flight_refusals_on_one_proxy_counts_once() -> None:
    """Revue PR #17 : 3 requêtes en vol refusées en rafale = une seule entrée en cooldown."""
    pool = ProxyPool.from_settings(Settings())
    (slot,) = pool.slots
    seen: list[str] = []
    pool.on_refusal = seen.append
    slot.in_flight = 3
    for _ in range(3):
        pool.release(slot, Outcome.RATE_LIMITED)
    assert seen == [slot.label]
    slot.cooldown_until = 0.0  # cooldown fini : un nouveau refus compte de nouveau
    slot.in_flight = 1
    pool.release(slot, Outcome.FORBIDDEN)
    assert seen == [slot.label, slot.label]
    slot.in_flight = 1
    pool.release(slot, Outcome.HTTP_ERROR)
    assert len(seen) == 2, "seuls les 429/403 comptent"
    ok: list[str] = []
    pool.on_success = ok.append
    slot.in_flight = 1
    pool.release(slot, Outcome.OK)
    assert ok == [slot.label], "une réponse OK est signalée (elle débloque le proxy)"


def _cursor(key: str, kind: str, late_s: float, state: str = "pending") -> Cursor:
    return Cursor(
        key=key,
        kind=kind,
        catalog_id=1,
        state=state,
        next_run_at=datetime.now(UTC) - timedelta(seconds=late_s),
    )


def test_lateness_distinguishes_feeds_and_backfill() -> None:
    """Revue PR #17 : définition du retard (grâce, curseurs en vol, backoff, tranches faites)."""
    sch = Scheduler(Settings(), None)  # type: ignore[arg-type]

    def late(*cursors: Cursor, in_flight: tuple[str, ...] = ()) -> tuple[bool, bool]:
        sch.cursors = {c.key: c for c in cursors}
        sch.in_flight = set(in_flight)
        return sch.lateness(120)

    assert late() == (False, False)
    assert late(_cursor("feed:1", "catalog_feed", 60)) == (False, False), "dans la grâce"
    assert late(_cursor("feed:1", "catalog_feed", 300)) == (True, False)
    assert late(_cursor("global", "global_feed", 300)) == (True, False)
    assert late(_cursor("feed:1", "catalog_feed", 300), in_flight=("feed:1",)) == (
        False,
        False,
    ), "un curseur en cours de traitement n'est pas en retard"
    assert late(_cursor("feed:1", "catalog_feed", -600)) == (False, False), (
        "un curseur en backoff (prévu plus tard) n'est pas en retard"
    )
    assert late(_cursor("bf:1", "backfill", 0)) == (False, True)
    assert late(_cursor("bf:1", "backfill", -60)) == (False, False), "tranche pas encore due"
    assert late(_cursor("bf:1", "backfill", 600, state="done")) == (False, False)
    assert late(_cursor("bf:1", "backfill", 600, state="split")) == (False, False)
    assert late(_cursor("bf:1", "backfill", 0), in_flight=("bf:1",)) == (False, False)


async def test_engine_wires_successes_so_isolated_refusals_never_add_up(
    clean: asyncpg.Pool,
) -> None:
    """Revue n° 3 de la PR #17 : dans le moteur, un OK doit remettre à zéro la série de
    cooldowns d'un proxy. Sinon, des 429 isolés au milieu de milliers d'OK finiraient par
    arrêter la production."""
    s = Settings(proxy_interval_min_s=0.4, boost_min_interval_s=0.05)
    engine = Engine(s, clean, {})
    gov_ = engine.governor
    assert gov_ is not None
    (slot,) = engine.proxies.slots

    def refused_then_cooldown_over() -> None:
        slot.in_flight = 1
        engine.proxies.release(slot, Outcome.RATE_LIMITED)
        slot.cooldown_until = 0.0  # le cooldown se termine

    for _ in range(4):  # 2 refus, un OK, 2 refus : jamais 3 de suite
        refused_then_cooldown_over()
        refused_then_cooldown_over()
        slot.in_flight = 1
        engine.proxies.release(slot, Outcome.OK)
        gov_.tick(time.monotonic(), late_feeds=True, late_backfill=True)
    assert gov_.level == 0, "des refus entrecoupés d'OK ne sont pas un blocage"
    for _ in range(3):
        refused_then_cooldown_over()
    gov_.tick(time.monotonic(), late_feeds=True, late_backfill=True)
    assert gov_.level == 1, "3 refus de suite sans OK : blocage"
    await engine.fetcher.close()


def test_hard_floor_must_not_exceed_base() -> None:
    with pytest.raises(ValueError):
        gov(hard_floor=2.0)


async def test_engine_speeds_up_then_backs_off_then_halts_and_stays_halted(
    clean: asyncpg.Pool,
) -> None:
    setup_logging("WARNING", persist=False)
    async with fake_vinted(("p1", "p2"), initial=20000, rate=20) as h:
        s = settings_for(
            h.url,
            list(h.proxies.values()),
            proxy_interval_s=0.4,
            proxy_interval_min_s=0.4,
            boost_min_interval_s=0.05,
            boost_tick_s=0.1,
            boost_step=0.2,
            boost_overdue_grace_s=0,
            block_threshold=3,
            block_grace_s=0.5,
            proxy_cooldown_base_s=0.2,
            proxy_cooldown_max_s=0.5,
        )
        status: dict[str, object] = {}
        engine = Engine(s, clean, status)
        assert engine.governor is not None
        task = asyncio.create_task(engine.run())
        try:
            # Retard (rattrapage au démarrage) : le plancher des proxies descend sous la base.
            await asyncio.wait_for(
                _until(lambda: all(sl.interval_min_s < 0.2 for sl in engine.proxies.slots)), 20
            )
            # Premier blocage : niveau 1 en base, plancher remis au rythme sage.
            # 4 s de refus : plusieurs entrées en cooldown (0,2 à 0,5 s chacune) sur les 2 proxies,
            # donc au moins les 3 du seuil même si peu de tâches sont dues.
            h.admin("/__admin/fail", proxy="*", status=429, seconds=4)
            await asyncio.wait_for(_until(lambda: engine.governor.level == 1), 20)
            await asyncio.wait_for(_until_level(clean, 1), 10)
            h.admin("/__admin/clear")
            await asyncio.sleep(1.0)  # au-delà de la grâce
            # Second blocage : arrêt.
            # Il faut 3 entrées en cooldown sans OK sur un proxy, alors que les curseurs en échec
            # sont repoussés d'une minute (peu de tâches dues) : environ 10 s ici, marge large.
            h.admin("/__admin/fail", proxy="*", status=429, seconds=60)
            await asyncio.wait_for(_until(lambda: status.get("state") == "halted_blocked"), 60)
            h.admin("/__admin/clear")
            await asyncio.sleep(0.3)  # les requêtes déjà en vol se terminent
            sent = sum(sl.requests_total for sl in engine.proxies.slots)
            await asyncio.sleep(1.0)
            assert sum(sl.requests_total for sl in engine.proxies.slots) == sent, (
                "plus aucune requête après l'arrêt"
            )
            assert not task.done(), "le processus reste en vie (sinon Docker le relance)"
            await asyncio.wait_for(_until_level(clean, HALTED), 10)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

        # Redémarrage : toujours arrêté, aucune requête.
        status2: dict[str, object] = {}
        engine2 = Engine(s, clean, status2)
        task2 = asyncio.create_task(engine2.run())
        try:
            await asyncio.wait_for(_until(lambda: status2.get("state") == "halted_blocked"), 15)
            await asyncio.sleep(0.5)
            assert sum(sl.requests_total for sl in engine2.proxies.slots) == 0
        finally:
            task2.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task2


async def _until_level(db: asyncpg.Pool, level: int) -> None:
    """Le niveau est écrit en base juste après le changement en mémoire : on l'attend."""
    while await db.fetchval("SELECT level FROM rate_control WHERE platform = 'vinted'") != level:  # noqa: ASYNC110
        await asyncio.sleep(0.05)


async def _until(cond: object) -> None:
    assert callable(cond)
    while not cond():  # noqa: ASYNC110 (état d'un autre composant, sondé)
        await asyncio.sleep(0.05)
