#!/bin/sh
# Controlla che go2rtc (servizio media) riceva il flusso di sim-camera e ne
# sappia estrarre un fotogramma.
#
#   COMPOSE_CMD  comando compose dello stack
#   STREAM       nome del flusso (camera_n1)
set -eu

: "${COMPOSE_CMD:?serve COMPOSE_CMD}"
STREAM="${STREAM:-camera_n1}"
fails=0
ok() { echo "ok    $1"; }
ko() { echo "ERR   $1${2:+ ($2)}"; fails=$((fails + 1)); }

i=0
streams=""
while [ "$i" -lt 20 ]; do
    streams="$($COMPOSE_CMD exec -T media wget -q -O - http://127.0.0.1:1984/api/streams 2>/dev/null || true)"
    case "$streams" in *'"producers"'*'rtsp'*) break ;; esac
    i=$((i + 1)); sleep 2
done
case "$streams" in
    *"\"$STREAM\""*) ok "go2rtc conosce il flusso $STREAM" ;;
    *) ko "go2rtc conosce il flusso $STREAM" "$streams" ;;
esac
case "$streams" in
    *'"producers"'*'"medias"'*'H264'*|*'"producers"'*'H264'*) ok "sim-camera pubblica H.264 su $STREAM" ;;
    *) ko "sim-camera pubblica H.264 su $STREAM" "$streams" ;;
esac

$COMPOSE_CMD exec -T media wget -q -O /tmp/frame.jpg "http://127.0.0.1:1984/api/frame.jpeg?src=$STREAM" 2>/dev/null || true
size="$($COMPOSE_CMD exec -T media sh -c 'wc -c < /tmp/frame.jpg 2>/dev/null || echo 0' | tr -d ' \r')"
magic="$($COMPOSE_CMD exec -T media sh -c 'head -c 2 /tmp/frame.jpg 2>/dev/null | od -An -tx1' | tr -d ' \r\n')"
if [ "$magic" = "ffd8" ] && [ "$size" -gt 1000 ]; then ok "fotogramma JPEG dal flusso ($size byte)"; else ko "fotogramma JPEG dal flusso" "magic=$magic size=$size"; fi

if [ "$fails" -gt 0 ]; then echo "media: $fails controlli falliti"; exit 1; fi
echo "media: tutto a posto"
