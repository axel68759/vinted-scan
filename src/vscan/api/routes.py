"""Routes REST et SSE du dashboard. Formes de réponse : docs/api.md."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

import asyncpg
from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from vscan.api import events as sse_events
from vscan.api.events import Broadcaster, event_row, sse
from vscan.config import Settings
from vscan.sources.base import PLATFORMS, Platform
from vscan.stats import find_deals, market_overview, subtree_filter

router = APIRouter()
LEVELS = ["debug", "info", "warning", "error", "critical"]
HEARTBEAT_STALE_S = 90


def _db(request: Request) -> asyncpg.Pool:
    pool: asyncpg.Pool = request.app.state.pool
    return pool


def _settings(request: Request) -> Settings:
    s: Settings = request.app.state.settings
    return s


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


# `?platform=vinted|leboncoin` sur chaque route ; absent = toutes les plateformes.
PlatformQ = Annotated[Platform | None, Query()]


async def _resolve_platform(
    db: asyncpg.Pool, catalog_id: int | None, platform: Platform | None
) -> Platform | None:
    """Les ids de catégorie ne sont uniques que dans une plateforme. Sans `platform`, on prend
    celle qui a cette catégorie (le dashboard d'avant le chantier n'envoie que `catalog_id`) ;
    422 si l'id existe dans plusieurs plateformes."""
    if catalog_id is None or platform is not None:
        return platform
    found = [
        r["platform"]
        for r in await db.fetch("SELECT DISTINCT platform FROM catalogs WHERE id = $1", catalog_id)
    ]
    if len(found) > 1:
        raise HTTPException(422, "catalog_id ambigu entre plateformes : préciser platform")
    # Catégorie inconnue : aucun résultat, comme avant (la plateforme est alors indifférente).
    resolved: Platform = found[0] if found else PLATFORMS[0]
    return resolved


def _scraper(hb: asyncpg.Record) -> dict[str, Any]:
    raw = hb["status"]
    status = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    return {
        "platform": hb["platform"],
        "state": status.get("state", "unknown"),
        "healthy": hb["age"] is not None and float(hb["age"]) < HEARTBEAT_STALE_S,
        "version": hb["version"],
        "started_at": _iso(hb["started_at"]),
        "last_beat_at": _iso(hb["last_beat_at"]),
        "status": status,
    }


@router.get("/platforms")
async def platforms(request: Request) -> list[dict[str, Any]]:
    """Plateformes connues, avec leurs annonces (estimation) et l'état de leur scraper."""
    db = _db(request)
    beats = {
        r["platform"]: r
        for r in await db.fetch(
            "SELECT platform, started_at, last_beat_at, version, status,"
            " extract(epoch FROM now() - last_beat_at) AS age FROM scraper_heartbeat"
        )
    }
    out = []
    for p in PLATFORMS:
        n = await _count_items(db, p)
        hb = beats.get(p)
        out.append({"platform": p, "items": n, "scraper": _scraper(hb) if hb else None})
    return out


# Au-delà, les comptes de l'API sont estimés ou lus dans les métriques : un parcours de
# `items` coûte des dizaines de secondes à 12 M d'annonces.
EXACT_MAX = 100_000


async def _count_items(db: asyncpg.Pool, platform: Platform | None) -> int:
    """Nombre d'annonces : exact sur une petite table, estimé (statistiques de Postgres, sans
    parcours) sur une grande."""
    est = await db.fetchval(
        "SELECT greatest(reltuples, 0)::bigint FROM pg_class WHERE relname = 'items'"
    )
    if not est or est <= EXACT_MAX:
        return int(
            await db.fetchval(
                "SELECT count(*) FROM items WHERE ($1::text IS NULL OR platform = $1)", platform
            )
        )
    if platform is None:
        return int(est)
    freq = await db.fetchval(
        """
        SELECT f FROM pg_stats s,
             unnest(s.most_common_vals::text::text[], s.most_common_freqs) AS t(v, f)
        WHERE s.tablename = 'items' AND s.attname = 'platform' AND t.v = $1
        """,
        platform,
    )
    if freq is not None:
        return round(int(est) * float(freq))
    # Plateforme absente des valeurs fréquentes : elle est petite, on compte (index de la PK).
    return int(await db.fetchval("SELECT count(*) FROM items WHERE platform = $1", platform))


