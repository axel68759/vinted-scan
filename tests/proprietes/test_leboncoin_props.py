"""Propriétés de la source leboncoin : parseur robuste, tranches de prix sans trou ni doublon."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from vscan.scraper.scheduler import split_range
from vscan.sources.base import SearchQuery
from vscan.sources.leboncoin import euro_bounds, parse_search_page

json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=20),
    lambda children: (
        st.lists(children, max_size=4) | st.dictionaries(st.text(max_size=12), children, max_size=4)
    ),
    max_leaves=12,
)
keys = st.sampled_from(
    [
        "list_id",
        "subject",
        "price",
        "price_cents",
        "url",
        "images",
        "attributes",
        "location",
        "owner",
        "category_id",
    ]
)


@settings(max_examples=300)
@given(st.lists(st.dictionaries(keys, json_values, max_size=10), max_size=8), json_values)
def test_parser_never_raises_and_texts_are_postgres_safe(
    ads: list[dict[str, object]], total: object
) -> None:
    page = parse_search_page(
        {"ads": ads, "total": total}, SearchQuery(), 35, 3500, "https://www.leboncoin.fr"
    )
    assert len(page.items) + page.skipped == len(ads)
    assert 0 <= page.total_entries <= 3500
    for it in page.items:
        for v in (it.title, it.brand, it.size, it.condition, it.url, it.photo_url, it.city):
            if v is not None:
                assert "\x00" not in v
                v.encode("utf-8")  # pas de surrogate isolé
        assert 0 <= it.price_cents <= 10**11 and it.url.startswith(("http://", "https://"))


def _in(price_eur: int, bounds: tuple[int | None, int | None]) -> bool:
    lo, hi = bounds
    return (lo is None or price_eur >= lo) and (hi is None or price_eur <= hi)


@given(
    st.integers(0, 200_000),
    st.integers(1, 200_000) | st.none(),
    st.integers(0, 3000),
)
def test_split_slices_partition_integer_euro_prices(lo: int, width: int | None, price: int) -> None:
    """Une tranche [lo, hi[ en centimes et ses deux moitiés : chaque prix entier en euros est
    dans la tranche ssi il est dans exactement une des moitiés (ni trou ni doublon)."""
    hi = None if width is None else lo + width
    halves = split_range(lo, hi)
    whole = _in(price, euro_bounds(lo, hi))
    assert whole == (lo <= price * 100 and (hi is None or price * 100 < hi))
    if halves is not None:
        inside = [_in(price, euro_bounds(a, b)) for a, b in halves]
        assert sum(inside) == (1 if whole else 0)
