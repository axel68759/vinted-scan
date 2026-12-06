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

## 2026-12-05 — Dashboard : direction visuelle

- Options : trois thèmes (variables CSS) sur les mêmes composants, commutables par `?theme=a|b|c` et par le sélecteur en bas de la sidebar.
  - **A « Verre »** : au plus près des inspirations d'Axel (fond gris-bleu clair, cartes blanches translucides, flou d'arrière-plan, fines hachures, sidebar d'icônes flottante avec pilule sombre, gros titres).
  - **B « Console »** : clair et compact, « console d'opérations » (bordures fines au lieu des ombres, rayons courts, typo plus petite, plus de lignes par écran, libellés texte dans la sidebar).
  - **C « Nuit »** : version sombre ; palette des graphiques re-étagée pour le fond sombre (pas une simple inversion).
- Critères (écrits avant de construire) :
  1. **Lisibilité des KPI à 1 m** : hauteur rendue des chiffres des tuiles KPI à 1440×900, mesurée dans le navigateur (`getBoundingClientRect` et `font-size` calculé). Seuil : corps ≥ 24 px (environ 3 fois la taille minimale lisible à 1 m sur un écran 24" 1080p).
  2. **Contraste** : palette catégorielle des graphiques passée au validateur du skill `dataviz` (`validate_palette.js`, mode clair et sombre, contre la surface réelle des cartes) : aucune ligne FAIL. Textes principal et secondaire ≥ 4,5:1 (WCAG AA) contre la surface des cartes et contre le fond, calculés avec la fonction `contrast()` du même script.
  3. **Densité** : page Annonces à 1440×900, nombre de lignes du tableau visibles sans défiler ; Vue d'ensemble, hauteur du document rapportée à 900 px (moins = plus dense). Plus de données par écran = mieux, à lisibilité égale.
  4. **Fluidité du Live avec 1 000 lignes** : flux factice accéléré (`?mock=1&mockrate=20`, un événement toutes les 20 ms), 1 000 lignes en mémoire et à l'écran, auto-scroll actif ; dans Chromium (Playwright) on mesure les images par seconde (`requestAnimationFrame` sur 5 s) et les tâches longues (`PerformanceObserver`, `longtask`). Seuil : ≥ 30 i/s et aucune tâche > 200 ms.
  5. **Zéro erreur console** sur les 7 pages × 3 thèmes (Playwright).
- Plafond de temps : la session du worker (pas de plafond fixé par le contrat).
- Résultats (mesurés le 2026-12-05, build de production servi par `vite preview`, mode mock, Chromium headless Playwright, 1440×900, machine 2 cœurs ARM) :

  | Critère | A « Verre » | B « Console » | C « Nuit » |
  |---|---|---|---|
  | 1. Chiffre KPI : corps / hauteur rendue | 30 px / 33 px | 26 px / 29 px | 30 px / 33 px |
  | 2. Palette des graphiques (validateur dataviz) | PASS partout (CVD adjacent ΔE 15,0, vision normale 24,5, contraste ≥ 3:1) | idem A | PASS partout (CVD 14,4, vision normale 22,9, bande sombre) |
  | 2. Contraste texte minimum (11 paires texte/surface, dont lignes d'alerte du Live) | 4,66:1 | 5,02:1 | 5,72:1 |
  | 3. Lignes visibles sans défiler : Annonces / Couverture / Live | 9 / 9 / 23 | 17 / 16 / 28 | 9 / 9 / 23 |
  | 3. Hauteur de la Vue d'ensemble (900 = tient dans l'écran) | 1 054 px | 900 px | 1 054 px |
  | 4. Live, 1 000 lignes, 1 évt / 20 ms : i/s, image p95, tâches longues | 49,6 i/s, 33 ms, 0 | 52,6 i/s, 33 ms, 0 | 43,1 i/s, 50 ms, 0 |
  | 5. Erreurs console (7 pages) | 0 | 0 | 0 |

  Lecture : les trois passent tous les seuils. B tient presque deux fois plus de lignes par écran et la Vue d'ensemble entière sans défiler ; A est la plus proche des inspirations mais la moins dense ; C est la plus contrastée mais la plus coûteuse à l'affichage (flou d'arrière-plan sur fond sombre : −13 % d'images par seconde par rapport à A).
  Écarts assumés avec le skill `dataviz` : le donut des résultats (demandé) garde une légende-tableau avec chiffres et pourcentages, car les segments d'erreur (< 3 %) sont trop fins pour être lus seuls ; débit et nouvelles annonces sont deux petits graphiques alignés (jamais deux axes). Skill `mon-design` : la Base design du vault n'a pas été lue (le `CLAUDE.md` interdit le connecteur Obsidian) et Impeccable n'a pas été lancé ; critique et audit d'accessibilité faits à la main.
- Retenue : _choix d'Axel_ (captures dans `artifacts/dashboard/`, hors dépôt). Avis du worker : B par défaut pour l'usage (console d'opérations consultée souvent, densité), A si l'esthétique des inspirations prime ; C en option sombre à garder si Axel la veut, son coût est connu.
- Coût : une seule session de worker, options construites en série (trois thèmes sur les mêmes composants, pas de worktree par option : seul le CSS diffère). Jauges 5 h et hebdomadaire non visibles depuis le worker.

## 2026-12-05 — Seuil des bonnes affaires (données réelles)

- Données : run réel de 15 min en connexion directe depuis le VPS (sans proxies). 895 requêtes, 100 % de succès, 84 128 annonces, 1 934 groupes catégorie × marque × état, dont 189 de taille ≥ 20. Base séparée `vscan_real`, sur le Postgres de test.
- Critères, écrits avant de comparer :
  - sur les 25 premières affaires, le nombre de « suspectes » : prix de 2 € ou moins, écart à la médiane de moins de 5 €, ou titre qui contient un mot de demande ou d'emballage ;
  - pour un filtre sur le titre, le nombre d'annonces exclues **à tort**, relevé sur un échantillon de titres exclus.
- Options, toutes avec groupe ≥ 20 et ratio ≤ 0,6 :

  | Variante | Affaires | Suspectes dans le top 25 | Titres exclus (sur 84 128) |
  |---|---|---|---|
  | A : ratio seul (réglage d'origine) | 1 264 | 21 | — |
  | B : A + prix ≥ 5 € + économie ≥ 10 € | 193 | 1 | — |
  | C1 : B + regex par préfixe (`\m(lot\|box\|reserv…)`) | 187 | 0 | 2 864, en grande majorité à tort |
  | **C2 : B + regex en mots entiers (retenue)** | 193 | 1 | 30, dont 5 à 7 à tort |

  En tête de A, on trouve des annonces à 1 € dans des groupes à médiane de 6-7 €, « Je cherche cette veste », « Boîte lunettes » ou « Embalagens vazias ». **Le gain vient de B** (prix plancher et économie minimale), et il ne doit rien aux mots surveillés.

  C1 (relevé en relecture de la PR #9) excluait des lots, des « lotion », « boxer », « Box bimbi » (parc pour bébé en italien), et des marques entières (Reserved, Lotto, Bundle). Sur les 6 affaires qu'il retirait par rapport à B, 4 étaient des parcs pour bébé légitimes. Écarté.

  C2 ne garde que des mots entiers sans ambiguïté : demandes (« je cherche », « recherche », « looking for »…) et emballages vides (« vide », « empty », « vazio », « vuoto », « leere »…), sauf « vide dressing » et « vide-poche », expressions courantes sur Vinted. « leer » (cuir en néerlandais) et « zoek » en ont été retirés après échantillonnage.

  Sur les 30 titres exclus, les exclusions à tort sont « sous vide », « battery empty », « astuccio vuoto », « Caja vacía para guardar cosas » et « boîtes métalliques vides », plus deux cas discutables (boîtes à bijoux vides). Cela fait 5 à 7, soit **17 à 23 %, à la limite du seuil de maintien ci-dessous**. Le seuil n'a pas été relevé après coup : c'est à revoir lors de la remesure sur 7 jours.

  Sur ces données, C2 ne change pas les 193 affaires. C'est un filet pour les demandes et les emballages vides qui atteindront des groupes assez grands sur 30 jours. Une première version comptait « 33 titres, dont environ 4 à tort » : c'était sous-estimé, relevé en relecture.
- Variations testées : un groupe ≥ 30 ou ≥ 50 réduit le volume (808 et 516 avec le ratio à 0,6) sans retirer les annonces à 1 €. Un ratio à 0,4 ou 0,5 ne les retire pas non plus. Le problème vient du prix absolu, pas du ratio.
- Retenue : **B + C2**, avec ces réglages par défaut : `VSCAN_DEALS_MIN_PRICE_CENTS=500`, `VSCAN_DEALS_MIN_SAVING_CENTS=1000`, `VSCAN_DEALS_EXCLUDE_TITLE_REGEX`. Le ratio (0,6) et la taille de groupe (20) ne changent pas.
- Limites connues :
  - les sous-catégories sont mal rangées par les vendeurs (des verres Oakley dans « Lunettes », « Boîte lunettes » dans « Lunettes de soleil ») ;
  - un même article listé plusieurs fois par une boutique apparaît plusieurs fois ;
  - vinted.fr montre aussi des annonces d'autres pays (titres en espagnol, néerlandais, allemand, italien).
- Maintien : à refaire sur 7 jours de données réelles avec les proxies d'Axel (critère 9). Revoir les seuils si plus de 3 suspectes sur 25 réapparaissent, ou si la regex exclut à tort plus de 20 % de ses titres.
- Coût : un seul agent, requêtes SQL sur les données du run réel, sans option lancée en parallèle.

## 2026-12-05 — Débit toléré par Vinted depuis le VPS (IPv6)

**Question.** IPRoyal résidentiel coûte trop cher (environ 38 Ko par page, soit 15 à 20 Go par jour à 4,6 à 6 req/s). Le VPS peut-il aller plus vite que 1 req/s, et son bloc IPv6 /64 peut-il servir de « proxies » gratuits ?

**Critères, écrits avant la mesure** (les scripts de mesure sont sur le VPS dans `~/vscan-experiences/ipv6-test/`, hors dépôt) :
- *Par adresse ou par /64* : A, une adresse seule, débit en paliers de 1, 2, 4 et 8 req/s pendant 90 s chacun, jusqu'à au moins 3 refus. B, N adresses du même /64 à T/2 chacune (T = seuil de A). Si B ne reçoit aucun refus, les limites s'appliquent par adresse ; si B est bridé, elles s'appliquent par /64.
- *Endurance* : un palier tient si moins de 1 % de refus sur le palier et aucune minute au-dessus de 5 %.

**Résultats.**
| Test | Requêtes | Refus | Verdict |
|---|---|---|---|
| A, 1 → 8 req/s (90 s par palier), adresse `::a1` | 1 350 | 0 | jamais bloquée : seuil T introuvable jusqu'à 8 req/s |
| B, 9 adresses × 8 req/s (72 req/s), 180 s | 12 960 | 10 652 (429) | environ 12,8 req/s acceptées au total : **la limite n'est pas par adresse**, elle est partagée au moins au niveau du /64 (l'échelle exacte n'est pas mesurée) |
| Endurance à 4 req/s, 30 min, adresse `::a3` | 7 200 | 0 | tient |
| Endurance à 6 req/s, 30 min, adresse `::a3` | 10 800 | 0 | tient |

Limites de la mesure :
- faute de seuil T mesuré, B a tourné à 8 req/s par adresse au lieu de T/2 ;
- A n'a été testée à 8 req/s que 90 s, alors que B a duré 180 s ;
- B a démarré juste après A sur le même /64, donc un compteur cumulé ne peut pas être exclu ;
- aucun autre /64 n'a été testé, donc une limite par /48, par machine ou par réseau donnerait le même résultat.

Ce qui reste sûr : plusieurs adresses du même bloc ne s'additionnent pas.
Les 29 premières minutes de chaque palier d'endurance sont journalisées minute par minute ; la dernière n'apparaît que dans le total du palier, qui est aussi à 0 refus.

**Décisions.**
- **Écarté** : utiliser plusieurs adresses du /64 comme proxies. Elles partagent une même limite (environ 13 req/s au total mesurés), donc le gain reste faible.
- **Retenu** : une adresse IPv6 du VPS a tenu 6 req/s pendant 30 min. On accélère la production avec un régulateur piloté par le retard, et un arrêt sur blocages répétés (chantier `debit-adaptatif`, `docs/contrats/debit-adaptatif.md`). Limite dure **proposée** : 4 req/s (marge sous 6), à valider par Axel avant la mise en production.
- **À vérifier en production** : ces mesures portent sur l'IPv6, alors que la production sort en IPv4. Le régulateur n'empêche pas les blocages, il les borne : au premier, il ralentit et retire le rattrapage du retard ; au second, il arrête le scraper.
- **Coût** : environ 1 Go de trafic sur le VPS (inclus dans ses 20 To), aucune dépense.

## 2026-12-06 — Sonde leboncoin depuis le VPS (chantier `leboncoin`, étape 0)

**Question.** Le VPS passe-t-il la protection Datadome de leboncoin avec le même client que pour Vinted (`curl_cffi`, empreinte Chrome) ? Quelle forme ont les réponses de `POST api.leboncoin.fr/finder/search` ?

**Protocole.** `scripts/probe_leboncoin.py` : accueil `www.leboncoin.fr`, puis 4 recherches prévues (Vêtements p0 et p1, Informatique dans une tranche de prix, offset haut pour trouver le plafond), clé publique `api_key` du site. Garde-fous : au plus 12 requêtes, 6 s d'écart, arrêt à la première réponse qui n'est pas un 200. Leboncoin n'a pas d'IPv6 : la sonde sort par **l'IPv4 du VPS, la même que le scraper Vinted de production**, d'où ce plafond serré.

**Résultats.**
| Requête | Statut | Taille | Challenge Datadome |
|---|---|---|---|
| `GET /` (accueil) | 200 | 527 Ko | non |
| `POST /finder/search` (Vêtements, offset 0) | **403** | 442 o | **oui** (`geo.captcha-delivery.com`) |

Arrêt après 2 requêtes. L'accueil ne contient aucune annonce dans son `__NEXT_DATA__`, mais il liste 92 catégories (`/c/<slug>`).

**Décisions.**
- **Constat** : depuis l'IPv4 du VPS, une empreinte TLS seule ne suffit pas (elle suffit sur Vinted) : la première requête API reçoit un challenge Datadome. **Hypothèses non départagées** (un seul 403 observé) : réputation de l'IP, en-têtes ou cookies manquants, ou JavaScript du challenge obligatoire. Les chiffres sur l'accueil (pas d'annonce dans `__NEXT_DATA__`, 92 catégories) viennent de l'analyse de la réponse enregistrée, pas d'une mesure de la sonde.
- **Pas de nouvelle tentative cette nuit** : chaque challenge supplémentaire dégrade la réputation de l'IPv4 du VPS, que le scraper Vinted utilise pendant l'observation du débit adaptatif.
- **Retenu pour le chantier** : on construit tout le reste (abstraction source, schéma, faux leboncoin, dashboard). Le parseur suit la forme publique connue de `finder/search` ; il est marqué « non validé sur réel » (critère 6 du contrat, voir `IMPOSSIBLE.md`).
- **Pistes pour Axel, à mesurer avant de choisir** : (a) les pages SSR `/recherche?category=…`, qui renvoient peut-être les annonces dans `__NEXT_DATA__` (l'accueil SSR passe) ; (b) les proxies maison, résidentiels ; (c) un navigateur sans tête (Playwright) qui résout le challenge puis réutilise le cookie, au prix d'un coût CPU et mémoire bien plus élevé.
- **Coût** : 2 requêtes, environ 530 Ko.

## 2026-12-06 — Dashboard : présentation de la plateforme (chantier `leboncoin`, étape 3B)

- **Question** : où mettre le sélecteur global Tous / Vinted / Leboncoin, et comment marquer la plateforme de chaque ligne, sans perdre la lisibilité (demande d'Axel) ?
- **Options** (les deux restent dans le code, `?ui=a|b`, retenue dans `localStorage` comme `?theme`) :
  - **A « En-tête »** : contrôle segmenté « Plateforme » dans le coin haut droit de l'en-tête de chaque page (même composant que la fenêtre des courbes), badge en pastille teintée sur chaque ligne.
  - **B « Barre latérale »** : liste « Source » sous la navigation, un point de couleur par plateforme ; badge point + nom ; rappel de la plateforme dans le fil d'Ariane (« VSCAN · ● LEBONCOIN »), car le sélecteur est loin du contenu.
  - Communs : le nom est toujours écrit (jamais la couleur seule) ; couleurs prises dans la palette catégorielle déjà validée (cyan `#0891b2` Vinted, orange `#ea580c` leboncoin, proches des marques) ; le choix vit dans l'URL (`?p=`), les liens de la barre latérale le reportent.
- **Critères** (écrits avant de construire) : 1. place prise dans le contenu (bas de l'en-tête, lignes visibles sans défiler) ; 2. clics pour changer de plateforme, et visibilité de la vue courante sans chercher ; 3. lisibilité des badges (taille, contraste WCAG du texte et du point) ; 4. cohérence avec le thème A ; 5. zéro erreur console (7 pages × 3 vues).
- **Mesures** (build de production, `vite preview`, mode mock, Chromium Playwright 1440×900, thème A ; script hors dépôt) :

  | Critère | A « En-tête » | B « Barre latérale » |
  |---|---|---|
  | 1. Bas de l'en-tête (Annonces / Affaires / Vue d'ensemble Tous) | 128 / 148 / 148 px | 128 / 148 / 148 px |
  | 1. Lignes visibles sans défiler : Annonces / cartes Affaires | 9 / 5 | 9 / 5 |
  | 1. Emprise du sélecteur | 252 × 40 px dans l'en-tête (place libre à droite du titre) | 100 × 127 px dans la barre latérale |
  | 2. Clics pour changer / pour revenir à Tous | 1 / 1 | 1 / 1 |
  | 2. Vue courante lisible | sur le sélecteur lui-même, à côté du titre (y = 36 px) | rappel 12 px en capitales dans le fil d'Ariane ; sélecteur à gauche, y = 496 px |
  | 3. Badge : corps, hauteur | 11 px gras, 17 px (pastille) | 12 px, 12 px (point + nom) |
  | 3. Contraste | texte sur pastille 13,7:1 (Vinted), 13,6:1 (leboncoin) | texte secondaire 6,5:1 ; point 3,4:1 / 3,3:1 (≥ 3:1 graphique) |
  | 4. Cohérence | réutilise le contrôle segmenté existant ; deux contrôles empilés à droite sur la Vue d'ensemble (plateforme, fenêtre), distingués par le libellé « Plateforme » | reprend la pilule flottante de la navigation ; « Leboncoin » remplit tout juste les 100 px de la barre |
  | 5. Erreurs console (21 vues) | 0 | 0 |

- **Lecture** : aucune des deux ne coûte de place dans le contenu (l'en-tête garde sa hauteur). La différence est dans la lecture : en A, la vue courante se lit là où l'œil arrive (titre), et le badge pastille se repère d'un coup d'œil dans un tableau mélangé ; en B, la vue courante n'est rappelée qu'en petit dans le fil d'Ariane, et le point + nom, plus discret, se perd un peu dans la ligne marque/ville. B est plus calme dans les vues filtrées (où le badge est redondant).
- **Retenue par défaut : A**, pour la lisibilité de la vue courante (critère 2), décisive pour un filtre global : un chiffre lu sans savoir s'il couvre une plateforme ou deux est un chiffre faux. B reste disponible par `?ui=b`. _Choix final : Axel_, sur les captures `docs/dashboard-variantes/plateformes/{a,b}-{overview,annonces,affaires}-{tous,leboncoin}.png`.
- **Écarts** : skill `mon-design` : la Base design du vault n'a pas été lue (le `CLAUDE.md` interdit le connecteur Obsidian) et Impeccable n'a pas été lancé ; critique et audit (focus, libellés, couleur jamais seule) faits à la main.
- **Coût** : une session de worker, deux variantes construites en série sur les mêmes composants (seule la présentation diffère, pas de worktree par option). Jauges 5 h et hebdomadaire non visibles depuis le worker.
