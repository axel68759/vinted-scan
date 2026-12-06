# API leboncoin : ce qu'on sait, et ce qui est vérifié

État au 2026-12-06. **Ce qui a été vu sur le réel** est marqué ✅. Le reste vient de la forme publique de l'API, que les outils open source décrivent de longue date. C'est **non vérifié** ⚠️ : la sonde a été bloquée (voir `docs/experiences.md`, 2026-12-06).

## Accès

- ✅ `GET https://www.leboncoin.fr/` avec `curl_cffi` (empreinte `chrome`) depuis l'IPv4 du VPS : 200, sans challenge.
- ✅ `POST https://api.leboncoin.fr/finder/search` avec la même session : **403**, avec un challenge Datadome (`{"url": "https://geo.captcha-delivery.com/captcha/?…"}`).
- ✅ Pas d'IPv6 (ni `www` ni `api`).
- ⚠️ L'API attend l'en-tête `api_key: ba0c2dad52b3ec` (une clé publique, servie dans le JS du site) et un cookie `datadome` valide.

## Recherche ⚠️

`POST /finder/search`, corps JSON :

```json
{
  "filters": {
    "category": {"id": "22"},
    "enums": {"ad_type": ["offer"]},
    "ranges": {"price": {"min": 10, "max": 50}}
  },
  "limit": 35, "limit_alu": 0, "offset": 0,
  "sort_by": "time", "sort_order": "desc"
}
```

Réponse : `{"total": int, "max_pages": int, "ads": [Ad, ...]}`. Le nombre de pages est plafonné (`max_pages`, environ 100 pages de 35). On peut donc découper par tranches de prix, comme pour Vinted.

`Ad` (seuls les champs utiles sont listés) :

| Champ | Type | Usage |
|---|---|---|
| `list_id` | int | id de l'annonce |
| `first_publication_date` | `"YYYY-MM-DD HH:MM:SS"` (heure de Paris) | date de publication |
| `subject` | str | titre |
| `url` | str | lien vers l'annonce |
| `category_id` | str | catégorie (feuille) |
| `price` | `[int]` (euros) | prix ; `price_cents` quand il est présent |
| `images.thumb_url` / `images.urls[0]` | str | photo |
| `attributes` | `[{key, value, value_label}]` | marque, état… selon la catégorie |
| `location.city`, `location.zipcode` | str | **gardés** (décision d'Axel) |
| `location.lat`, `lng` | float | **jetés** |
| `owner.user_id` | str (uuid) | id du vendeur (gardé) |
| `owner.type` | `"private"` / `"pro"` | type de vendeur (gardé) |
| `owner.name` | str | **jeté** |

Attributs utiles pour le modèle commun : marque (`brand`, `clothing_brand_a`…) et état (`condition`, `item_condition`). Les clés varient selon la catégorie : le parseur cherche plusieurs clés connues et garde `value_label`.

## Catégories retenues (mode + objets)

- ✅ Les slugs existent dans l'accueil (`/c/<slug>`).
- ⚠️ Les ids numériques n'ont pas été vérifiés.

| Groupe | Catégories (id) |
|---|---|
| Mode | Vêtements (22), Chaussures (53), Accessoires & Bagagerie (47), Montres & Bijoux (42) |
| Famille | Équipement bébé (23), Vêtements bébé (54) |
| Électronique | Ordinateurs (15), Accessoires informatique (82), Téléphones & objets connectés (17), Photo, audio & vidéo (16), Consoles (43), Jeux vidéo (83) |
| Maison | Ameublement (19), Électroménager (20), Décoration (39), Arts de la table (45), Linge de maison (40), Bricolage (66), Jardin & plantes (52) |
| Loisirs | Livres (27), CD & musique (26), DVD & films (25), Jeux & jouets (41), Sport & plein air (29), Vélos (55), Instruments de musique (30), Collection (id à trouver), Antiquités (69) |

Exclus (décision d'Axel) : immobilier, véhicules, emploi, services, locations.

## Pistes pour passer Datadome (à mesurer, pas encore tentées)

1. Pages SSR `/recherche?category=22&page=N` : elles renvoient peut-être les annonces dans `__NEXT_DATA__` (l'accueil SSR passe sans challenge).
2. Proxies maison résidentiels.
3. Navigateur sans tête qui résout le challenge, puis réutilisation du cookie `datadome` dans `curl_cffi`.
