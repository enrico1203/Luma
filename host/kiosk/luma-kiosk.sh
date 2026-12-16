#!/bin/sh
# Avvia Chromium a schermo intero sul display di LUMA.
#
# Lo usano sia l'unità systemd sull'host (luma-kiosk.service, variante scelta
# per H-01) sia l'immagine container di prova (container/). Le opzioni sono
# spiegate in host/kiosk/README.md (H-04).
#
# Variabili (valori predefiniti tra parentesi):
#   LUMA_KIOSK_URL          pagina del display (http://127.0.0.1:8081/)
#   LUMA_KIOSK_CHROMIUM     eseguibile (/usr/lib/chromium/chromium, poi chromium nel PATH)
#   LUMA_KIOSK_PROFILE      cartella del profilo, svuotata a ogni avvio
#   LUMA_KIOSK_GPU_FLAGS    opzioni grafiche (vedi MISURE.md)
#   LUMA_KIOSK_EXTRA_FLAGS  opzioni in più, separate da spazi
#   LUMA_KIOSK_DEBUG_PORT   porta DevTools su 127.0.0.1, solo per le misure (vuota)
#   LUMA_KIOSK_NO_SANDBOX   1 solo nel container (0)
#   LUMA_KIOSK_X_WAIT_S     attesa massima dello schermo X (120)
#   DISPLAY, XAUTHORITY     schermo X (:0)
set -eu

URL="${LUMA_KIOSK_URL:-http://127.0.0.1:8081/}"
HERE="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
RUNTIME="${RUNTIME_DIRECTORY:-${TMPDIR:-/tmp}/luma-kiosk-$(id -u)}"
PROFILE="${LUMA_KIOSK_PROFILE:-$RUNTIME/profile}"
GPU_FLAGS="${LUMA_KIOSK_GPU_FLAGS---enable-gpu-rasterization --ignore-gpu-blocklist}"
EXTRA_FLAGS="${LUMA_KIOSK_EXTRA_FLAGS:-}"
DEBUG_PORT="${LUMA_KIOSK_DEBUG_PORT:-}"
X_WAIT_S="${LUMA_KIOSK_X_WAIT_S:-120}"
export DISPLAY="${DISPLAY:-:0}"

log() { echo "luma-kiosk: $*" >&2; }

BIN="${LUMA_KIOSK_CHROMIUM:-}"
if [ -z "$BIN" ]; then
    if [ -x /usr/lib/chromium/chromium ]; then
        BIN=/usr/lib/chromium/chromium
    else
        BIN="$(command -v chromium || command -v chromium-browser || true)"
    fi
fi
[ -n "$BIN" ] && [ -x "$BIN" ] || { log "Chromium non trovato"; exit 1; }

# 1. Aspetta lo schermo X (lightdm può partire dopo di noi).
waited=0
until xset q >/dev/null 2>&1; do
    if [ "$waited" -ge "$X_WAIT_S" ]; then
        log "lo schermo X $DISPLAY non risponde dopo ${X_WAIT_S}s"
        exit 1
    fi
    sleep 1
    waited=$((waited + 1))
done

# 2. Lo schermo non si spegne da solo: accensione e spegnimento li decide LUMA
#    tramite luma-hostd (display_power).
xset s off s noblank -dpms || log "impostazione del risparmio energetico non riuscita"

# 3. Cursore nascosto: compare solo se si muove un mouse vero.
if command -v unclutter >/dev/null 2>&1; then
    unclutter --start-hidden --hide-on-touch --timeout 1 &
fi

# 4. Profilo pulito a ogni avvio: niente sessioni da ripristinare, niente
#    avvisi di chiusura anomala. Il kiosk non salva dati suoi nel browser.
case "$PROFILE" in
    /tmp/*|/run/*|"$RUNTIME"/*) rm -rf "$PROFILE" ;;
    *) log "profilo fuori da /tmp o /run: non lo svuoto ($PROFILE)" ;;
esac
mkdir -p "$PROFILE/Default"
cat > "$PROFILE/Default/Preferences" <<'JSON'
{"translate":{"enabled":false},"translate_blocked_languages":["it","en"],"intl":{"accept_languages":"it-IT,it"},"browser":{"has_seen_welcome_page":true},"profile":{"exit_type":"Normal","exited_cleanly":true}}
JSON

# 5. Pagina d'attesa: riprova finché Caddy risponde, poi passa all'interfaccia.
START="$URL"
if [ -f "$HERE/attesa.html" ]; then
    enc=$(printf '%s' "$URL" | sed -e 's/%/%25/g' -e 's/&/%26/g' -e 's/?/%3F/g' -e 's/#/%23/g' -e 's/=/%3D/g')
    START="file://$HERE/attesa.html?url=$enc"
fi

set -- \
    --kiosk \
    --noerrdialogs \
    --disable-infobars \
    --no-first-run \
    --no-default-browser-check \
    --disable-session-crashed-bubble \
    --hide-crash-restore-bubble \
    --disable-translate \
    --disable-features=Translate,TranslateUI,OverscrollHistoryNavigation,MediaRouter \
    --overscroll-history-navigation=0 \
    --disable-pinch \
    --touch-events=enabled \
    --ozone-platform=x11 \
    --password-store=basic \
    --check-for-update-interval=31536000 \
    --disable-component-update \
    --autoplay-policy=no-user-gesture-required \
    --disk-cache-size=67108864 \
    --lang=it \
    --accept-lang=it-IT,it \
    --user-data-dir="$PROFILE"

if [ -n "$DEBUG_PORT" ]; then
    set -- "$@" --remote-debugging-address=127.0.0.1 --remote-debugging-port="$DEBUG_PORT" \
        --remote-allow-origins=http://127.0.0.1:"$DEBUG_PORT"
fi
if [ "${LUMA_KIOSK_NO_SANDBOX:-0}" = "1" ]; then
    set -- "$@" --no-sandbox --test-type
fi

log "avvio $BIN su $DISPLAY: $URL"
# shellcheck disable=SC2086 # GPU_FLAGS ed EXTRA_FLAGS sono elenchi separati da spazi
exec "$BIN" "$@" $GPU_FLAGS $EXTRA_FLAGS "$START"
