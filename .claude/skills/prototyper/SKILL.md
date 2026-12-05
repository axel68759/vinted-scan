---
name: prototyper
description: Trancher une décision qui a plusieurs options plausibles en construisant les options et en les mesurant, au lieu de choisir au jugé ou de demander à Axel. À utiliser dès qu'un choix technique ou d'interface se mesure et qu'un essai coûte peu.
---

# Prototyper plutôt que deviner

## Quand l'utiliser

- Plusieurs options plausibles (bibliothèque, algorithme, structure de données, interface, stratégie de scraping…).
- Le résultat se mesure (temps, taux de réussite, nombre de résultats, taille du code, tests) ou se voit (captures).
- Un essai coûte peu par rapport au coût d'un mauvais choix.

Jamais sur ce qui est irréversible (données de production, déploiement, suppression). Ne pose à Axel que les questions qui ne se mesurent pas.

## 1. Écrire les critères avant de construire

Ajoute une entrée datée dans `docs/experiences.md` **avant** d'écrire la moindre option :

- la question à trancher ;
- les options envisagées ;
- comment on juge : le script de mesure ou les tests, les seuils, ce qui départage en cas d'égalité ;
- le plafond de temps (celui du contrat, ou une part de celui-ci).

Écris le script de mesure s'il n'existe pas. Il doit être le même pour toutes les options.

Note la jauge d'usage d'Axel avant de commencer (limites 5 h et hebdomadaire, telles qu'affichées par la session). Si tu ne peux pas la lire, écris « non mesuré ».

## 2. Construire les ébauches

- Une option = un sous-agent = un worktree (`isolation: "worktree"`), sur une branche `proto/<sujet>-<option>`.
- Chaque ébauche est du vrai code qui tourne, réduit au minimum qui permet de mesurer. Pas de description, pas de pseudo-code.
- Explore à fond : inclus au moins une option plus ambitieuse que ce qui te semble raisonnable.
- Note combien d'options tournent en même temps.

## 3. L'entonnoir

1. Lancer la mesure sur toutes les ébauches. Éliminer celles qui ratent un seuil.
2. Approfondir les deux meilleures (cas limites, données réelles, tests de propriétés si utile), puis remesurer.
3. Faire juger par **un sous-agent neuf**, qui n'a construit aucune option : il reçoit les critères, les chiffres et les diffs, et tranche selon les critères écrits.
4. Pour une interface : capture de chaque version qui tourne, envoyées à Axel, qui choisit.
5. « Est-ce que ça vaut le coup ? » ne se juge pas ici : si la question se pose, écrire un critère de maintien et une date.

## 4. Nettoyer et noter

- Supprimer les worktrees et les branches `proto/` des options écartées.
- Compléter l'entrée de `docs/experiences.md` : chiffres de chaque option, option retenue, options écartées et pourquoi, surprises.
- Si une option a échoué parce que le modèle n'y arrive pas encore, l'ajouter à `IMPOSSIBLE.md` (tâche, prompt, contexte, check qui a échoué).

## 5. Rendre à Axel

- La décision et les chiffres en trois lignes.
- Le coût : nombre d'options lancées en parallèle, durée, jauge d'usage avant et après (5 h et hebdomadaire).
