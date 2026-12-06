"""Faux serveur Vinted pour les tests et l'e2e (aucun appel réseau vers vinted.fr).

Reproduit les formats observés (docs/vinted-api.md) :
- `GET /` pose le cookie `access_token_web` ;
- `GET /catalog` renvoie une page avec l'arbre des catégories dans les données Next.js ;
- `GET /svc-catalogue/items` : pagination plafonnée à 960 résultats, page > 10 -> 400,
  filtres `attribute_ids[catalog]`, `price_from`, `price_to` (bornes incluses, en euros).
  Comme le vrai, `catalog_ids` est ignoré.

Des annonces apparaissent en continu (`FAKE_RATE` par seconde). Les pannes se pilotent par
`POST /__admin/fail` (par proxy, identifié par l'en-tête `X-Fake-Proxy` du faux proxy).
"""

from __future__ import annotations

import json
import os
import random
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

BRANDS = [
    "Nike",
    "Adidas",
    "Zara",
    "H&M",
    "Levi's",
    "Carhartt",
    "Ralph Lauren",
    "Lacoste",
    "Uniqlo",
    "Mango",
]
CONDITIONS = [
    "Neuf avec étiquette",
    "Neuf sans étiquette",
    "Très bon état",
    "Bon état",
    "Satisfaisant",
]
SIZES = ["XS", "S", "M", "L", "XL", "38", "40", "42"]
ID_BASE = 10_000_000
CAP = 960

TREE: list[dict[str, Any]] = [
    {
        "id": 1904,
        "title": "Femmes",
        "url": "/catalog/1904-women",
        "catalogs": [
            {
                "id": 4,
                "title": "Vêtements",
                "url": "/catalog/4",
                "catalogs": [
                    {
                        "id": 1037 + i,
                        "title": f"Vêtement F{i}",
                        "url": f"/catalog/{1037 + i}",
                        "catalogs": [],
                    }
                    for i in range(6)
                ],
            },
            {
                "id": 16,
                "title": "Chaussures",
                "url": "/catalog/16",
                "catalogs": [
                    {
                        "id": 2000 + i,
                        "title": f"Chaussure F{i}",
                        "url": f"/catalog/{2000 + i}",
                        "catalogs": [],
                    }
                    for i in range(4)
                ],
            },
        ],
    },
    {
        "id": 5,
        "title": "Hommes",
        "url": "/catalog/5-men",
        "catalogs": [
            {"id": 3000 + i, "title": f"Homme {i}", "url": f"/catalog/{3000 + i}", "catalogs": []}
            for i in range(6)
        ],
    },
]


def _leaves(nodes: list[dict[str, Any]]) -> list[int]:
    out: list[int] = []
    for n in nodes:
        if n["catalogs"]:
            out += _leaves(n["catalogs"])
        else:
            out.append(n["id"])
    return out


LEAVES = _leaves(TREE)


@dataclass
class Fake:
    initial: int = int(os.environ.get("FAKE_INITIAL", "6000"))
    rate: float = float(os.environ.get("FAKE_RATE", "3"))
    started: float = field(default_factory=time.monotonic)
    # proxy -> (status, jusqu'à quand)
    failures: dict[str, tuple[int, float]] = field(default_factory=dict)
    requests: dict[str, int] = field(default_factory=dict)
    cache: list[dict[str, Any]] = field(default_factory=list)
    # Paramètres de chaque recherche reçue, dans l'ordre (test différentiel).
    queries: list[str] = field(default_factory=list)

    def count(self) -> int:
        return self.initial + int(self.rate * (time.monotonic() - self.started))

    def items(self) -> list[dict[str, Any]]:
        n = self.count()
        while len(self.cache) < n:
            self.cache.append(make_item(len(self.cache)))
        return self.cache[:n]


