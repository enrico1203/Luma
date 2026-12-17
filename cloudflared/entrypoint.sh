#!/bin/sh
# Avvio di cloudflared per LUMA.
#
# Il token del tunnel lo scrive il backend su un volume condiviso. Lo script lo
# aspetta, avvia il tunnel e termina se il token cambia o se cloudflared esce:
# a riavviare il container, con attese crescenti, ci pensa Docker.
#
# Parte come root solo per i permessi della cartella, poi gira come cloudflared.
set -eu

TOKEN_FILE="${LUMA_TUNNEL_TOKEN_FILE:-/run/luma-tunnel/token}"
TOKEN_DIR="$(dirname "$TOKEN_FILE")"

if [ "$(id -u)" = 0 ]; then
    # Il backend scrive qui perché ha il gruppo 65532. Con il bit setgid anche
    # il file del token prende quel gruppo.
    mkdir -p "$TOKEN_DIR"
    chown 65532:65532 "$TOKEN_DIR"
    chmod 2770 "$TOKEN_DIR"
    exec su-exec 65532:65532 "$0"
fi

trap 'kill $(jobs -p) 2>/dev/null; exit 0' TERM INT
# I segnali interrompono "wait", non "sleep".
pausa() { sleep 5 & wait $!; }

[ -s "$TOKEN_FILE" ] || echo "luma-cloudflared: in attesa del token in $TOKEN_FILE"
until [ -s "$TOKEN_FILE" ]; do pausa; done

token="$(cat "$TOKEN_FILE")"
cloudflared tunnel --no-autoupdate --metrics 0.0.0.0:20241 run --token-file "$TOKEN_FILE" &
tunnel=$!
while kill -0 "$tunnel" 2>/dev/null && [ "$(cat "$TOKEN_FILE" 2>/dev/null)" = "$token" ]; do pausa; done

echo "luma-cloudflared: tunnel fermo o token cambiato, il container riparte"
kill "$tunnel" 2>/dev/null || true
wait "$tunnel" || true
exit 1