# --- État du scraper ------------------------------------------------------------------


@router.get("/overview")
async def overview(request: Request, platform: PlatformQ = None) -> dict[str, Any]:
    db = _db(request)
    beats = await db.fetch(
        "SELECT platform, started_at, last_beat_at, version, status,"
        " extract(epoch FROM now() - last_beat_at) AS age FROM scraper_heartbeat"
        " WHERE ($1::text IS NULL OR platform = $1)"
        " ORDER BY array_position($2::text[], platform), platform",
        platform,
        list(PLATFORMS),
    )
    total = await _count_items(db, platform)
    if total <= EXACT_MAX:
        items = await db.fetchrow(
            """
            SELECT count(*) FILTER (WHERE first_seen_at > now() - interval '1 hour') AS last_hour,
                   count(*) AS last_24h
            FROM items WHERE first_seen_at > now() - interval '24 hours'
              AND ($1::text IS NULL OR platform = $1)
            """,
            platform,
        )
    else:
        # Grande table : les nouvelles annonces comptées par le scraper, minute par minute
        # (`metrics_minute`, quelques milliers de lignes) au lieu d'un parcours de `items`.
        items = await db.fetchrow(
            """
            SELECT coalesce(sum(items_new) FILTER (WHERE minute > now() - interval '1 hour'),
                            0)::bigint AS last_hour,
                   coalesce(sum(items_new), 0)::bigint AS last_24h
            FROM metrics_minute WHERE minute > now() - interval '24 hours'
              AND ($1::text IS NULL OR platform = $1)
            """,
            platform,
        )
    if total <= EXACT_MAX:
        with_catalog = await db.fetchval(
            "SELECT count(*) FROM items WHERE catalog_id IS NOT NULL"
            " AND ($1::text IS NULL OR platform = $1)",
            platform,
        )
    else:
        # Grande table : part estimée depuis les statistiques de Postgres (pas de parcours).
        null_frac = await db.fetchval(
            "SELECT null_frac FROM pg_stats WHERE tablename = 'items' AND attname = 'catalog_id'"
        )
        with_catalog = round(total * (1 - float(null_frac or 0)))
    req = await db.fetchrow(
        """
        SELECT coalesce(sum(requests), 0)::bigint AS requests, coalesce(sum(ok), 0)::bigint AS ok,
               coalesce(sum(http_429), 0)::bigint AS http_429,
               coalesce(sum(http_403), 0)::bigint AS http_403,
               coalesce(sum(http_other), 0)::bigint AS http_other,
               coalesce(sum(net_errors), 0)::bigint AS net_errors,
               coalesce(sum(requests) FILTER (WHERE minute >= date_trunc('minute', now())
                   - interval '5 minutes' AND minute < date_trunc('minute', now())), 0)::bigint
                   AS last_5
        FROM metrics_minute WHERE minute > now() - interval '1 hour'
          AND ($1::text IS NULL OR platform = $1)
        """,
        platform,
    )
    assert req is not None
    proxies = await db.fetchrow(
        "SELECT count(*) AS total, count(*) FILTER (WHERE healthy) AS healthy FROM proxy_state"
        " WHERE ($1::text IS NULL OR platform = $1)",
        platform,
    )
    cov = await db.fetchrow(
        """
        SELECT count(*) AS leaves,
               count(*) FILTER (WHERE last_run_at > now() - interval '24 hours') AS polled_24h,
               count(*) FILTER (WHERE next_run_at < now() - interval '10 minutes') AS overdue
        FROM scrape_cursors WHERE kind = 'catalog_feed' AND ($1::text IS NULL OR platform = $1)
        """,
        platform,
    )
    bf: dict[str, int] = {
        r[0]: r[1]
        for r in await db.fetch(
            "SELECT state, count(*) FROM scrape_cursors WHERE kind = 'backfill'"
            " AND ($1::text IS NULL OR platform = $1) GROUP BY 1",
            platform,
        )
    }
    scrapers = [_scraper(hb) for hb in beats]
    never: dict[str, Any] = {
        "platform": platform,
        "state": "never_started",
        "healthy": False,
        "version": None,
        "started_at": None,
        "last_beat_at": None,
        "status": {},
    }
    requests_total = int(req["requests"])
    errors = requests_total - int(req["ok"])
    return {
        # `scraper` : celui de la plateforme demandée, sans filtre le premier dans l'ordre fixe
        # des plateformes (Vinted d'abord) ; `scrapers` : tous.
        "scraper": scrapers[0] if scrapers else never,
        "scrapers": scrapers,
        "items": {
            "total": total,
            "last_hour": int(items["last_hour"]) if items else 0,
            "last_24h": int(items["last_24h"]) if items else 0,
            "with_catalog": int(with_catalog or 0),
        },
        "requests": {
            "per_min": round(int(req["last_5"]) / 5, 1),
            "last_hour": requests_total,
            "error_rate_1h": round(errors / requests_total, 4) if requests_total else 0.0,
            "outcomes_1h": {
                k: int(req[k]) for k in ("ok", "http_429", "http_403", "http_other", "net_errors")
            },
        },
        "proxies": {"total": proxies["total"], "healthy": proxies["healthy"]}
        if proxies
        else {"total": 0, "healthy": 0},
        "coverage": dict(cov) if cov else {"leaves": 0, "polled_24h": 0, "overdue": 0},
        "backfill": {k: int(bf.get(k, 0)) for k in ("pending", "done", "split")},
    }


