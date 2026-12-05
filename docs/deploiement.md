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

Les trois services ont `restart: unless-stopped` et tini en PID 1. Un plantage est donc relancé, et le scraper reprend ses curseurs (vérifié par `make e2e`, test 6). Un `docker compose stop` reste un arrêt voulu.

## Accès au dashboard

- **Tailscale** (recommandé) : avec `VSCAN_BIND` réglé sur l'IP Tailscale, ouvrir `http://<ip-tailscale>:8000` depuis un appareil du tailnet.
- **Tunnel SSH** : avec `VSCAN_BIND=127.0.0.1`, lancer `ssh -N -L 8000:127.0.0.1:8000 <vps>`, puis ouvrir `http://localhost:8000`.

Le dashboard n'a pas d'authentification : il ne doit jamais être lié à `0.0.0.0` ni à l'IP publique.

## Suivre le scraper

- Dans le dashboard : page Live (flux SSE, filtres par niveau et par composant).
- En ligne de commande : `docker compose logs -f scraper | jq -c '{ts: .timestamp, event, component, proxy}'`.

## Mise à jour

```sh
git pull && docker compose up -d --build
```

Les migrations SQL s'appliquent au démarrage (verrou consultatif : pas de course entre scraper et API).

## Sauvegarde

```sh
docker compose exec -T db pg_dump -U vscan -Fc vscan > vscan-$(date +%F).dump
```
