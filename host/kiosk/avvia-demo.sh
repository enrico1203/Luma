#!/bin/sh
# Prova sul display: kiosk in modalità demo servito da un http.server locale.
# Lo script del kiosk sta in /opt/luma-dev, leggibile dall'utente di X (dietpi).
pkill -f "http.server 8081" || true
pkill -f "luma-kiosk[.]sh" || true
pkill -f "/usr/lib/chromium/chromium" || true
sleep 1
install -d -m 755 /opt/luma-dev
cp /root/luma-dev/main/host/kiosk/luma-kiosk.sh /opt/luma-dev/luma-kiosk.sh
chmod 755 /opt/luma-dev/luma-kiosk.sh
cd /root/luma-dev/kiosk-dist
nohup python3 -m http.server 8081 --bind 127.0.0.1 >/tmp/kiosk-http.log 2>&1 &
nohup runuser -u dietpi -- env DISPLAY=:0 XAUTHORITY=/home/dietpi/.Xauthority \
  LUMA_KIOSK_URL="http://127.0.0.1:8081/?demo=1" sh /opt/luma-dev/luma-kiosk.sh >/tmp/kiosk.log 2>&1 &
sleep 10
tail -5 /tmp/kiosk.log
pgrep -c chromium
