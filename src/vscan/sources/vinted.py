"""Source Vinted : lecture des réponses (`/svc-catalogue/items`, arbre des catégories) et
construction des recherches.

Formats observés le 2026-12-05 (voir docs/vinted-api.md). Le parsing est tolérant :
une annonce mal formée est ignorée (et comptée), jamais fatale.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from vscan.config import Settings
from vscan.sources.base import (
    Catalog,
    HttpRequest,
    Item,
    Page,
    Platform,
    SearchQuery,
    iter_leaves,
)
from vscan.text import clean_text

__all__ = [
    "Catalog",
    "Item",
    "Page",
    "VintedSource",
    "extract_catalog_tree",
    "flatten_catalogs",
    "iter_leaves",
    "money_to_cents",
    "parse_item",
    "parse_items_page",
    "search_params",
]


_AMOUNT_RE = re.compile(r"^\s*(\d{1,12})(?:\.(\d{1,6}))?\s*$")


def money_to_cents(value: Any) -> int | None:
    """`{"amount": "13.00"}`, `"13.0"` ou `13` -> 1300. None si illisible ou démesuré.

    Le texte est validé par une regex AVANT toute conversion : pas de `Decimal("1e999999")`
    (exception ou calcul de plusieurs secondes) sur une donnée venue de Vinted.
    """
    if isinstance(value, dict):
        value = value.get("amount")
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        cents = value * 100 if 0 <= value <= MAX_PRICE_CENTS // 100 else None
        return cents
    if isinstance(value, float):
        if not math.isfinite(value) or not 0 <= value <= MAX_PRICE_CENTS / 100:
            return None
        value = f"{value:.2f}"
    if not isinstance(value, str):
        return None
    m = _AMOUNT_RE.match(value)
    if m is None:
        return None
    cents = int(m.group(1)) * 100 + int(((m.group(2) or "") + "00")[:2])
    frac = m.group(2) or ""
    if len(frac) > 2 and int(frac[2]) >= 5:  # arrondi au centime le plus proche
        cents += 1
    return cents if cents <= MAX_PRICE_CENTS else None


_INT_MAX = 2**63 - 1  # bigint Postgres
MAX_PRICE_CENTS = 10**11  # 1 milliard d'euros : au-delà, l'annonce est jugée illisible


def _opt_int(value: Any) -> int | None:
    """Entier positif ou nul tenant dans un bigint, sinon None (`"²"`, `-1`, `True`…)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and len(value) <= 19 and value.isascii() and value.isdigit():
        value = int(value)
    if isinstance(value, int) and 0 <= value <= _INT_MAX:
        return value
    return None


