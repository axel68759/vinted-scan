-- Schéma initial vinted-scan.

CREATE TABLE catalogs (
    id          integer PRIMARY KEY,
    parent_id   integer,
    title       text NOT NULL,
    url         text,
    depth       smallint NOT NULL,
    is_leaf     boolean NOT NULL,
    path        text NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE items (
    id                 bigint PRIMARY KEY,
    title              text NOT NULL,
    price_cents        integer NOT NULL,
    total_price_cents  integer,
    currency           text NOT NULL DEFAULT 'EUR',
    brand              text,
    size               text,
    condition          text,
    catalog_id         integer,
    seller_id          bigint,
    seller_business    boolean,
    url                text NOT NULL,
    photo_url          text,
    favourite_count    integer,
    view_count         integer,
    promoted           boolean NOT NULL DEFAULT false,
    source             text NOT NULL,
    first_seen_at      timestamptz NOT NULL DEFAULT now(),
    last_seen_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX items_first_seen_idx ON items (first_seen_at DESC);
CREATE INDEX items_group_idx ON items (catalog_id, brand, condition);
CREATE INDEX items_title_fts_idx ON items USING gin (to_tsvector('simple', title));

CREATE TABLE item_price_history (
    item_id      bigint NOT NULL,
    price_cents  integer NOT NULL,
    seen_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (item_id, seen_at)
);

-- Curseurs de balayage : reprise après redémarrage.
-- kind = 'catalog_feed' (nouveautés d'une catégorie) ou 'backfill' (tranche de prix).
CREATE TABLE scrape_cursors (
    key               text PRIMARY KEY,
    kind              text NOT NULL,
    catalog_id        integer,
    price_from_cents  integer,
    price_to_cents    integer,          -- exclu ; NULL = sans borne haute
    parent_key        text,
    page              integer NOT NULL DEFAULT 1,
    state             text NOT NULL DEFAULT 'pending',  -- pending | done | split
    newest_item_id    bigint,
    items_seen        bigint NOT NULL DEFAULT 0,
    runs              bigint NOT NULL DEFAULT 0,
    last_run_at       timestamptz,
    done_at           timestamptz,
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX scrape_cursors_kind_state_idx ON scrape_cursors (kind, state, last_run_at);

-- Événements récents (logs pour le dashboard), purgés après N jours.
CREATE TABLE scrape_events (
    id         bigserial PRIMARY KEY,
    ts         timestamptz NOT NULL DEFAULT now(),
    level      text NOT NULL,
    component  text NOT NULL,
    event      text NOT NULL,
    data       jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX scrape_events_ts_idx ON scrape_events (ts DESC);

-- Agrégats par minute et par proxy.
CREATE TABLE metrics_minute (
    minute          timestamptz NOT NULL,
    proxy           text NOT NULL,
    requests        integer NOT NULL DEFAULT 0,
    ok              integer NOT NULL DEFAULT 0,
    http_429        integer NOT NULL DEFAULT 0,
    http_403        integer NOT NULL DEFAULT 0,
    http_other      integer NOT NULL DEFAULT 0,
    net_errors      integer NOT NULL DEFAULT 0,
    items_new       integer NOT NULL DEFAULT 0,
    items_updated   integer NOT NULL DEFAULT 0,
    latency_ms_sum  bigint NOT NULL DEFAULT 0,
    PRIMARY KEY (minute, proxy)
);

CREATE TABLE proxy_state (
    proxy                 text PRIMARY KEY,
    healthy               boolean NOT NULL,
    score                 real NOT NULL,
    interval_s            real NOT NULL,
    cooldown_until        timestamptz,
    consecutive_failures  integer NOT NULL DEFAULT 0,
    last_status           text,
    last_used_at          timestamptz,
    requests_total        bigint NOT NULL DEFAULT 0,
    ok_total              bigint NOT NULL DEFAULT 0,
    updated_at            timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE scraper_heartbeat (
    id            integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    started_at    timestamptz NOT NULL,
    last_beat_at  timestamptz NOT NULL,
    version       text NOT NULL,
    status        jsonb NOT NULL DEFAULT '{}'::jsonb
);

-- Statistiques de marché par groupe (catégorie x marque x état), recalculées périodiquement.
CREATE TABLE market_stats (
    catalog_id    integer NOT NULL,
    brand         text NOT NULL,
    condition     text NOT NULL,
    n             integer NOT NULL,
    p25_cents     integer NOT NULL,
    median_cents  integer NOT NULL,
    p75_cents     integer NOT NULL,
    computed_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (catalog_id, brand, condition)
);
