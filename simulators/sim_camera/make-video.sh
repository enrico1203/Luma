#!/bin/sh
# Crea il video di prova di sim-camera e la descrizione del movimento.
#
# Ciclo di 30 secondi, 640x360, 15 fotogrammi al secondo, H.264:
#   0-10 s   scena ferma
#   10-20 s  un quadrato arancione da 80x80 attraversa l'inquadratura da
#            sinistra a destra all'altezza y=140
#   20-30 s  scena ferma
# Un rilevatore di movimento deve quindi segnalare un evento per ciclo, tra il
# secondo 10 e il 20, e nessuno nel resto.
set -eu
out="${1:-.}"
mkdir -p "$out"

ffmpeg -hide_banner -loglevel error -y \
    -f lavfi -i "color=c=0x2F3A40:s=640x360:r=15:d=30" \
    -f lavfi -i "color=c=0xF2A33A:s=80x80:r=15:d=30" \
    -filter_complex "\
[0:v]drawbox=x=40:y=250:w=200:h=90:color=0x55656D:t=fill,\
drawbox=x=420:y=40:w=160:h=120:color=0x46555C:t=fill,\
drawbox=x=0:y=340:w=640:h=20:color=0x252E33:t=fill[bg];\
[bg][1:v]overlay=x='if(between(t,10,20),(t-10)*56,-200)':y=140:eval=frame:shortest=1,format=yuv420p[v]" \
    -map "[v]" -c:v libx264 -preset veryfast -profile:v baseline -tune zerolatency \
    -g 15 -keyint_min 15 -sc_threshold 0 -an -movflags +faststart \
    "$out/video.mp4"

cat > "$out/movimento.json" <<JSON
{"ciclo_s": 30, "fps": 15, "risoluzione": [640, 360], "movimento": [{"inizio_s": 10, "fine_s": 20, "riquadro": "80x80 da x=0 a x=560, y=140"}]}
JSON
echo "sim-camera: video di prova creato in $out"