def _labels(raw: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    """Marque, taille, état depuis `item_box` (le format API n'a plus de champs dédiés)."""
    box = raw.get("item_box")
    if not isinstance(box, dict):
        box = {}
    label = str(box.get("accessibility_label") or "")
    first = box.get("first_line")
    second = str(box.get("second_line") or "")
    has_brand = bool(re.search(r",\s*(marque|brand)\s*:", label, re.IGNORECASE))
    has_condition = bool(re.search(r",\s*(état|condition)\s*:", label, re.IGNORECASE))
    has_size = bool(re.search(r",\s*(taille|size)\s*:", label, re.IGNORECASE))
    brand = (str(first).strip() or None) if (has_brand and first) else None
    parts = [p.strip() for p in second.split("·") if p.strip()] if second else []
    size: str | None = None
    condition: str | None = None
    if has_size and has_condition and len(parts) >= 2:
        size, condition = parts[0], parts[-1]
    elif has_condition and parts:
        condition = parts[-1]
    elif has_size and parts:
        size = parts[0]
    # Repli si le libellé d'accessibilité est absent : convention « taille · état ».
    if not label and parts:
        if len(parts) >= 2:
            size, condition = parts[0], parts[-1]
        else:
            condition = parts[0]
    return brand, size, condition


def _safe_item_url(value: Any, item_id: int, web_url: str) -> str:
    """Lien vers l'annonce : chemin relatif ou URL http(s) seulement (jamais `javascript:`)."""
    base = web_url.rstrip("/")
    url = str(value or "")
    if url.startswith("/") and not url.startswith("//"):
        return base + url
    if url.startswith(("https://", "http://")):
        return url
    return f"{base}/items/{item_id}"


def _txt(value: str | None) -> str | None:
    return clean_text(value) if value is not None else None


def parse_item(raw: dict[str, Any], web_url: str = "https://www.vinted.fr") -> Item | None:
    """Une annonce, ou None si elle est illisible. Ne lève jamais d'exception."""
    try:
        item = _parse_item(raw, web_url)
    except Exception:  # filet par annonce : une donnée inattendue ne coûte qu'une annonce
        return None
    if item is None:
        return None
    return replace(
        item,
        title=clean_text(item.title),
        currency=clean_text(item.currency),
        brand=_txt(item.brand),
        size=_txt(item.size),
        condition=_txt(item.condition),
        url=clean_text(item.url),
        photo_url=_txt(item.photo_url),
    )


def _parse_item(raw: dict[str, Any], web_url: str) -> Item | None:
    item_id = _opt_int(raw.get("id"))
    price = money_to_cents(raw.get("price"))
    title = raw.get("title")
    if item_id is None or price is None or not isinstance(title, str):
        return None
    price_obj = raw.get("price")
    currency = (
        str(price_obj.get("currency_code") or "EUR") if isinstance(price_obj, dict) else "EUR"
    )
    url = _safe_item_url(raw.get("url"), item_id, web_url)
    photo = raw.get("photo") or {}
    photo_url: str | None = None
    if isinstance(photo, dict):
        thumbs = photo.get("thumbnails")
        thumbs = thumbs if isinstance(thumbs, list) else []
        for t in thumbs:
            if isinstance(t, dict) and t.get("type") == "thumb310x430" and t.get("url"):
                photo_url = str(t["url"])
                break
        photo_url = photo_url or (str(photo["url"]) if photo.get("url") else None)
        if photo_url and not photo_url.startswith(("https://", "http://")):
            photo_url = None
    user = raw.get("user") or {}
    brand, size, condition = _labels(raw)
    return Item(
        id=item_id,
        title=title.strip(),
        price_cents=price,
        currency=currency,
        total_price_cents=money_to_cents(raw.get("total_item_price")),
        brand=brand or (str(raw["brand_title"]) if raw.get("brand_title") else None),
        size=size or (str(raw["size_title"]) if raw.get("size_title") else None),
        condition=condition or (str(raw["status"]) if raw.get("status") else None),
        # Données personnelles minimales : id numérique du vendeur, pas de pseudo.
        seller_id=_opt_int(user.get("id")) if isinstance(user, dict) else None,
        seller_business=(
            user["business"]
            if isinstance(user, dict) and isinstance(user.get("business"), bool)
            else None
        ),
        url=url,
        photo_url=photo_url,
        favourite_count=_opt_int(raw.get("favourite_count")),
        view_count=_opt_int(raw.get("view_count")),
        promoted=bool(raw.get("promoted") or raw.get("is_promoted")),
    )


def search_params(
    *,
    page: int = 1,
    catalog_id: int | None = None,
    price_from_cents: int | None = None,
    price_to_cents: int | None = None,
) -> dict[str, str | int]:
    """Paramètres de `/svc-catalogue/items`, pour la tranche de prix [from, to[ en centimes.

    La catégorie passe par `attribute_ids[catalog]` : `catalog_ids` est accepté mais IGNORÉ
    par Vinted (relevé le 2026-12-05). Vinted prend des bornes en euros, toutes deux
    incluses : on envoie donc `to - 1` centime, pour que des tranches contiguës ne se
    recouvrent pas.
    """
    params: dict[str, str | int] = {"page": page, "order": "newest_first"}
    if catalog_id is not None:
        params["attribute_ids[catalog]"] = catalog_id
    if price_from_cents is not None and price_from_cents > 0:
        params["price_from"] = f"{price_from_cents / 100:.2f}"
    if price_to_cents is not None and price_to_cents > 0:
        params["price_to"] = f"{(price_to_cents - 1) / 100:.2f}"
    return params


def parse_items_page(data: dict[str, Any], web_url: str = "https://www.vinted.fr") -> Page:
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        raise ValueError("réponse sans liste 'items'")
    items: list[Item] = []
    skipped = 0
    seen: set[int] = set()
    for raw in raw_items:
        item = parse_item(raw, web_url) if isinstance(raw, dict) else None
        if item is None or item.id in seen:
            skipped += 1
            continue
        seen.add(item.id)
        items.append(item)
    pag = data.get("pagination")
    if not isinstance(pag, dict):
        pag = {}
    return Page(
        items=items,
        current_page=_opt_int(pag.get("current_page")) or 1,
        total_pages=_opt_int(pag.get("total_pages")) or 0,
        total_entries=_opt_int(pag.get("total_entries")) or 0,
        per_page=_opt_int(pag.get("per_page")) or len(raw_items),
        skipped=skipped,
    )


_FLIGHT_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')


def extract_catalog_tree(html: str) -> list[dict[str, Any]]:
    """L'arbre des catégories est dans les données Next.js (« flight ») de la page /catalog."""
    flight = "".join(json.loads(m.group(1)) for m in _FLIGHT_RE.finditer(html))
    m = re.search(r'"catalogTree"\s*:\s*', flight)
    if m is None:
        raise ValueError("catalogTree introuvable dans la page")
    tree, _ = json.JSONDecoder().raw_decode(flight, m.end())
    if not isinstance(tree, list):
        raise ValueError("catalogTree n'est pas une liste")
    return tree


def flatten_catalogs(tree: list[dict[str, Any]]) -> dict[int, Catalog]:
    out: dict[int, Catalog] = {}

    def walk(node: dict[str, Any], parent: Catalog | None) -> None:
        cid = _opt_int(node.get("id"))
        if cid is None or cid in out:
            return
        title = str(node.get("title") or cid)
        cat = Catalog(
            id=cid,
            title=title,
            url=node.get("url"),
            parent_id=parent.id if parent else None,
            depth=parent.depth + 1 if parent else 0,
            path=f"{parent.path} > {title}" if parent else title,
        )
        out[cid] = cat
        if parent:
            parent.children.append(cid)
        for child in node.get("catalogs") or []:
            if isinstance(child, dict):
                walk(child, cat)

    for root in tree:
        if isinstance(root, dict):
            walk(root, None)
    return out


class VintedSource:
    """Vinted : session ouverte par la page d'accueil (cookie `access_token_web`), recherche
    par `GET /svc-catalogue/items`, arbre des catégories dans la page `/catalog`."""

    name: Platform = "vinted"
    has_global_feed = True

    def __init__(self, settings: Settings) -> None:
        self.web = settings.vinted_web_url.rstrip("/")
        self.api = settings.vinted_api_url.rstrip("/")
        self.per_page = settings.per_page
        self.pagination_cap = settings.pagination_cap
        self._headers = {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": f"{settings.locale},fr;q=0.9",
            "Platform": "web",
            "X-Next-App": "marketplace-web",
            "Locale": settings.locale,
            "Origin": self.web,
            "Referer": f"{self.web}/catalog",
        }

    def warmup_url(self) -> str:
        return self.web + "/"

    def session_token(self, cookies: Mapping[str, str]) -> bool:
        return "access_token_web" in cookies

    def headers(self) -> dict[str, str]:
        return self._headers

    def search(self, query: SearchQuery) -> HttpRequest:
        params: dict[str, Any] = {
            "per_page": self.per_page,
            "order": "newest_first",
            **search_params(
                page=query.page,
                catalog_id=query.catalog_id,
                price_from_cents=query.price_from_cents,
                price_to_cents=query.price_to_cents,
            ),
        }
        return HttpRequest("GET", self.api + "/svc-catalogue/items", params=params)

    def parse_page(self, data: Any, query: SearchQuery) -> Page:
        return parse_items_page(data, self.web)

    def catalogs_url(self) -> str | None:
        return self.web + "/catalog"

    def parse_catalogs(self, text: str | None) -> dict[int, Catalog]:
        return flatten_catalogs(extract_catalog_tree(text or ""))
