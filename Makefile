# Comandi principali di LUMA. Elenco: make help
#
# Le variabili si possono passare sulla riga di comando o mettere in .env,
# per esempio: make sync LUMA_DEV_HOST=luma-hub LUMA_DEV_DIR=/root/luma-dev/mio

SHELL := /bin/sh
COMPOSE ?= docker compose
PROJECT ?= luma
BASE := -p $(PROJECT) -f compose.yaml
DEV := $(BASE) -f compose.dev.yaml

# I simulatori scritti in altre cartelle si accendono solo se esistono.
DEV_PROFILES := $(if $(wildcard simulators/sim_hostd/Dockerfile),--profile hostd) \
                $(if $(wildcard simulators/sim_node/Dockerfile),--profile nodi)

SHELLCHECK_IMAGE ?= koalaman/shellcheck-alpine:stable
CADDY_IMAGE ?= caddy:2.11.9-alpine
PYTHON_VERSION ?= 3.15

.PHONY: help env secrets secrets-dev up down dev dev-down logs ps config build \
        test test-infra lint shellcheck caddy-validate sim-wled-test secrets-check sync

help:
	@echo "make up            avvia lo stack dell'hub (compose.yaml)"
	@echo "make down          ferma lo stack dell'hub"
	@echo "make dev           avvia lo stack con i simulatori (compose.dev.yaml)"
	@echo "make dev-down      ferma lo stack di sviluppo e ne cancella i volumi"
	@echo "make logs          segue i registri"
	@echo "make test          controlli dell'infrastruttura e test dei simulatori (serve Docker)"
	@echo "make test-infra    prova completa sullo stack di sviluppo avviato (make dev)"
	@echo "make secrets       crea i segreti mancanti in LUMA_SECRETS_DIR"
	@echo "make secrets-check cerca segreti e indirizzi privati nei file"
	@echo "make sync          copia la repository sul Raspberry (LUMA_DEV_HOST, LUMA_DEV_DIR)"

.env:
	cp .env.example .env
	@echo "creato .env da .env.example: controllalo"

env: .env

secrets: .env
	sh scripts/gen-secrets.sh

secrets-dev: .env
	sh scripts/gen-secrets.sh --dev

up: secrets
	$(COMPOSE) $(BASE) up -d --build

down:
	$(COMPOSE) $(BASE) down

dev: secrets-dev
	$(COMPOSE) $(DEV) $(DEV_PROFILES) up -d --build

dev-down:
	$(COMPOSE) $(DEV) --profile hostd --profile nodi down -v

logs:
	$(COMPOSE) $(DEV) $(DEV_PROFILES) logs -f --tail=100

ps:
	$(COMPOSE) $(DEV) $(DEV_PROFILES) ps

config:
	$(COMPOSE) $(BASE) config --quiet
	$(COMPOSE) $(DEV) --profile hostd --profile nodi config --quiet
	@echo "compose: configurazione valida"

build:
	$(COMPOSE) $(DEV) $(DEV_PROFILES) build

lint: shellcheck caddy-validate config

shellcheck:
	docker run --rm -e LANG=C.UTF-8 -v "$(CURDIR):/mnt" -w /mnt $(SHELLCHECK_IMAGE) \
		shellcheck -x scripts/*.sh scripts/smoke/*.sh mqtt/*.sh cloudflared/*.sh \
		simulators/sim_camera/*.sh web/build-frontend.sh

caddy-validate:
	docker run --rm -v "$(CURDIR)/web/Caddyfile:/etc/caddy/Caddyfile:ro" $(CADDY_IMAGE) \
		caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile

sim-wled-test:
	docker run --rm -v "$(CURDIR)/simulators/sim_wled:/src" -w /src python:$(PYTHON_VERSION)-alpine \
		sh -c "pip install -q --root-user-action=ignore '.[test]' && python -m pytest -q -p no:cacheprovider"

test: lint sim-wled-test

test-infra:
	PROJECT=$(PROJECT) sh scripts/test-infra.sh

secrets-check:
	sh scripts/check-secrets.sh --dir

sync:
	sh scripts/dev-sync.sh
