"""Prototype : quel client HTTP passe la protection de Vinted ? (journal : docs/experiences.md)

Critère : taux de succès (HTTP 200 + JSON avec `items`) sur N requêtes espacées de 2 s,
même IP, même parcours (accueil -> cookie -> /svc-catalogue/items). Coût : temps CPU et RSS.
"""

from __future__ import annotations

import asyncio
import json
import resource
import sys
import time

API = "https://api.vinted.fr/svc-catalogue/items"
WEB = "https://www.vinted.fr/"
H = {
    "Platform": "web",
    "X-Next-App": "marketplace-web",
    "Locale": "fr-FR",
    "Origin": "https://www.vinted.fr",
    "Referer": "https://www.vinted.fr/catalog",
}
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
CATS = [1206, 1231, 1904, 5, 1037, 16, 79, 1242, 2050, 1782]


def ok(status: int, text: str) -> bool:
    if status != 200:
        return False
    try:
        return isinstance(json.loads(text).get("items"), list)
    except ValueError:
        return False


async def run_curl_cffi(n: int, imp: str) -> list[tuple[int, bool, float]]:
    from curl_cffi.requests import AsyncSession

    out = []
    async with AsyncSession(impersonate=imp) as s:
        await s.get(WEB)
        for i in range(n):
            t = time.perf_counter()
            r = await s.get(
                API,
                params={
                    "page": 1,
                    "per_page": 96,
                    "order": "newest_first",
                    "attribute_ids[catalog]": CATS[i % len(CATS)],
                },
                headers=H,
            )
            out.append((r.status_code, ok(r.status_code, r.text), time.perf_counter() - t))
            await asyncio.sleep(2)
    return out


async def run_httpx(n: int) -> list[tuple[int, bool, float]]:
    import httpx

    out = []
    async with httpx.AsyncClient(
        http2=False, headers={"User-Agent": UA}, follow_redirects=True
    ) as c:
        await c.get(WEB)
        for i in range(n):
            t = time.perf_counter()
            r = await c.get(
                API,
                params={
                    "page": 1,
                    "per_page": 96,
                    "order": "newest_first",
                    "attribute_ids[catalog]": CATS[i % len(CATS)],
                },
                headers=H,
            )
            out.append((r.status_code, ok(r.status_code, r.text), time.perf_counter() - t))
            await asyncio.sleep(2)
    return out


async def main() -> None:
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 15
    opt = sys.argv[1]
    t0 = time.process_time()
    res = await (run_httpx(n) if opt == "httpx" else run_curl_cffi(n, opt.split(":", 1)[1]))
    cpu = time.process_time() - t0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    succ = sum(1 for r in res if r[1])
    lat = sorted(r[2] for r in res)
    print(
        json.dumps(
            {
                "option": opt,
                "n": n,
                "succes": succ,
                "taux": round(succ / n, 2),
                "statuts": sorted({r[0] for r in res}),
                "latence_med_s": round(lat[len(lat) // 2], 3),
                "cpu_s": round(cpu, 2),
                "rss_mo": round(rss, 1),
            }
        )
    )


asyncio.run(main())
