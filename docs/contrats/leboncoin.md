# Contrat — chantier `leboncoin`

Écrit avec Axel le 2026-12-05 (plan mode). Le but est figé, le chemin est libre.

**But.** Le scraper collecte aussi les annonces leboncoin (mode + objets) dans la même base, avec une colonne plateforme, et le dashboard montre les deux plateformes séparément ou ensemble via un sélecteur global, sans perte de lisibilité.

**Pourquoi.** Axel veut comparer les marchés Vinted et leboncoin sur les mêmes biens. Le code actuel est façonné Vinted de bout en bout (pas d'abstraction « source », `items.id` = id Vinted sans plateforme). Leboncoin est protégé par un Datadome plus sévère que Vinted, et Datadome partage la réputation des IP entre ses clients : un blocage sur leboncoin peut dégrader l'IP du VPS sur Vinted. Ce chantier tourne seul la nuit pendant qu'Axel observe le débit adaptatif sur Vinted ; il décide sur la PR au réveil.

**Décisions d'Axel.** Périmètre mode + objets (catégories comparables à Vinted, pas d'immobilier/véhicules/emploi). Données gardées : id vendeur, type pro/particulier, ville, code postal ; pas de nom, téléphone ni coordonnées.

**Contraintes.**
- Vinted inchangé (test différentiel ancien/nouveau).
- Leboncoin désactivé par défaut (`.env`).
- Un processus scraper par plateforme : bans, régulateur, budget et halte isolés.
- Aucune requête réelle dans les tests.
- Sonde réelle plafonnée : ≤ 30 requêtes, ≥ 5 s d'écart, arrêt au premier 403 ou challenge.

**Exclu.** Déploiement et migration en production (Axel) ; immobilier, véhicules, emploi ; détection des ventes leboncoin (une annonce disparaît sans dire si elle est vendue) ; alertes ; toute modification de CI, `CLAUDE.md`, `WORKFLOW.md`, `.claude/`.

**Fini quand.**
1. Toutes les commandes de « Vérifier son travail » du `CLAUDE.md` vertes, `make e2e` compris.
2. Test différentiel : sur les fixtures et le faux Vinted (graine fixe), ancien et nouveau code produisent les mêmes annonces et curseurs.
3. E2E : faux leboncoin et faux Vinted en parallèle → ≥ 1 000 annonces leboncoin, 0 doublon sur `(platform, id)`, Vinted continue.
4. Isolation : une halte sur blocage leboncoin n'arrête pas Vinted (et inversement).
5. Migration 006 sur une base à l'état 005 avec données Vinted : comptes identiques, tout en `platform='vinted'` ; durée mesurée sur 1 M lignes synthétiques (chiffre dans la PR).
6. Parseurs leboncoin testés sur réponses réelles enregistrées (si la sonde passe ; sinon noté « non validé sur réel » et consigné dans `IMPOSSIBLE.md`).
7. Dashboard : chaque page rendue sans erreur console en Tous / Vinted / Leboncoin (Playwright + captures) ; test : un groupe « bonnes affaires » ne mélange jamais deux plateformes.
8. Chaque test cité comme preuve échoue quand on retire le code visé (mutation).

**Budget.** La nuit du 2026-12-05 au 2026-12-06 ; PR finale prête au réveil, avec la liste de ce qui reste si incomplet. Si le quota est épuisé : attendre la réinitialisation et reprendre.

**Revenir vers Axel si.** Rien de bloquant la nuit : les décisions prises seul vont dans une section « Décisions à valider » de la PR finale. Aucune action irréversible.

## Avancement (reprise : partir de la première case non cochée)

- [x] Étape 0 — Sonde leboncoin, fixtures, `docs/leboncoin-api.md` (#20)
- [x] Étape 1 — Abstraction `Source`, Vinted déplacé, test différentiel (#21)
- [x] Étape 2 — Migration 006 `platform`, repo, stats, config (#22)
- [x] Étape 3A — Source leboncoin, faux leboncoin, service `scraper-lbc` (#23)
- [x] Étape 3B — API `platform` + dashboard (sélecteur global, variantes UI) (#24)
- [ ] Étape 4 (en cours : test renforcé #25, puis PR finale) — Intégration, e2e, mutation, verify, relecture, carte, propositions, PR finale
