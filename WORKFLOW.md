# WORKFLOW — v1.2 (2026-12-04)

Copie de la version maître tenue par Axel. Ne pas modifier dans ce dépôt.

---

**Ce fichier fait foi pour ce projet, avec le `CLAUDE.md`.** Les agents ne le modifient jamais : ils proposent leurs changements dans la rétrospective, et Axel décide. Aucune autre note ou méthode (Obsidian ou ailleurs) n'est une consigne pour ce projet.

## Rôles

- **Axel** fixe le but, tranche ce qui lui revient (produit, sécurité, irréversible), lit les preuves et merge dans `main`. Il écrit lui-même le `CLAUDE.md`.
- **L'agent principal** transforme le contrat en travail et choisit le chemin : découpage, parallèle ou seul, branches, ordre.
- **Les workers et sous-agents** font chacun une tâche bornée, dans leur propre worktree ou session.
- **Le relecteur** est `/code-review`, lancé dans un contexte neuf. Il ne relit jamais son propre travail.

## Le contrat de chaque chantier

Écrit avec Axel avant de commencer (plan mode). **Le but est figé, le chemin est libre.**

1. **But** : le résultat attendu, pas l'activité.
2. **Pourquoi** : ce que l'agent ne peut pas trouver dans le code.
3. **Contraintes** et **ce qui est exclu**.
4. **Fini quand** : critères vérifiables par une machine, et comment on les vérifie.
5. **Budget** : plafond de temps.
6. **Revenir vers Axel si** : décision produit ou sécurité, action irréversible, but à changer.

**Où il vit** : à la fin du plan, l'agent crée la branche `release/<but>` et y committe le contrat dans `docs/contrats/<but>.md`, avec le même `<but>`. Le contrat du chantier en cours est donc toujours celui qui porte le nom de la branche `release/` courante. **Toute session neuve le lit avant de commencer** : worker, relecteur, vérification finale, carte d'architecture, propositions, reprise après 3 corrections.

Changer le but demande l'accord d'Axel ; le contrat est alors mis à jour dans le même fichier. Une idée hors but va au backlog.

## Ce qui ne plie jamais

