# Contrat — chantier `debit-adaptatif`

Écrit le 2026-12-05 à partir des consignes d'Axel (session du déploiement).

**But.** Le scraper accélère progressivement tant qu'il a du retard et cesse d'accélérer (puis ralentit) quand il n'en a plus. Le rattrapage des anciennes annonces compte d'abord comme du retard ; au premier blocage de Vinted, il ne compte plus ; à un second blocage, le scraper s'arrête.

**Pourquoi.** Le test d'endurance IPv6 (2026-12-05, `docs/experiences.md`) montre qu'une IP du VPS tient au moins 6 req/s sans refus, alors que la production est bridée à 1 req/s. Axel veut les données de ventes (anciennes annonces) au plus vite, sans payer de proxy, mais sans se faire bannir : l'escalade (retirer le rattrapage, puis s'arrêter) borne le risque.

**Contraintes.**
- Désactivé par défaut (aucun changement de comportement sans configuration) ; réglages dans `.env`.
- Le plancher de l'intervalle par proxy ne descend jamais sous une limite dure configurée.
- Un 429/403 continue de faire ralentir immédiatement le proxy (AIMD et cooldown existants).
- L'arrêt sur blocage laisse le processus en vie (Docker ne le relance pas) et survit aux redémarrages ; seul Axel le lève.
- Aucune requête vers le vrai Vinted dans les tests.

**Exclu.** Utiliser l'IPv6 du VPS comme second proxy, les proxies maison, toute autre partie du chantier qu'Axel lance dans une autre session.

**Fini quand.**
1. `uv run pytest -q`, ruff, mypy, `make e2e` verts (CI `verifier` et `e2e`).
2. Test : avec du retard (nouveautés ou rattrapage), le plancher descend par paliers jusqu'à la limite dure et pas en dessous ; sans retard, il remonte jusqu'à `VSCAN_PROXY_INTERVAL_MIN_S`.
3. Test : un premier blocage (seuil de refus atteint) fait passer au niveau 1 ; le rattrapage seul ne fait plus accélérer.
4. Test : un second blocage arrête le scraper (plus aucune requête, processus vivant, état `halted_blocked`), et un redémarrage reste arrêté.
5. Chaque test cité comme preuve échoue quand on retire le code visé (mutation).

**Budget.** Pas de plafond fixé par Axel.

**Revenir vers Axel si :** changement de la configuration de production, déploiement, ou modification des seuils par défaut proposés.
