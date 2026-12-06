"""Ce que le moteur attend d'une plateforme (Vinted, leboncoin) : le modèle commun des annonces
et l'interface `Source`.

Le moteur, le planificateur, les proxies, le budget et le régulateur sont communs. Une source
dit seulement comment construire une recherche (catégorie, tranche de prix, page), comment lire
la réponse, comment ouvrir une session et où trouver les catégories.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Platform = Literal["vinted", "leboncoin"]
PLATFORMS: tuple[Platform, ...] = ("vinted", "leboncoin")


@dataclass(frozen=True, slots=True)
class Item:
    id: int
    title: str
    price_cents: int
    currency: str
    total_price_cents: int | None
    brand: str | None
    size: str | None
    condition: str | None
    seller_id: int | None
    seller_business: bool | None
    url: str
    photo_url: str | None
    favourite_count: int | None
    view_count: int | None
    promoted: bool
    # Leboncoin seulement (décision d'Axel : ville et code postal, jamais de coordonnées).
    city: str | None = None
    zipcode: str | None = None
    # Catégorie lue dans l'annonce elle-même (leboncoin) ; Vinted ne la donne pas.
    catalog_id: int | None = None


@dataclass(frozen=True, slots=True)
class Page:
    items: list[Item]
    current_page: int
    total_pages: int
    total_entries: int
    per_page: int
    skipped: int = 0


@dataclass(slots=True)
class Catalog:
    id: int
    title: str
    url: str | None
    parent_id: int | None
    depth: int
    path: str
    children: list[int] = field(default_factory=list)

    @property
    def is_leaf(self) -> bool:
        return not self.children


def iter_leaves(catalogs: Mapping[int, Catalog]) -> Iterator[Catalog]:
    return (c for c in catalogs.values() if c.is_leaf)


@dataclass(frozen=True, slots=True)
class SearchQuery:
    """Une page de résultats triés du plus récent au plus ancien, pour la tranche de prix
    [price_from_cents, price_to_cents[ (borne haute exclue, None = sans borne)."""

    page: int = 1
    catalog_id: int | None = None
    price_from_cents: int | None = None
    price_to_cents: int | None = None


@dataclass(frozen=True, slots=True)
class HttpRequest:
    method: Literal["GET", "POST"]
    url: str
    params: dict[str, Any] | None = None
    json: dict[str, Any] | None = None


class Source(Protocol):
    """Une plateforme. Aucune méthode n'envoie de requête : le `Fetcher` s'en charge (proxy,
    budget, régulateur, logs), la source ne fait que construire et lire."""

    name: Platform
    # Taille d'une page et plafond de résultats d'une recherche (au-delà, on découpe la
    # tranche de prix en deux).
    per_page: int
    pagination_cap: int
    # Le planificateur crée-t-il un flux « toutes catégories » ?
    has_global_feed: bool

    def warmup_url(self) -> str:
        """Page ouverte à la création d'une session (cookies, jeton anti-robot)."""
        ...

    def session_token(self, cookies: Mapping[str, str]) -> bool:
        """La session porte-t-elle le jeton attendu ? (pour les logs seulement)"""
        ...

    def headers(self) -> dict[str, str]:
        """En-têtes des appels d'API."""
        ...

    def search(self, query: SearchQuery) -> HttpRequest: ...

    def parse_page(self, data: Any, query: SearchQuery) -> Page:
        """Lève ValueError/TypeError/AttributeError si la réponse est illisible."""
        ...

    def catalogs_url(self) -> str | None:
        """Page qui contient l'arbre des catégories, ou None s'il est connu sans requête."""
        ...

    def parse_catalogs(self, text: str | None) -> dict[int, Catalog]: ...
