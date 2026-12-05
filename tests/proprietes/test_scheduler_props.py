from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from vscan.scraper.scheduler import FEED_MAX_INTERVAL_S, next_interval, split_range


@given(st.integers(0, 10**7), st.one_of(st.none(), st.integers(1, 10**7)))
def test_split_partitions_the_range(lo: int, width: int | None) -> None:
    hi = None if width is None else lo + width
    halves = split_range(lo, hi)
    if halves is None:
        assert hi is not None and hi - lo < 2
        return
    (a_lo, a_hi), (b_lo, b_hi) = halves
    assert a_lo == lo and a_hi == b_lo and b_hi == hi  # contiguës, mêmes bornes que le parent
    assert a_hi is not None and a_lo < a_hi
    assert b_hi is None or b_lo < b_hi


@given(st.integers(0, 10**6), st.one_of(st.none(), st.integers(2, 10**6)))
def test_repeated_split_terminates(lo: int, width: int | None) -> None:
    lo_, hi_ = lo, (None if width is None else lo + width)
    for _ in range(64):
        h = split_range(lo_, hi_)
        if h is None:
            return
        lo_, hi_ = h[0]  # toujours la moitié basse : bornée, elle rétrécit
    raise AssertionError("le découpage ne termine pas")


@given(
    st.one_of(st.none(), st.floats(1, 1e5)),
    st.integers(0, 10**4),
    st.one_of(st.none(), st.floats(0, 1e6)),
    st.booleans(),
)
def test_interval_bounded(prev: float | None, new: int, elapsed: float | None, full: bool) -> None:
    v = next_interval(prev, new, elapsed, full, 60.0)
    assert 60.0 <= v <= FEED_MAX_INTERVAL_S
    if full and prev:
        assert v <= max(60.0, prev)  # une page pleine de nouveautés ne ralentit jamais
