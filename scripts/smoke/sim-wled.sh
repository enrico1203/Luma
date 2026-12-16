#!/bin/sh
# Controlla sim-wled sul broker dello stack: status online, risposta ai comandi
# su luma/led/api ed elenco degli effetti.
#
#   COMPOSE_CMD  comando compose dello stack
#   SECRETS_DIR  cartella dei segreti (per la password del backend)
set -eu

: "${COMPOSE_CMD:?serve COMPOSE_CMD}"
SECRETS_DIR="${SECRETS_DIR:-locale/secrets}"
BP="$(tr -d '\r\n' < "$SECRETS_DIR/mqtt_backend_password")"
fails=0
ok() { echo "ok    $1"; }
ko() { echo "ERR   $1${2:+ ($2)}"; fails=$((fails + 1)); }
ex() { $COMPOSE_CMD exec -T mqtt "$@"; }

status="$(ex mosquitto_sub -h 127.0.0.1 -u backend -P "$BP" -t luma/led/status -C 1 -W 5 2>/dev/null || true)"
if [ "$status" = online ]; then ok "luma/led/status è online (retained)"; else ko "luma/led/status è online" "$status"; fi

ex sh -c "mosquitto_sub -h 127.0.0.1 -u backend -P '$BP' -t 'luma/led/+' -v -W 6 > /tmp/wled-recv 2>&1 &"
sleep 1
ex mosquitto_pub -h 127.0.0.1 -u backend -P "$BP" -t luma/led/api \
    -m '{"on":true,"bri":178,"seg":[{"col":[[255,122,0]],"fx":67}]}'
sleep 6
recv="$(ex cat /tmp/wled-recv)"
case "$recv" in *"luma/led/g 178"*) ok "risposta g = 178" ;; *) ko "risposta g" "$recv" ;; esac
case "$recv" in *"luma/led/c #FF7A00"*) ok "risposta c = #FF7A00" ;; *) ko "risposta c" "$recv" ;; esac
case "$recv" in *"<fx>67</fx>"*) ok "risposta v con l'effetto 67" ;; *) ko "risposta v" "$recv" ;; esac

effects="$($COMPOSE_CMD exec -T sim-wled wget -q -O - http://127.0.0.1:8080/json/eff 2>/dev/null || true)"
case "$effects" in *'"id": 67, "name": "Colorwaves"'*) ok "elenco degli effetti con ID su /json/eff" ;; *) ko "elenco degli effetti" "$(echo "$effects" | head -c 200)" ;; esac

# Caduta della connessione: il broker pubblica il testamento "offline".
ex sh -c "mosquitto_sub -h 127.0.0.1 -u backend -P '$BP' -t luma/led/status -v -W 20 > /tmp/wled-lwt 2>&1 &"
sleep 1
$COMPOSE_CMD exec -T sim-wled wget -q -O - --post-data '' http://127.0.0.1:8080/sim/drop >/dev/null 2>&1 || true
sleep 19
lwt="$(ex cat /tmp/wled-lwt)"
case "$lwt" in *"luma/led/status offline"*"luma/led/status online"*) ok "testamento offline e ritorno online" ;; *) ko "testamento offline e ritorno online" "$lwt" ;; esac

if [ "$fails" -gt 0 ]; then echo "sim-wled: $fails controlli falliti"; exit 1; fi
echo "sim-wled: tutto a posto"
