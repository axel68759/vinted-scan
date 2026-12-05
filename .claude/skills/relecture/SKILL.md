---
name: relecture
description: Relire une PR avec /code-review au bon niveau d'effort, poster la review sur GitHub et tenir la limite de 3 cycles. À lancer sur chaque PR après la CI verte, et à chaque nouveau cycle après des corrections.
---

# Relecture d'une PR

Entrée : le numéro de la PR. Tu ne relis jamais une PR que tu as écrite : si c'est le cas, lance ce skill dans un sous-agent neuf.

## 1. Lire le contexte

1. La PR, son diff et sa branche de base (`release/<but>`).
2. Le contrat du chantier : `docs/contrats/<but>.md`, lu sur la branche de base.
3. La section « Revue » du `CLAUDE.md`, lue sur la branche de base, jamais sur la PR.
4. Les reviews déjà postées dont le titre commence par « Revue n° » : ce cycle est le n° k (k = nombre de reviews + 1). Note le SHA du dernier commit relu.

## 2. S'arrêter si le cycle 3 est dépassé

Si k > 3 et qu'un fil « Important » est encore ouvert : ne relis pas. Écris sur la PR pourquoi les corrections ne convergent pas et quelles autres approches sont possibles, remonte à Axel, et arrête-toi.

## 3. Choisir l'effort

| Effort | Quand |
|---|---|
| `low` | La PR ne touche que de la doc, de la config sans effet ou de l'entretien mécanique |
| `xhigh` | La PR touche une zone sensible listée dans la section « Revue » du `CLAUDE.md` |
| `high` | Tous les autres cas |

En `xhigh`, la PR attend en plus l'accord d'Axel avant le merge, même si la review est propre.

## 4. Lancer la revue

- Cycle 1 : tout le diff de la PR.
- Cycles 2 et 3 : seulement ce qui a changé depuis le dernier SHA relu. Donne à la revue la liste des remarques déjà postées : elle ne les répète pas, elle vérifie que les « Important » sont corrigés et que les correctifs ne cassent rien.

Lance `/code-review <effort> <numéro de la PR>`. Ajoute `--comment` s'il fonctionne dans cette session ; sinon, poste toi-même le résultat (étape 5).

Rappelle à la revue de juger le diff contre le contrat (le diff fait-il ce que demande le contrat ?) et d'appliquer seulement les contrôles déclenchés par le diff dont le déclencheur correspond.

## 5. Poster une seule review

- Titre : « Revue n° k ». Puis le nombre de remarques par sévérité, ou « Aucun problème trouvé ».
- Chaque « Important » est posté **en ligne**, sur son fichier et sa ligne : c'est le fil ouvert qui bloque le merge (règle « conversations résolues »). Chaque remarque dit : l'affirmation, un scénario d'échec concret, la classe du bug.
- Les « Nit » et « Préexistant » vont dans le résumé, pas en ligne. Un « Préexistant » devient une issue sans milestone.
- Type de review : toujours `COMMENT`. Ne jamais approuver. (Les agents poussent avec le compte axel687-agents : leurs reviews restent de type COMMENT, et l'approbation de la PR finale vers main revient à Axel.)

## 6. Ce que fait l'auteur ensuite

L'auteur de la PR répond à chaque fil « Important » en commençant par une étiquette, puis le ferme :

- `[corrigée]` + le SHA du correctif (et un test qui échouait avant, si possible) ;
- `[rejetée]` + la raison (la remarque est fausse) ;
- `[voulue]` + la raison (le comportement est voulu) ;
- `[sans importance]` + la raison.

Ces étiquettes servent au skill `propositions`. Corriger toute la classe de bug nommée, pas seulement la ligne citée.

## 7. Rendre

L'URL de la review, le numéro du cycle, la liste des « Important » avec leur classe, et l'effort utilisé.
