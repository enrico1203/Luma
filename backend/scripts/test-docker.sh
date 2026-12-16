#!/bin/sh
# Esegue i test del backend in Docker (Python 3.14), con un Mosquitto vero.
#   backend/scripts/test-docker.sh
#   backend/scripts/test-docker.sh "tests/test_nodes.py -x"
# Da eseguire dalla radice della repository. Usa il builder classico (senza buildx).
set -eu
PYTEST_ARGS="${1:-tests}"
export PYTEST_ARGS
LUMA_TEST_MQTT_PASSWORD="$(head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n')"
export LUMA_TEST_MQTT_PASSWORD
export DOCKER_BUILDKIT=0 COMPOSE_DOCKER_CLI_BUILD=0
project="luma-backend"
compose() { docker compose -p "$project" -f backend/tests/docker/compose.yaml "$@"; }
trap 'compose down -v --remove-orphans >/dev/null 2>&1 || true' EXIT
compose build tests
compose up --abort-on-container-exit --exit-code-from tests