_WINDOWS = {"1h": timedelta(hours=1), "24h": timedelta(hours=24), "7d": timedelta(days=7)}


@router.get("/metrics")
async def metrics(
    request: Request,
    window: Literal["1h", "24h", "7d"] = "24h",
    bucket: Annotated[int, Query(ge=1, le=1440)] = 5,
    platform: PlatformQ = None,
) -> list[dict[str, Any]]:
    rows = await _db(request).fetch(
        """
        SELECT to_timestamp(floor(extract(epoch FROM minute) / ($2 * 60)) * $2 * 60) AS t,
               sum(requests)::int AS requests, sum(ok)::int AS ok, sum(http_429)::int AS http_429,
               sum(http_403)::int AS http_403, sum(http_other)::int AS http_other,
               sum(net_errors)::int AS net_errors, sum(items_new)::int AS items_new,
               sum(items_updated)::int AS items_updated,
               CASE WHEN sum(requests) > 0
                    THEN (sum(latency_ms_sum) / sum(requests))::int ELSE 0 END AS latency_ms_avg
        FROM metrics_minute WHERE minute > now() - $1::interval
          AND ($3::text IS NULL OR platform = $3)
        GROUP BY 1 ORDER BY 1
        """,
        _WINDOWS[window],
        bucket,
        platform,
    )
    return [{**dict(r), "t": r["t"].astimezone(UTC).isoformat()} for r in rows]


@router.get("/events")
async def events(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    level: Literal["debug", "info", "warning", "error", "critical"] = "info",
    component: str | None = None,
    before_id: int | None = None,
    platform: PlatformQ = None,
) -> list[dict[str, Any]]:
    rows = await _db(request).fetch(
        """
        SELECT id, ts, level, component, event, data, platform FROM scrape_events
        WHERE level = ANY($1::text[]) AND ($2::text IS NULL OR component = $2)
          AND ($3::bigint IS NULL OR id < $3) AND ($5::text IS NULL OR platform = $5)
        ORDER BY id DESC LIMIT $4
        """,
        LEVELS[LEVELS.index(level) :],
        component,
        before_id,
        limit,
        platform,
    )
    return [event_row(r) for r in rows]


