# API du dashboard (contrat)

Toutes les routes sont sous `/api`, en JSON. Montants en **centimes** (entiers), dates en ISO 8601 UTC. Le dashboard est servi par la même API (pas de CORS).

## Plateformes

Les données viennent de plusieurs plateformes : `vinted` et `leboncoin` (dans cet ordre fixe partout où l'API les liste).

- **Filtre** : chaque route accepte `?platform=vinted|leboncoin`. Absent = toutes les plateformes ; les compteurs et les volumes sont alors additionnés. Une valeur inconnue répond 422.
- **Catégories** : un `catalog_id` n'est unique que dans sa plateforme. Avec `platform`, il est cherché dans cette plateforme. Sans `platform`, l'API prend la plateforme qui a cette catégorie ; si l'id existe dans plusieurs plateformes, elle répond **422** (« catalog_id ambigu entre plateformes : préciser platform ») ; un id inconnu ne rend aucun résultat. Le dashboard envoie toujours `platform` avec `catalog_id`, et désactive le filtre catégorie en vue Tous.
- **Prix** : aucun groupe de prix (médianes du marché, bonnes affaires) ne mélange deux plateformes ; en vue Tous, les classements de catégories ont une ligne par couple (plateforme, catégorie).
- **Lignes** : les annonces, affaires, catégories, lignes de couverture, proxies et événements portent un champ `platform`.
- **Flux SSE** (`/api/events/stream?platform=`) : filtré par le serveur, rattrapage compris ; chaque événement porte `platform`.

### `GET /api/platforms`

Plateformes connues, avec leur nombre d'annonces (exact sur une petite table, estimé par les statistiques de Postgres au-delà de 100 000 lignes) et l'état de leur scraper (`null` s'il n'a jamais battu) :

```json
[{"platform": "vinted", "items": 182340,
  "scraper": {"platform": "vinted", "state": "running", "healthy": true, "version": "0.1.0",
              "started_at": "…", "last_beat_at": "…", "status": {}}},
 {"platform": "leboncoin", "items": 0, "scraper": null}]
```

## État du scraper

### `GET /api/overview?platform=`

`scrapers` : un état par plateforme qui a déjà battu (un processus scraper par plateforme), dans l'ordre fixe des plateformes, filtré par `platform`. `scraper` : celui de la plateforme demandée ; sans filtre, le premier de `scrapers` (Vinted d'abord) ; s'il n'y en a aucun, un état `never_started` (champs à `null`). Les autres blocs additionnent les plateformes en vue Tous.

```json
{
  "scraper": {"platform": "vinted", "state": "running", "healthy": true, "version": "0.1.0",
              "started_at": "2026-12-05T16:00:00Z", "last_beat_at": "2026-12-05T16:10:00Z",
              "status": {}},
  "scrapers": [{"platform": "vinted", "state": "running", "healthy": true, "…": "…"},
               {"platform": "leboncoin", "state": "running", "healthy": true, "…": "…"}],
  "items": {"total": 182340, "last_hour": 5210, "last_24h": 98012, "with_catalog": 150000},
  "requests": {"per_min": 42.5, "last_hour": 2550, "error_rate_1h": 0.031,
               "outcomes_1h": {"ok": 2471, "http_429": 50, "http_403": 9, "http_other": 4, "net_errors": 16}},
  "proxies": {"total": 10, "healthy": 8},
  "coverage": {"leaves": 2530, "polled_24h": 2400, "overdue": 37},
  "backfill": {"pending": 12000, "done": 3000, "split": 800}
}
```

### `GET /api/metrics?window=24h&bucket=5&platform=`

`window` vaut `1h`, `24h` ou `7d` ; `bucket` est la taille d'un pas, en minutes. Rend un tableau de pas, du plus ancien au plus récent :

```json
[{"t": "2026-12-05T15:00:00Z", "requests": 210, "ok": 200, "http_429": 6, "http_403": 1,
  "http_other": 0, "net_errors": 3, "items_new": 450, "items_updated": 1200, "latency_ms_avg": 180}]
```

### `GET /api/events?limit=200&level=warning&component=client&before_id=123&platform=`

Les événements récents, du plus récent au plus ancien. `level` est le niveau minimum. `before_id` sert à paginer.

```json
[{"id": 123, "ts": "2026-12-05T16:10:00.123Z", "level": "info", "component": "client",
  "event": "request.ok", "platform": "vinted", "data": {"proxy": "p01-3fa2", "status": 200, "latency_ms": 120,
  "items": 96, "kind": "catalog_feed", "catalog_id": 1773, "page": 1}}]
```

Événements émis :
- `request.ok`, `request.blocked`, `request.failed` ;
- `proxy.cooldown` ;
- `session.new`, `session.expired` ;
- `catalogs.fetch`, `catalogs.refresh`, `catalogs.refresh_failed` ;
- `scheduler.ready`, `scheduler.cursors_added`, `scheduler.cursors_removed` ;
- `feed.done` (champs `kind`, `catalog_id`, `pages`, `new`, `updated`, `interval_s`, `failed`) ;
- `backfill.page`, `backfill.split`, `backfill.done`, `backfill.cycle` ;
- `engine.start`, `task.crash`, `background.failed`, `retention.purge` ;
- `stats.done` (PR API et stats) ;
- `scraper.start`, `scraper.stop`, `scraper.crash`.

### `GET /api/events/stream` (Server-Sent Events)

