#!/bin/sh
# Prova sul display: apre il kiosk servito da Caddy (stack avviato) in Chromium.
# Finché il client non è allineato all'API vera si usa la modalità demo.
# Lo script del kiosk sta in /opt/luma-dev, leggibile dall'utente di X (dietpi).
URL="${1:-http://127.0.0.1:8081/?demo=1}"
pkill -f "luma-kiosk[.]sh" || true
pkill -f "/usr/lib/chromium/chromium" || true
sleep 1
install -d -m 755 /opt/luma-dev
cp "$(dirname "$0")/luma-kiosk.sh" /opt/luma-dev/luma-kiosk.sh
chmod 755 /opt/luma-dev/luma-kiosk.sh
nohup runuser -u dietpi -- env DISPLAY=:0 XAUTHORITY=/home/dietpi/.Xauthority \
  LUMA_KIOSK_URL="$URL" sh /opt/luma-dev/luma-kiosk.sh >/tmp/kiosk.log 2>&1 &
sleep 8
pgrep -c chromium
