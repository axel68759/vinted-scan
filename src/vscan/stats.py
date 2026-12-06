"""Statistiques de marché et bonnes affaires (requêtes partagées par le scraper et l'API).

Un groupe = plateforme x catégorie x marque x état (jamais deux plateformes mélangées : les
prix, les catégories et les états ne se comparent pas directement). Sa médiane (sur
`stats_window_days`) sert de prix de référence ; une bonne affaire est une annonce récente
sous `deals_max_ratio` x médiane, dans un groupe d'au moins `deals_min_group_size` annonces
(en dessous, la médiane ne veut rien dire).
"""

from __future__ import annotations

import json
from typing import Any

import asyncpg

from vscan.sources.base import PLATFORMS, Platform

MIN_GROUP_STORED = 5  # en dessous, le groupe n'est même pas gardé

_GROUPS_SQL = """
SELECT catalog_id, brand, condition, count(*)::int AS n,
       percentile_disc(0.25) WITHIN GROUP (ORDER BY price_cents) AS p25,
       percentile_disc(0.5) WITHIN GROUP (ORDER BY price_cents) AS median,
       percentile_disc(0.75) WITHIN GROUP (ORDER BY price_cents) AS p75
FROM items
WHERE platform = $3 AND first_seen_at > now() - make_interval(days => $1)
  AND catalog_id IS NOT NULL AND brand IS NOT NULL AND condition IS NOT NULL
  AND price_cents > 0
GROUP BY 1, 2, 3
HAVING count(*) >= $2
"""


async def compute_market_stats(
    pool: asyncpg.Pool, window_days: int, platform: Platform = "vinted"
) -> int:
    """Recalcule `market_stats` d'une plateforme d'un bloc (remplacement atomique)."""
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("DELETE FROM market_stats WHERE platform = $1", platform)
        status = await conn.execute(
            f"""
            INSERT INTO market_stats (platform, catalog_id, brand, condition, n, p25_cents,
                                      median_cents, p75_cents)
            SELECT $3, catalog_id, brand, condition, n, p25, median, p75 FROM ({_GROUPS_SQL}) g
            """,  # noqa: S608  (requête constante, valeurs paramétrées)
            window_days,
            MIN_GROUP_STORED,
            platform,
        )
    return int(status.split()[-1])


def subtree_filter(
    param: str, platform_param: str, column: str = "i.catalog_id", alias: str = "i"
) -> str:
    """Filtre SQL « la catégorie `param` de la plateforme `platform_param`, ou une de ses
    sous-catégories » (catégorie NULL : pas de filtre). Les ids de catégorie ne sont uniques
    que dans une plateforme : l'appelant fournit toujours la plateforme avec la catégorie."""
    # Fragments constants (placeholders $n et noms de colonnes) : les valeurs restent paramétrées.
    # `= ANY(ARRAY(...))` et non `IN (sous-requête)` : sous un OR, Postgres garde alors
    # l'index sur la colonne (l'ensemble est calculé une fois) au lieu d'un parcours complet.
    return f"""({param}::int IS NULL OR ({alias}.platform = {platform_param}::text
        AND {column} = ANY(ARRAY(
        WITH RECURSIVE sub(id) AS (
            SELECT {param}::int
            UNION SELECT c.id FROM catalogs c JOIN sub ON c.parent_id = sub.id
            WHERE c.platform = {platform_param}::text
        ) SELECT id FROM sub))))"""  # noqa: S608


