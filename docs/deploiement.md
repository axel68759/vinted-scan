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
- **Reprendre** : relever le budget dans `.env`, puis `docker compose up -d scraper`. Pour remettre le compteur à zéro : `docker compose exec db psql -U vscan -d vscan -c "UPDATE proxy_traffic SET bytes = 0"`.

## Mise à jour

```sh
git pull && docker compose up -d --build
```

Le scraper applique les migrations SQL à son démarrage, sous un verrou consultatif (deux scrapers lancés en même temps ne les appliquent pas deux fois). L'API n'en applique pas ; sur une base neuve, ses pages de données répondent en erreur tant que le scraper n'a pas démarré.

## Sauvegarde

```sh
docker compose exec -T db pg_dump -U vscan -Fc vscan > vscan-$(date +%F).dump
```
