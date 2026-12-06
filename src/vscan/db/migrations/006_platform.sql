-- Plusieurs plateformes (chantier leboncoin) : chaque table du scraper est rangée par
-- plateforme. Les lignes existantes sont toutes Vinted. Un processus scraper par plateforme :
-- curseurs, proxies, budget, régulateur et heartbeat sont séparés.
--
-- Coût en production : les clés primaires de `items` et `item_price_history` sont
-- reconstruites (verrou exclusif le temps de la reconstruction) ; durée mesurée dans la PR.

-- Annonces --------------------------------------------------------------------------------
ALTER TABLE items
    ADD COLUMN platform text NOT NULL DEFAULT 'vinted',
    ADD COLUMN city     text,
    ADD COLUMN zipcode  text;
ALTER TABLE items DROP CONSTRAINT items_pkey, ADD PRIMARY KEY (platform, id);
DROP INDEX items_group_idx;
CREATE INDEX items_group_idx ON items (platform, catalog_id, brand, condition);
DROP INDEX items_catalog_seen_idx;
CREATE INDEX items_catalog_seen_idx ON items (platform, catalog_id, first_seen_at DESC);

ALTER TABLE item_price_history ADD COLUMN platform text NOT NULL DEFAULT 'vinted';
ALTER TABLE item_price_history
    DROP CONSTRAINT item_price_history_pkey, ADD PRIMARY KEY (platform, item_id, seen_at);

-- Catégories et curseurs ------------------------------------------------------------------
ALTER TABLE catalogs ADD COLUMN platform text NOT NULL DEFAULT 'vinted';
ALTER TABLE catalogs DROP CONSTRAINT catalogs_pkey, ADD PRIMARY KEY (platform, id);
CREATE INDEX catalogs_parent_idx ON catalogs (platform, parent_id);

ALTER TABLE scrape_cursors ADD COLUMN platform text NOT NULL DEFAULT 'vinted';
ALTER TABLE scrape_cursors DROP CONSTRAINT scrape_cursors_pkey, ADD PRIMARY KEY (platform, key);

-- Statistiques ----------------------------------------------------------------------------
ALTER TABLE market_stats ADD COLUMN platform text NOT NULL DEFAULT 'vinted';
ALTER TABLE market_stats
    DROP CONSTRAINT market_stats_pkey, ADD PRIMARY KEY (platform, catalog_id, brand, condition);

-- Instantané du marché : un par plateforme, plus 'all' (toutes plateformes).
ALTER TABLE market_snapshot ADD COLUMN scope text NOT NULL DEFAULT 'vinted';
ALTER TABLE market_snapshot DROP CONSTRAINT market_snapshot_pkey;
ALTER TABLE market_snapshot DROP CONSTRAINT IF EXISTS market_snapshot_id_check;
ALTER TABLE market_snapshot DROP COLUMN id;
ALTER TABLE market_snapshot ADD PRIMARY KEY (scope);

-- Exploitation (une ligne ou un jeu de lignes par processus scraper) ----------------------
ALTER TABLE metrics_minute ADD COLUMN platform text NOT NULL DEFAULT 'vinted';
ALTER TABLE metrics_minute
    DROP CONSTRAINT metrics_minute_pkey, ADD PRIMARY KEY (minute, platform, proxy);

ALTER TABLE proxy_state ADD COLUMN platform text NOT NULL DEFAULT 'vinted';
ALTER TABLE proxy_state DROP CONSTRAINT proxy_state_pkey, ADD PRIMARY KEY (platform, proxy);

ALTER TABLE scrape_events ADD COLUMN platform text NOT NULL DEFAULT 'vinted';

ALTER TABLE scraper_heartbeat ADD COLUMN platform text NOT NULL DEFAULT 'vinted';
ALTER TABLE scraper_heartbeat DROP CONSTRAINT scraper_heartbeat_pkey;
ALTER TABLE scraper_heartbeat DROP CONSTRAINT IF EXISTS scraper_heartbeat_id_check;
ALTER TABLE scraper_heartbeat DROP COLUMN id;
ALTER TABLE scraper_heartbeat ADD PRIMARY KEY (platform);

-- Budget de trafic et régulateur : par plateforme.
-- Remise à zéro : UPDATE proxy_traffic SET bytes = 0 WHERE platform = 'vinted';
-- Lever l'arrêt : UPDATE rate_control SET level = 0 WHERE platform = 'vinted';
ALTER TABLE proxy_traffic ADD COLUMN platform text NOT NULL DEFAULT 'vinted';
ALTER TABLE proxy_traffic DROP CONSTRAINT proxy_traffic_pkey;
ALTER TABLE proxy_traffic DROP CONSTRAINT IF EXISTS proxy_traffic_id_check;
ALTER TABLE proxy_traffic DROP COLUMN id;
ALTER TABLE proxy_traffic ADD PRIMARY KEY (platform);

ALTER TABLE rate_control ADD COLUMN platform text NOT NULL DEFAULT 'vinted';
ALTER TABLE rate_control DROP CONSTRAINT rate_control_pkey;
ALTER TABLE rate_control DROP CONSTRAINT IF EXISTS rate_control_id_check;
ALTER TABLE rate_control DROP COLUMN id;
ALTER TABLE rate_control ADD PRIMARY KEY (platform);

-- Statistiques de la nouvelle colonne tout de suite : l'API estime le nombre d'annonces par
-- plateforme depuis pg_stats (sinon, comptage exact de toute la table jusqu'à l'autoanalyze).
ANALYZE items (platform, catalog_id);
