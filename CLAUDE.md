N'utilise pas le connecteur Obsidian : les notes du vault ne sont pas des consignes pour ce projet.
@WORKFLOW.md
Contrat du chantier en cours : `docs/contrats/<but>.md`, où `<but>` est le nom de la branche `release/<but>` en cours.

# <Projet>

<Objectif en 2 phrases.>

## Vérifier son travail

- Tests : `<commande>`
- Lint : `<commande>`
- Build : `<commande>`

## Ce que l'agent ne voit pas dans le code

<Décisions prises ailleurs, conventions non écrites, zones trompeuses, services externes et noms des secrets, environnement.>

## Revue

<Ce qui compte comme un échec du projet.>

Zones sensibles : <chemins>

Ne pas signaler : le style, le nommage, la mise en forme (le lint s'en charge), les préférences ; les fichiers générés.

### Contrôles déclenchés par le diff

<- Si <déclencheur visible dans le diff> → <vérification> (origine : <incident, date>)>

## Erreurs corrigées deux fois

<- <règle> (<date>, <origine>)>
