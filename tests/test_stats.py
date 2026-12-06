"""Critère 8 du contrat : bonnes affaires sous la médiane d'un groupe assez grand."""

from __future__ import annotations

import asyncpg
import pytest

from tests.test_repo import item
from vscan.config import Settings
from vscan.db.repo import upsert_catalogs, upsert_items
from vscan.sources.vinted import Catalog
from vscan.stats import compute_market_stats, find_deals, market_overview, refresh_market_snapshot


async def seed(pool: asyncpg.Pool) -> None:
    await upsert_catalogs(
        pool,
        {
            1: Catalog(1, "Hommes", None, None, 0, "Hommes", [10, 11]),
            10: Catalog(10, "Sneakers", None, 1, 1, "Hommes > Sneakers"),
            11: Catalog(11, "Vestes", None, 1, 1, "Hommes > Vestes"),
        },
    )
    # Grand groupe (catégorie 10, Nike, Bon état) : 30 annonces autour de 40 €, plus une à 10 €.
    big = [
        item(1000 + i, price=3500 + i * 30, brand="Nike", condition="Bon état") for i in range(30)
    ]
    big.append(item(1, price=1000, brand="Nike", condition="Bon état"))
    await upsert_items(pool, big, source="catalog_feed", catalog_id=10)
    # Petit groupe (catégorie 11) : 6 annonces, dont une très basse, mais groupe trop petit.
    small = [item(2000 + i, price=5000, brand="Zara", condition="Bon état") for i in range(5)]
    small.append(item(2, price=500, brand="Zara", condition="Bon état"))
    await upsert_items(pool, small, source="catalog_feed", catalog_id=11)


async def test_deal_listed_only_in_large_enough_group(clean: asyncpg.Pool) -> None:
    await seed(clean)
    assert await compute_market_stats(clean, 30) == 2
    median = await clean.fetchval(
        "SELECT median_cents FROM market_stats WHERE catalog_id = 10 AND brand = 'Nike'"
    )
    assert 3500 <= median <= 4500
    deals = await find_deals(clean, min_group=20, max_ratio=0.6)
    ids = [d["id"] for d in deals]
    assert ids == [1]  # l'annonce à 10 € du grand groupe, pas celle du petit groupe
    d = deals[0]
    assert d["ratio"] < 0.3 and d["group_n"] == 31 and d["catalog_path"] == "Hommes > Sneakers"
    # Recalcul idempotent (remplacement atomique).
    assert await compute_market_stats(clean, 30) == 2


async def test_market_overview_and_snapshot(clean: asyncpg.Pool) -> None:
    await seed(clean)
    m = await market_overview(clean, 30)
    assert m["top_catalogs"][0]["catalog_id"] == 10 and m["top_catalogs"][0]["n"] == 31
    assert {b["brand"] for b in m["top_brands"]} == {"Nike", "Zara"}
    assert sum(h["n"] for h in m["price_histogram"]) == 37
    assert m["daily"][0]["new_items"] == 37
    # Une catégorie parente couvre ses sous-catégories.
    sub = await market_overview(clean, 30, catalog_id=1, platform="vinted")
    assert sum(h["n"] for h in sub["price_histogram"]) == 37
    only = await market_overview(clean, 30, catalog_id=11, platform="vinted")
    assert sum(h["n"] for h in only["price_histogram"]) == 6
    await refresh_market_snapshot(clean, 30)
    # Un instantané pour la plateforme du scraper et un pour toutes les plateformes.
    scopes = [r[0] for r in await clean.fetch("SELECT scope FROM market_snapshot ORDER BY 1")]
    assert scopes == ["all", "vinted"]


async def test_deal_filters_measured_on_real_data(clean: asyncpg.Pool) -> None:
    """Prix plancher, économie minimale et titres exclus (seuils de docs/experiences.md)."""
    await seed(clean)
    extra = [
        item(3, price=300, brand="Nike", condition="Bon état", title="Nike pas chère"),
        item(4, price=900, brand="Nike", condition="Bon état", title="Je cherche cette paire"),
        item(5, price=800, brand="Nike", condition="Bon état", title="Boîte vide Nike"),
        # Mots proches mais légitimes : ils ne doivent pas être exclus.
        item(6, price=900, brand="Nike", condition="Bon état", title="Lot de 2 boxers, lotion"),
        # Fin de mot (\M) et expressions courantes : à garder.
        item(8, price=900, brand="Nike", condition="Bon état", title="Videogame Nike"),
        item(9, price=900, brand="Nike", condition="Bon état", title="Vide dressing Nike"),
        # Sous le ratio 0,9 mais à moins de 10 € de la médiane (~40 €).
        item(7, price=3200, brand="Nike", condition="Bon état", title="Nike presque au prix"),
    ]
    await upsert_items(clean, extra, source="catalog_feed", catalog_id=10)
    await compute_market_stats(clean, 30)
    loose = await find_deals(clean, min_group=20, max_ratio=0.6)
    assert {d["id"] for d in loose} == {1, 3, 4, 5, 6, 8, 9}
    strict = await find_deals(
        clean,
        min_group=20,
        max_ratio=0.6,
        min_price_cents=500,
        min_saving_cents=1000,
        exclude_title_regex=Settings().deals_exclude_title_regex,
    )
    # 3 € < plancher ; 4 et 5 exclus par leur titre ; 6, 8 et 9 gardées (mots proches).
    assert {d["id"] for d in strict} == {1, 6, 8, 9}
    # Économie minimale : l'annonce 7 passe le ratio 0,9 mais pas les 10 € d'écart.
    wide = await find_deals(clean, min_group=20, max_ratio=0.9)
    assert 7 in {d["id"] for d in wide}
    saving = await find_deals(clean, min_group=20, max_ratio=0.9, min_saving_cents=1000)
    assert 7 not in {d["id"] for d in saving} and 1 in {d["id"] for d in saving}


async def test_snapshot_all_is_not_recomputed_while_alone(
    clean: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Seule plateforme en base : `all` reprend l'instantané de la plateforme, sans second calcul
    (plusieurs minutes à 12 M d'annonces). Dès qu'une autre plateforme a des annonces, `all` est
    recalculé et les compte."""
    import vscan.stats as stats

    await seed(clean)
    calls: list[object] = []
    real = stats.market_overview

    async def spy(*a: object, **kw: object) -> dict[str, object]:
        calls.append(kw.get("platform"))
        return await real(*a, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(stats, "market_overview", spy)
    await refresh_market_snapshot(clean, 30)
    assert calls == ["vinted"]
    snap = {r[0]: r[1] for r in await clean.fetch("SELECT scope, payload FROM market_snapshot")}
    assert snap["all"] == snap["vinted"]

    await clean.execute(
        "INSERT INTO items (platform, id, title, price_cents, url, source)"
        " VALUES ('leboncoin', 1, 'x', 1000, 'https://e/1', 'test')"
    )
    calls.clear()
    await refresh_market_snapshot(clean, 30)
    assert calls == ["vinted", None]
    snap = {r[0]: r[1] for r in await clean.fetch("SELECT scope, payload FROM market_snapshot")}
    assert snap["all"] != snap["vinted"]