async def market_overview(
    conn: asyncpg.Pool | asyncpg.Connection,
    days: int,
    catalog_id: int | None = None,
    platform: Platform | None = None,
) -> dict[str, Any]:
    """Agrégats de la page Marché (`docs/api.md`), sur toutes les catégories ou une branche,
    pour une plateforme ou toutes (`platform` None). Une catégorie demande une plateforme."""
    if catalog_id is not None and platform is None:
        raise ValueError("une catégorie n'a de sens que dans une plateforme")
    # Une catégorie choisie couvre aussi ses sous-catégories (arbre récursif).
    scope = """
        WITH RECURSIVE sub(id) AS (
            SELECT $2::int WHERE $2::int IS NOT NULL
            UNION SELECT c.id FROM catalogs c JOIN sub ON c.parent_id = sub.id
            WHERE c.platform = $3::text
        ),
        base AS (
            SELECT i.* FROM items i
            WHERE i.first_seen_at > now() - make_interval(days => $1) AND i.price_cents > 0
              AND ($3::text IS NULL OR i.platform = $3::text)
              AND ($2::int IS NULL OR i.catalog_id = ANY(ARRAY(SELECT id FROM sub)))
        )
    """
    top_catalogs = await conn.fetch(
        scope  # noqa: S608  (fragments constants, valeurs paramétrées)
        + """
        SELECT b.platform, b.catalog_id, coalesce(c.path, b.catalog_id::text) AS path,
               count(*)::int AS n,
               percentile_disc(0.5) WITHIN GROUP (ORDER BY b.price_cents) AS median_cents
        FROM base b LEFT JOIN catalogs c ON c.platform = b.platform AND c.id = b.catalog_id
        WHERE b.catalog_id IS NOT NULL GROUP BY 1, 2, 3 ORDER BY n DESC LIMIT 15
        """,
        days,
        catalog_id,
        platform,
    )
    top_brands = await conn.fetch(
        scope  # noqa: S608  (fragments constants, valeurs paramétrées)
        + """
        SELECT brand, count(*)::int AS n,
               percentile_disc(0.5) WITHIN GROUP (ORDER BY price_cents) AS median_cents
        FROM base WHERE brand IS NOT NULL GROUP BY 1 ORDER BY n DESC LIMIT 15
        """,
        days,
        catalog_id,
        platform,
    )
    conditions = await conn.fetch(
        scope  # noqa: S608  (fragments constants, valeurs paramétrées)
        + """
        SELECT condition, count(*)::int AS n,
               percentile_disc(0.5) WITHIN GROUP (ORDER BY price_cents) AS median_cents
        FROM base WHERE condition IS NOT NULL GROUP BY 1 ORDER BY n DESC
        """,
        days,
        catalog_id,
        platform,
    )
    histogram = await conn.fetch(
        scope  # noqa: S608  (fragments constants, valeurs paramétrées)
        + """
        , bounds(lo, hi) AS (VALUES (0, 500), (500, 1000), (1000, 1500), (1500, 2000),
            (2000, 3000), (3000, 5000), (5000, 7500), (7500, 10000), (10000, 20000),
            (20000, 50000), (50000, NULL))
        SELECT b.lo AS from_cents, b.hi AS to_cents, count(x.price_cents)::int AS n
        FROM bounds b
        LEFT JOIN base x ON x.price_cents >= b.lo AND (b.hi IS NULL OR x.price_cents < b.hi)
        GROUP BY b.lo, b.hi ORDER BY b.lo
        """,
        days,
        catalog_id,
        platform,
    )
    daily = await conn.fetch(
        scope  # noqa: S608  (fragments constants, valeurs paramétrées)
        + """
        SELECT to_char(date_trunc('day', first_seen_at), 'YYYY-MM-DD') AS day,
               count(*)::int AS new_items,
               percentile_disc(0.5) WITHIN GROUP (ORDER BY price_cents) AS median_cents
        FROM base GROUP BY 1 ORDER BY 1
        """,
        days,
        catalog_id,
        platform,
    )
    return {
        "top_catalogs": [dict(r) for r in top_catalogs],
        "top_brands": [dict(r) for r in top_brands],
        "conditions": [dict(r) for r in conditions],
        "price_histogram": [dict(r) for r in histogram],
        "daily": [dict(r) for r in daily],
    }


