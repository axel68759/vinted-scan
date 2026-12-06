"""Configuration lue depuis l'environnement (et `.env`). Aucun secret en dur."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal
from urllib.parse import quote

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VSCAN_", env_file=".env", extra="ignore")

    # Soit une URL complète, soit les morceaux (le mot de passe est alors encodé pour l'URL :
    # un mot de passe avec « / », « @ » ou « : » ne casse pas la connexion).
    database_url: SecretStr | None = None
    db_host: str = "localhost"
    db_port: int = 5432
    db_user: str = "vscan"
    db_password: SecretStr = SecretStr("vscan")
    db_name: str = "vscan"

    # Plateforme scrapée par CE processus (un processus scraper par plateforme).
    platform: Literal["vinted", "leboncoin"] = "vinted"

    # Cibles Vinted (surchargées par le faux serveur en test).
    vinted_web_url: str = "https://www.vinted.fr"
    vinted_api_url: str = "https://api.vinted.fr"
    locale: str = "fr-FR"
    impersonate: str = "chrome"

    # Proxies : une URL par ligne ou séparées par des virgules. Vide = connexion directe.
    # Cibles leboncoin (docs/leboncoin-api.md ; surchargées par le faux leboncoin en test).
    # La clé d'API est publique (servie dans le JS du site), ce n'est pas un secret.
    lbc_web_url: str = "https://www.leboncoin.fr"
    lbc_api_url: str = "https://api.leboncoin.fr"
    lbc_api_key: str = "ba0c2dad52b3ec"
    lbc_per_page: int = 35
    # Leboncoin plafonne une recherche à environ 100 pages (à vérifier sur le réel).
    lbc_pagination_cap: int = 3500

    proxy_urls: SecretStr = SecretStr("")
    proxy_file: str | None = None

    # Débit par proxy (secondes entre deux requêtes), adaptatif entre min et max.
    proxy_interval_s: float = 2.0
    proxy_interval_min_s: float = 1.0
    proxy_interval_max_s: float = 30.0
    proxy_cooldown_base_s: float = 30.0
    proxy_cooldown_max_s: float = 900.0
    request_timeout_s: float = 20.0
    # Régulateur de débit (docs/deploiement.md). 0 = désactivé. Sinon, plancher dur de
    # l'intervalle par proxy : tant qu'il y a du retard, le plancher descend de
    # proxy_interval_min_s vers cette valeur, d'un cran par tick ; il remonte sans retard.
    boost_min_interval_s: float = 0.0
    boost_tick_s: float = 30.0
    boost_step: float = 0.1
    # Une catégorie est en retard quand son passage prévu a plus de ce délai de retard.
    boost_overdue_grace_s: float = 120.0
    # Un proxy est bloqué après block_threshold entrées en cooldown sur 429/403 sans aucun OK
    # entre-temps ; blocage quand au moins la moitié des proxies le sont.
    block_threshold: int = 3
    block_grace_s: float = 60.0
    # Budget de trafic par les proxies, en octets (0 = sans limite). Une fois atteint, le
    # scraper n'envoie plus aucune requête (il reste en vie : l'API et le dashboard marchent).
    proxy_budget_bytes: int = 0
    # Facteur appliqué aux octets vus par curl pour couvrir ce qu'il ne compte pas
    # (CONNECT au proxy, poignées de main et enveloppe TLS).
    proxy_traffic_overhead: float = 1.15

    per_page: int = 96
    # Vinted plafonne une recherche à 960 résultats (10 pages de 96).
    pagination_cap: int = 960
    global_feed_interval_s: float = 60.0
    global_feed_max_pages: int = 3
    catalog_feed_max_pages: int = 3
    catalog_feed_min_interval_s: float = 60.0
    backfill_enabled: bool = True
    backfill_max_price_cents: int = 100_000
    backfill_max_depth: int = 2  # 6 bandes x 2^2 = 24 tranches par catégorie au plus
    backfill_cycle_s: float = 24 * 3600
    # Requêtes simultanées par proxy (le débit reste réglé par l'intervalle du proxy).
    workers_per_proxy: int = 1
    catalog_refresh_interval_s: float = 6 * 3600
    catalog_ids: list[int] = Field(default_factory=list)  # vide = toutes les feuilles

    events_retention_days: int = 3
    metrics_retention_days: int = 30
    stats_interval_s: float = 600.0
    stats_window_days: int = 30
    deals_min_group_size: int = 20
    deals_max_ratio: float = 0.6  # prix <= 60 % de la médiane du groupe
    deals_min_price_cents: int = 500  # 5 € : en dessous, presque rien à gagner
    deals_min_saving_cents: int = 1000  # au moins 10 € d'écart avec la médiane
    # Titres exclus (regex Postgres, insensible à la casse, mots entiers) : demandes et
    # emballages vides (sauf « vide dressing », « vide-poche »). Mesuré sur 84 128 titres :
    # 30 exclus, dont 5 à 7 à tort (docs/experiences.md).
    deals_exclude_title_regex: str = (
        r"\m(je cherche|recherche|looking for|searching|suche|busco|cerco"
        r"|vide(?!\s*-?\s*(dressing|poche))|vides|empty"
        r"|vazias|vazio|vacío|vacía|vuoto|vuota|leere|leeres)\M"
    )

    api_host: str = "127.0.0.1"
    api_port: int = 8000
    web_dist: str = "web/dist"

    log_level: str = "INFO"

    def dsn(self) -> str:
        if self.database_url is not None and self.database_url.get_secret_value():
            return self.database_url.get_secret_value()
        user = quote(self.db_user, safe="")
        pwd = quote(self.db_password.get_secret_value(), safe="")
        name = quote(self.db_name, safe="")
        return f"postgresql://{user}:{pwd}@{self.db_host}:{self.db_port}/{name}"

    def proxy_list(self) -> list[str]:
        raw = self.proxy_urls.get_secret_value()
        if self.proxy_file:
            with open(self.proxy_file, encoding="utf-8") as fh:
                raw += "\n" + fh.read()
        parts = [p.strip() for chunk in raw.splitlines() for p in chunk.split(",")]
        return [p for p in parts if p and not p.startswith("#")]


@lru_cache
def get_settings() -> Settings:
    return Settings()
