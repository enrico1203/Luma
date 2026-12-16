#!/bin/sh
# Prova completa dell'infrastruttura su uno stack di sviluppo avviato
# (make dev). Esegue tutti gli script di scripts/smoke.
#
#   PROJECT        nome del progetto compose (luma)
#   COMPOSE_FILES  file compose separati da spazi (compose.yaml compose.dev.yaml)
#   KIOSK_URL, LAN_URL, ECHO_PATH, BODY_LIMIT_MB: vedi smoke/web-routes.sh
set -eu

cd "$(dirname "$0")/.."
# shellcheck source=scripts/lib.sh
. scripts/lib.sh
load_env

PROJECT="${PROJECT:-luma}"
COMPOSE_FILES="${COMPOSE_FILES:-compose.yaml compose.dev.yaml}"
COMPOSE_CMD="docker compose -p $PROJECT"
for f in $COMPOSE_FILES; do COMPOSE_CMD="$COMPOSE_CMD -f $f"; done
export COMPOSE_CMD
export SECRETS_DIR="${LUMA_SECRETS_DIR:-./locale/secrets}"
export KIOSK_URL="${KIOSK_URL:-http://127.0.0.1:${LUMA_KIOSK_PORT:-8081}}"
export LAN_URL="${LAN_URL:-http://127.0.0.1:${LUMA_HTTP_PORT:-80}}"
export CONSOLE_HOST="${LUMA_CONSOLE_HOST:-luma.nuvola.zip}"
export API_HOST="${LUMA_API_HOST:-lumaapi.nuvola.zip}"
export TUNNEL_VOLUME="${PROJECT}_tunnel"
export MQTT_EXEC="$COMPOSE_CMD exec -T mqtt"

failed=""
run() {
    echo "== $1"
    if sh "scripts/smoke/$1.sh"; then :; else failed="$failed $1"; fi
}

echo "== stato dei servizi"
$COMPOSE_CMD ps --format 'table {{.Service}}\t{{.Status}}'

run mqtt-acl
run web-routes
run tunnel-wait
if $COMPOSE_CMD ps --services --status running | grep -qx sim-wled; then run sim-wled; fi
if $COMPOSE_CMD ps --services --status running | grep -qx sim-camera; then run media; fi

if [ -n "$failed" ]; then
    echo "test-infra: falliti:$failed"
    exit 1
fi
echo "test-infra: tutto a posto"
