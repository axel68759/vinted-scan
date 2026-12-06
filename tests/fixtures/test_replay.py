from __future__ import annotations

import json

from tests.conftest import FIXTURES
from vscan.sources.vinted import (
    extract_catalog_tree,
    flatten_catalogs,
    iter_leaves,
    parse_item,
    parse_items_page,
)


def test_parse_real_page_fixture() -> None:
    data = json.loads((FIXTURES / "svc_catalogue_items.json").read_text())
    page = parse_items_page(data)
    assert page.total_entries == 960 and page.total_pages == 10 and page.per_page == 96
    assert len(page.items) == len(data["items"]) and page.skipped == 0
    first = page.items[0]
    assert first.id == 11097245802
    assert first.price_cents == 1300 and first.total_price_cents == 1435
    assert first.brand == "unicorno"
    assert first.size == "Taille unique" and first.condition == "Très bon état"
    assert first.url == "https://www.vinted.fr/items/11097245802-peluche-unicorno-grande-60cm"
    assert first.photo_url and "310x430" in first.photo_url
    # Données personnelles minimales : jamais le pseudo.
    assert "login" not in repr(first) and "anon_" not in repr(first)


def test_item_without_brand_uses_no_brand() -> None:
    data = json.loads((FIXTURES / "svc_catalogue_items.json").read_text())
    raw = next(i for i in data["items"] if "marque:" not in i["item_box"]["accessibility_label"])
    item = parse_item(raw)
    assert item is not None and item.brand is None and item.condition == "Très bon état"


def test_malformed_items_are_skipped_not_fatal() -> None:
    page = parse_items_page(
        {
            "items": [
                {"id": "x"},
                {"id": 1, "title": "t", "price": "abc"},
                3,
                {"id": 2, "title": "ok", "price": {"amount": "1.5"}},
                {"id": 2, "title": "dup", "price": {"amount": "1.5"}},
            ]
        }
    )
    assert [i.id for i in page.items] == [2] and page.skipped == 4
    assert page.items[0].price_cents == 150


def test_catalog_tree_from_page() -> None:
    html = (FIXTURES / "catalog_page_min.html").read_text()
    cats = flatten_catalogs(extract_catalog_tree(html))
    assert cats[1904].depth == 0 and cats[1904].parent_id is None
    leaves = list(iter_leaves(cats))
    assert leaves and all(c.depth > 0 and c.path.startswith("Women > ") for c in leaves)


def test_full_tree_fixture_counts() -> None:
    tree = json.loads((FIXTURES / "catalog_tree.json").read_text())
    cats = flatten_catalogs(tree)
    assert len(cats) == 2952
    assert sum(1 for _ in iter_leaves(cats)) == 2530
    # Invariant : chaque enfant pointe vers son parent, profondeur = parent + 1.
    for c in cats.values():
        for child in c.children:
            assert cats[child].parent_id == c.id and cats[child].depth == c.depth + 1


def test_bad_ids_and_prices_lose_one_item_not_the_page() -> None:
    page = parse_items_page(
        {
            "items": [
                {"id": "²", "title": "a", "price": {"amount": "1"}},
                {"id": -5, "title": "b", "price": {"amount": "1"}},
                {"id": 7, "title": "c", "price": {"amount": "1e30"}},
                {"id": 8, "title": "ok", "price": {"amount": "2"}, "user": {"id": 3}},
            ]
        }
    )
    assert [i.id for i in page.items] == [8] and page.skipped == 3
    # Sans champ `business`, on ne sait pas : None (ne pas écraser une valeur connue).
    assert page.items[0].seller_business is None


def test_absurd_values_are_rejected_fast() -> None:
    import time

    t = time.perf_counter()
    page = parse_items_page(
        {
            "items": [
                {"id": 1, "title": "a", "price": {"amount": "1e999999"}},
                {"id": 2, "title": "b", "price": {"amount": "9e999990"}},
                {"id": "9" * 5000, "title": "c", "price": {"amount": "1"}},
                {"id": 4, "title": "d", "price": {"amount": "12.345"}},
                {"id": 5, "title": "e", "price": 7},
                {"id": 6, "title": "f", "price": float("inf")},
            ]
        }
    )
    assert time.perf_counter() - t < 0.5
    assert [(i.id, i.price_cents) for i in page.items] == [(4, 1235), (5, 700)]


def test_unexpected_shapes_cost_one_item_at_most() -> None:
    ok = {"id": 9, "title": "ok", "price": {"amount": "2"}}
    page = parse_items_page(
        {
            "items": [
                {"id": 1, "title": "a", "price": {"amount": "1"}, "item_box": "x"},
                {"id": 2, "title": "b", "price": {"amount": "1"}, "photo": {"thumbnails": 5}},
                {"id": 3, "title": "c", "price": {"amount": "1"}, "user": [1]},
                {"id": 4, "title": "d", "price": {"amount": "1,5"}},
                ok,
            ],
            "pagination": [1, 2],
        }
    )
    ids = [i.id for i in page.items]
    assert 9 in ids and 4 not in ids and page.total_entries == 0
    assert len(page.items) + page.skipped == 5


def test_search_params_use_attribute_ids_and_exclusive_upper_bound() -> None:
    from vscan.sources.vinted import search_params

    p = search_params(page=2, catalog_id=1773, price_from_cents=1000, price_to_cents=2000)
    assert p == {
        "page": 2,
        "order": "newest_first",
        "attribute_ids[catalog]": 1773,
        "price_from": "10.00",
        "price_to": "19.99",
    }
    assert "catalog_ids" not in p
    assert "price_from" not in search_params(price_from_cents=0)


def test_search_params_zero_upper_bound_is_omitted() -> None:
    from vscan.sources.vinted import search_params

    assert "price_to" not in search_params(price_to_cents=0)
