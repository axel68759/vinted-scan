"""Client Vinted (curl_cffi, empreinte TLS de navigateur) et `Fetcher` : proxy + requête + logs.

Une session HTTP par proxy. La session est (re)créée au premier usage, après un 403 (le
cookie est probablement brûlé) ou sur 401 (jeton expiré : une seule nouvelle tentative).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import Any

from curl_cffi.requests import AsyncSession, Response
from curl_cffi.requests.exceptions import RequestException

from vscan.config import Settings
from vscan.logs import get_logger, scrub
from vscan.scraper.budget import TrafficMeter
from vscan.scraper.metrics import Metrics
from vscan.scraper.proxies import Outcome, ProxyPool, ProxySlot
from vscan.vinted import Page, extract_catalog_tree, parse_items_page

log = get_logger("client")


@dataclass(frozen=True, slots=True)
class FetchResult:
    outcome: Outcome
    status: int | None
    proxy: str
    latency_ms: int
    page: Page | None = None
    error: str | None = None


class VintedClient:
    """Session Vinted attachée à un proxy."""

    def __init__(self, settings: Settings, slot: ProxySlot, meter: TrafficMeter) -> None:
        self.settings = settings
        self.slot = slot
        self.meter = meter
        self._session: AsyncSession | None = None
        self._generation = -1
        web = settings.vinted_web_url.rstrip("/")
        self._headers = {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": f"{settings.locale},fr;q=0.9",
            "Platform": "web",
            "X-Next-App": "marketplace-web",
            "Locale": settings.locale,
            "Origin": web,
            "Referer": f"{web}/catalog",
        }

    async def _get(self, session: AsyncSession, url: str, **kw: Any) -> Response:
        """Seul point d'envoi : le trafic est compté même si la requête échoue en route
        (timeout, connexion coupée : curl a déjà transféré des octets)."""
        try:
            resp = await session.get(url, **kw)
        except RequestException as exc:
            partial = getattr(exc, "response", None)
            if partial is not None:
                self.meter.add_response(partial)
            raise
        self.meter.add_response(resp)
        return resp

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None

    async def _session_ready(self, *, force: bool = False) -> AsyncSession:
        if force or self._session is None or self._generation != self.slot.session_generation:
            await self.close()
            session = AsyncSession(
                impersonate=self.settings.impersonate,
                proxy=self.slot.url,
                timeout=self.settings.request_timeout_s,
            )
            try:
                resp = await self._get(session, self.settings.vinted_web_url.rstrip("/") + "/")
            except BaseException:
                await session.close()
                raise
            # La session n'est gardée qu'une fois la page d'accueil obtenue.
            self._session = session
            self._generation = self.slot.session_generation
            has_token = "access_token_web" in session.cookies
            log.info(
                "session.new",
                proxy=self.slot.label,
                status=resp.status_code,
                token=has_token,
            )
        return self._session

    async def get_json(self, path: str, params: dict[str, Any]) -> tuple[int, Any]:
        url = self.settings.vinted_api_url.rstrip("/") + path
        session = await self._session_ready()
        resp = await self._get(session, url, params=params, headers=self._headers)
        if resp.status_code == 401:
            log.info("session.expired", proxy=self.slot.label)
            session = await self._session_ready(force=True)
            resp = await self._get(session, url, params=params, headers=self._headers)
        if resp.status_code != 200:
            return resp.status_code, None
        return resp.status_code, resp.json()

    async def get_text(self, path: str) -> tuple[int, str]:
        session = await self._session_ready()
        resp = await self._get(session, self.settings.vinted_web_url.rstrip("/") + path)
        return resp.status_code, resp.text


def classify(status: int | None) -> Outcome:
    if status == 200:
        return Outcome.OK
    if status == 429:
        return Outcome.RATE_LIMITED
    if status == 403:
        return Outcome.FORBIDDEN
    if status is None:
        return Outcome.NET_ERROR
    return Outcome.HTTP_ERROR


class Fetcher:
    """Point d'entrée unique des requêtes : choisit le proxy, journalise, compte."""

    def __init__(
        self,
        settings: Settings,
        pool: ProxyPool,
        metrics: Metrics,
        meter: TrafficMeter | None = None,
    ) -> None:
        self.settings = settings
        self.pool = pool
        self.metrics = metrics
        self.meter = meter or TrafficMeter()
        # Vérification supplémentaire avant chaque envoi (le régulateur lève ScrapingHalted).
        self.gate: Callable[[], None] | None = None
        self._clients: dict[str, VintedClient] = {}

    def _check(self) -> None:
        self.meter.check()
        if self.gate is not None:
            self.gate()

    async def _acquire(self, exclude: Collection[str] = ()) -> ProxySlot:
        """Réserve un proxy, en vérifiant budget et arrêt avant ET après l'attente : un arrêt
        survenu pendant qu'on attendait un proxy libre ne laisse partir aucune requête."""
        self._check()
        slot = await self.pool.acquire(exclude)
        try:
            self._check()
        except BaseException:
            self.pool.unreserve(slot)
            raise
        return slot

    def client(self, slot: ProxySlot) -> VintedClient:
        if slot.label not in self._clients:
            self._clients[slot.label] = VintedClient(self.settings, slot, self.meter)
        return self._clients[slot.label]

    async def close(self) -> None:
        for c in self._clients.values():
            await c.close()

    async def items(
        self, params: dict[str, Any], *, exclude: Collection[str] = (), **ctx: Any
    ) -> FetchResult:
        """`GET /svc-catalogue/items`. `ctx` (kind, catalog_id…) s'ajoute aux logs ; il ne
        peut pas écraser les champs mesurés (proxy, status, latency_ms, page…). `exclude` :
        libellés de proxies à ne pas utiliser (déjà essayés pour cette page)."""
        full = {"per_page": self.settings.per_page, "order": "newest_first", **params}
        # Vérifié avant de réserver un proxy : au-delà du budget, plus rien ne part (seules les
        # requêtes déjà en vol se terminent).
        slot = await self._acquire(exclude)
        started = time.perf_counter()
        status: int | None = None
        page: Page | None = None
        error: str | None = None
        try:
            status, data = await self.client(slot).get_json("/svc-catalogue/items", full)
            outcome = classify(status)
            if outcome is Outcome.OK:
                try:
                    page = parse_items_page(data, self.settings.vinted_web_url)
                except (ValueError, TypeError, AttributeError) as exc:
                    outcome, error = Outcome.PARSE_ERROR, repr(exc)
        except RequestException as exc:
            outcome, error = Outcome.NET_ERROR, type(exc).__name__ + ": " + str(exc)[:200]
        except ValueError as exc:  # JSON invalide malgré un 200
            outcome, error = Outcome.PARSE_ERROR, repr(exc)[:200]
        latency_ms = int((time.perf_counter() - started) * 1000)
        cooldown = self.pool.release(slot, outcome)
        self.metrics.record_request(slot.label, outcome, latency_ms)
        fields = {
            **ctx,
            "proxy": slot.label,
            "status": status,
            "latency_ms": latency_ms,
            "page": full.get("page"),
        }
        if error is not None:
            error = scrub(error)  # les erreurs curl citent l'hôte du proxy
        if outcome is Outcome.OK and page is not None:
            fields.update(items=len(page.items), skipped=page.skipped)
            log.info("request.ok", **fields)
        elif outcome in (Outcome.RATE_LIMITED, Outcome.FORBIDDEN):
            log.warning("request.blocked", **fields)
        else:
            fields.update(outcome=outcome.value, error=error)
            log.warning("request.failed", **fields)
        if cooldown:
            log.warning(
                "proxy.cooldown",
                proxy=slot.label,
                seconds=round(cooldown, 1),
                failures=slot.consecutive_failures,
                reason=outcome.value,
                healthy=self.pool.healthy_count(),
                total=len(self.pool.slots),
            )
        return FetchResult(outcome, status, slot.label, latency_ms, page, error)

    async def catalog_tree(self) -> list[dict[str, Any]]:
        """Arbre des catégories depuis la page /catalog. Lève une exception en cas d'échec."""
        slot = await self._acquire()
        started = time.perf_counter()
        outcome = Outcome.NET_ERROR
        status: int | None = None
        try:
            status, html = await self.client(slot).get_text("/catalog")
            outcome = classify(status)
            if outcome is not Outcome.OK:
                raise RuntimeError(f"/catalog a répondu {status}")
            try:
                return extract_catalog_tree(html)
            except Exception:
                outcome = Outcome.PARSE_ERROR
                raise
        except RequestException as exc:
            outcome = Outcome.NET_ERROR
            raise RuntimeError(f"/catalog injoignable : {scrub(str(exc))[:200]}") from None
        finally:
            latency_ms = int((time.perf_counter() - started) * 1000)
            self.pool.release(slot, outcome)
            self.metrics.record_request(slot.label, outcome, latency_ms)
            log.info(
                "catalogs.fetch",
                proxy=slot.label,
                status=status,
                outcome=outcome.value,
                latency_ms=latency_ms,
            )
