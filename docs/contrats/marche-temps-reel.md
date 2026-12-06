# Contrat : `marche-temps-reel`

Écrit avec Axel le 2026-12-06 (plan approuvé). **Le but est figé, le chemin est libre.**

## But

La page Marché, toutes vues comprises (7/30/90 j, avec ou sans catégorie, par plateforme ou Tous), et les médianes des bonnes affaires sont servies depuis des agrégats tenus à jour au fil de la collecte. On ne parcourt plus jamais les annonces de la période.

## Pourquoi

- Le débit adaptatif fait entrer environ 1 M d'annonces par heure (12,6 M au 2026-12-06, après 14 h de collecte).
- La boucle `_stats` du scraper prend 150 s toutes les 10 min : elle recalcule `compute_market_stats` puis l'instantané en parcourant la fenêtre de 30 j. Sa durée grandit avec la base.
- Les vues Marché hors instantané (7 j, 90 j, catégorie) relancent ce calcul à chaque requête et prennent plusieurs minutes.
- À ~25 M d'annonces par jour, une fenêtre de 30 j représente des centaines de millions de lignes. Les parcourir à chaque rafraîchissement ne tiendra pas, même avec des requêtes optimisées.

Décisions d'Axel :
- volumes exacts, médianes approchées à ±2 % ;
- périmètre : tout le Marché et les médianes des bonnes affaires ;
- objectif : le meilleur rafraîchissement possible.

Cardinalités mesurées en prod sur 1 h (880 k annonces) :
- 703 catégories, 41 k marques, 177 k groupes, 229 tranches de prix à 4 % ;
- combinaisons distinctes : 28 k catégorie × tranche, 157 k marque × tranche, 401 k groupe × tranche.

## Contraintes

- Volumes exacts ; médianes à ±2 % au plus (erreur relative de prix).
- Pas de nouvelle extension Postgres : l'image reste `postgres:16-alpine`.
- Les agrégats restent cohérents avec `items` : soit ils sont écrits dans la même transaction que l'upsert, soit le mécanisme est rejouable et idempotent.
- Le format de réponse de `/api/market` et `/api/deals` ne change pas. Le web ne bouge pas, sauf éventuellement pour afficher la fraîcheur.
- Un groupe d'affaires ne mélange jamais deux plateformes.

## Exclu

- Déploiement et migration en production : c'est Axel qui les fait.
- Stratégie de rétention et de volume disque.
- Leboncoin réel.
- Tout changement d'interface au-delà de l'affichage de la fraîcheur.
- Toute modification de la CI, du `CLAUDE.md`, de `WORKFLOW.md` ou de `.claude/`.

## Fini quand

1. Toutes les commandes de « Vérifier son travail » sont vertes, `make e2e` compris.
2. Sur une copie des données de prod (dump du 2026-12-06 restauré à part) et sur un jeu agrandi à 60 M d'annonces :
   - toute vue de `/api/market` répond en **≤ 1 s** ;
   - l'instantané par défaut a **≤ 60 s** de retard ;
   - les médianes des affaires ont **≤ 5 min** de retard.
3. Exactitude, mesurée contre le calcul exact actuel gardé comme référence de test, sur les mêmes données :
   - volumes identiques ;
   - médianes à ±2 % (catégories, marques, états, jours, groupes d'affaires) ;
   - même ensemble d'affaires à la marge près, avec l'écart chiffré.
4. Coût en continu, mesuré au débit actuel :
   - surcoût de l'upsert ≤ 20 % ;
   - CPU consommé par le rafraîchissement ≤ 10 % d'un cœur ;
   - taille des agrégats chiffrée sur 90 j.
5. Tests de propriétés :
   - agrégats incrémentaux = recalcul complet, quel que soit l'ordre des lots ;
   - rejouer un lot ne change rien ;
   - une annonce qui sort de la fenêtre sort aussi des agrégats.
6. Une migration construit les agrégats depuis les données existantes ; sa durée est mesurée sur la copie de prod.
7. Mutation : chaque test cité comme preuve échoue quand on retire le code visé.

## Budget

Une journée de travail autonome. Si le prototypage dépasse 3 h, on garde la meilleure option mesurée à ce moment-là.

## Revenir vers Axel si

- Aucune option ne tient les critères 2 à 4 : on rediscute la cible.
- Une décision de rétention ou de disque devient nécessaire.
- Le but doit changer.

## Avancement (reprise : partir de la première case non cochée)

- [ ] Étape 0 : banc de mesure (copie de prod restaurée, `scripts/banc_marche.py`, jeu de 60 M d'annonces)
- [ ] Étape 1 : prototypage (A incrémental, B tranches horaires, C exact optimisé), décision dans `docs/experiences.md`
- [ ] Étape 2 : implémentation de l'option retenue (migration 007, écriture, lecture, boucle de rafraîchissement)
- [ ] Étape 3 : preuves et PR finale
