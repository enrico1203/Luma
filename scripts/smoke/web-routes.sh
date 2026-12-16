#!/bin/sh
# Prova gli ascoltatori di Caddy (servizio web) su uno stack avviato.
#
# Variabili:
#   COMPOSE_CMD   comando compose dello stack (es. "docker compose -p luma -f compose.yaml")
#   KIOSK_URL     ascoltatore del kiosk dall'host (http://127.0.0.1:8081)
#   LAN_URL       ascoltatore di casa dall'host (http://127.0.0.1:80)
#   CONSOLE_HOST, API_HOST  nomi pubblici (luma.nuvola.zip, lumaapi.nuvola.zip)
#   ECHO_PATH     facoltativo: percorso del backend che risponde con le
#                 intestazioni ricevute (solo con il backend finto di prova)
#   BODY_LIMIT_MB facoltativo: limite configurato, per provare il 413
#
# Le richieste del tunnel partono dal container cloudflared (rete edge),
# quelle "interne" dal container mqtt (rete core).
set -eu

: "${COMPOSE_CMD:?serve COMPOSE_CMD}"
KIOSK_URL="${KIOSK_URL:-http://127.0.0.1:8081}"
LAN_URL="${LAN_URL:-http://127.0.0.1:80}"
CONSOLE_HOST="${CONSOLE_HOST:-luma.nuvola.zip}"
API_HOST="${API_HOST:-lumaapi.nuvola.zip}"
ECHO_PATH="${ECHO_PATH:-}"
fails=0
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

ok() { echo "ok    $1"; }
ko() { echo "ERR   $1${2:+ ($2)}"; fails=$((fails + 1)); }

# req <nome> <url> [opzioni curl...]: salva intestazioni e corpo in $tmp/<nome>.
req() {
    name="$1"; url="$2"; shift 2
    # Il codice resta anche se curl esce per tempo scaduto (WebSocket aperto).
    curl -s -o "$tmp/$name.body" -D "$tmp/$name.head" -w '%{http_code}' "$@" "$url" > "$tmp/$name.code" || true
    [ -s "$tmp/$name.code" ] || echo 000 > "$tmp/$name.code"
}
code() { cat "$tmp/$1.code"; }
head_has() { grep -qi "^$2" "$tmp/$1.head"; }
body_has() { grep -q -- "$2" "$tmp/$1.body"; }

# Richiesta dall'interno di un container con wget di busybox. Stampa
# intestazioni (stderr di wget -S) e corpo in $tmp/<nome>.{head,body}.
creq() {
    name="$1"; svc="$2"; url="$3"; shift 3
    # shellcheck disable=SC2086
    $COMPOSE_CMD exec -T "$svc" wget -S -q -T 5 -O - "$@" "$url" > "$tmp/$name.body" 2> "$tmp/$name.head" || true
    sed -n 's/^ *HTTP\/[0-9.]* \([0-9]*\).*/\1/p' "$tmp/$name.head" | tail -1 > "$tmp/$name.code"
    [ -s "$tmp/$name.code" ] || echo 000 > "$tmp/$name.code"
    sed 's/^ *//' "$tmp/$name.head" > "$tmp/$name.h2" && mv "$tmp/$name.h2" "$tmp/$name.head"
}

expect_code() {
    got="$(code "$2")"
    if [ "$got" = "$3" ]; then ok "$1"; else ko "$1" "atteso $3, ricevuto $got"; fi
}

# --- kiosk --------------------------------------------------------------
req k_root "$KIOSK_URL/"
expect_code "kiosk: / risponde" k_root 200
if body_has k_root "<html" && head_has k_root "Cache-Control: no-cache"; then ok "kiosk: pagina html senza cache"; else ko "kiosk: pagina html senza cache"; fi
for h in "Content-Security-Policy" "X-Content-Type-Options: nosniff" "X-Frame-Options: DENY" "Referrer-Policy"; do
    if head_has k_root "$h"; then ok "kiosk: intestazione $h"; else ko "kiosk: intestazione $h"; fi
