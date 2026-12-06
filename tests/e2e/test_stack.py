"""Bout en bout : la pile docker compose complète contre le faux Vinted et le faux leboncoin
(critères 3 à 6 du contrat scraper-h24 ; critère 3 du contrat leboncoin).

Lancer avec `make e2e` (construit et démarre la pile, lance ces tests, l'arrête).
Les tests sont ordonnés : ils suivent la vie d'une même pile.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parents[2]
API = "http://127.0.0.1:18000"
FAKE = "http://127.0.0.1:18080"
FAKE_LBC = "http://127.0.0.1:18081"
COMPOSE = [
    "docker",
    "compose",
    "-f",
    "docker-compose.yml",
    "-f",
    "docker-compose.e2e.yml",
    "-p",
    "vscan-e2e",
]
ENV = {**os.environ, "POSTGRES_PASSWORD": "vscan-e2e"}
# Le client des tests ne passe pas par un éventuel proxy de l'environnement.
HTTP = httpx.Client(timeout=10, trust_env=False)
PROXY_SECRETS = ("pw-p1", "pw-p2", "pw-p3", "fake-proxies", "e2e:pw")


def compose(*args: str) -> str:
    out = subprocess.run(
        [*COMPOSE, *args], cwd=ROOT, env=ENV, capture_output=True, text=True, check=True
    )
    return out.stdout


def sql(query: str) -> str:
    return compose("exec", "-T", "db", "psql", "-U", "vscan", "-d", "vscan", "-tAc", query).strip()


def container_started_at(service: str) -> datetime:
    cid = compose("ps", "-a", "-q", service).strip()
    raw = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.StartedAt}}", cid],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    # Docker rend des nanosecondes : on garde les microsecondes.
    head, _, frac = raw.rstrip("Z").partition(".")
    return datetime.fromisoformat(f"{head}.{(frac or '0')[:6]}").replace(tzinfo=UTC)


def wait_for[T](cond: Callable[[], T], timeout: float, step: float = 1.0) -> T:
    deadline = time.monotonic() + timeout
    while True:
        value = cond()
        if value or time.monotonic() > deadline:
            return value
        time.sleep(step)


def item_count(platform: str = "vinted") -> int:
    return int(sql(f"SELECT count(*) FROM items WHERE platform = '{platform}'"))


def cursor_pages(where: str) -> dict[str, int]:
    rows = sql(f"SELECT key, page FROM scrape_cursors WHERE {where}")
    return {k: int(v) for k, v in (line.split("|") for line in rows.splitlines() if line)}


def test_1_stack_healthy_under_60s() -> None:
    """Critère 3 : postgres, scraper, api sains en moins de 60 s (mesuré par make e2e-up)."""
    seconds = int((ROOT / "artifacts" / "e2e-up-seconds").read_text())
    assert seconds < 60, f"pile saine en {seconds} s"
    assert HTTP.get(f"{API}/healthz").status_code == 200
    states = {}
    for line in compose("ps", "--format", "json").splitlines():
        if line.strip():
            row = json.loads(line)
            states[row["Service"]] = row["Health"]
    for svc in ("db", "scraper", "api"):
        assert states.get(svc) == "healthy", states


def test_2_sse_line_under_5s() -> None:
    """Critère 6 (côté API) : une ligne de log arrive sur le flux SSE en moins de 5 s."""
    t0 = time.monotonic()
    with HTTP.stream("GET", f"{API}/api/events/stream", timeout=10) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("event: log"):
                break
            assert time.monotonic() - t0 < 5, "pas de ligne de log en 5 s"
    assert time.monotonic() - t0 < 5


def test_3_thousand_items_in_two_minutes_without_duplicates() -> None:
    """Critère 4 : ≥ 1 000 annonces dans les 2 min qui suivent le démarrage, 0 doublon."""
    started = container_started_at("scraper")
    reached = wait_for(lambda: item_count() >= 1000, timeout=120)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    assert reached, f"{item_count()} annonces seulement"
    assert elapsed < 120, f"1 000 annonces atteintes en {elapsed:.0f} s"
    dups = sql(
        "SELECT count(*) FROM (SELECT 1 FROM items GROUP BY platform, id HAVING count(*) > 1) d"
    )
    assert dups == "0"


def test_4_blocked_proxy_cools_down_and_scraping_continues() -> None:
    """Critère 5 : 429 sur un proxy → cooldown visible dans les logs, les autres continuent."""
    last = int(sql("SELECT coalesce(max(id), 0) FROM scrape_events"))
    HTTP.post(f"{FAKE}/__admin/fail", json={"proxy": "p2", "status": 429, "seconds": 30})
    before = item_count()

    def cooldown_events() -> list[dict[str, object]]:
        evs = HTTP.get(f"{API}/api/events", params={"level": "warning", "limit": 500}).json()
        return [e for e in evs if e["event"] == "proxy.cooldown" and int(e["id"]) > last]

    assert wait_for(cooldown_events, timeout=30), "aucun proxy.cooldown après les 429"

    # L'état des proxies est copié en base toutes les 10 s, et un cooldown peut ne durer que 5 s :
    # « healthy = false » est un instantané qu'on peut rater. Pendant les 30 s de 429, le
    # dernier statut du proxy bloqué reste 429 (aucun succès possible) : ça, c'est stable.
    def blocked() -> list[dict[str, object]]:
        rows = HTTP.get(f"{API}/api/proxies").json()
        return [p for p in rows if p["last_status"] == "429" and p["consecutive_failures"] >= 1]

    hit = wait_for(blocked, timeout=20)
    assert len(hit) == 1, HTTP.get(f"{API}/api/proxies").json()
    assert wait_for(lambda: item_count() > before, timeout=30), "le scraping s'est arrêté"
    HTTP.post(f"{FAKE}/__admin/clear")


def test_5_no_proxy_secret_in_logs() -> None:
    """Contrainte : aucune URL ni identifiant de proxy dans les logs (stdout et base)."""
    logs = compose("logs", "--no-color", "scraper", "scraper-lbc")
    stored = sql("SELECT coalesce(string_agg(data::text, ' '), '') FROM scrape_events")
    for secret in PROXY_SECRETS:
        assert secret not in logs, secret
        assert secret not in stored, secret


KILL_SCRAPER = (
    "import os\n"
    "for p in os.listdir('/proc'):\n"
    "    if p.isdigit() and int(p) not in (1, os.getpid()):\n"
    "        cmd = open(f'/proc/{p}/cmdline', 'rb').read()\n"
    "        if b'vscan-scraper' in cmd:\n"
    "            os.kill(int(p), 9)\n"
)


def test_6_crashed_scraper_restarts_and_resumes_its_cursors() -> None:
    """Critère 5 : le scraper tué net (kill -9) est relancé par compose et reprend ses curseurs.

    Pas `docker kill` : Docker le compte comme un arrêt manuel et n'applique pas la politique
    de redémarrage. Un kill -9 du processus sous tini est un vrai plantage vu de Docker.
    """
    # Une tranche EN COURS, assez avancée (page >= 3) : repartir de la page 1 se verrait.
    in_progress = "page >= 3 AND state = 'pending'"
    assert wait_for(lambda: cursor_pages(in_progress), timeout=90), "aucune tranche en cours"
    before = cursor_pages(in_progress)
    assert before
    started = container_started_at("scraper")
    killed_at = sql("SELECT now()")
    # Le conteneur s'arrête avec le scraper et emporte ce `exec` : 137 (SIGKILL) est attendu.
    killed = subprocess.run(
        [*COMPOSE, "exec", "-T", "scraper", "python", "-c", KILL_SCRAPER],
        cwd=ROOT,
        env=ENV,
        capture_output=True,
        text=True,
    )
    assert killed.returncode in (0, 137), killed.stderr

    assert wait_for(lambda: container_started_at("scraper") > started, timeout=60), (
        "le scraper n'a pas redémarré"
    )
    # Le NOUVEAU processus bat : heartbeat démarré après le kill (l'ancien a moins de 90 s
    # et suffirait à rendre le conteneur « healthy »).
    assert wait_for(
        lambda: (
            sql(
                f"SELECT started_at > '{killed_at}'::timestamptz FROM scraper_heartbeat"
                " WHERE platform = 'vinted'"
            )
            == "t"
        ),
        timeout=60,
    ), "pas de heartbeat du scraper relancé"
    assert wait_for(
        lambda: compose("ps", "--format", "{{.Health}}", "scraper").strip() == "healthy",
        timeout=60,
    )
    # Preuve par les événements du NOUVEAU processus (horodatés après son démarrage, donc
    # ni l'ancien processus juste avant le kill, ni un relevé trop tardif) : la première page
    # qu'il traite pour une tranche en cours est sa page sauvegardée, pas la page 1.
    restarted_at = sql("SELECT started_at FROM scraper_heartbeat WHERE platform = 'vinted'")

    def first_pages_after_restart() -> dict[str, int]:
        rows = sql(
            "SELECT data->>'catalog_id', data->>'price_from', coalesce(data->>'price_to', 'inf'),"
            " data->>'page' FROM scrape_events"
            " WHERE event IN ('backfill.page', 'backfill.done', 'backfill.split')"
            f" AND ts > '{restarted_at}'::timestamptz ORDER BY id"
        )
        first: dict[str, int] = {}
        for line in rows.splitlines():
            cat, lo, hi, page = line.split("|")
            first.setdefault(f"bf:{cat}:{lo}:{hi}", int(page))
        return {k: p for k, p in first.items() if k in before}

    resumed = wait_for(first_pages_after_restart, timeout=120, step=0.5)
    assert resumed, f"aucune tranche en cours reprise après le redémarrage : {before}"
    regressed = {k: (before[k], p) for k, p in resumed.items() if p < before[k]}
    assert not regressed, f"tranches reparties en arrière (sauvegardée, reprise) : {regressed}"
    n = item_count()
    assert wait_for(lambda: item_count() > n, timeout=60), "pas de reprise après le kill"


def test_7_leboncoin_thousand_items_beside_vinted() -> None:
    """Contrat leboncoin, critère 3 : faux leboncoin et faux Vinted en parallèle -> au moins
    1 000 annonces leboncoin, 0 doublon sur (platform, id), et Vinted continue."""
    started = container_started_at("scraper-lbc")
    reached = wait_for(lambda: item_count("leboncoin") >= 1000, timeout=120)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    assert reached, f"{item_count('leboncoin')} annonces leboncoin seulement"
    assert elapsed < 180, f"1 000 annonces leboncoin atteintes en {elapsed:.0f} s"
    dups = sql(
        "SELECT count(*) FROM (SELECT 1 FROM items GROUP BY platform, id HAVING count(*) > 1) d"
    )
    assert dups == "0"
    # Données leboncoin : ville et catégorie lues dans l'annonce, rien sur Vinted.
    row = sql(
        "SELECT count(*) FILTER (WHERE city IS NULL OR catalog_id IS NULL), "
        "(SELECT count(*) FROM items WHERE platform = 'vinted' AND city IS NOT NULL) "
        "FROM items WHERE platform = 'leboncoin'"
    )
    assert row == "0|0", row
    n = item_count("vinted")
    assert wait_for(lambda: item_count("vinted") > n, timeout=60), "Vinted s'est arrêté"
    # Deux scrapers, deux heartbeats frais, et l'API les montre séparément.
    beats = HTTP.get(f"{API}/api/platforms").json()
    assert {b["platform"]: bool(b["scraper"] and b["scraper"]["healthy"]) for b in beats} == {
        "vinted": True,
        "leboncoin": True,
    }
    lbc = HTTP.get(f"{API}/api/items", params={"platform": "leboncoin", "limit": 5}).json()
    assert lbc["items"] and all(it["platform"] == "leboncoin" for it in lbc["items"])
    assert HTTP.get(f"{FAKE_LBC}/__admin/stats").json()["requests"], "aucune requête au faux"
