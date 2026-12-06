"""Sonde leboncoin (chantier leboncoin, étape 0). Journal : docs/experiences.md.

Questions : le VPS passe-t-il Datadome de leboncoin ? Quelle forme ont les réponses
de `POST api.leboncoin.fr/finder/search` (champs, pagination, plafond) ?

Garde-fous du contrat : au plus MAX_REQ requêtes, au moins GAP_S secondes entre deux,
arrêt à la première réponse qui n'est pas un 200 (refus ou challenge Datadome).
Les réponses brutes vont dans le dossier passé en argument (hors dépôt) ; elles sont
anonymisées ensuite par scripts/anonymize_leboncoin.py avant d'entrer dans tests/.

Usage : uv run python scripts/probe_leboncoin.py /tmp/lbc-probe
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from curl_cffi import requests

WEB = "https://www.leboncoin.fr/"
API = "https://api.leboncoin.fr/finder/search"
# Clé publique embarquée dans le site web (pas un secret : servie à tout visiteur).
API_KEY = "ba0c2dad52b3ec"
MAX_REQ = 12
GAP_S = 6.0

# (nom du fichier, corps de la recherche). Vêtements = 22, Informatique = 15.
SEARCHES: list[tuple[str, str, int, tuple[int, int] | None]] = [
    ("search_vetements_p0", "22", 0, None),
    ("search_vetements_p1", "22", 35, None),
    ("search_informatique_prix", "15", 0, (20, 60)),
    ("search_vetements_offset_haut", "22", 3465, None),
]


def body(category: str, offset: int, price: tuple[int, int] | None = None) -> dict[str, object]:
    filters: dict[str, object] = {
        "category": {"id": category},
        "enums": {"ad_type": ["offer"]},
    }
    if price:
        filters["ranges"] = {"price": {"min": price[0], "max": price[1]}}
    return {
        "filters": filters,
        "limit": 35,
        "limit_alu": 0,
        "offset": offset,
        "sort_by": "time",
        "sort_order": "desc",
    }


def main(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    log: list[dict[str, object]] = []
    n = 0

    def record(name: str, r: requests.Response) -> bool:
        nonlocal n
        n += 1
        dd = "datadome" in r.text[:4000].lower() or "captcha-delivery" in r.text[:4000]
        entry = {
            "name": name,
            "status": r.status_code,
            "bytes": len(r.content),
            "datadome_challenge": dd,
            "content_type": r.headers.get("content-type", ""),
        }
        log.append(entry)
        print(json.dumps(entry), flush=True)
        (out / f"{name}.raw").write_bytes(r.content)
        return r.status_code == 200 and not dd

    with requests.Session(impersonate="chrome") as s:
        ok = record("home", s.get(WEB, timeout=30))
        for name, category, offset, price in SEARCHES:
            if not ok or n >= MAX_REQ:
                break
            time.sleep(GAP_S)
            r = s.post(
                API,
                json=body(category, offset, price),
                headers={
                    "api_key": API_KEY,
                    "Origin": "https://www.leboncoin.fr",
                    "Referer": "https://www.leboncoin.fr/",
                    "Accept": "application/json",
                },
                timeout=30,
            )
            ok = record(name, r)
            # Un 400 sur l'offset haut renseigne le plafond de pagination : on le garde
            # mais on s'arrête quand même (règle : premier non-200 = arrêt).
    (out / "log.json").write_text(json.dumps(log, indent=2))
    print(f"{n} requêtes", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
