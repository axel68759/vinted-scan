# Déploiement sur le VPS

Le déploiement réel se fait **avec Axel** (contrat : action irréversible). Ce document décrit la marche.

## Pré-requis

- Docker et le plugin compose (v2.24 ou plus, pour `env_file.required`).
- Tailscale installé sur le VPS et sur le poste d'Axel (`tailscale up`).

## Configuration

```sh
cp .env.example .env
# éditer .env :
#   POSTGRES_PASSWORD=<mot de passe long>    (openssl rand -hex 24)
#   VSCAN_PROXY_URLS=http://user:pass@hote:port,...   (ou VSCAN_PROXY_FILE)
#   VSCAN_BIND=<IP Tailscale du VPS>          (tailscale ip -4), ou 127.0.0.1
chmod 600 .env
```

`.env` n'est jamais commité. Les URLs de proxy sont masquées dans tous les logs.

## Démarrage

```sh
docker compose up -d --build
docker compose ps                 # db, scraper, api : healthy en moins de 60 s
curl -fsS http://<VSCAN_BIND>:8000/healthz
```

Les trois services ont `restart: unless-stopped` ; scraper et api ont aussi tini en PID 1. Un plantage est donc relancé, et le scraper reprend ses curseurs (vérifié par `make e2e`, test 6). Un `docker compose stop` reste un arrêt voulu.

## Accès au dashboard

- **Tailscale** (recommandé) : avec `VSCAN_BIND` réglé sur l'IP Tailscale, ouvrir `http://<ip-tailscale>:8000` depuis un appareil du tailnet.
  Au démarrage du VPS, Docker doit trouver l'IP Tailscale déjà présente, sinon la publication du port échoue et l'API ne démarre pas. Pour garantir l'ordre : `systemctl edit docker`, puis ajouter `[Unit]`, `After=tailscaled.service` et `Wants=tailscaled.service`. Autre solution : garder `VSCAN_BIND=127.0.0.1` et lancer `tailscale serve --bg 8000`. Le dashboard est alors servi en HTTPS sur `https://<machine>.<tailnet>.ts.net/` (port 443, HTTPS à activer dans la console du tailnet), et non sur `http://<ip-tailscale>:8000`.
- **Tunnel SSH** : avec `VSCAN_BIND=127.0.0.1`, lancer `ssh -N -L 8000:127.0.0.1:8000 <vps>`, puis ouvrir `http://localhost:8000`.

Le dashboard n'a pas d'authentification : il ne doit jamais être lié à `0.0.0.0` ni à l'IP publique.

## Suivre le scraper

- Dans le dashboard : page Live (flux SSE, filtres par niveau et par composant).
- En ligne de commande : `docker compose logs -f --no-log-prefix scraper | jq -c '{ts: .timestamp, event, component, proxy}'`.

## Budget de trafic des proxies

`VSCAN_PROXY_BUDGET_BYTES` (dans `.env`, en octets ; 0 = sans limite) coupe le scraping quand le trafic estimé par les proxies atteint ce total. Par exemple `1000000000` pour 1 Go.

- **Estimation** : octets de chaque requête et réponse vus par curl (corps compressés, en-têtes), multipliés par `VSCAN_PROXY_TRAFFIC_OVERHEAD` (1,15 par défaut) pour le CONNECT et l'enveloppe TLS. Compare avec le compteur du fournisseur après le premier run, puis ajuste le facteur.
- **À la coupure** : l'événement `budget.exhausted` apparaît dans les logs (page Live). Les requêtes déjà en vol se terminent, puis plus rien ne part. Le processus reste en vie, et le dashboard reste consultable.
- **Le compteur est en base** (`proxy_traffic`) : un redémarrage ne le remet pas à zéro. Des paliers `proxy.traffic` (10 %, 20 %…) sont journalisés.
- **Reprendre** : relever le budget dans `.env`, puis `docker compose up -d scraper`. Pour remettre le compteur à zéro : `docker compose exec db psql -U vscan -d vscan -c "UPDATE proxy_traffic SET bytes = 0 WHERE platform = 'vinted'"` (un compteur par plateforme).

## Régulateur de débit

Désactivé par défaut. Pour l'activer, dans `.env` :

```sh
VSCAN_BOOST_MIN_INTERVAL_S=0.25   # au plus 4 requêtes/s par proxy (limite dure)
VSCAN_WORKERS_PER_PROXY=3          # sinon un seul worker plafonne vers 3 à 5 req/s
```

puis `docker compose up -d scraper`.