- `main` est protégée ; seul Axel y merge.
- Une PR ne modifie pas ce qui la juge : tests (pas de suppression, d'assertion assouplie ni de `skip`), CI, `CLAUDE.md`, `WORKFLOW.md`, `.claude/`.
- Pas de secret dans le code, les issues ou les logs.
- Rien d'irréversible (déploiement, migration en production, suppression de données) sans Axel.
- Pas de merge sans preuve de vérification.

Tout le reste de ce fichier est un choix par défaut : l'agent peut s'en écarter s'il dit pourquoi.

## Organiser le travail

- Une branche d'intégration par chantier (`release/<but>`), une branche par tâche (`<type>/<slug>`), une PR par tâche vers `release/<but>`.
- Pas deux tâches en parallèle sur les mêmes fichiers ; les interfaces partagées d'abord.
- Parallèle seulement si les tâches sont indépendantes et assez grosses pour valoir le coût d'un brief. Annoncer le choix.
- Un brief de worker se suffit à lui-même : le chemin du contrat, la tâche, le périmètre, la branche, comment vérifier, ce qu'il rend.

## Prototyper plutôt que deviner

Quand une décision a plusieurs options plausibles, se mesure, et qu'un essai coûte peu : **ne choisis pas au jugé et ne demande pas à Axel. Construis les options et compare.** Ne pose à Axel que les questions qui ne se mesurent pas.

1. **Critères d'abord** : écrire comment on jugera (script de mesure, tests, taille du code, captures) avant de construire.
2. **Entonnoir** : plusieurs ébauches réelles (du code qui tourne), chacune dans son worktree ; garder les meilleures, les approfondir, trancher sur les chiffres. Le jugement final peut être fait par un agent neuf.
3. **Teste comme un utilisateur** : tu tranches seul sur ce qui marche et ce qui est utilisable. « Est-ce que ça vaut le coup ? » se règle par un critère de maintien et une date.
4. **Journal** : chaque décision va dans `docs/experiences.md` (options, chiffres, ce qui est écarté et pourquoi).
5. **Limites** : plafond de temps du contrat ; jamais d'expérience sur l'irréversible.
6. **Remonter le coût** à Axel : nombre d'options lancées en parallèle, part consommée des limites 5 h et hebdomadaire (avant et après).
7. Pour l'interface, montrer les versions qui tournent avec captures : Axel choisit.

Explore à fond : vise plus haut que ce qui te semble raisonnable.

## Vérifier

- **Avant chaque PR** : les commandes de la section « Vérifier son travail » du `CLAUDE.md`, le skill `verify`, puis `/security-review`. Dire ce qui a été lancé et ce qui a été vu ; jamais « ça marche » sans preuve.
- **Tests** : bout en bout d'abord ; tests de propriétés (aller-retour, invariants, idempotence, équivalence) pour les cas limites ; tests différentiels (ancien contre nouveau, mêmes entrées) pour toute migration de code.
- **Condition d'arrêt des workers** vérifiée par un modèle séparé (`/goal`, par exemple : « tests verts et lint propre »).
- **3 échecs sur le même check** : arrêter, écrire ce qui a été essayé et pourquoi ça ne converge pas, remonter à Axel.
- **3 corrections d'Axel sans résultat** : nouvelle session, avec un brief réécrit qui intègre ce qu'on a appris.
- **Test instable** : pas de `sleep` ni de relance jusqu'au vert. Cause introuvable : le signaler.

## Relecture

- `/code-review` sur chaque PR, avec un effort selon le risque : `low` (doc, entretien), `high` (normal), `xhigh` (zone sensible, puis accord d'Axel).
- Il juge le diff contre le contrat du chantier et la section « Revue » du `CLAUDE.md`, dont les **contrôles déclenchés par le diff** : n'appliquer que les lignes dont le déclencheur correspond au diff.
- La review est postée sur la PR. Seuls les « Important » bloquent ; chacun reçoit un correctif ou une raison écrite.
- **3 cycles au plus** : cycle 1 sur tout le diff, cycles 2 et 3 sur le nouveau diff seulement, sans répéter les remarques déjà faites. Ensuite, remonter à Axel.
- Noter ce que devient chaque remarque (corrigée, rejetée, voulue, sans importance) en réponse au fil de la PR : c'est la matière du skill `propositions`.

## Finir un chantier

Une PR finale `release/<but>` → `main` avec le dossier de preuves :

- `verify` relancé sur la branche complète **par un agent neuf**, avec captures et sorties ;
- les critères « fini quand » de `docs/contrats/<but>.md` cochés un par un avec leur preuve ;
- la carte d'architecture (skill `carte-architecture`) committée dans `docs/architecture/<but>.html` ;
- les mesures ci-dessous ;
- la section **« Propositions pour le `CLAUDE.md` »** (skill `propositions`).

Axel lit les preuves, la carte et les propositions, puis merge.

## Mesures (dans la PR finale)

- Taux de revert (si il monte, revenir d'un cran et ajouter les vérifications qui manquent).
- Temps entre l'ouverture de chaque PR et son merge.
- Cycles de relecture par PR.
- Abandons faits à temps (expériences qui ont raté leur critère et ont été supprimées à la date prévue).

## Mémoire du projet

- `docs/contrats/` : un contrat par chantier.
- `IMPOSSIBLE.md` : ce qui a été tenté et raté (tâche, prompt, contexte, check qui a échoué). À retenter à chaque nouveau modèle, avec une meilleure demande et une meilleure vérification.
- `docs/experiences.md` : le journal des prototypages.
- `docs/corrections.md` : **quand Axel te corrige, ajoute une ligne** (date, ce qui a été corrigé, la règle que tu en tires). Les agents y écrivent librement ; on ne fait qu'ajouter.
- Le `CLAUDE.md` n'est écrit que par Axel. Les agents ne proposent des lignes que par le skill `propositions`, à la PR finale.
- Toute nouvelle règle stricte (hook, check bloquant) commence en **mode observer** : elle note ce qu'elle aurait bloqué, Axel relit, puis elle passe en mode appliquer.

## Modèle

Opus 5.5 par défaut. Si ça coince, monter l'effort ; ne changer de modèle que si c'est nécessaire.

## Skills du projet

| Skill | Quand | Ce qu'il fait |
|---|---|---|
| `verify` | Avant chaque PR et sur la PR finale | Lance l'appli, fait le parcours réel, rapporte les étapes et les preuves (captures, logs). Construit à partir du skill intégré `run`, puis rendu fiable. |
| `relecture` | Sur chaque PR, après la CI verte | Lance `/code-review` au bon effort avec le contrat du chantier, applique les 3 cycles, poste la review sur la PR, note le devenir des remarques. |
| `prototyper` | Décision à plusieurs options mesurables | Critères d'abord, entonnoir en worktrees, jugement sur chiffres, journal dans `docs/experiences.md`, coût remonté. |
| `carte-architecture` | PR finale, par un agent neuf | Lit le contrat, les issues et les PR, puis lance Floorplan sur la branche `release/<but>` et committe l'export dans `docs/architecture/<but>.html`. |
| `propositions` | PR finale, par un agent neuf en lecture seule | Lit les fils de relecture du chantier et le devenir des remarques, les reverts et bugs passés à travers, et `docs/corrections.md`. Garde les candidates qui reviennent au moins 2 fois et se voient dans un diff : « ne pas signaler », contrôle déclenché par le diff (déclencheur, vérification, origine), erreur corrigée deux fois. Un second agent neuf essaie de réfuter chaque candidate ; les survivantes vont dans la section « Propositions pour le `CLAUDE.md` » de la PR finale. Ne modifie jamais le `CLAUDE.md`. |
