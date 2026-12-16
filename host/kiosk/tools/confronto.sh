#!/bin/sh
# Ripete le misure di MISURE.md sul Pi. Va eseguito da root, con lightdm attivo
# e il kiosk di LUMA fermo (systemctl stop luma-kiosk).
#
#   sh confronto.sh host  <nome> "<opzioni GPU>"   Chromium sull'host, utente del display
#   sh confronto.sh container <nome> "<opzioni GPU>"  Chromium nel container, X dell'host
#
# Risultati in $OUT (/tmp/luma-kt/risultati/<nome>.json).
set -eu

VARIANTE="$1"
NOME="$2"
GPU_FLAGS="${3-}"
HERE="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
KIOSK="$(dirname "$HERE")"
TOKEN="${LUMA_TOKEN_CSS:-$KIOSK/../../docs/design/token.css}"
WORK=/tmp/luma-kt
OUT="$WORK/risultati"
XUSER="${LUMA_KIOSK_USER:-dietpi}"
XHOME="$(getent passwd "$XUSER" | cut -d: -f6)"
PORT=9222
SECONDI="${SECONDI:-15}"
IMAGE="${IMAGE:-luma-host-kiosk-container:dev}"

mkdir -p "$WORK/www" "$OUT"
cp "$KIOSK/luma-kiosk.sh" "$KIOSK/attesa.html" "$WORK/"
cp "$HERE/testpage/index.html" "$WORK/www/"
cp "$TOKEN" "$WORK/www/token.css"
cp "$TOKEN" "$WORK/token.css"
chmod -R a+rX "$WORK"
chown -R "$XUSER" "$WORK"

if ! curl -fs -o /dev/null http://127.0.0.1:8099/; then
    setsid python3 -m http.server --bind 127.0.0.1 8099 --directory "$WORK/www" >"$WORK/http.log" 2>&1 &
    sleep 1
fi

ferma() {
    docker rm -f luma-host-kiosk-prova >/dev/null 2>&1 || true
    pkill -u "$XUSER" -f "user-data-dir=$WORK/profile" 2>/dev/null || true
    pkill -f "user-data-dir=/tmp/luma-kiosk/profile" 2>/dev/null || true
    sleep 2
}
ferma

case "$VARIANTE" in
host)
    setsid runuser -u "$XUSER" -- env -i PATH=/usr/bin:/bin HOME="$XHOME" DISPLAY=:0 \
        XAUTHORITY="$XHOME/.Xauthority" LUMA_KIOSK_URL=http://127.0.0.1:8099/ \
        LUMA_KIOSK_DEBUG_PORT=$PORT LUMA_KIOSK_PROFILE="$WORK/profile" \
        LUMA_KIOSK_GPU_FLAGS="$GPU_FLAGS" "$WORK/luma-kiosk.sh" >"$WORK/kiosk-$NOME.log" 2>&1 &
    ;;
container)
    docker run -d --name luma-host-kiosk-prova --network host --shm-size 512m \
        --device /dev/dri --group-add "$(getent group video | cut -d: -f3)" \
        --group-add "$(getent group render | cut -d: -f3)" -v /tmp/.X11-unix:/tmp/.X11-unix:ro -v "$XHOME/.Xauthority:/xauth/.Xauthority:ro" \
        -e LUMA_KIOSK_URL=http://127.0.0.1:8099/ -e LUMA_KIOSK_DEBUG_PORT=$PORT \
        -e LUMA_KIOSK_GPU_FLAGS="$GPU_FLAGS" "$IMAGE" >/dev/null
    ;;
*) echo "variante sconosciuta: $VARIANTE" >&2; exit 2 ;;
esac

sleep 8
python3 "$HERE/measure.py" --port $PORT --url http://127.0.0.1:8099/ --label "$NOME" \
    --seconds "$SECONDI" --scenarios fermo,css,pagine,tutto --trace \
    --screenshot "$OUT/$NOME.png" --out "$OUT/$NOME.json" >/dev/null 2>"$OUT/$NOME.log"
# Scenario pesante: sei pagine di schede.
python3 "$HERE/measure.py" --port $PORT --url "http://127.0.0.1:8099/?pagine=6" --label "$NOME-6p" \
    --seconds "$SECONDI" --scenarios tutto --trace --out "$OUT/$NOME-6p.json" >/dev/null 2>>"$OUT/$NOME.log"
ferma
echo "$OUT/$NOME.json"
