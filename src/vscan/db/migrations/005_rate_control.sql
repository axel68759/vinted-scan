-- Niveau du régulateur de débit (0 : normal, 1 : rattrapage retiré du retard, 2 : arrêté).
-- Lever l'arrêt : UPDATE rate_control SET level = 0;  puis docker compose restart scraper
CREATE TABLE rate_control (
    id          integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    level       integer NOT NULL DEFAULT 0,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
INSERT INTO rate_control (id, level) VALUES (1, 0);
