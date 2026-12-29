#!/bin/sh
# Prova i permessi del broker (contracts/mqtt.md) con i client di sviluppo
# creati da mqtt/seed.dev.txt. I comandi girano dentro il container mqtt.
# I permessi dei nodi li crea il backend e li prova backend/tests/test_mqtt_integration.py.
#
# Uso: MQTT_EXEC="docker compose -p luma exec -T mqtt" SECRETS_DIR=locale/secrets scripts/smoke/mqtt-acl.sh
set -eu

: "${MQTT_EXEC:?serve MQTT_EXEC, per esempio: docker compose exec -T mqtt}"
SECRETS_DIR="${SECRETS_DIR:-locale/secrets}"

BP="$(tr -d '\r\n' < "$SECRETS_DIR/mqtt_backend_password")"
WP="$(tr -d '\r\n' < "$SECRETS_DIR/mqtt-clients/wled")"
fails=0

ex() {
    # shellcheck disable=SC2086 # MQTT_EXEC è un comando con argomenti
    $MQTT_EXEC "$@"
}
ok() { echo "ok    $1"; }
ko() { echo "ERR   $1"; fails=$((fails + 1)); }

pub() { ex mosquitto_pub -h 127.0.0.1 -u "$1" -P "$2" -t "$3" -m "$4" -q 1 >/dev/null 2>&1; }

expect_pub() {
    if pub "$2" "$3" "$4" "$5"; then ok "$1"; else ko "$1"; fi
}
expect_refused_conn() {
    if ex mosquitto_pub -h 127.0.0.1 "$@" -t luma/x -m 1 >/dev/null 2>&1; then
        ko "connessione rifiutata ($*)"
    else
        ok "connessione rifiutata ($*)"
    fi
}

# Il backend ascolta tutto luma/# e registra cosa arriva davvero.
ex sh -c "rm -f /tmp/acl-recv; mosquitto_sub -h 127.0.0.1 -u backend -P '$BP' -i acl-test-backend -t 'luma/#' -v -W 5 > /tmp/acl-recv 2>&1 &"
sleep 1

expect_pub "wled scrive luma/led/g" wled "$WP" luma/led/g 128
expect_pub "backend scrive config/set" backend "$BP" luma/nodes/n1/config/set '{"rev":2}'

# Pubblicazioni vietate: con QoS 1 il broker le scarta in silenzio, quindi si
# controlla che il backend non le abbia ricevute.
pub wled "$WP" luma/nodes/n1/telemetry VIETATO-nodo || true
pub wled "$WP" luma/gateways/n1/peers VIETATO-ponte || true

expect_refused_conn
expect_refused_conn -u wled -P password-sbagliata

# wled legge i propri comandi (retained) e non i messaggi dei nodi.
ex mosquitto_pub -h 127.0.0.1 -u backend -P "$BP" -t luma/led/prova -r -m prova >/dev/null 2>&1
got="$(ex mosquitto_sub -h 127.0.0.1 -u wled -P "$WP" -t luma/led/prova -C 1 -W 3 2>/dev/null || true)"
if [ "$got" = prova ]; then ok "wled legge luma/led"; else ko "wled legge luma/led"; fi
ex mosquitto_pub -h 127.0.0.1 -u backend -P "$BP" -t luma/led/prova -r -n >/dev/null 2>&1

ex mosquitto_pub -h 127.0.0.1 -u backend -P "$BP" -t luma/nodes/prova/state -r -m prova >/dev/null 2>&1
got="$(ex mosquitto_sub -h 127.0.0.1 -u wled -P "$WP" -t 'luma/nodes/#' -C 1 -W 2 2>/dev/null || true)"
if [ -z "$got" ]; then ok "wled non legge luma/nodes"; else ko "wled non legge luma/nodes"; fi
ex mosquitto_pub -h 127.0.0.1 -u backend -P "$BP" -t luma/nodes/prova/state -r -n >/dev/null 2>&1

sleep 4
recv="$(ex cat /tmp/acl-recv)"
case "$recv" in *"luma/led/g 128"*) ok "il backend riceve luma/led/g" ;; *) ko "il backend riceve luma/led/g" ;; esac
case "$recv" in
    *VIETATO*) ko "nessuna pubblicazione vietata arriva al backend: $(echo "$recv" | grep VIETATO | tr '\n' ' ')" ;;
    *) ok "nessuna pubblicazione vietata arriva al backend" ;;
esac

if [ "$fails" -gt 0 ]; then
    echo "mqtt-acl: $fails controlli falliti"
    exit 1
fi
echo "mqtt-acl: tutto a posto"
