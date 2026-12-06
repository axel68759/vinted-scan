"""Test différentiel (chantier leboncoin, critère 2) : le refactor « source » ne change rien
pour Vinted.

Le golden a été produit par le code d'AVANT le refactor (commit 95b1dd9, `release/leboncoin`
au départ) : même faux Vinted (rate = 0, annonces déterministes par index), même suite de
tâches exécutées une à une dans un ordre fixe. On compare une empreinte des annonces, des
curseurs et des catégories (hors horodatages et hors colonnes ajoutées depuis).

Régénérer (seulement si un changement de comportement Vinted est VOULU) :
    VSCAN_GOLDEN_WRITE=1 uv run pytest -q tests/test_differentiel_vinted.py
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import asyncpg

from tests.fake_vinted.harness import fake_vinted
from tests.test_engine import settings_for
from vscan.logs import setup_logging
from vscan.scraper.engine import Engine

GOLDEN = Path(__file__).parent / "fixtures" / "golden_vinted.json"
BACKFILL_STEPS = 40

ITEM_COLS = (
    "id, title, price_cents, total_price_cents, currency, brand, size, condition, catalog_id,"
    " seller_id, seller_business, url, photo_url, favourite_count, view_count, promoted, source"
)
CURSOR_COLS = (
    "key, kind, catalog_id, price_from_cents, price_to_cents, parent_key, page, state, depth,"
    " items_seen, last_new, runs, cycle"
)
CATALOG_COLS = "id, parent_id, title, url, depth, is_leaf, path"


def _digest(rows: list[asyncpg.Record], base_url: str) -> str:
    """Empreinte des lignes ; l'URL du faux serveur (port aléatoire) est neutralisée."""
    h = hashlib.sha256()
    for r in rows:
        line = json.dumps(list(r.values()), default=str, ensure_ascii=False)
        h.update(line.replace(base_url, "BASE").encode())
        h.update(b"\n")
    return h.hexdigest()


async def snapshot(pool: asyncpg.Pool, base_url: str, queries: list[str]) -> dict[str, object]:
    items = await pool.fetch(f"SELECT {ITEM_COLS} FROM items ORDER BY id")
    cursors = await pool.fetch(f"SELECT {CURSOR_COLS} FROM scrape_cursors ORDER BY key")
    cats = await pool.fetch(f"SELECT {CATALOG_COLS} FROM catalogs ORDER BY id")
    history = await pool.fetchval("SELECT count(*) FROM item_price_history")
    return {
        "items": len(items),
        "items_sha256": _digest(items, base_url),
        "cursors": len(cursors),
        "cursors_sha256": _digest(cursors, base_url),
        "catalogs": len(cats),
        "catalogs_sha256": _digest(cats, base_url),
        "price_history_rows": history,
        # Les requêtes elles-mêmes : une borne de prix décalée ne change pas toujours les
        # annonces trouvées (le faux Vinted est petit), mais elle change la requête.
        "queries": len(queries),
        "queries_sha256": hashlib.sha256("\n".join(queries).encode()).hexdigest(),
    }


async def test_vinted_inchange_apres_refactor(clean: asyncpg.Pool) -> None:
    setup_logging("WARNING", persist=False)
    async with fake_vinted(("p1",), initial=3000, rate=0) as h:
        s = settings_for(h.url, list(h.proxies.values()), backfill_max_depth=2)
        engine = Engine(s, clean, {})
        try:
            await engine.bootstrap()
            sched = engine.scheduler
            # Nouveautés : flux global puis chaque catégorie, ordre des clés.
            for key in sorted(k for k, c in sched.cursors.items() if c.kind != "backfill"):
                await engine.execute(sched.cursors[key])
            # Rattrapage : toujours la première tranche « pending » par clé.
            for _ in range(BACKFILL_STEPS):
                pending = sorted(
                    k
                    for k, c in sched.cursors.items()
                    if c.kind == "backfill" and c.state == "pending"
                )
                if not pending:
                    break
                await engine.execute(sched.cursors[pending[0]])
        finally:
            await engine.fetcher.close()
        snap = await snapshot(clean, h.url, list(h.fake.queries))
    if os.environ.get("VSCAN_GOLDEN_WRITE"):
        GOLDEN.write_text(json.dumps(snap, indent=2) + "\n")
    expected = json.loads(GOLDEN.read_text())
    assert snap == expected
