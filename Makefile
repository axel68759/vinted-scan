# Commandes de vérification (à reprendre dans « Vérifier son travail » du CLAUDE.md et dans la CI).
UV ?= $(shell command -v uv || echo $(HOME)/.local/bin/uv)
TEST_DB ?= vscan-test-db
E2E = POSTGRES_PASSWORD=vscan-e2e docker compose -f docker-compose.yml -f docker-compose.e2e.yml -p vscan-e2e
export VSCAN_TEST_ADMIN_DSN ?= postgresql://vscan:vscan@localhost:55432/postgres

.PHONY: install test test-py test-web lint fmt build up down e2e e2e-up e2e-down e2e-test e2e-browser test-db

install:
	$(UV) sync
	cd web && npm ci

test-db:
	@docker inspect $(TEST_DB) >/dev/null 2>&1 || docker run -d --name $(TEST_DB) \
		-e POSTGRES_USER=vscan -e POSTGRES_PASSWORD=vscan -p 127.0.0.1:55432:5432 postgres:16-alpine >/dev/null
	@docker start $(TEST_DB) >/dev/null
	@for i in $$(seq 1 30); do docker exec $(TEST_DB) pg_isready -U vscan >/dev/null 2>&1 && exit 0; sleep 1; done; \
		echo "postgres de test indisponible"; exit 1

test: test-py test-web

test-py: test-db
	$(UV) run pytest -q

test-web:
	cd web && npm run -s test

lint:
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	$(UV) run mypy .
	cd web && npm run -s lint

fmt:
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

build:
	cd web && npm run -s build
	docker compose --env-file .env.example build

up:
	docker compose up -d --build

down:
	docker compose down

# Bout en bout : pile complète contre le faux Vinted et les faux proxies, puis Playwright.
e2e-up:
	mkdir -p artifacts
	@# Repart d'une pile vide : un run interrompu laisserait sa base (et fausserait le test 3).
	$(E2E) down -v --remove-orphans
	$(E2E) build
	@start=$$(date +%s); $(E2E) up -d --wait --wait-timeout 120 || exit 1; \
		echo $$(( $$(date +%s) - start )) > artifacts/e2e-up-seconds; \
		echo "pile e2e saine en $$(cat artifacts/e2e-up-seconds) s"

e2e-down:
	$(E2E) logs --no-color > artifacts/e2e-compose.log 2>&1 || true
	$(E2E) down -v

# Navigateur des tests du dashboard (une fois par machine ; en CI : --with-deps).
e2e-browser:
	$(UV) run playwright install chromium

e2e: e2e-up
	$(UV) run pytest -q -m e2e tests/e2e; status=$$?; $(MAKE) e2e-down; exit $$status

# Le même parcours, mais en laissant la pile e2e ouverte (débogage) : make e2e-up puis
# make e2e-test, et make e2e-down à la fin.
e2e-test:
	$(UV) run pytest -q -m e2e tests/e2e
