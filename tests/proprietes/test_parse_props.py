from __future__ import annotations

from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from vscan.sources.vinted import money_to_cents, parse_item


@given(st.decimals(min_value=0, max_value=10**6, places=2, allow_nan=False))
def test_money_roundtrip(d: Decimal) -> None:
    cents = money_to_cents({"amount": f"{d:.2f}"})
    assert cents is not None and Decimal(cents) / 100 == d.quantize(Decimal("0.01"))


@given(st.one_of(st.none(), st.text(), st.booleans(), st.lists(st.integers())))
def test_money_never_raises(v: object) -> None:
    out = money_to_cents(v)
    assert out is None or out >= 0


@given(st.text(max_size=40), st.integers(1, 10**12))
def test_item_url_is_always_http(url: str, item_id: int) -> None:
    item = parse_item({"id": item_id, "title": "t", "price": {"amount": "1"}, "url": url})
    assert item is not None and item.url.startswith(("https://", "http://"))
