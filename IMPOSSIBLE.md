# IMPOSSIBLE

Ce que les agents ont tenté et raté. À retenter à chaque nouveau modèle, avec une meilleure demande et une meilleure vérification.

Une entrée par tentative :

## AAAA-MM-JJ — <tâche>

- Prompt : <la demande, telle quelle>
- Contexte : <modèle, effort, ce que l'agent avait sous la main>
- Check qui a échoué : <commande ou critère, et ce qu'il a donné>
- Retenté : <date, modèle, résultat>

## 2026-12-06 — Lire l'API de recherche leboncoin depuis le VPS

- Prompt : « étendre le scraper et son interface à leboncoin » (chantier `leboncoin`, étape 0 : sonde).
- Contexte : Opus 5.5 ; `curl_cffi` avec l'empreinte `chrome`, IPv4 du VPS (leboncoin n'a pas d'IPv6), sans proxy, clé publique `api_key` du site.
- Check qui a échoué : `uv run python scripts/probe_leboncoin.py /tmp/lbc-probe` → l'accueil répond 200, mais `POST https://api.leboncoin.fr/finder/search` répond 403 avec un challenge Datadome dès la première requête API (la 2e au total). Arrêt volontaire, pour ne pas exposer l'IP du scraper Vinted.
- Conséquence : le parseur leboncoin n'est validé que contre le faux leboncoin. Le critère 6 est tenu par son repli prévu (« non validé sur réel » + cette entrée) ; la validation sur réel reste à faire.
- Retenté : —
