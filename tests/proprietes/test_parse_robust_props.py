from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from vscan.sources.vinted import parse_items_page

json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=20),
    lambda children: (
        st.lists(children, max_size=4) | st.dictionaries(st.text(max_size=12), children, max_size=4)
    ),
    max_leaves=12,
)
keys = st.sampled_from(
    [
        "id",
        "title",
        "price",
        "item_box",
        "photo",
        "user",
        "url",
        "promoted",
        "favourite_count",
        "total_item_price",
    ]
)


@settings(max_examples=300)
@given(st.lists(st.dictionaries(keys, json_values, max_size=10), max_size=8), json_values)
def test_parser_never_raises_and_texts_are_postgres_safe(
    items: list[dict[str, object]], pag: object
) -> None:
    page = parse_items_page({"items": items, "pagination": pag})
    assert len(page.items) + page.skipped == len(items)
    for it in page.items:
        for v in (it.title, it.brand, it.size, it.condition, it.url, it.photo_url, it.currency):
            if v is not None:
                assert "\x00" not in v
                v.encode("utf-8")  # pas de surrogate isolé
        assert 0 <= it.price_cents <= 10**11 and it.url.startswith(("http://", "https://"))