Chaque nouvel événement arrive en `event: log`, avec `id:` = son id et `data:` = le même objet que ci-dessus (avec `platform`). Avec `?platform=`, seuls les événements de cette plateforme passent (rattrapage compris) ; les ids des autres plateformes sont sautés, donc les `id:` reçus ne se suivent pas.

Un `event: ping` est envoyé à l'ouverture, puis après 15 s sans événement. Il porte lui aussi un `id:` : celui du dernier événement vu. En vue filtrée, cet id compte aussi les événements des autres plateformes, et un ping part au moins toutes les 15 s tant que l'autre plateforme écrit ; le client reprend après cet id.

Reprise :
- `?last_id=N` rejoue tout ce qui suit N (sans plafond), puis passe au direct ;
- l'en-tête `Last-Event-ID`, renvoyé automatiquement par `EventSource` à chaque reconnexion, est prioritaire sur `?last_id=` ;
- sans aucun des deux, le flux part de maintenant ;
- le serveur relit la base s'il voit un trou dans les ids, et à chaque ping : un NOTIFY perdu ne fait donc pas perdre de ligne.

Usage conseillé côté navigateur : charger l'historique (`GET /api/events`), puis ouvrir `EventSource('/api/events/stream?last_id=<plus grand id reçu>&platform=<vue>')`. Historique vide : ne pas passer `last_id` (sinon `last_id=0` rejoue toute la table).

### `GET /api/proxies?platform=`

Chaque plateforme a ses propres sorties ; triés par plateforme puis par proxy.

```json
[{"platform": "vinted", "proxy": "p01-3fa2", "healthy": true, "score": 0.97, "interval_s": 1.4, "cooldown_until": null,
  "consecutive_failures": 0, "last_status": "ok", "last_used_at": "…", "requests_total": 10234,
  "ok_total": 10001, "requests_1h": 820, "success_rate_1h": 0.98, "latency_ms_avg_1h": 150}]
```

### `GET /api/coverage?sort=overdue&limit=100&offset=0&platform=`

```json
{"summary": {"leaves": 2530, "polled_24h": 2400, "overdue": 37, "never": 12},
 "catalogs": [{"platform": "vinted", "catalog_id": 1773, "path": "Women > Clothing > Outerwear > Capes & ponchos",
               "last_run_at": "…", "next_run_at": "…", "interval_s": 600, "last_new": 14,
               "items": 5120, "backfill": {"pending": 3, "done": 13}}]}
```

## Données

### `GET /api/market?catalog_id=&days=30&platform=`

Sans `catalog_id` et sur la fenêtre par défaut, la réponse vient d'un instantané précalculé par plateforme (`platform` absent : instantané `all`, toutes plateformes) ; `computed_at` donne son heure.

```json
{"top_catalogs": [{"platform": "vinted", "catalog_id": 1773, "path": "…", "n": 5120, "median_cents": 1200}],
 "top_brands": [{"brand": "Nike", "n": 9000, "median_cents": 2500}],
 "conditions": [{"condition": "Très bon état", "n": 40000, "median_cents": 1500}],
 "price_histogram": [{"from_cents": 0, "to_cents": 500, "n": 30000}],
 "daily": [{"day": "2026-12-05", "new_items": 98012, "median_cents": 1400}],
 "computed_at": "…"}
```

### `GET /api/deals?catalog_id=&brand=&max_ratio=0.6&limit=50&platform=`

Annonces vues ces 7 derniers jours sous la médiane de leur groupe (plateforme × catégorie × marque × état, groupe d'au moins N annonces), triées par écart. Sont exclues les annonces sous un prix plancher (5 €), celles à moins de 10 € de la médiane, et celles dont le titre trahit une demande ou un emballage vide (mots entiers). Ces seuils sont réglables par `VSCAN_DEALS_*` et ont été mesurés le 2026-12-05 (`docs/experiences.md`).

```json
[{"platform": "vinted", "id": 11097245802, "title": "…", "price_cents": 1300, "median_cents": 4000, "ratio": 0.33,
  "group_n": 85, "brand": "Nike", "condition": "Très bon état", "size": "M", "catalog_id": 1773,
  "catalog_path": "…", "url": "https://www.vinted.fr/items/…", "photo_url": "https://…",
  "city": null, "first_seen_at": "…"}]
```

### `GET /api/items?q=&catalog_id=&brand=&min_price=&max_price=&sort=recent&limit=50&offset=0&platform=`

`sort` vaut `recent`, `price_asc`, `price_desc` ou `favourites` (départagé par id puis plateforme). `total` est plafonné à 10 001 (`total_capped` vrai au-delà de 10 000). `city` et `zipcode` ne sont remplis que pour leboncoin (`null` sinon) ; `favourite_count` et `total_price_cents` peuvent être `null`.

```json
{"total": 1234, "total_capped": false, "items": [{"platform": "leboncoin", "id": 1, "title": "…", "price_cents": 1300, "total_price_cents": 1435,
  "brand": "…", "size": "…", "condition": "…", "catalog_id": 1773, "catalog_path": "…",
  "url": "…", "photo_url": "…", "favourite_count": 3, "city": "Lyon", "zipcode": "69003",
  "first_seen_at": "…", "last_seen_at": "…"}]}
```

### `GET /api/catalogs?platform=`

L'arbre aplati, pour les filtres, trié par plateforme puis chemin : `[{"platform": "vinted", "id": 1773, "parent_id": 1037, "title": "…", "path": "…", "depth": 3, "is_leaf": true}]`.
