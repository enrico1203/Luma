#!/bin/sh
# Copia il cookie di X dell'host come "qualsiasi nome host", perché nel
# container il nome è diverso, poi avvia lo stesso script del kiosk sull'host.
set -eu
SRC="${XAUTH_SRC:-/xauth/.Xauthority}"
export XAUTHORITY=/tmp/.Xauthority
until [ -S /tmp/.X11-unix/X0 ] && [ -r "$SRC" ]; do
    echo "luma-kiosk: attendo lo schermo X" >&2
    sleep 2
done
: > "$XAUTHORITY"
# Il file dell'host è montato in sola lettura: xauth non riesce a bloccarlo,
# quindi si legge una copia.
cp "$SRC" /tmp/xauth.src
xauth -f /tmp/xauth.src nlist | sed -e 's/^..../ffff/' | xauth -f "$XAUTHORITY" nmerge -
rm -f /tmp/xauth.src
exec /opt/luma-kiosk/luma-kiosk.sh
