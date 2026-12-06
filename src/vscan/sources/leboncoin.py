"""Source leboncoin : recherche par `POST /finder/search` et lecture des annonces.

⚠️ Forme de l'API NON VÉRIFIÉE sur le réel : la sonde du 2026-12-06 a été bloquée par Datadome
(docs/leboncoin-api.md, docs/experiences.md). Le parseur suit la forme publique connue et il
est tolérant : un champ absent ou inattendu coûte au plus une annonce, jamais la page.

Périmètre (décision d'Axel) : mode + objets, pas d'immobilier, de véhicules, d'emploi ni de
services. Données gardées : id du vendeur (store_id numérique), type pro/particulier, ville,
code postal. Jamais le nom du vendeur ni les coordonnées.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from vscan.config import Settings
from vscan.sources.base import Catalog, HttpRequest, Item, Page, Platform, SearchQuery
from vscan.sources.vinted import MAX_PRICE_CENTS, _opt_int, money_to_cents
from vscan.text import clean_text

# Groupes (racines synthétiques, ids >= 900 000 pour ne croiser aucun id leboncoin) et
# catégories feuilles (ids leboncoin, à vérifier sur le réel : docs/leboncoin-api.md).
_GROUPS: list[tuple[int, str, list[tuple[int, str]]]] = [
    (
        900_001,
        "Mode",
        [
            (22, "Vêtements"),
            (53, "Chaussures"),
            (47, "Accessoires & Bagagerie"),
            (42, "Montres & Bijoux"),
        ],
    ),
    (900_002, "Famille", [(23, "Équipement bébé"), (54, "Vêtements bébé")]),
    (
        900_003,
        "Électronique",
        [
            (15, "Ordinateurs"),
            (82, "Accessoires informatique"),
            (17, "Téléphones & objets connectés"),
            (16, "Photo, audio & vidéo"),
            (43, "Consoles"),
            (83, "Jeux vidéo"),
        ],
    ),
    (
        900_004,
        "Maison & jardin",
        [
            (19, "Ameublement"),
            (20, "Électroménager"),
            (39, "Décoration"),
            (45, "Arts de la table"),
            (40, "Linge de maison"),
            (66, "Bricolage"),
            (52, "Jardin & plantes"),
        ],
    ),
    (
        900_005,
        "Loisirs",
        [
            (27, "Livres"),
            (26, "CD & musique"),
            (25, "DVD & films"),
            (41, "Jeux & jouets"),
            (29, "Sport & plein air"),
            (55, "Vélos"),
            (30, "Instruments de musique"),
            (69, "Antiquités"),
        ],
    ),
]

# Clés d'attributs connues pour la marque, l'état et la taille (elles varient selon la
# catégorie) : la première présente gagne.
_BRAND_KEYS = ("brand", "clothing_brand_a", "shoe_brand", "baby_clothing_brand", "phone_brand")
_CONDITION_KEYS = ("condition", "item_condition", "clothing_condition")
_SIZE_KEYS = ("clothing_tag", "clothing_size", "shoe_size", "baby_clothing_size")


def catalog_tree() -> dict[int, Catalog]:
    out: dict[int, Catalog] = {}
    for gid, gtitle, leaves in _GROUPS:
        group = Catalog(gid, gtitle, None, None, 0, gtitle, [lid for lid, _ in leaves])
        out[gid] = group
        for lid, title in leaves:
            out[lid] = Catalog(lid, title, None, gid, 1, f"{gtitle} > {title}")
    return out


def euro_bounds(lo_cents: int | None, hi_cents: int | None) -> tuple[int | None, int | None]:
    """Tranche [lo, hi[ en centimes -> bornes en euros entiers, toutes deux incluses (les prix
    leboncoin sont en euros entiers). Un prix p € est dans la tranche ssi lo <= 100p < hi."""
    lo = math.ceil(lo_cents / 100) if lo_cents else None
    hi = math.ceil(hi_cents / 100) - 1 if hi_cents is not None and hi_cents > 0 else None
    return lo, hi


def _attrs(raw: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    attrs = raw.get("attributes")
    for a in attrs if isinstance(attrs, list) else []:
        if not isinstance(a, dict) or not isinstance(a.get("key"), str):
            continue
        label = a.get("value_label") or a.get("value")
        if isinstance(label, str | int) and not isinstance(label, bool) and str(label).strip():
            out.setdefault(a["key"], str(label).strip())
    return out


def _first(attrs: dict[str, str], keys: tuple[str, ...]) -> str | None:
    return next((attrs[k] for k in keys if k in attrs), None)


def _safe_url(value: Any, ad_id: int, web: str) -> str:
    url = value if isinstance(value, str) else ""
    if url.startswith(("https://", "http://")):
        return url
    if url.startswith("/") and not url.startswith("//"):
        return web + url
    return f"{web}/ad/{ad_id}"


def _price_cents(raw: dict[str, Any]) -> int | None:
    cents = _opt_int(raw.get("price_cents"))
    if cents is not None:
        return cents if cents <= MAX_PRICE_CENTS else None
    price = raw.get("price")
    if isinstance(price, list) and price:
        price = price[0]
    return money_to_cents(price)


def _parse_ad(raw: dict[str, Any], web: str) -> Item | None:
    ad_id = _opt_int(raw.get("list_id"))
    title = raw.get("subject")
    price = _price_cents(raw)
    if ad_id is None or price is None or not isinstance(title, str) or not title.strip():
        return None
    images = raw.get("images")
    photo: str | None = None
    if isinstance(images, dict):
        urls = images.get("urls")
        cand = images.get("thumb_url") or images.get("small_url")
        if not cand and isinstance(urls, list) and urls:
            cand = urls[0]
        if isinstance(cand, str) and cand.startswith(("https://", "http://")):
            photo = cand
    loc = raw.get("location")
    loc = loc if isinstance(loc, dict) else {}
    owner = raw.get("owner")
    owner = owner if isinstance(owner, dict) else {}
    attrs = _attrs(raw)
    city = loc.get("city")
    zipcode = loc.get("zipcode")
    kind = owner.get("type")
    return Item(
        id=ad_id,
        title=title.strip(),
        price_cents=price,
        currency="EUR",
        total_price_cents=None,
        brand=_first(attrs, _BRAND_KEYS),
        size=_first(attrs, _SIZE_KEYS),
        condition=_first(attrs, _CONDITION_KEYS),
        # Données personnelles minimales : l'id numérique du compte, jamais le nom.
        seller_id=_opt_int(owner.get("store_id")),
        seller_business=(kind == "pro") if kind in ("pro", "private") else None,
        url=_safe_url(raw.get("url"), ad_id, web),
        photo_url=photo,
        favourite_count=None,
        view_count=None,
        promoted=bool(raw.get("is_boosted") or raw.get("has_option")),
        city=city.strip() or None if isinstance(city, str) else None,
        zipcode=zipcode.strip() or None if isinstance(zipcode, str) else None,
        catalog_id=_opt_int(raw.get("category_id")),
    )


def _txt(v: str | None) -> str | None:
    return clean_text(v) if v is not None else None


def parse_ad(raw: dict[str, Any], web: str = "https://www.leboncoin.fr") -> Item | None:
    """Une annonce, ou None si elle est illisible. Ne lève jamais d'exception."""
    try:
        it = _parse_ad(raw, web.rstrip("/"))
    except Exception:  # filet par annonce : une donnée inattendue ne coûte qu'une annonce
        return None
    if it is None:
        return None
    return replace(
        it,
        title=clean_text(it.title),
        brand=_txt(it.brand),
        size=_txt(it.size),
        condition=_txt(it.condition),
        url=clean_text(it.url),
        photo_url=_txt(it.photo_url),
        city=_txt(it.city),
        zipcode=_txt(it.zipcode),
    )


def parse_search_page(
    data: dict[str, Any], query: SearchQuery, per_page: int, cap: int, web: str
) -> Page:
    raw_ads = data.get("ads")
    if raw_ads is None and isinstance(data.get("total"), int):
        raw_ads = []  # page vide (au-delà de la fin) : leboncoin omet alors la liste
    if not isinstance(raw_ads, list):
        raise ValueError("réponse sans liste 'ads'")
    items: list[Item] = []
    seen: set[int] = set()
    skipped = 0
    for raw in raw_ads:
        it = parse_ad(raw, web) if isinstance(raw, dict) else None
        if it is None or it.id in seen:
            skipped += 1
            continue
        seen.add(it.id)
        items.append(it)
    total = min(_opt_int(data.get("total")) or 0, cap)
    max_pages = _opt_int(data.get("max_pages"))
    pages = -(-total // per_page) if per_page else 0
    if max_pages is not None:
        pages = min(pages, max_pages)
    return Page(
        items=items,
        current_page=query.page,
        total_pages=pages,
        total_entries=total,
        per_page=per_page,
        skipped=skipped,
    )


class LeboncoinSource:
    """Leboncoin : session ouverte par la page d'accueil (cookie `datadome`), recherche par
    `POST /finder/search` (corps JSON), catégories connues sans requête."""

    name: Platform = "leboncoin"
    # Le flux sans catégorie mêlerait immobilier, véhicules… (hors périmètre).
    has_global_feed = False

    def __init__(self, settings: Settings) -> None:
        self.web = settings.lbc_web_url.rstrip("/")
        self.api = settings.lbc_api_url.rstrip("/")
        self.per_page = settings.lbc_per_page
        self.pagination_cap = settings.lbc_pagination_cap
        self._headers = {
            "Accept": "application/json",
            "Accept-Language": f"{settings.locale},fr;q=0.9",
            "Content-Type": "application/json",
            "api_key": settings.lbc_api_key,
            "Origin": self.web,
            "Referer": self.web + "/",
        }

    def warmup_url(self) -> str:
        return self.web + "/"

    def session_token(self, cookies: Mapping[str, str]) -> bool:
        return "datadome" in cookies

    def headers(self) -> dict[str, str]:
        return self._headers

    def search(self, query: SearchQuery) -> HttpRequest:
        filters: dict[str, Any] = {"enums": {"ad_type": ["offer"]}}
        if query.catalog_id is not None:
            filters["category"] = {"id": str(query.catalog_id)}
        lo, hi = euro_bounds(query.price_from_cents, query.price_to_cents)
        if lo is not None or hi is not None:
            rng: dict[str, int] = {}
            if lo is not None:
                rng["min"] = lo
            if hi is not None:
                rng["max"] = hi
            filters["ranges"] = {"price": rng}
        body = {
            "filters": filters,
            "limit": self.per_page,
            "limit_alu": 0,
            "offset": (max(1, query.page) - 1) * self.per_page,
            "sort_by": "time",
            "sort_order": "desc",
        }
        return HttpRequest("POST", self.api + "/finder/search", json=body)

    def parse_page(self, data: Any, query: SearchQuery) -> Page:
        if not isinstance(data, dict):
            raise ValueError("réponse leboncoin inattendue")
        return parse_search_page(data, query, self.per_page, self.pagination_cap, self.web)

    def catalogs_url(self) -> str | None:
        return None

    def parse_catalogs(self, text: str | None) -> dict[int, Catalog]:
        return catalog_tree()
