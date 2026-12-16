#!/bin/sh
# Manda a go2rtc (servizio media) un video di prova nello stesso modo del
# backend e controlla che ne ricavi un fotogramma.
#
#   COMPOSE_CMD  comando compose dello stack
set -eu

: "${COMPOSE_CMD:?serve COMPOSE_CMD}"
API=http://127.0.0.1:1984/api
fails=0
ok() { echo "ok    $1"; }
ko() { echo "ERR   $1${2:+ ($2)}"; fails=$((fails + 1)); }

$COMPOSE_CMD exec -T media ffmpeg -loglevel error -re -f lavfi -i testsrc=s=640x360:r=15:d=20 \
    -c:v libx264 -preset ultrafast -tune zerolatency -pix_fmt yuv420p -g 15 \
    -f mpegts -method POST "$API/stream.ts?dst=prova" >/dev/null 2>&1 &
video=$!
sleep 5

streams="$($COMPOSE_CMD exec -T media wget -q -O - "$API/streams?src=prova" 2>/dev/null || true)"
case "$streams" in
    *H264*) ok "go2rtc riceve il video" ;;
    *) ko "go2rtc riceve il video" "$streams" ;;
esac

$COMPOSE_CMD exec -T media wget -q -O /tmp/frame.jpg "$API/frame.jpeg?src=prova" 2>/dev/null || true
magic="$($COMPOSE_CMD exec -T media sh -c 'head -c 2 /tmp/frame.jpg 2>/dev/null | od -An -tx1' | tr -d ' \r\n')"
if [ "$magic" = "ffd8" ]; then ok "fotogramma JPEG dal video"; else ko "fotogramma JPEG dal video" "$magic"; fi
wait "$video" || true

if [ "$fails" -gt 0 ]; then echo "media: $fails controlli falliti"; exit 1; fi
echo "media: tutto a posto"
