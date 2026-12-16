#!/bin/sh
# Pubblica in ciclo il video di prova verso go2rtc.
#
#   SIM_CAMERA_URL    destinazione RTSP (predefinita rtsp://media:8554/camera_n1)
#   SIM_CAMERA_VIDEO  file da trasmettere (predefinito il video generato)
set -u
URL="${SIM_CAMERA_URL:-rtsp://media:8554/camera_n1}"
VIDEO="${SIM_CAMERA_VIDEO:-/opt/sim-camera/video.mp4}"

[ -r "$VIDEO" ] || { echo "sim-camera: video non trovato: $VIDEO" >&2; exit 1; }

child=""
trap 'echo "sim-camera: arresto"; [ -n "$child" ] && kill "$child" 2>/dev/null; exit 0' TERM INT

delay=1
while :; do
    echo "sim-camera: trasmetto $VIDEO verso $URL"
    started="$(date +%s)"
    ffmpeg -hide_banner -loglevel warning -nostdin \
        -re -stream_loop -1 -fflags +genpts -i "$VIDEO" \
        -c copy -f rtsp -rtsp_transport tcp "$URL" &
    child=$!
    wait "$child"
    rc=$?
    child=""
    [ $(( $(date +%s) - started )) -lt 30 ] || delay=1
    echo "sim-camera: ffmpeg terminato (codice $rc), riprovo tra ${delay}s"
    sleep "$delay" & wait $!
    delay=$(( delay * 2 )); [ "$delay" -le 30 ] || delay=30
done
