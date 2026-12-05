-- Trafic cumulé par les proxies (estimation), pour couper le scraper à un budget donné.
-- Remise à zéro : UPDATE proxy_traffic SET bytes = 0;
CREATE TABLE proxy_traffic (
    id          integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    bytes       bigint NOT NULL DEFAULT 0,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
INSERT INTO proxy_traffic (id, bytes) VALUES (1, 0);