@router.get("/events/stream")
async def events_stream(
    request: Request,
    last_id: int | None = None,
    last_event_id: Annotated[str | None, Header()] = None,
    platform: PlatformQ = None,
) -> StreamingResponse:
    broadcaster: Broadcaster = request.app.state.broadcaster
    db = _db(request)
    # Reconnexion automatique du navigateur : il renvoie le dernier id dans Last-Event-ID.
    # Il passe avant `?last_id=` : EventSource se reconnecte sur la même URL, le paramètre
    # initial ferait rejouer tout ce qui a déjà été reçu.
    if last_event_id and last_event_id.isascii() and last_event_id.isdigit():
        last_id = int(last_event_id[:19])

    async def catch_up(after: int) -> AsyncIterator[tuple[int, str]]:
        """Tout ce qui suit `after` en base (de la plateforme demandée), par pages de 500."""
        while True:
            rows = await db.fetch(
                "SELECT id, ts, level, component, event, data, platform FROM scrape_events"
                " WHERE id > $1 AND ($2::text IS NULL OR platform = $2) ORDER BY id LIMIT 500",
                after,
                platform,
            )
            for r in rows:
                after = r["id"]
                yield after, json.dumps(event_row(r), default=str)
            if len(rows) < 500:
                return

    async def gen() -> AsyncIterator[str]:
        async with broadcaster.subscribe() as q:
            # Abonné AVANT la lecture de la base : rien ne tombe entre les deux.
            if last_id is None:
                sent = int(await db.fetchval("SELECT coalesce(max(id), 0) FROM scrape_events"))
            else:
                sent = last_id
                async for ev_id, data in catch_up(sent):
                    sent = ev_id
                    yield sse("log", data, ev_id)
            # Avec un id : un client qui n'a encore reçu aucune ligne reprend d'ici s'il est coupé.
            yield sse("ping", "{}", sent)
            last_out = time.monotonic()
            while True:
                if await request.is_disconnected():
                    return
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=sse_events.PING_S)
                except TimeoutError:
                    # Filet : des NOTIFY perdus (listener reconnecté) sont relus depuis la base.
                    async for ev_id, data in catch_up(sent):
                        sent = ev_id
                        yield sse("log", data, ev_id)
                    yield sse("ping", "{}", sent)
                    continue
                try:
                    note = json.loads(payload)
                    ev_id = int(note.get("id", 0))
                except (ValueError, AttributeError):
                    continue
                if ev_id <= sent:
                    continue  # déjà envoyé par le rattrapage
                if platform is not None and note.get("platform") != platform:
                    # Autre plateforme : rien à envoyer, mais l'id compte comme vu (sinon chaque
                    # ligne de l'autre plateforme passerait pour un trou à relire en base).
                    if ev_id > sent + 1:
                        async for gap_id, data in catch_up(sent):
                            if gap_id >= ev_id:
                                break
                            sent = gap_id
                            yield sse("log", data, gap_id)
                    sent = ev_id
                    # Le ping porte l'id vu : sans lui, un flux filtré dont l'autre plateforme
                    # écrit sans cesse ne recevrait rien, et sa reprise repartirait de loin.
                    if time.monotonic() - last_out >= sse_events.PING_S:
                        last_out = time.monotonic()
                        yield sse("ping", "{}", sent)
                    continue
                if ev_id > sent + 1:
                    # Trou dans les ids : on relit la base (un trou peut aussi venir d'un
                    # rollback, la requête ne rend alors rien de plus).
                    async for gap_id, data in catch_up(sent):
                        if gap_id >= ev_id:
                            break
                        sent = gap_id
                        yield sse("log", data, gap_id)
                sent = ev_id
                yield sse("log", payload, ev_id)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/proxies")
async def proxies(request: Request, platform: PlatformQ = None) -> list[dict[str, Any]]:
    rows = await _db(request).fetch(
        """
        SELECT p.platform, p.proxy, p.healthy, p.score, p.interval_s, p.cooldown_until,
               p.consecutive_failures, p.last_status, p.last_used_at, p.requests_total,
               p.ok_total, coalesce(m.requests, 0)::int AS requests_1h,
               CASE WHEN m.requests > 0 THEN round(m.ok::numeric / m.requests, 4)::float END
                   AS success_rate_1h,
               CASE WHEN m.requests > 0 THEN (m.lat / m.requests)::int END AS latency_ms_avg_1h
        FROM proxy_state p
        LEFT JOIN (SELECT platform, proxy, sum(requests) AS requests, sum(ok) AS ok,
                          sum(latency_ms_sum) AS lat
                   FROM metrics_minute WHERE minute > now() - interval '1 hour'
                   GROUP BY platform, proxy) m ON m.platform = p.platform AND m.proxy = p.proxy
        WHERE ($1::text IS NULL OR p.platform = $1)
        ORDER BY p.platform, p.proxy
        """,
        platform,
    )
    out = []
    for r in rows:
        d = dict(r)
        for k in ("cooldown_until", "last_used_at"):
            d[k] = _iso(d[k])
        out.append(d)
    return out