done
if head_has k_root "Server:"; then ko "kiosk: intestazione Server nascosta"; else ok "kiosk: intestazione Server nascosta"; fi
req k_spa "$KIOSK_URL/una/pagina/interna"
expect_code "kiosk: percorso dell'applicazione torna a index.html" k_spa 200
req k_health "$KIOSK_URL/api/v1/health"
expect_code "kiosk: /api/v1/health arriva al backend" k_health 200
if head_has k_health "Cache-Control: no-store"; then ok "kiosk: /api senza cache"; else ko "kiosk: /api senza cache"; fi

# --- rete di casa -------------------------------------------------------
req l_root "$LAN_URL/"
expect_code "casa: / risponde (console)" l_root 200
req l_health "$LAN_URL/api/v1/health"
expect_code "casa: /api/v1/health arriva al backend" l_health 200

asset="$(grep -o '/assets/[^"]*\.css' "$tmp/l_root.body" | head -1 || true)"
if [ -n "$asset" ]; then
    req l_asset "$LAN_URL$asset" -H 'Accept-Encoding: gzip'
    expect_code "casa: asset $asset" l_asset 200
    if head_has l_asset "Cache-Control: public, max-age=31536000, immutable"; then ok "casa: cache lunga sugli asset"; else ko "casa: cache lunga sugli asset"; fi
else
    ko "casa: nessun asset css nella pagina"
fi
req l_missing "$LAN_URL/assets/non-esiste-123.js"
expect_code "casa: asset mancante è 404" l_missing 404
if head_has l_missing "Cache-Control: public, max-age=31536000"; then ko "casa: un 404 non va in cache"; else ok "casa: un 404 non va in cache"; fi

# Compressione: serve una risposta abbastanza grande, quindi solo con l'eco.
if [ -n "$ECHO_PATH" ]; then
    req l_gz "$LAN_URL$ECHO_PATH?pad=$(printf '%0800d' 0)" -H 'Accept-Encoding: gzip'
    if head_has l_gz "Content-Encoding: gzip"; then ok "casa: risposte compresse"; else ko "casa: risposte compresse"; fi
fi

if [ -n "${BODY_LIMIT_MB:-}" ]; then
    head -c $(( (BODY_LIMIT_MB + 1) * 1024 * 1024 )) /dev/zero > "$tmp/big.bin"
    req l_413 "$LAN_URL/api/v1/upload" -X POST --data-binary "@$tmp/big.bin" -H 'Content-Type: application/octet-stream'
    expect_code "casa: richiesta oltre il limite rifiutata" l_413 413
    if body_has l_413 '"payload_too_large"'; then ok "casa: errore 413 nel formato dell'API"; else ko "casa: errore 413 nel formato dell'API"; fi
fi

# --- X-Luma-Listener ----------------------------------------------------
if [ -n "$ECHO_PATH" ]; then
    req k_echo "$KIOSK_URL$ECHO_PATH" -H 'X-Luma-Listener: falso' -H 'X-Luma-Listener: altro'
    if body_has k_echo '"x-luma-listener": \["kiosk"\]'; then ok "kiosk: X-Luma-Listener vale solo kiosk"; else ko "kiosk: X-Luma-Listener vale solo kiosk" "$(cat "$tmp/k_echo.body")"; fi
    req l_echo "$LAN_URL$ECHO_PATH" -H 'X-Luma-Listener: kiosk'
    if body_has l_echo 'x-luma-listener'; then ko "casa: X-Luma-Listener del client rimosso" "$(cat "$tmp/l_echo.body")"; else ok "casa: X-Luma-Listener del client rimosso"; fi
    if body_has l_echo '"x-real-ip"'; then ok "casa: X-Real-IP passato al backend"; else ko "casa: X-Real-IP passato al backend"; fi
    req l_ws "$LAN_URL/api/v1/ws" -H 'Connection: Upgrade' -H 'Upgrade: websocket' \
        -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' --max-time 3
    expect_code "casa: WebSocket /api/v1/ws inoltrato" l_ws 101
    req k_ws "$KIOSK_URL/api/v1/ws" -H 'Connection: Upgrade' -H 'Upgrade: websocket' \
        -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' --max-time 3
    expect_code "kiosk: WebSocket /api/v1/ws inoltrato" k_ws 101
