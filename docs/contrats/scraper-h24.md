# Contrat — scraper-h24

Écrit avec Axel le 2026-12-05 (plan mode). Le but est figé, le chemin est libre.

**But.** Un scraper vinted.fr qui tourne en continu (docker compose, redémarrage auto) et alimente une base Postgres avec les annonces du flux des nouveautés et des catégories ; un dashboard privé montre en direct l'état du scraper (logs, débit, erreurs, proxies, couverture) et les données (stats de marché, bonnes affaires, explorateur d'annonces).

**Pourquoi.** Usage achat-revente et veille de marché. Vinted bloque vite (Datadome, 429, 403) : la robustesse (rotation des proxies, backoff, reprise) compte plus que la vitesse brute. Le dashboard n'est pas exposé sur Internet.

**Contraintes.**
- Python 3.12+ (uv), FastAPI, Postgres 16, React + Vite + TypeScript ; tout en docker compose.
- Proxies et secrets uniquement via `.env` (jamais commité, `.env.example` fourni) ; aucune URL de proxy dans les logs (masquée).
- Débit adaptatif par proxy (cooldown sur 429/403), jamais de boucle de relance sans backoff.
- Données personnelles minimales : on garde l'id numérique du vendeur, pas de pseudo, photo de profil ni localisation fine.
- Dashboard lié à `127.0.0.1` / interface Tailscale uniquement.
- CI sans réseau vers Vinted : tests sur réponses enregistrées et un faux serveur Vinted.

**Exclu (backlog).** Alertes push (Discord/Telegram), autres pays, suivi des ventes (revisite des annonces pour détecter « vendu »), achat automatique, multi-utilisateur.

**Fini quand** (chaque point vérifié par une commande) :
1. `make test` vert : unitaires + propriétés (parsing, upsert idempotent, découpage des tranches de prix) + e2e.
2. `make lint` propre (ruff + mypy côté Python, eslint + tsc côté web).
3. `docker compose up` démarre postgres, scraper, api+web ; healthchecks verts en < 60 s.
4. E2E contre le faux serveur Vinted : après 2 min, ≥ 1 000 annonces en base, 0 doublon (`SELECT id, count(*) … HAVING count(*) > 1` vide).
5. Résilience : le faux serveur renvoie 429/403 sur un proxy → le proxy passe en cooldown, le scraper continue sur les autres, l'événement est visible dans les logs live ; `docker kill scraper` → redémarré et reprend son curseur (pas de re-balayage complet).
6. Logs : sortie JSON structurée (stdout) + flux live dans le dashboard (SSE) avec filtres niveau/composant ; test Playwright qui voit une ligne arriver en < 5 s.
7. Dashboard : pages Vue d'ensemble, Live, Proxies, Couverture, Marché, Bonnes affaires, Annonces, toutes rendues sans erreur console (Playwright + captures).
8. Bonnes affaires : test qui vérifie qu'une annonce à < X % de la médiane de son groupe (catégorie × marque × état, n ≥ seuil) est listée, et pas une annonce d'un groupe trop petit.
9. Run réel court (avec les proxies d'Axel, en local, 15 min) : taux de succès des requêtes et annonces/min rapportés dans la PR finale.

**Revenir vers Axel si :** déploiement sur le VPS (fait avec lui), choix sur les données personnelles, ajout d'un service payant, changement du but, modification de la CI / `CLAUDE.md` / `.claude/` (je propose le contenu, il committe).

**Budget.** Pas de plafond de temps fixé par Axel : suivre le workflow.
