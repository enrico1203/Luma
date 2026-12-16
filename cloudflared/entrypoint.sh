#!/bin/sh
# Avvio di cloudflared per LUMA.
#
# Il token del tunnel lo scrive il backend (prima accensione o console) in
# LUMA_TUNNEL_TOKEN_FILE, su un volume condiviso. Finché il file non c'è il
# servizio resta in attesa e lo segnala una volta sola nel registro. Quando il
# file cambia o sparisce, cloudflared viene fermato e riavviato con il nuovo
# token.
#
# Parte come root solo per sistemare i permessi della cartella del token, poi
# tutto gira come utente cloudflared (65532).
set -eu

TOKEN_FILE="${LUMA_TUNNEL_TOKEN_FILE:-/run/luma-tunnel/token}"
TOKEN_DIR="$(dirname "$TOKEN_FILE")"
METRICS="${LUMA_CLOUDFLARED_METRICS:-0.0.0.0:20241}"
POLL_S="${LUMA_TUNNEL_POLL_S:-5}"
STATE_FILE="${LUMA_TUNNEL_STATE_FILE:-/tmp/luma-tunnel-state}"
RUN_AS=65532

log() { echo "luma-cloudflared: $*"; }

if [ "$(id -u)" = 0 ]; then
    # Cartella scrivibile dal gruppo 65532 (il backend lo ha come gruppo
    # aggiuntivo). Il bit setgid fa ereditare il gruppo al file del token.
    mkdir -p "$TOKEN_DIR"
    chown "$RUN_AS:$RUN_AS" "$TOKEN_DIR"
    chmod 2770 "$TOKEN_DIR"
    exec su-exec "$RUN_AS:$RUN_AS" "$0" "$@"
fi

child=""
stopping=0

stop_child() {
    if [ -n "$child" ] && kill -0 "$child" 2>/dev/null; then
        kill -TERM "$child" 2>/dev/null || true
        wait "$child" 2>/dev/null || true
    fi
    child=""
}

on_term() {
    stopping=1
    log "arresto"
    stop_child
    exit 0
}
trap on_term TERM INT

set_state() { printf '%s\n' "$1" > "$STATE_FILE"; }

# Attesa interrompibile dai segnali.
pause() {
    sleep "$1" &
    wait $! 2>/dev/null || true
}

token_sum() {
    sha256sum "$TOKEN_FILE" 2>/dev/null | cut -d' ' -f1
}

token_ready() {
    [ -s "$TOKEN_FILE" ] && [ -r "$TOKEN_FILE" ]
}

last_msg=""
say_once() {
    if [ "$last_msg" != "$1" ]; then
        log "$1"
        last_msg="$1"
    fi
}

backoff=5
while [ "$stopping" = 0 ]; do
    if ! token_ready; then
        set_state waiting
        if [ -e "$TOKEN_FILE" ] && [ -s "$TOKEN_FILE" ]; then
            say_once "il file del token esiste ma non è leggibile dall'utente $RUN_AS: $TOKEN_FILE"
        else
            say_once "in attesa del token del tunnel in $TOKEN_FILE"
        fi
        pause "$POLL_S"
        continue
    fi

    sum="$(token_sum)"
    say_once "token trovato, avvio del tunnel"
    set_state starting
    cloudflared tunnel --no-autoupdate --metrics "$METRICS" --loglevel "${LUMA_CLOUDFLARED_LOGLEVEL:-info}" \
        run --token-file "$TOKEN_FILE" &
    child=$!
    started_at="$(date +%s)"
    set_state running

    while [ "$stopping" = 0 ]; do
        pause "$POLL_S"
        if ! kill -0 "$child" 2>/dev/null; then
            wait "$child" 2>/dev/null && rc=0 || rc=$?
            child=""
            # Un tunnel rimasto su a lungo riparte subito, uno che cade
            # all'avvio (token sbagliato) aspetta sempre di più, fino a 5 minuti.
            if [ $(( $(date +%s) - started_at )) -gt 300 ]; then backoff=5; fi
            set_state failed
            say_once "cloudflared si è fermato (codice $rc), nuovo tentativo tra ${backoff}s"
            pause "$backoff"
            backoff=$(( backoff * 2 )); [ "$backoff" -le 300 ] || backoff=300
            last_msg=""
            break
        fi
        if [ "$(token_sum)" != "$sum" ]; then
            log "token cambiato o rimosso, riavvio del tunnel"
            stop_child
            backoff=5
            last_msg=""
            break
        fi
    done
done