- **Accélération** : toutes les 30 s (`VSCAN_BOOST_TICK_S`), s'il y a du retard, le plancher de l'intervalle par proxy baisse de 10 % (`VSCAN_BOOST_STEP`), sans descendre sous la limite dure. Sans retard, il remonte vers `VSCAN_PROXY_INTERVAL_MIN_S` (1 s). Une catégorie est en retard quand son passage prévu a plus de 120 s de retard (`VSCAN_BOOST_OVERDUE_GRACE_S`). Le débit réel reste limité par ce que le planificateur a à faire, et chaque 429 fait toujours ralentir le proxy.
- **Escalade sur blocage**. Un proxy est bloqué quand il est entré 3 fois de suite en cooldown sur refus 429/403 sans aucune réponse OK entre-temps (`VSCAN_BLOCK_THRESHOLD`), quel que soit le temps écoulé. Il y a blocage quand au moins la moitié des proxies sont bloqués. Une rafale de refus sur des requêtes déjà en vol ne compte qu'une fois, et un seul proxy en difficulté parmi des proxies sains ne fait pas escalader. Avec le seul VPS en direct et les réglages par défaut, le niveau 1 arrive après environ 90 s de refus continus (cooldowns de 30 puis 60 s), et l'arrêt après environ 15 min de plus (cooldowns de 120, 240 et 480 s). Les niveaux :
  - niveau 0 : le rattrapage des anciennes annonces compte comme du retard, et fait donc accélérer ;
  - niveau 1, après un premier blocage : il ne compte plus, et seules les nouveautés font accélérer ;
  - niveau 2, après un second blocage : **le scraper s'arrête** (événement `rate.halted`, état `halted_blocked` dans le statut). Le processus reste en vie, et le dashboard reste consultable.
  
  Chaque escalade remet le rythme à 1 s. Les refus des 60 s qui suivent (requêtes déjà en vol) ne comptent pas. Les changements de niveau apparaissent dans les logs (`rate.level`).
- **Limites** :
  - le niveau n'est réévalué qu'à chaque tick, donc l'arrêt peut arriver jusqu'à 30 s après le second blocage ;
  - un bannissement qui se traduit par des erreurs réseau, et non par des 429/403, ne compte pas comme blocage ;
  - mettre `VSCAN_BOOST_MIN_INTERVAL_S=0` désactive le régulateur, donc aussi l'arrêt, sans remettre le niveau à zéro.
- **Le niveau est gardé en base** (`rate_control`) : un redémarrage ne le remet pas à zéro. Pour repartir de zéro :
  ```sh
  docker compose exec db psql -U vscan -d vscan -c "UPDATE rate_control SET level = 0 WHERE platform = 'vinted'"
  docker compose restart scraper
  ```

## Mise à jour

```sh
git pull && docker compose up -d --build
```

Le scraper applique les migrations SQL à son démarrage, sous un verrou consultatif (deux scrapers lancés en même temps ne les appliquent pas deux fois). L'API n'en applique pas ; sur une base neuve, ses pages de données répondent en erreur tant que le scraper n'a pas démarré.

### Migration 006 (chantier leboncoin)

Elle ajoute la colonne `platform` aux clés primaires et reconstruit celles de `items` et `item_price_history`. Mesure : 5 s pour 1 M d'annonces synthétiques (`scripts/mesure_migration_006.py`). Sur la production (1,3 M d'annonces, 679 Mo au 2026-12-06), il faut prévoir **environ 7 à 15 s de verrou exclusif** au premier démarrage du nouveau scraper ; l'API attend pendant ce temps. Faire une sauvegarde avant (voir plus bas).

## Leboncoin (désactivé par défaut)

Un second processus scraper, `scraper-lbc`, scrape leboncoin (catégories mode et objets) dans la même base. Ses curseurs, proxies, budget, régulateur et heartbeat sont séparés de ceux de Vinted : un blocage leboncoin n'arrête pas Vinted, et inversement.

```sh
# .env :
#   VSCAN_LBC_PROXY_URLS=http://user:pass@hote:port,...   (proxies résidentiels : Datadome
#                                                          refuse l'IP du VPS, voir docs/leboncoin-api.md)
#   VSCAN_LBC_PROXY_BUDGET_BYTES=1000000000               (optionnel)
#   VSCAN_LBC_PROXY_FILE, VSCAN_LBC_CATALOG_IDS, VSCAN_LBC_WORKERS_PER_PROXY,
#   VSCAN_LBC_BOOST_MIN_INTERVAL_S                        (optionnels, mêmes rôles que sans LBC_)
# Les autres réglages VSCAN_* du .env (intervalles, cooldowns, seuils) valent pour les deux.
docker compose --profile leboncoin up -d scraper-lbc
docker compose logs -f scraper-lbc
```

- **État** : le dashboard a un sélecteur Tous / Vinted / Leboncoin ; `curl -s 127.0.0.1:8000/api/platforms` donne le heartbeat de chaque scraper.
- **Arrêt sur blocage** : comme pour Vinted, mais sur sa propre ligne : `UPDATE rate_control SET level = 0 WHERE platform = 'leboncoin'`, puis `docker compose --profile leboncoin restart scraper-lbc`.
- **⚠️ Non validé sur le réel** : la forme de l'API leboncoin vient de sources publiques ; la sonde depuis le VPS a été bloquée par Datadome (2026-12-06). Au premier lancement réel, surveiller `request.failed` avec `outcome=parse_error` dans les logs.
- **Ne pas lancer sans proxies** depuis l'IPv4 du VPS : Datadome partage la réputation des IP entre ses clients, un blocage leboncoin peut gêner le scraper Vinted.

## Sauvegarde

```sh
docker compose exec -T db pg_dump -U vscan -Fc vscan > vscan-$(date +%F).dump
```