def make_item(i: int) -> dict[str, Any]:
    rng = random.Random(i)
    catalog = LEAVES[rng.randrange(len(LEAVES))]
    brand = rng.choice(BRANDS)
    condition = rng.choice(CONDITIONS)
    base = 5 + (catalog % 7) * 6 + BRANDS.index(brand) * 2
    price = max(1.0, rng.lognormvariate(0, 0.25) * base)
    if rng.random() < 0.03:  # quelques bonnes affaires
        price = max(1.0, base * 0.3)
    price_d = Decimal(str(round(price, 1)))
    fee = (price_d * Decimal("0.05") + Decimal("0.70")).quantize(Decimal("0.01"))
    has_size = rng.random() < 0.7
    size = rng.choice(SIZES)
    second = f"{size} · {condition}" if has_size else condition
    label = f"Article {i}, marque: {brand}, état: {condition}"
    label += f", taille: {size}" if has_size else ""
    label += f", {price_d:.2f} €, {price_d + fee:.2f} €"
    item_id = ID_BASE + i
    return {
        "_catalog": catalog,
        "_price": float(price_d),
        "id": item_id,
        "title": f"Article {i}",
        "url": f"/items/{item_id}-article-{i}",
        "price": {"amount": f"{price_d:.2f}", "currency_code": "EUR"},
        "service_fee": {"amount": f"{fee:.2f}", "currency_code": "EUR"},
        "total_item_price": {"amount": f"{price_d + fee:.2f}", "currency_code": "EUR"},
        "favourite_count": rng.randrange(20),
        "view_count": 0,
        "promoted": False,
        "is_favourite": False,
        "content_source": "catalog",
        "user": {"id": 1000 + rng.randrange(500), "login": "fake", "business": False},
        "photo": {"url": f"https://images.example/{item_id}.webp", "thumbnails": []},
        "item_box": {"first_line": brand, "second_line": second, "accessibility_label": label},
    }


def create_app(fake: Fake | None = None) -> FastAPI:
    app = FastAPI(title="fake-vinted")
    state = fake or Fake()
    app.state.fake = state

    def check_failure(request: Request) -> Response | None:
        proxy = request.headers.get("x-fake-proxy", "direct")
        state.requests[proxy] = state.requests.get(proxy, 0) + 1
        fail = state.failures.get(proxy) or state.failures.get("*")
        if fail and fail[1] > time.monotonic():
            return JSONResponse({"code": "BLOCKED"}, status_code=fail[0])
        return None

    @app.get("/")
    def home(request: Request) -> Response:
        if (blocked := check_failure(request)) is not None:
            return blocked
        resp = HTMLResponse("<html><body>fake vinted</body></html>")
        resp.set_cookie("access_token_web", f"fake-{int(time.time())}", httponly=True)
        return resp

    @app.get("/catalog")
    def catalog(request: Request) -> Response:
        if (blocked := check_failure(request)) is not None:
            return blocked
        payload = '0:{"x":1}\n5:' + json.dumps(["$", "div", None, {"catalogTree": TREE}])
        script = f"self.__next_f.push([1,{json.dumps(payload)}])"
        html = f"<html><body><script>{script}</script></body></html>"
        return HTMLResponse(html)

    @app.get("/svc-catalogue/items")
    def items(request: Request) -> Response:
        if (blocked := check_failure(request)) is not None:
            return blocked
        if not request.cookies.get("access_token_web"):
            return JSONResponse({"code": "UNAUTHORIZED"}, status_code=401)
        q = request.query_params
        if len(state.queries) < 100_000:  # borné : le faux Vinted tourne en continu en e2e
            state.queries.append(json.dumps(sorted(q.multi_items())))
        try:
            page = int(q.get("page", "1"))
            per_page = min(int(q.get("per_page", "96")), 96)
            cats = {int(c) for c in q.get("attribute_ids[catalog]", "").split(",") if c}
            pmin = float(q["price_from"]) if q.get("price_from") else None
            pmax = float(q["price_to"]) if q.get("price_to") else None
        except ValueError:
            return JSONResponse({"code": "INVALID_REQUEST"}, status_code=400)
        if page < 1 or page > CAP // per_page:
            return JSONResponse({"code": "INVALID_REQUEST"}, status_code=400)
        sel = [
            it
            for it in reversed(state.items())  # newest_first
            if (not cats or it["_catalog"] in cats)
            and (pmin is None or it["_price"] >= pmin)
            and (pmax is None or it["_price"] <= pmax)
        ]
        total = min(len(sel), CAP)
        chunk = (
            sel[(page - 1) * per_page : page * per_page] if (page - 1) * per_page < total else []
        )
        out = [{k: v for k, v in it.items() if not k.startswith("_")} for it in chunk]
        return JSONResponse(
            {
                "items": out,
                "pagination": {
                    "current_page": page,
                    "per_page": per_page,
                    "total_entries": total,
                    "total_pages": -(-total // per_page),
                    "time": int(time.time()),
                },
                "search_tracking_params": {},
            }
        )

    @app.post("/__admin/fail")
    async def fail(request: Request) -> dict[str, Any]:
        body = await request.json()
        state.failures[str(body.get("proxy", "*"))] = (
            int(body.get("status", 429)),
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
