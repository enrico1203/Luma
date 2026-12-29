#!/bin/sh
# Senza token il servizio aspetta ed è sano. Con il token conta /ready di cloudflared.
# Nello stack root non ha DAC_OVERRIDE e non vede la cartella del token: si passa a cloudflared.
[ "$(id -u)" != 0 ] || exec su-exec 65532:65532 "$0"
[ -s "${LUMA_TUNNEL_TOKEN_FILE:-/run/luma-tunnel/token}" ] || exit 0
exec wget -q -T 4 -O /dev/null http://127.0.0.1:20241/ready
