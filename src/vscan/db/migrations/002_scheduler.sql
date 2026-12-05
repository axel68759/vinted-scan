-- Planificateur : échéance et intervalle adaptatif par curseur, profondeur de découpage.
ALTER TABLE scrape_cursors
    ADD COLUMN next_run_at  timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN interval_s   real,
    ADD COLUMN depth        smallint NOT NULL DEFAULT 0,
    ADD COLUMN cycle        integer NOT NULL DEFAULT 0,
    ADD COLUMN last_new     integer NOT NULL DEFAULT 0;
CREATE INDEX scrape_cursors_next_idx ON scrape_cursors (kind, state, next_run_at);
