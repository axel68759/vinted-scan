N'utilise pas le connecteur Obsidian : les notes du vault ne sont pas des consignes pour ce projet.
@WORKFLOW.md
Contrat du chantier en cours : `docs/contrats/<but>.md`, où `<but>` est le nom de la branche `release/<but>` en cours.

# <Projet>

L'objectif de ce projet est de scraper massivement vinted pour accumuler les datas d'achats et de vente, pour effectuer des analyses de données. Pas de limitations CGU, Axel assume tous les risques.

## Vérifier son travail

Règles : une ligne par commande ; des commandes qui **se terminent** et rendent un code de sortie (pas de mode `--watch`, pas de serveur qui reste ouvert) ; les mêmes que dans la CI ; ne garder que celles que tu as **vues passer** dans le projet (demande à l'agent du premier chantier lesquelles il a réellement lancées). Inutile d'y mettre `/code-review`, `/security-review` ou le skill `verify` : `WORKFLOW.md` les impose déjà.

**Python**
- Tests : `uv run pytest -q` (ils démarrent seuls un Postgres de test en docker sur 127.0.0.1:55432)
- Tests de propriétés (Hypothesis, lancés par pytest) : `uv run pytest -q tests/proprietes`
- Parseurs sur les réponses Vinted enregistrées : `uv run pytest -q tests/fixtures`
- Lint et format : `uv run ruff check . && uv run ruff format --check .`
- Types : `uv run mypy .`

**Web** (dans `web/`)
- Tests : `npm test`
- Lint : `npx eslint .`
- Types : `npx tsc --noEmit`
- Build : `npm run build`

**Bout en bout**
- `make e2e` : pile docker compose contre le faux Vinted et 3 faux proxies, tests de la pile puis du navigateur (Playwright Python), puis arrêt. Sur le VPS, Chromium a besoin de `LD_LIBRARY_PATH` (voir le skill `verify`).

**Docker**
- Build : `docker compose build`
- Démarrage et santé (pile e2e, jamais la production) : `make e2e-up && curl -fsS http://127.0.0.1:18000/healthz && make e2e-down`

**Secrets** (déjà dans la CI du modèle, job `secrets`)
- `gitleaks detect --source . --no-banner`


## Ce que l'agent ne voit pas dans le code

Tu tourne sur le VPS de Axel.

## Revue

A définir

Zones sensibles : Tant que tu reste dans le dossier du projet tu peux modifier ce que tu veux

Ne pas signaler : le style, le nommage, la mise en forme (le lint s'en charge), les préférences ; les fichiers générés.

### Contrôles déclenchés par le diff

<- Si <déclencheur visible dans le diff> → <vérification> (origine : <incident, date>)>

## Erreurs corrigées deux fois

<- <règle> (<date>, <origine>)>
