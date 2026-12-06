"""Écritures et lectures partagées par le scraper et l'API."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import asyncpg

from vscan.db import Conn
from vscan.sources.base import Catalog, Item, Platform


@dataclass(frozen=True, slots=True)
class UpsertResult:
    new_ids: list[int]
    updated: int
    price_changed: int
    # Annonces déjà connues mais sans catégorie, qui en reçoivent une avec ce lot (vues
    # d'abord par le flux global) : « nouvelles » du point de vue d'un flux de catégorie.
    attributed: int = 0

    @property
    def new(self) -> int:
        return len(self.new_ids)


_CHUNK = 200

_UPSERT_SQL = """
INSERT INTO items AS i (
    id, title, price_cents, total_price_cents, currency, brand, size, condition, catalog_id,
    seller_id, seller_business, url, photo_url, favourite_count, view_count, promoted, source,
    city, zipcode, platform
)
SELECT *, $20::text FROM unnest(
    $1::bigint[], $2::text[], $3::bigint[], $4::bigint[], $5::text[], $6::text[], $7::text[],
    $8::text[], $9::int[], $10::bigint[], $11::bool[], $12::text[], $13::text[], $14::bigint[],
    $15::bigint[], $16::bool[], $17::text[], $18::text[], $19::text[]
)
ON CONFLICT (platform, id) DO UPDATE SET
    title = EXCLUDED.title,
    price_cents = EXCLUDED.price_cents,
    total_price_cents = EXCLUDED.total_price_cents,
    currency = EXCLUDED.currency,
    brand = COALESCE(EXCLUDED.brand, i.brand),
    size = COALESCE(EXCLUDED.size, i.size),
    condition = COALESCE(EXCLUDED.condition, i.condition),
    catalog_id = COALESCE(EXCLUDED.catalog_id, i.catalog_id),
    seller_id = COALESCE(EXCLUDED.seller_id, i.seller_id),
    seller_business = COALESCE(EXCLUDED.seller_business, i.seller_business),
    url = EXCLUDED.url,
    photo_url = COALESCE(EXCLUDED.photo_url, i.photo_url),
    favourite_count = COALESCE(EXCLUDED.favourite_count, i.favourite_count),
    view_count = COALESCE(EXCLUDED.view_count, i.view_count),
    promoted = EXCLUDED.promoted,
    city = COALESCE(EXCLUDED.city, i.city),
    zipcode = COALESCE(EXCLUDED.zipcode, i.zipcode),
    last_seen_at = now()
"""


async def upsert_items(
    conn: asyncpg.Connection | asyncpg.Pool,
    items: Sequence[Item],
    *,
    source: str,
    catalog_id: int | None = None,
    platform: Platform = "vinted",
) -> UpsertResult:
    """Insère ou met à jour un lot d'annonces. Idempotent : rejouer le même lot ne crée rien.

    `catalog_id` : catégorie de la recherche ; à défaut, celle lue dans l'annonce (leboncoin)."""
    uniq: dict[int, Item] = {}
    for it in items:
        uniq[it.id] = it
    if not uniq:
        return UpsertResult([], 0, 0, 0)
    rows = sorted(uniq.values(), key=lambda r: r.id)
    # Sous-lots : un verrou consultatif par annonce, la table des verrous est partagée.
    results: list[UpsertResult] = []
    for start in range(0, len(rows), _CHUNK):
        chunk = rows[start : start + _CHUNK]
        ids = [r.id for r in chunk]
        if isinstance(conn, asyncpg.Pool):
            async with conn.acquire() as c:
                results.append(await _upsert(c, chunk, ids, source, catalog_id, platform))
        else:
            results.append(await _upsert(conn, chunk, ids, source, catalog_id, platform))
    return UpsertResult(
        new_ids=[i for r in results for i in r.new_ids],
        updated=sum(r.updated for r in results),
        price_changed=sum(r.price_changed for r in results),
        attributed=sum(r.attributed for r in results),
    )