@router.get("/coverage")
async def coverage(
    request: Request,
    sort: Literal["overdue", "recent", "new", "path"] = "overdue",
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    platform: PlatformQ = None,
) -> dict[str, Any]:
    db = _db(request)
    order = {
        "overdue": "f.next_run_at ASC",
        "recent": "f.last_run_at DESC NULLS LAST",
        "new": "f.last_new DESC",
        "path": "c.path ASC",
    }[sort]
    summary = await db.fetchrow(
        """
        SELECT count(*) AS leaves,
               count(*) FILTER (WHERE last_run_at > now() - interval '24 hours') AS polled_24h,
               count(*) FILTER (WHERE next_run_at < now() - interval '10 minutes') AS overdue,
               count(*) FILTER (WHERE last_run_at IS NULL) AS never
        FROM scrape_cursors WHERE kind = 'catalog_feed' AND ($1::text IS NULL OR platform = $1)
        """,
        platform,
    )
    rows = await db.fetch(
        f"""
        SELECT f.platform, f.catalog_id, coalesce(c.path, f.catalog_id::text) AS path,
               f.last_run_at,
               f.next_run_at, f.interval_s, f.last_new,
               (f.items_seen + coalesce(b.seen, 0))::bigint AS items,
               coalesce(b.pending, 0)::int AS bf_pending, coalesce(b.done, 0)::int AS bf_done
        FROM scrape_cursors f
        LEFT JOIN catalogs c ON c.platform = f.platform AND c.id = f.catalog_id
        LEFT JOIN (SELECT platform, catalog_id, sum(items_seen) AS seen,
                          count(*) FILTER (WHERE state = 'pending') AS pending,
                          count(*) FILTER (WHERE state = 'done') AS done
                   FROM scrape_cursors WHERE kind = 'backfill' GROUP BY platform, catalog_id) b
               ON b.platform = f.platform AND b.catalog_id = f.catalog_id
        WHERE f.kind = 'catalog_feed' AND ($3::text IS NULL OR f.platform = $3)
        ORDER BY {order}, f.platform, f.catalog_id LIMIT $1 OFFSET $2
        """,  # noqa: S608  (ORDER BY choisi dans une liste fermée)
        limit,
        offset,
        platform,
    )
    return {
        "summary": dict(summary) if summary else {},
        "catalogs": [
            {
                "platform": r["platform"],
                "catalog_id": r["catalog_id"],
                "path": r["path"],
                "last_run_at": _iso(r["last_run_at"]),
                "next_run_at": _iso(r["next_run_at"]),
                "interval_s": r["interval_s"],
                "last_new": r["last_new"],
                "items": r["items"],
                "backfill": {"pending": r["bf_pending"], "done": r["bf_done"]},
            }
            for r in rows
        ],
    }


# --- Données ----------------------------------------------------------------------------


@router.get("/market")
async def market(
    request: Request,
    catalog_id: int | None = None,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    platform: PlatformQ = None,
) -> dict[str, Any]:
    db = _db(request)
    platform = await _resolve_platform(db, catalog_id, platform)
    if catalog_id is None and days == _settings(request).stats_window_days:
        snap = await db.fetchrow(
            "SELECT payload, computed_at FROM market_snapshot WHERE scope = $1",
            platform or "all",
        )
        if snap is not None:
            payload = snap["payload"]
            data: dict[str, Any] = json.loads(payload) if isinstance(payload, str) else payload
            return {**data, "computed_at": _iso(snap["computed_at"])}
    data = await market_overview(db, days, catalog_id, platform)
    return {**data, "computed_at": datetime.now(UTC).isoformat()}


