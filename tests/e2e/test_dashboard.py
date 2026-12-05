"""Bout en bout dans le navigateur : le dashboard branché sur la vraie API (critères 6 et 7).

Lancé par `make e2e` avec les tests de la pile (même pile docker compose, port 18000).
Le navigateur est Chromium de Playwright (`uv run playwright install chromium`).
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, ConsoleMessage, Page, Route, sync_playwright

pytestmark = pytest.mark.e2e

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
    page.on(
        "requestfailed",
        lambda r: (
            errors.append(f"requestfailed: {r.url}")
            if not r.url.endswith("/api/events/stream") and "/api/events/stream?" not in r.url
            else None
        ),
    )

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
    # Contenu réel visible : le compteur d'annonces n'est pas nul.
    page.goto(f"{BASE}/annonces?mock=0")
    page.locator(".table-items tbody tr").first.wait_for(timeout=10_000)
    assert page.locator(".table-items tbody tr").count() > 0
    page.close()


def test_6_live_line_appears_in_browser_under_5s(browser: Browser) -> None:
    """Critère 6 : sur la page Live, une nouvelle ligne de log arrive en moins de 5 s."""
    errors: list[str] = []
    page = open_page(browser, errors)
    page.goto(f"{BASE}/live?mock=0")
    page.locator(".log-row").first.wait_for(timeout=10_000)
    page.wait_for_function(NOT_LOADING, timeout=10_000)
    before = page.locator(".log-row").count()
    t0 = time.monotonic()
    page.wait_for_function(
        f"document.querySelectorAll('.log-row').length > {before}", timeout=5_000
    )
    elapsed = time.monotonic() - t0
    page.screenshot(path=str(SHOTS / "live-direct.png"))
    assert elapsed < 5
    assert errors == []
    page.close()