async def refresh_market_snapshot(
    pool: asyncpg.Pool, days: int, platform: Platform = "vinted"
) -> None:
    """Instantané de la plateforme du scraper, et celui de toutes les plateformes (`all`) :
    chaque scraper le recalcule, le dernier écrit gagne (même résultat). Tant qu'aucune autre
    plateforme n'a d'annonce, `all` est le même instantané : il n'est pas recalculé (le calcul
    parcourt la fenêtre entière, plusieurs minutes à 12 M d'annonces)."""
    mine = await market_overview(pool, days, platform=platform)
    others = [p for p in PLATFORMS if p != platform]
    # Une recherche d'index par plateforme (clé primaire (platform, id)), jamais un parcours.
    alone = True
    for other in others:
        if await pool.fetchval("SELECT EXISTS (SELECT 1 FROM items WHERE platform = $1)", other):
            alone = False
    every = mine if alone else await market_overview(pool, days, platform=None)
    for scope, payload in ((platform, mine), ("all", every)):
        await pool.execute(
            """
            INSERT INTO market_snapshot (scope, payload, computed_at) VALUES ($2, $1::jsonb, now())
            ON CONFLICT (scope) DO UPDATE SET payload = EXCLUDED.payload, computed_at = now()
            """,
            json.dumps(payload, default=str),
            scope,
        )


DEALS_SQL = """
SELECT i.platform, i.id, i.title, i.price_cents, m.median_cents, m.n AS group_n,
       round(i.price_cents::numeric / m.median_cents, 3)::float AS ratio,
       i.brand, i.condition, i.size, i.catalog_id, c.path AS catalog_path, i.url, i.photo_url,
       i.city, i.first_seen_at
FROM items i
JOIN market_stats m ON m.platform = i.platform AND m.catalog_id = i.catalog_id
                   AND m.brand = i.brand AND m.condition = i.condition
LEFT JOIN catalogs c ON c.platform = i.platform AND c.id = i.catalog_id
WHERE ($10::text IS NULL OR i.platform = $10::text)
  AND i.first_seen_at > now() - make_interval(days => $1::int)
  AND m.n >= $2::int
  AND m.median_cents > 0
  AND i.price_cents > 0
  AND i.price_cents <= m.median_cents * $3::float8
  AND {SUBTREE4}
  AND ($5::text IS NULL OR lower(i.brand) = lower($5))
  AND i.price_cents >= $7::bigint
  AND m.median_cents - i.price_cents >= $8::bigint
  AND ($9::text IS NULL OR NOT (i.title ~* $9::text))
ORDER BY ratio ASC, i.first_seen_at DESC
LIMIT $6
""".replace("{SUBTREE4}", subtree_filter("$4", "$10"))


async def find_deals(
    conn: asyncpg.Pool | asyncpg.Connection,
    *,
    min_group: int,
    max_ratio: float,
    days: int = 7,
    catalog_id: int | None = None,
    brand: str | None = None,
    limit: int = 50,
    min_price_cents: int = 0,
    min_saving_cents: int = 0,
    exclude_title_regex: str | None = None,
    platform: Platform | None = None,
) -> list[dict[str, Any]]:
    """Annonces sous `max_ratio` × la médiane de leur groupe (catégorie × marque × état).

    Filtres mesurés sur données réelles (docs/experiences.md, 2026-12-05) : sans prix plancher
    ni économie minimale, le haut de la liste est fait d'annonces à 1-2 € dans des groupes à
    médiane de 5-7 € ; les demandes (« je cherche… ») et emballages vides passent aussi.
    """
    if catalog_id is not None and platform is None:
        raise ValueError("une catégorie n'a de sens que dans une plateforme")
    rows = await conn.fetch(
        DEALS_SQL,
        days,
        min_group,
        max_ratio,
        catalog_id,
        brand,
        limit,
        min_price_cents,
        min_saving_cents,
        exclude_title_regex or None,
        platform,
    )
    return [dict(r) for r in rows]
