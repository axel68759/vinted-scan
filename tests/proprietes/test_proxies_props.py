from __future__ import annotations

import asyncio

from hypothesis import given
from hypothesis import strategies as st

from vscan.scraper.proxies import Outcome, ProxyPool, ProxySlot


def slot(label: str = "p01-0000") -> ProxySlot:
    return ProxySlot(
        label=label,
        url=None,
        interval_s=2.0,
        interval_min_s=1.0,
        interval_max_s=30.0,
        cooldown_base_s=30.0,
        cooldown_max_s=900.0,
    )


outcomes = st.lists(st.sampled_from(list(Outcome)), max_size=60)


@given(outcomes)
def test_interval_and_cooldown_stay_bounded(seq: list[Outcome]) -> None:
    s = slot()
    now = 1000.0
    for o in seq:
        cd = s.record(o, now=now)
        assert 1.0 <= s.interval_s <= 30.0
        assert 0.0 <= cd <= 900.0
        assert 0.0 <= s.score <= 1.0
        if o in (Outcome.RATE_LIMITED, Outcome.FORBIDDEN):
            assert cd >= 30.0 and s.in_cooldown(now)
        now += 1
    assert s.requests_total == len(seq)


@given(st.integers(1, 12))
def test_consecutive_blocks_back_off_exponentially(n: int) -> None:
    s = slot()
    cds = [s.record(Outcome.RATE_LIMITED, now=0.0) for _ in range(n)]
    assert cds == sorted(cds)  # jamais de relance plus rapide après un nouveau blocage
    assert s.record(Outcome.OK, now=0.0) == 0.0 and s.consecutive_failures == 0


@given(st.lists(st.booleans(), min_size=2, max_size=6))
def test_acquire_never_returns_a_slot_in_cooldown(blocked: list[bool]) -> None:
    if all(blocked):
        blocked[0] = False
    slots = [slot(f"p{i:02d}-x") for i in range(len(blocked))]
    pool = ProxyPool(slots)

    async def go() -> None:
        for s, b in zip(slots, blocked, strict=True):
            if b:
                pool.release(s, Outcome.RATE_LIMITED)
            s.next_at = 0.0
        got = [await pool.acquire() for _ in range(blocked.count(False))]
        assert all(not g.in_cooldown() for g in got)
        assert {g.label for g in got} == {
            s.label for s, b in zip(slots, blocked, strict=True) if not b
        }

    asyncio.run(go())