@router.get("/deals")
async def deals(
    request: Request,
    catalog_id: int | None = None,
    brand: str | None = None,
    max_ratio: Annotated[float | None, Query(gt=0, le=1)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    platform: PlatformQ = None,
) -> list[dict[str, Any]]:
    platform = await _resolve_platform(_db(request), catalog_id, platform)
    s = _settings(request)
    rows = await find_deals(
        _db(request),
        min_group=s.deals_min_group_size,
        max_ratio=max_ratio or s.deals_max_ratio,
        catalog_id=catalog_id,
        brand=brand,
        limit=limit,
        min_price_cents=s.deals_min_price_cents,
        min_saving_cents=s.deals_min_saving_cents,
        exclude_title_regex=s.deals_exclude_title_regex,
        platform=platform,
    )
    return [{**r, "first_seen_at": _iso(r["first_seen_at"])} for r in rows]


_SORTS = {
    # Départage par (plateforme, id) : un même id peut exister sur deux plateformes, et la
    # pagination par OFFSET doit rester stable.
    "recent": "i.first_seen_at DESC, i.id DESC, i.platform",  # même instant pour une page
    "price_asc": "i.price_cents ASC, i.id, i.platform",
    "price_desc": "i.price_cents DESC, i.id, i.platform",
    "favourites": "i.favourite_count DESC NULLS LAST, i.id, i.platform",
}


@router.get("/items")
async def items(
    request: Request,
    q: Annotated[str | None, Query(max_length=200)] = None,
    catalog_id: int | None = None,
    brand: Annotated[str | None, Query(max_length=100)] = None,
    min_price: Annotated[int | None, Query(ge=0)] = None,
    max_price: Annotated[int | None, Query(ge=0)] = None,
    sort: Literal["recent", "price_asc", "price_desc", "favourites"] = "recent",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    platform: PlatformQ = None,
) -> dict[str, Any]:
    platform = await _resolve_platform(_db(request), catalog_id, platform)
    where = """
        WHERE ($1::text IS NULL OR to_tsvector('simple', i.title) @@ plainto_tsquery('simple', $1))
          AND {subtree}
          AND ($3::text IS NULL OR lower(i.brand) = lower($3))
          AND ($4::bigint IS NULL OR i.price_cents >= $4)
          AND ($5::bigint IS NULL OR i.price_cents <= $5)
          AND ($6::text IS NULL OR i.platform = $6)
    """
    where = where.replace("{subtree}", subtree_filter("$2", "$6"))
    args = (q or None, catalog_id, brand or None, min_price, max_price, platform)
    db = _db(request)
    # Compte plafonné : un count(*) exact sur des millions de lignes coûterait trop cher.
    total = await db.fetchval(
        f"SELECT count(*) FROM (SELECT 1 FROM items i {where} LIMIT 10001) t",  # noqa: S608
        *args,
    )
    rows = await db.fetch(
        f"""
        SELECT i.platform, i.id, i.title, i.price_cents, i.total_price_cents, i.brand, i.size,
               i.condition, i.catalog_id, c.path AS catalog_path, i.url, i.photo_url,
               i.favourite_count, i.city, i.zipcode, i.first_seen_at, i.last_seen_at
        FROM items i LEFT JOIN catalogs c ON c.platform = i.platform AND c.id = i.catalog_id
        {where}
        ORDER BY {_SORTS[sort]} LIMIT $7 OFFSET $8
        """,  # noqa: S608  (filtres paramétrés, tri choisi dans une liste fermée)
        *args,
        limit,
        offset,
    )
    return {
        "total": int(total or 0),
        "total_capped": int(total or 0) > 10_000,
        "items": [
            {
                **dict(r),
                "first_seen_at": _iso(r["first_seen_at"]),
                "last_seen_at": _iso(r["last_seen_at"]),
            }
            for r in rows
        ],
    }


@router.get("/catalogs")
async def catalogs(request: Request, platform: PlatformQ = None) -> list[dict[str, Any]]:
    rows = await _db(request).fetch(
        "SELECT platform, id, parent_id, title, path, depth, is_leaf FROM catalogs"
        " WHERE ($1::text IS NULL OR platform = $1) ORDER BY platform, path",
        platform,
    )
    return [dict(r) for r in rows]
