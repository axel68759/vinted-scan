"""Bout en bout dans le navigateur : le dashboard branché sur la vraie API (critères 6 et 7).

Lancé par `make e2e` avec les tests de la pile (même pile docker compose, port 18000).
Le nom du fichier le fait passer APRÈS `test_stack.py` (ordre alphabétique de pytest) : la
pile a alors quelques minutes de vie, les stats de marché et les bonnes affaires existent, et
le budget de 2 min du test 3 n'est pas entamé.
Le navigateur est Chromium de Playwright (`uv run playwright install chromium`).
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import (
    Browser,
    ConsoleMessage,
    Page,
    Request,
    Route,
    sync_playwright,
)

pytestmark = pytest.mark.e2e
HTTP = httpx.Client(timeout=10, trust_env=False)

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:18000"
SHOTS = ROOT / "artifacts" / "e2e"
PAGES = [
    ("overview", "/", "Vue d'ensemble"),
    ("live", "/live", "Live"),
    ("proxies", "/proxies", "Proxies"),
    ("couverture", "/couverture", "Couverture"),
    ("marche", "/marche", "Marché"),
    ("affaires", "/affaires", "Bonnes affaires"),
    ("annonces", "/annonces", "Annonces"),
]
NOT_LOADING = "!document.querySelector('.load-state[role=status]')"
# 1x1 PNG transparent : les photos du faux Vinted pointent vers un hôte qui n'existe pas.
PIXEL = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as p:
        yield p.chromium.launch()


def open_page(browser: Browser, errors: list[str]) -> Page:
    page = browser.new_page(viewport={"width": 1440, "height": 900})

    def on_console(m: ConsoleMessage) -> None:
        if m.type in ("error", "warning"):
            errors.append(f"console.{m.type}: {m.text}")

    page.on("console", on_console)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

    def on_failed(r: Request) -> None:
        # Seule exception : le flux SSE interrompu par le changement de page (ERR_ABORTED).
        if "/api/events/stream" in r.url and "ERR_ABORTED" in (r.failure or ""):
            return
        errors.append(f"requestfailed: {r.url} ({r.failure})")

    page.on("requestfailed", on_failed)

    def photo(route: Route) -> None:
        route.fulfill(status=200, content_type="image/png", body=PIXEL)

    page.route(re.compile(r"^https://images\.example/.*"), photo)
    return page


def test_7_pages_render_from_real_api_without_console_errors(browser: Browser) -> None:
    """Critère 7 : les 7 pages se rendent sur la vraie API, sans erreur console."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    page = open_page(browser, errors)
    for name, path, title in PAGES:
        before = len(errors)
        page.goto(f"{BASE}{path}?mock=0", wait_until="domcontentloaded")
        page.get_by_role("heading", level=1, name=title).wait_for(timeout=10_000)
        # Fin du chargement : plus d'indicateur « chargement », et pas d'état d'erreur.
        page.wait_for_function(NOT_LOADING, timeout=15_000)
        assert page.locator(".load-state[role=alert]").count() == 0, (
            f"{name} : {page.locator('.load-state[role=alert]').first.inner_text()}"
        )
        assert page.get_by_text("Factice").count() == 0, f"{name} : données factices affichées"
        page.wait_for_timeout(300)  # laisse arriver les erreurs console asynchrones
        page.screenshot(path=str(SHOTS / f"{name}.png"))
        assert errors[before:] == [], f"{name} : {errors[before:]}"
    # Contenu réel visible : des annonces, et des bonnes affaires (stats calculées par la pile).
    page.goto(f"{BASE}/annonces?mock=0")
    page.locator(".table-items tbody tr").first.wait_for(timeout=10_000)
    assert page.locator(".table-items tbody tr").count() > 0
    # Les stats de marché sont calculées par la pile 30 s après le démarrage, puis toutes les
    # 30 s : on attend qu'elles existent côté API avant de juger la page.
    deadline = time.monotonic() + 60
    while not HTTP.get(f"{BASE}/api/deals", params={"limit": 1}).json():
        assert time.monotonic() < deadline, "aucune bonne affaire calculée par la pile en 60 s"
        time.sleep(2)
    page.goto(f"{BASE}/affaires?mock=0")
    page.locator(".deal").first.wait_for(timeout=10_000)
    assert page.locator(".deal").count() > 0
    page.screenshot(path=str(SHOTS / "affaires.png"))
    page.wait_for_timeout(300)
    assert errors == [], errors  # y compris les erreurs tardives de la dernière page
    page.close()


