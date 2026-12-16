#!/bin/sh
# In attesa del token il servizio è sano: non c'è niente da fare finché il
# backend non lo scrive. Con il tunnel avviato conta /ready di cloudflared.
state="$(cat "${LUMA_TUNNEL_STATE_FILE:-/tmp/luma-tunnel-state}" 2>/dev/null || echo starting)"
case "$state" in
    waiting) exit 0 ;;
    *) exec wget -q -T 4 -O /dev/null "http://127.0.0.1:${LUMA_CLOUDFLARED_METRICS_PORT:-20241}/ready" ;;
esac
