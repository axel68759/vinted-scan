-- Instantané des agrégats de marché (calculés par le scraper), lu par l'API sans filtre.
CREATE TABLE market_snapshot (
    id           integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    payload      jsonb NOT NULL,
    computed_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX items_catalog_seen_idx ON items (catalog_id, first_seen_at DESC);
