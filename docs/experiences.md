# Journal d'expériences

Une entrée par prototypage (skill `prototyper`). Les critères sont écrits **avant** de construire.

## AAAA-MM-JJ — <question à trancher>

- Options : <liste>
- Critères : <script de mesure ou tests, seuils, ce qui départage>
- Plafond de temps : <durée>
- Résultats : <chiffres par option>
- Retenue : <option> ; écartées : <options et pourquoi>
- Coût : <options en parallèle, durée, jauge 5 h et hebdomadaire avant et après>

## 2026-12-05 — Client HTTP du scraper

- Options : `httpx` (UA Chrome), `curl_cffi` avec empreinte `chrome`, `firefox`, `safari`. Playwright écarté d'office : un navigateur par proxy ne tient pas sur le VPS (2 cœurs, 3 Go).
- Critères (écrits avant) : taux de succès (HTTP 200 et JSON avec `items`) sur 15 requêtes `/svc-catalogue/items` espacées de 2 s, catégories variées, même IP (VPS, sans proxy) ; à égalité, CPU et mémoire. Script : `scripts/proto_client.py`.
- Plafond de temps : 15 min.
- Résultats :

  | Option | Succès | Latence médiane | CPU | RSS |
  |---|---|---|---|---|
  | httpx | 15/15 | 0,124 s | 0,49 s | 60 Mo |
  | curl_cffi chrome | 15/15 | 0,120 s | 0,40 s | 42 Mo |
  | curl_cffi firefox | 15/15 | 0,118 s | 0,31 s | 41 Mo |
  | curl_cffi safari | 15/15 | 0,113 s | 0,30 s | 40 Mo |

- Retenue : `curl_cffi`, avec une empreinte configurable (`VSCAN_IMPERSONATE`, `chrome` par défaut). À ce débit, tous les clients passent ; `curl_cffi` coûte moins de CPU et de mémoire, et son empreinte TLS de navigateur protège contre Datadome, qui juge cette empreinte quand le débit monte. Écartée : `httpx`, pour son empreinte TLS de Python, facile à repérer.
- Non mesuré : comportement sous forte charge. Pas de test de rafale, pour ne pas faire bloquer l'IP du VPS. À mesurer lors du run réel avec les proxies d'Axel (contrat, critère 9).
- Coût : 4 options en série, ~3 min, une seule session.
