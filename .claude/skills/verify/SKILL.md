---
name: verify
description: Vérifier un changement dans l'application réelle, comme un utilisateur, et rapporter les preuves (sorties, captures, logs). À lancer avant chaque PR, et sur la branche release/<but> complète au moment de la PR finale, par un agent neuf.
---

# Vérifier dans l'application réelle

Les tests et le lint ne suffisent pas : ce skill lance l'application et fait le parcours réel. Il ne dit jamais « ça marche » sans preuve.

> **Squelette commun.** Au premier chantier du projet, l'agent remplit la section « Ce projet » ci-dessous à partir du skill intégré `run` (comment lancer l'appli, comment la piloter). Axel relit et committe : ce fichier fait partie de `.claude/`, qu'une PR de chantier ne modifie pas. Tant que la section est vide, utilise le skill `run` et signale dans ton rapport que `verify` n'est pas encore rempli.

## Ce projet

- **Lancer** : `<commande>` (prête quand : `<signe visible : port ouvert, ligne de log, URL>`)
- **Piloter** : `<navigateur via Playwright, requêtes HTTP, CLI, TUI…>`
- **Données de test** : `<fixtures, compte de test, base locale ; jamais de données de production>`
- **Arrêter et nettoyer** : `<commande>`
- **Pièges connus** : `<ports, variables d'environnement, services externes à simuler>`

## 1. Savoir quoi vérifier

1. Lis le contrat : `docs/contrats/<but>.md`, où `<but>` est le nom de la branche `release/<but>`.
2. Pour une PR : lis son diff et sa description. Le parcours à faire est celui qu'un utilisateur ferait pour profiter de ce changement.
3. Pour la PR finale : le parcours couvre chaque critère « fini quand » du contrat.

Écris la liste des parcours **avant** de lancer l'application.

## 2. Lancer et parcourir

1. Lance les commandes de la section « Vérifier son travail » du `CLAUDE.md` ; note leurs sorties.
2. Démarre l'application comme indiqué dans « Ce projet » et attends le signe de disponibilité.
3. Fais chaque parcours réellement : clics, saisies, requêtes, commandes. Inclus au moins un cas d'erreur (entrée invalide, service absent) et un cas limite.
4. À chaque étape, garde une preuve : capture d'écran (interface), requête et réponse (API), commande et sortie (CLI), extrait de log.
5. Arrête l'application et nettoie ce que tu as créé.

Rien d'irréversible : pas de déploiement, pas de base de production, pas d'envoi réel (mails, paiements, API payantes) sans simulation.

## 3. Quand ça échoue

- Corrige si c'est ton changement qui est en cause, puis refais tout le parcours concerné.
- **3 échecs sur le même parcours** : arrête, écris ce qui a été essayé et pourquoi ça ne converge pas, remonte à Axel.
- Test ou parcours instable : pas de `sleep` ni de relance jusqu'au vert. Cherche la cause ; si tu ne la trouves pas, signale-le.

## 4. Rendre

Un rapport, à coller dans la PR (section « Vérification ») :

| Parcours | Étapes faites | Résultat attendu | Résultat vu | Preuve |
|---|---|---|---|---|

Puis : les commandes lancées et leur sortie (résumée, avec les lignes clés), ce qui n'a **pas** pu être vérifié et pourquoi, et ce qui t'a surpris. Les captures vont dans la PR (pièces jointes), pas dans le dépôt.
