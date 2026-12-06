"""Faux serveur leboncoin pour les tests et l'e2e (aucun appel réseau vers leboncoin.fr).

Reproduit la forme publique connue de l'API (docs/leboncoin-api.md, NON vérifiée sur le réel) :
- `GET /` pose le cookie `datadome` ;
- `POST /finder/search` (en-tête `api_key` exigé, cookie exigé sinon 401) : filtres catégorie
  et prix (euros entiers, bornes incluses), tri par date décroissante, `limit`/`offset`,
  plafond de CAP résultats (au-delà : 400), réponse `{total, max_pages, ads}`.

Des annonces apparaissent en continu (`FAKE_RATE` par seconde). Les pannes se pilotent par
`POST /__admin/fail` (par proxy, identifié par l'en-tête `X-Fake-Proxy` du faux proxy).
"""

from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

from vscan.sources.leboncoin import catalog_tree

API_KEY = "ba0c2dad52b3ec"
CAP = 3500
ID_BASE = 2_900_000_000
LEAVES = sorted(c.id for c in catalog_tree().values() if c.is_leaf)
BRANDS = ["Nike", "Adidas", "Zara", "Apple", "Samsung", "Ikea", "Decathlon", "Lego", "Sony"]
CONDITIONS = ["Neuf", "Très bon état", "Bon état", "État satisfaisant", "Pour pièces"]
CITIES = [
    ("Paris", "75011"),
    ("Lyon", "69003"),
    ("Lille", "59000"),
    ("Marseille", "13006"),
    ("Nantes", "44000"),
    ("Bordeaux", "33000"),
]


@dataclass
class Fake:
    initial: int = int(os.environ.get("FAKE_INITIAL", "6000"))
    rate: float = float(os.environ.get("FAKE_RATE", "3"))
    started: float = field(default_factory=time.monotonic)
    failures: dict[str, tuple[int, float]] = field(default_factory=dict)
    requests: dict[str, int] = field(default_factory=dict)
    cache: list[dict[str, Any]] = field(default_factory=list)

    def count(self) -> int:
        return self.initial + int(self.rate * (time.monotonic() - self.started))

    def ads(self) -> list[dict[str, Any]]:
        n = self.count()
        while len(self.cache) < n:
            self.cache.append(make_ad(len(self.cache)))
        return self.cache[:n]


def make_ad(i: int) -> dict[str, Any]:
    rng = random.Random(f"lbc-{i}")
    cat = LEAVES[rng.randrange(len(LEAVES))]
    brand = rng.choice(BRANDS)
    condition = rng.choice(CONDITIONS)
    base = 8 + (cat % 9) * 7 + BRANDS.index(brand) * 3
    price = max(1, round(rng.lognormvariate(0, 0.3) * base))
    if rng.random() < 0.03:  # quelques bonnes affaires
        price = max(1, round(base * 0.3))
    city, zipcode = rng.choice(CITIES)
    ad_id = ID_BASE + i
    attributes = [
        {"key": "brand", "value": brand.lower(), "value_label": brand},
        {"key": "condition", "value": str(CONDITIONS.index(condition)), "value_label": condition},
    ]
    if rng.random() < 0.5:
        attributes.append({"key": "clothing_tag", "value": "m", "value_label": "M"})
    return {
        "_price": price,
        "list_id": ad_id,
        "first_publication_date": "2026-12-06 01:00:00",
        "status": "active",
        "category_id": str(cat),
        "subject": f"Annonce {i}",
        "body": "Description factice.",
        "url": f"https://www.leboncoin.fr/ad/x/{ad_id}",
        "price": [price],
        "price_cents": price * 100,
        "images": {
            "thumb_url": f"https://images.example/lbc/{ad_id}.jpg",
            "urls": [f"https://images.example/lbc/{ad_id}-large.jpg"],
        },
        "attributes": attributes,
        "location": {
            "city": city,
            "zipcode": zipcode,
            "lat": 48.85 + rng.random(),
            "lng": 2.35 + rng.random(),
        },
        "owner": {
            "store_id": str(5_000 + rng.randrange(800)),
            "user_id": f"uuid-{rng.randrange(800)}",
            "type": "pro" if rng.random() < 0.1 else "private",
            "name": "Vendeur factice",
        },
        "has_phone": False,
    }


def create_app(fake: Fake | None = None) -> FastAPI:
    app = FastAPI(title="fake-leboncoin")
    state = fake or Fake()
    app.state.fake = state

    def check_failure(request: Request) -> Response | None:
        proxy = request.headers.get("x-fake-proxy", "direct")
        state.requests[proxy] = state.requests.get(proxy, 0) + 1
        fail = state.failures.get(proxy) or state.failures.get("*")
        if fail and fail[1] > time.monotonic():
            # Comme le vrai (vu le 2026-12-06) : refus Datadome avec l'URL du challenge.
            return JSONResponse({"url": "https://geo.captcha-delivery.com/x"}, status_code=fail[0])
        return None

    @app.get("/")
    def home(request: Request) -> Response:
        if (blocked := check_failure(request)) is not None:
            return blocked
        resp = HTMLResponse("<html><body>faux leboncoin</body></html>")
        resp.set_cookie("datadome", f"fake-{int(time.time())}", httponly=True)
        return resp

    @app.post("/finder/search")
    async def search(request: Request) -> Response:
        if (blocked := check_failure(request)) is not None:
            return blocked
        if request.headers.get("api_key") != API_KEY:
            return JSONResponse({"message": "invalid api_key"}, status_code=403)
        if not request.cookies.get("datadome"):
            return JSONResponse({"message": "unauthorized"}, status_code=401)
        try:
            body = await request.json()
            filters = body.get("filters") or {}
            limit = min(int(body.get("limit", 35)), 100)
            offset = int(body.get("offset", 0))
            cat = (filters.get("category") or {}).get("id")
            cat_id = int(cat) if cat is not None else None
            rng = ((filters.get("ranges") or {}).get("price")) or {}
            pmin = int(rng["min"]) if "min" in rng else None
            pmax = int(rng["max"]) if "max" in rng else None
        except (ValueError, TypeError, AttributeError):
            return JSONResponse({"message": "bad request"}, status_code=400)
        if offset < 0 or offset >= CAP or limit < 1:
            return JSONResponse({"message": "offset out of range"}, status_code=400)
        sel = [
            ad
            for ad in reversed(state.ads())  # du plus récent au plus ancien
            if (cat_id is None or int(ad["category_id"]) == cat_id)
            and (pmin is None or ad["_price"] >= pmin)
            and (pmax is None or ad["_price"] <= pmax)
        ]
        total = len(sel)
        chunk = sel[offset : min(offset + limit, CAP)]
        out = [{k: v for k, v in ad.items() if not k.startswith("_")} for ad in chunk]
        resp: dict[str, Any] = {"total": total, "max_pages": CAP // limit}
        if out:
            resp["ads"] = out  # supposé (non vérifié) : pas de liste sur une page vide
        return JSONResponse(resp)

    @app.post("/__admin/fail")
    async def fail(request: Request) -> dict[str, Any]:
        body = await request.json()
        state.failures[str(body.get("proxy", "*"))] = (
            int(body.get("status", 403)),
            time.monotonic() + float(body.get("seconds", 60)),
        )
        return {"ok": True}

    @app.post("/__admin/clear")
    def clear() -> dict[str, Any]:
        state.failures.clear()
        return {"ok": True}

    @app.get("/__admin/stats")
    def stats() -> dict[str, Any]:
        return {"requests": state.requests, "items": state.count(), "leaves": LEAVES}

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
