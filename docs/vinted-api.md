# API Vinted observée (2026-12-05)

Ce que le scraper utilise, relevé à la main depuis la machine de dev (sans proxy, quelques requêtes). Vinted change ces routes sans prévenir : en cas de 404, refaire cette enquête (le client JS de `www.vinted.fr` contient les chemins).

## Session

- `GET https://www.vinted.fr/` avec une empreinte TLS de navigateur (`curl_cffi`, `impersonate="chrome"`) pose le cookie `access_token_web` (domaine `.vinted.fr`).
- Un `curl` simple obtient une page de challenge (Datadome) sur l'API : l'empreinte TLS compte.

## Annonces : `GET https://api.vinted.fr/svc-catalogue/items`

- L'ancienne route `/api/v2/catalog/items` renvoie **404**. La base `https://api.vinted.fr` vient du bundle JS (`api` + domaine ; `api.edge` pour certains services).
- En-têtes envoyés par le site : `Platform: web`, `X-Next-App: marketplace-web`, `Locale: fr-FR`, plus `Origin` et `Referer` de `www.vinted.fr`.
- Paramètres : `page`, `per_page` (96 max), `order=newest_first`, `price_from`, `price_to` (en euros, **bornes incluses**, décimales acceptées).
- **Catégorie : `attribute_ids[catalog]=<id>`** (plusieurs ids séparés par des virgules). Le client JS envoie un objet `attribute_ids: {catalog: "…"}` qu'axios sérialise ainsi ; la marque passe de la même façon (`attribute_ids[brand]`). **`catalog_ids` est accepté mais ignoré** : la réponse est alors celle du flux global, sans erreur. Piège vu le 2026-12-05.
- **Plafond : 960 résultats par recherche.** `total_entries` vaut au plus 960 et `page=11` renvoie **400**. Même une catégorie fine à un prix exact (`attribute_ids[catalog]=1773&price_from=10&price_to=10`, capes et ponchos à 10 €) atteint le plafond : impossible de connaître le vrai total, et le découpage par tranches de prix ne rattrape qu'un échantillon de l'historique. Seules quelques tranches hautes passent sous le plafond (1773 au-dessus de 1 000 € : 320).
- Une page de 96 contient souvent un peu moins d'annonces (75 à 96) : certaines sont filtrées côté serveur.
- Le flux global (`newest_first` sans catégorie) semble mis en cache : aucune annonce nouvelle en 15 s, et la même tête de liste plusieurs minutes de suite. **Les nouveautés par catégorie sont la source principale.**
- Le flux de vinted.fr mélange des annonces d'autres pays (titres en allemand ou en italien).

### Champs d'une annonce

`id`, `title`, `url` (relative), `price {amount, currency_code}`, `service_fee`, `total_item_price`, `favourite_count`, `view_count`, `promoted`, `user {id, login, business}`, `photo {url, thumbnails[]}`, `item_box {first_line, second_line, accessibility_label}`.

- **Plus de `brand_title`, `size_title`, `status`, `catalog_id`.** Marque, taille et état se lisent dans `item_box` :
  - `accessibility_label` : « Titre, marque: X, état: Y, taille: Z, 13.00 €, 14.35 € » (chaque partie est facultative) ;
  - `first_line` = la marque si `marque:` figure dans le libellé, sinon le titre ;
  - `second_line` = « taille · état » ou « état ».
- La catégorie n'est connue que si on a filtré par `attribute_ids[catalog]` : une annonce vue seulement dans le flux global reste sans catégorie jusqu'à ce qu'un balayage de catégorie la croise.
- Pas de date de publication : on retient `first_seen_at`.
- Données personnelles : on garde `user.id` et `user.business`, jamais `login` ni la photo de profil (contrat).

## Catégories

- Pas de route JSON trouvée (`/catalogs`, `/svc-catalogue/catalogs`, `/api/v2/catalogs`… renvoient 404).
- L'arbre est dans la page `GET https://www.vinted.fr/catalog`, dans les données Next.js (`self.__next_f.push([1,"…"])`), sous la clé `"catalogTree"` : nœuds `{id, title, url, catalogs: [...]}`.
- Le 2026-12-05 : 9 racines, 2 952 catégories, **2 530 feuilles**. Titres en anglais sans locale française (sans importance pour les stats, on garde l'id).
