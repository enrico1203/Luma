#!/bin/sh
# Prova i permessi del broker (contracts/mqtt.md) con i client di sviluppo
# creati da mqtt/seed.dev.txt. I comandi girano dentro il container mqtt.
#
# Uso: MQTT_EXEC="docker compose -p luma exec -T mqtt" SECRETS_DIR=locale/secrets scripts/smoke/mqtt-acl.sh
set -eu

: "${MQTT_EXEC:?serve MQTT_EXEC, per esempio: docker compose exec -T mqtt}"
SECRETS_DIR="${SECRETS_DIR:-locale/secrets}"

BP="$(tr -d '\r\n' < "$SECRETS_DIR/mqtt_backend_password")"
WP="$(tr -d '\r\n' < "$SECRETS_DIR/mqtt-clients/wled")"
NP="$(tr -d '\r\n' < "$SECRETS_DIR/mqtt-clients/n1")"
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
ex sh -c "rm -f /tmp/acl-recv; mosquitto_sub -h 127.0.0.1 -u backend -P '$BP' -i acl-test-backend -t 'luma/#' -v -W 8 > /tmp/acl-recv 2>&1 &"
sleep 1

expect_pub "wled scrive luma/led/g" wled "$WP" luma/led/g 128
expect_pub "n1 scrive la propria telemetria" n1 "$NP" luma/nodes/n1/telemetry '{"seq":1}'
expect_pub "n1 scrive per conto di n2 (ponte)" n1 "$NP" luma/nodes/n2/telemetry '{"seq":1,"via":{"gateway":"n1"}}'
expect_pub "n1 scrive config/applied" n1 "$NP" luma/nodes/n1/config/applied '{"rev":1,"ok":true}'
expect_pub "n1 scrive le statistiche del ponte" n1 "$NP" luma/gateways/n1/stats '{"rx":1}'

# Pubblicazioni vietate: con QoS 1 il broker le scarta in silenzio, quindi si
# controlla che il backend non le abbia ricevute.
pub n1 "$NP" luma/nodes/n1/config/set VIETATO-config-set || true
pub n1 "$NP" luma/nodes/n1/cmd VIETATO-cmd || true
pub n1 "$NP" luma/gateways/n1/peers VIETATO-peers || true
pub n1 "$NP" luma/nodes/n3/telemetry VIETATO-altro-nodo || true
pub wled "$WP" luma/nodes/n1/telemetry VIETATO-wled || true

expect_refused_conn
expect_refused_conn -u wled -P password-sbagliata

expect_pub "backend scrive config/set" backend "$BP" luma/nodes/n1/config/set '{"rev":2}'

# n1 deve poter leggere config/set (retained) e non luma/led.
ex mosquitto_pub -h 127.0.0.1 -u backend -P "$BP" -t luma/nodes/n1/config/set -r -m '{"rev":3}' >/dev/null 2>&1
got="$(ex mosquitto_sub -h 127.0.0.1 -u n1 -P "$NP" -t luma/nodes/n1/config/set -C 1 -W 3 2>/dev/null || true)"
case "$got" in *'"rev":3'*) ok "n1 legge la propria config/set" ;; *) ko "n1 legge la propria config/set" ;; esac
ex mosquitto_pub -h 127.0.0.1 -u backend -P "$BP" -t luma/nodes/n1/config/set -r -n >/dev/null 2>&1

ex mosquitto_pub -h 127.0.0.1 -u backend -P "$BP" -t luma/led/c -r -m '#FF0000' >/dev/null 2>&1
got="$(ex mosquitto_sub -h 127.0.0.1 -u n1 -P "$NP" -t 'luma/led/#' -C 1 -W 2 2>/dev/null || true)"
if [ -z "$got" ]; then ok "n1 non legge luma/led"; else ko "n1 non legge luma/led"; fi
ex mosquitto_pub -h 127.0.0.1 -u backend -P "$BP" -t luma/led/c -r -n >/dev/null 2>&1

sleep 8
recv="$(ex cat /tmp/acl-recv)"
for want in "luma/led/g 128" "luma/nodes/n1/telemetry" "luma/nodes/n2/telemetry" "luma/gateways/n1/stats"; do
    case "$recv" in *"$want"*) ok "il backend riceve $want" ;; *) ko "il backend riceve $want" ;; esac
done
case "$recv" in
    *VIETATO*) ko "nessuna pubblicazione vietata arriva al backend: $(echo "$recv" | grep VIETATO | tr '\n' ' ')" ;;
    *) ok "nessuna pubblicazione vietata arriva al backend" ;;
esac

if [ "$fails" -gt 0 ]; then
    echo "mqtt-acl: $fails controlli falliti"
    exit 1
fi
echo "mqtt-acl: tutto a posto"
