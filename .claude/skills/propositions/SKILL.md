---
name: propositions
description: Préparer, à la fin d'un chantier, les lignes qu'Axel pourrait ajouter au CLAUDE.md (règles de revue, contrôles déclenchés par le diff, erreurs corrigées deux fois), à partir des relectures, des reverts et de docs/corrections.md. À lancer une fois par chantier, à la PR finale, par un agent neuf.
---

# Propositions pour le CLAUDE.md

Ce skill est lancé par un agent neuf, en lecture seule : il ne modifie aucun fichier du dépôt. Sa seule écriture est une section dans la description de la PR finale. **Il ne touche jamais au `CLAUDE.md`** : c'est Axel qui l'écrit.

## 1. Rassembler la matière

Pour le chantier en cours (`release/<but>`) :

1. **Les relectures** : les fils de review de chaque PR mergée dans `release/<but>`, avec l'étiquette de réponse de l'auteur (`[corrigée]`, `[rejetée]`, `[voulue]`, `[sans importance]`).
2. **Les bugs passés à travers** : les reverts (`git log --grep '^Revert'` sur `release/<but>` et sur `main` depuis le chantier précédent), les correctifs d'un bug introduit par une PR plus ancienne, les issues de bug qui citent une PR.
3. **Les corrections d'Axel** : `docs/corrections.md`, en entier (les répétitions peuvent venir de chantiers différents).
4. **L'existant** : le `CLAUDE.md` actuel, la config du lint et la CI, pour ne pas proposer ce qui existe déjà.

## 2. Trouver les candidates

Trois sortes de candidates :

| Sorte | D'où elle vient | Forme de la ligne proposée |
|---|---|---|
| « Ne pas signaler » | Au moins 2 remarques de la même classe `[rejetée]`, `[voulue]` ou `[sans importance]` | Pour la section « Revue » : ce qu'il ne faut plus signaler |
| Contrôle déclenché par le diff | Un bug passé à travers la relecture, dont la cause se voit dans un diff | `Si <déclencheur visible dans le diff> → <vérification> (origine : <PR ou incident, date>)` |
| Erreur corrigée deux fois | Au moins 2 lignes de `docs/corrections.md` qui disent la même chose | Une règle courte, avec sa date et son origine |

Une candidate n'est gardée que si :

- elle revient **au moins 2 fois** (sauf un bug passé à travers, qui compte dès la première fois s'il a causé un revert) ;
- elle se **voit dans un diff** ou dans le comportement de l'agent, sans devoir deviner une intention ;
- elle n'est **pas déjà couverte** par le `CLAUDE.md`, le lint, un test ou la CI.

## 3. Essayer de les réfuter

Pour chaque candidate, lance **un sous-agent neuf** qui ne sait pas qui l'a trouvée. Il essaie de la réfuter : les occurrences sont-elles vraiment la même chose ? la cause se voit-elle vraiment dans un diff ? est-ce déjà couvert ailleurs ? la règle est-elle trop étroite pour resservir, ou trop large pour être suivie ?

Garde seulement les candidates qu'il n'a pas réfutées.

## 4. Écrire la section

Dans la description de la PR finale, ajoute une section **« Propositions pour le `CLAUDE.md` »** :

- **au plus 5 propositions**, les plus utiles d'abord ;
- pour chacune : la ligne prête à copier, la section du `CLAUDE.md` où elle irait, et les preuves (liens vers les fils, les PR, les lignes de `docs/corrections.md`) ;
- si rien ne survit : « Aucune proposition ce chantier. »

Ajoute aussi, si tu en as vu, les lignes du `CLAUDE.md` qui n'ont servi à rien pendant ce chantier ou qui ont été contredites : ce sont des candidates à l'élagage, qu'Axel jugera.

## 5. Rendre

Le nombre de candidates trouvées, réfutées et proposées, et le lien vers la section.