async def _upsert(
    conn: Conn,
    rows: list[Item],
    ids: list[int],
    source: str,
    catalog_id: int | None,
    platform: Platform,
) -> UpsertResult:
    cats = [catalog_id if catalog_id is not None else r.catalog_id for r in rows]
    async with conn.transaction():
        # Verrou consultatif par id, pris dans l'ordre croissant : deux lots qui partagent des
        # annonces (même nouvelles, donc sans ligne à verrouiller) s'attendent au lieu de se
        # compter deux fois ou de s'interbloquer. Les ids d'annonces sont > 0 ; le verrou des
        # migrations est négatif. Deux plateformes peuvent partager un id : le verrou est
        # alors simplement commun (un peu plus d'attente, jamais d'erreur).
        await conn.execute(
            "SELECT pg_advisory_xact_lock(id) FROM unnest($1::bigint[]) AS id ORDER BY id", ids
        )
        rows_prev = await conn.fetch(
            "SELECT id, price_cents, catalog_id FROM items"
            " WHERE platform = $2 AND id = ANY($1::bigint[])",
            ids,
            platform,
        )
        prev = {r["id"]: r["price_cents"] for r in rows_prev}
        known_cat = {r.id: c for r, c in zip(rows, cats, strict=True)}
        attributed = sum(
            1 for r in rows_prev if r["catalog_id"] is None and known_cat.get(r["id"]) is not None
        )
        await conn.execute(
            _UPSERT_SQL,
            ids,
            [r.title for r in rows],
            [r.price_cents for r in rows],
            [r.total_price_cents for r in rows],
            [r.currency for r in rows],
            [r.brand for r in rows],
            [r.size for r in rows],
            [r.condition for r in rows],
            cats,
            [r.seller_id for r in rows],
            [r.seller_business for r in rows],
            [r.url for r in rows],
            [r.photo_url for r in rows],
            [r.favourite_count for r in rows],
            [r.view_count for r in rows],
            [r.promoted for r in rows],
            [source] * len(rows),
            [r.city for r in rows],
            [r.zipcode for r in rows],
            platform,
        )
        new_ids = [r.id for r in rows if r.id not in prev]
        changed = [r for r in rows if r.id in prev and prev[r.id] != r.price_cents]
        history = [(r.id, r.price_cents) for r in rows if r.id not in prev] + [
            (r.id, r.price_cents) for r in changed
        ]
        if history:
            await conn.execute(
                "INSERT INTO item_price_history (item_id, price_cents, platform)"
                " SELECT *, $3::text FROM unnest($1::bigint[], $2::bigint[])"
                " ON CONFLICT DO NOTHING",
                [h[0] for h in history],
                [h[1] for h in history],
                platform,
            )
    return UpsertResult(
        new_ids=new_ids,
        updated=len(rows) - len(new_ids),
        price_changed=len(changed),
        attributed=attributed,
    )


async def upsert_catalogs(
    conn: asyncpg.Connection | asyncpg.Pool,
    cats: dict[int, Catalog],
    platform: Platform = "vinted",
) -> int:
    if not cats:
        return 0
    vals = list(cats.values())
    await conn.execute(
        """
        INSERT INTO catalogs (id, parent_id, title, url, depth, is_leaf, path, platform)
        SELECT *, $8::text FROM unnest($1::int[], $2::int[], $3::text[], $4::text[],
                                       $5::smallint[], $6::bool[], $7::text[])
        ON CONFLICT (platform, id) DO UPDATE SET parent_id = EXCLUDED.parent_id,
            title = EXCLUDED.title, url = EXCLUDED.url, depth = EXCLUDED.depth,
            is_leaf = EXCLUDED.is_leaf,
            path = EXCLUDED.path, updated_at = now()
        """,
        [c.id for c in vals],
        [c.parent_id for c in vals],
        [c.title for c in vals],
        [c.url for c in vals],
        [c.depth for c in vals],
        [c.is_leaf for c in vals],
        [c.path for c in vals],
        platform,
    )
    # Catégories disparues de l'arbre : gardées (des annonces y renvoient) mais plus balayées.
    await conn.execute(
        "UPDATE catalogs SET is_leaf = false, updated_at = now()"
        " WHERE platform = $2 AND is_leaf AND NOT (id = ANY($1::int[]))",
        [c.id for c in vals],
        platform,
    )
    return len(vals)
