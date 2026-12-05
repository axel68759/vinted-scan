---
name: carte-architecture
description: Produire la carte d'architecture du chantier avec Floorplan et la committer dans docs/architecture/. À lancer une fois par chantier, au moment de la PR finale release/<but> vers main, par un agent qui n'a pas écrit le code.
---

# Carte d'architecture d'un chantier

Ce skill est lancé par un agent neuf, qui n'a pas travaillé sur le chantier. Si tu as écrit du code de ce chantier, lance-le dans un sous-agent neuf.

## 1. Lire ce qui était demandé

Avant de lancer Floorplan, lis :

1. le contrat : `docs/contrats/<but>.md`, où `<but>` est le nom de la branche `release/<but>` ;
2. la liste des PR mergées dans `release/<but>` : titre, description, issue liée.

C'est de là que doivent venir les explications « ce qui était demandé » de la vue « Recent work », pas de la mémoire d'un agent.

## 2. Vérifier Floorplan

- Le plugin Floorplan doit être installé sur la machine (Node.js 18 ou plus). S'il ne l'est pas, ne l'installe pas toi-même : écris-le dans la PR finale et arrête-toi.
- Si Floorplan propose d'écrire dans `CLAUDE.local.md`, refuse : le projet n'a qu'un `CLAUDE.md`, écrit par Axel.

## 3. Générer la carte

1. Se placer sur la branche `release/<but>` à jour.
2. Demander à Floorplan « Update the floorplan » (ou « Make me a floorplan of this app » s'il n'y a pas encore de carte).
3. Quand il écrit les notes de « Recent work », lui donner le contrat et la liste des PR comme « ce qui était demandé ».
4. Exporter la carte en un seul fichier HTML (export `<projet>-map.html` de Floorplan).

Le dossier `floorplan/` est ignoré par git : ne le committe pas.

## 4. Committer l'export

- Copier l'export dans `docs/architecture/<but>.html`.
- Le committer sur `release/<but>` : `docs: carte d'architecture <but>`.
- Ajouter le lien vers ce fichier dans la description de la PR finale.

## 5. Rendre

Le chemin du fichier, le nombre de cartes de « Recent work » allumées, et ce qui t'a surpris dans la carte (un lien inattendu, une partie qui a beaucoup grossi, un module qui semble mort). Floorplan détecte les liens par motifs : signale ce qui paraît manquer plutôt que de le présenter comme sûr.
