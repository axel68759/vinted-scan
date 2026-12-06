from __future__ import annotations

from fastapi.testclient import TestClient

from tests.fake_vinted.server import LEAVES, Fake, create_app
from vscan.sources.vinted import (
    extract_catalog_tree,
    flatten_catalogs,
    iter_leaves,
    parse_items_page,
)


def test_fake_server_matches_parser() -> None:
    c = TestClient(create_app(Fake(initial=3000, rate=0)))
    assert c.get("/svc-catalogue/items").status_code == 401
    c.get("/")
    r = c.get("/svc-catalogue/items", params={"page": 1, "per_page": 96, "order": "newest_first"})
    page = parse_items_page(r.json())
    assert page.total_entries == 960 and len(page.items) == 96
    assert page.items[0].id > page.items[-1].id and page.items[0].brand
    assert c.get("/svc-catalogue/items", params={"page": 11}).status_code == 400
    r = c.get(
        "/svc-catalogue/items",
        params={"attribute_ids[catalog]": LEAVES[0], "price_from": 5, "price_to": 9.9},
    )
    prices = [i.price_cents for i in parse_items_page(r.json()).items]
    assert prices and all(500 <= p <= 990 for p in prices)
    cats = flatten_catalogs(extract_catalog_tree(c.get("/catalog").text))
    assert sorted(x.id for x in iter_leaves(cats)) == sorted(LEAVES)


def test_fake_server_failure_injection() -> None:
    c = TestClient(create_app(Fake(initial=100, rate=0)))
    c.post("/__admin/fail", json={"proxy": "p2", "status": 429, "seconds": 30})
    assert c.get("/", headers={"X-Fake-Proxy": "p2"}).status_code == 429
    assert c.get("/", headers={"X-Fake-Proxy": "p1"}).status_code == 200