fi

# --- tunnel (da cloudflared) --------------------------------------------
creq t_console cloudflared "http://web:8082/" --header "Host: $CONSOLE_HOST"
expect_code "tunnel: $CONSOLE_HOST / è la console" t_console 200
if body_has t_console "<html"; then ok "tunnel: $CONSOLE_HOST serve html"; else ko "tunnel: $CONSOLE_HOST serve html"; fi
if head_has t_console "Strict-Transport-Security"; then ok "tunnel: HSTS"; else ko "tunnel: HSTS"; fi
creq t_chealth cloudflared "http://web:8082/api/v1/health" --header "Host: $CONSOLE_HOST"
expect_code "tunnel: $CONSOLE_HOST /api/v1/health" t_chealth 200

creq t_api cloudflared "http://web:8082/" --header "Host: $API_HOST"
expect_code "tunnel: $API_HOST / risponde" t_api 200
if body_has t_api '"api":"/api/v1"'; then ok "tunnel: $API_HOST / è il JSON informativo"; else ko "tunnel: $API_HOST / è il JSON informativo"; fi
creq t_ahealth cloudflared "http://web:8082/api/v1/health" --header "Host: $API_HOST"
expect_code "tunnel: $API_HOST /api/v1/health" t_ahealth 200
creq t_anoconsole cloudflared "http://web:8082/index.html" --header "Host: $API_HOST"
expect_code "tunnel: $API_HOST non serve la console" t_anoconsole 404
creq t_other cloudflared "http://web:8082/" --header "Host: altro.example"
expect_code "tunnel: nome host sconosciuto è 404" t_other 404
creq t_kiosk cloudflared "http://web:8081/"
expect_code "tunnel: cloudflared non arriva al kiosk" t_kiosk 403
creq t_lan cloudflared "http://web:8080/"
expect_code "tunnel: cloudflared non arriva all'ascoltatore di casa" t_lan 403
creq t_metrics cloudflared "http://web:8083/ready"
expect_code "tunnel: cloudflared non arriva alle metriche" t_metrics 403

if [ -n "$ECHO_PATH" ]; then
    creq t_echo cloudflared "http://web:8082$ECHO_PATH" --header "Host: $API_HOST" \
        --header "X-Luma-Listener: kiosk" --header "Cf-Connecting-Ip: 203.0.113.9"
    if body_has t_echo 'x-luma-listener'; then ko "tunnel: X-Luma-Listener rimosso" "$(cat "$tmp/t_echo.body")"; else ok "tunnel: X-Luma-Listener rimosso"; fi
    if body_has t_echo '"x-real-ip": \["203.0.113.9"\]'; then ok "tunnel: X-Real-IP da Cf-Connecting-Ip"; else ko "tunnel: X-Real-IP da Cf-Connecting-Ip" "$(cat "$tmp/t_echo.body")"; fi
    if body_has t_echo 'cf-connecting-ip'; then ko "tunnel: Cf-Connecting-Ip non arriva al backend"; else ok "tunnel: Cf-Connecting-Ip non arriva al backend"; fi
fi

# --- dall'interno -------------------------------------------------------
creq i_tunnel mqtt "http://web:8082/" --header "Host: $CONSOLE_HOST"
expect_code "interno: l'ascoltatore del tunnel rifiuta chi non è cloudflared" i_tunnel 403
creq i_metrics mqtt "http://web:8083/ready"
case "$(code i_metrics)" in
    200|503) ok "interno: metriche di cloudflared raggiungibili ($(code i_metrics))" ;;
    *) ko "interno: metriche di cloudflared raggiungibili" "$(code i_metrics)" ;;
esac

if [ "$fails" -gt 0 ]; then
    echo "web-routes: $fails controlli falliti"
    exit 1
fi
echo "web-routes: tutto a posto"
