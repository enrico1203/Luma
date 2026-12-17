#!/bin/sh
# Senza token il servizio aspetta ed è sano. Con il token conta /ready di cloudflared.
[ -s "${LUMA_TUNNEL_TOKEN_FILE:-/run/luma-tunnel/token}" ] || exit 0
exec wget -q -T 4 -O /dev/null http://127.0.0.1:20241/ready