def test_6_live_line_appears_in_browser_under_5s(browser: Browser) -> None:
    """Critère 6 : sur la page Live, une nouvelle ligne de log arrive en moins de 5 s."""
    errors: list[str] = []
    page = open_page(browser, errors)
    page.goto(f"{BASE}/live?mock=0")
    page.locator(".log-row").first.wait_for(timeout=10_000)
    page.wait_for_function(NOT_LOADING, timeout=10_000)
    # La dernière ligne change (pas le nombre de lignes : la liste est plafonnée à 1 000).
    last = "(() => { const r = document.querySelectorAll('.log-row'); return r.length ?"
    last += " r[r.length - 1].textContent : ''; })()"
    before = page.evaluate(last)
    t0 = time.monotonic()
    page.wait_for_function(f"{last} !== {json.dumps(before)}", timeout=5_000)
    elapsed = time.monotonic() - t0
    page.screenshot(path=str(SHOTS / "live-direct.png"))
    assert elapsed < 5
    assert errors == []
    page.close()


PLATFORM_VIEWS = [
    ("tous", None, "Tous"),
    ("vinted", "vinted", "Vinted"),
    ("leboncoin", "leboncoin", "Leboncoin"),
]
OTHER = {"vinted": "Leboncoin", "leboncoin": "Vinted"}


def test_7_pages_par_plateforme_sans_erreur_console(browser: Browser) -> None:
    """Critère 7 (chantier leboncoin) : chaque page en Tous / Vinted / Leboncoin, sans erreur
    console. Une vue sans données (leboncoin tant que la pile ne le scrape pas) doit s'afficher
    proprement : un état vide lisible, jamais une erreur ni une ligne de l'autre plateforme."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    page = open_page(browser, errors)
    for view, platform, label in PLATFORM_VIEWS:
        for name, path, title in PAGES:
            before = len(errors)
            query = "?mock=0" + (f"&p={platform}" if platform else "")
            page.goto(f"{BASE}{path}{query}", wait_until="domcontentloaded")
            page.get_by_role("heading", level=1, name=title).wait_for(timeout=10_000)
            page.wait_for_function(NOT_LOADING, timeout=15_000)
            where = f"{view}/{name}"
            alert = page.locator(".load-state[role=alert]")
            assert alert.count() == 0, f"{where} : {alert.first.inner_text()}"
            # Le sélecteur global montre la vue courante.
            selector = page.get_by_role("group", name="Plateforme")
            pressed = selector.get_by_role("button", name=label, exact=True)
            assert pressed.get_attribute("aria-pressed") == "true", where
            if platform:
                other = page.locator(".platform-badge", has_text=OTHER[platform])
                assert other.count() == 0, f"{where} : ligne {OTHER[platform]} en vue {label}"
                # Filtre catégorie actif dès qu'une plateforme est choisie.
                if name in ("annonces", "affaires", "marche"):
                    assert page.get_by_role("combobox", name="Catégorie").is_enabled(), where
            elif name in ("annonces", "affaires", "marche"):
                assert page.get_by_role("combobox", name="Catégorie").is_disabled(), where
            if name == "annonces":
                rows = page.locator(".table-items tbody tr").count()
                assert rows > 0 or page.locator(".empty").is_visible(), (
                    f"{where} : ni ligne ni état vide"
                )
            if name == "affaires":
                cards = page.locator(".deal").count()
                assert cards > 0 or page.locator(".empty").is_visible(), (
                    f"{where} : ni carte ni état vide"
                )
            page.wait_for_timeout(300)  # laisse arriver les erreurs console asynchrones
            page.screenshot(path=str(SHOTS / f"plateforme-{view}-{name}.png"))
            assert errors[before:] == [], f"{where} : {errors[before:]}"
    # Le choix survit à la navigation par la barre latérale.
    page.goto(f"{BASE}/?mock=0&p=leboncoin")
    page.wait_for_function(NOT_LOADING, timeout=15_000)
    page.get_by_role("link", name="Annonces").click()
    page.get_by_role("heading", level=1, name="Annonces").wait_for(timeout=10_000)
    assert "p=leboncoin" in page.url
    page.wait_for_timeout(300)
    assert errors == [], errors
    page.close()
