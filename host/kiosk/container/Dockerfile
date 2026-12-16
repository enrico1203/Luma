# Variante "Chromium in container, X sull'host" (H-01). Non è quella scelta:
# resta per ripetere il confronto. Contesto di build: host/kiosk.
#   docker build -f container/Dockerfile -t luma-kiosk-container host/kiosk
FROM debian:trixie-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      chromium xauth x11-xserver-utils unclutter-xfixes \
      libgl1-mesa-dri libegl1 libgles2 fonts-dejavu-core ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 1000 --create-home --shell /usr/sbin/nologin kiosk

COPY luma-kiosk.sh attesa.html /opt/luma-kiosk/
COPY container/entrypoint.sh /entrypoint.sh
ENV LUMA_KIOSK_NO_SANDBOX=1 \
    LUMA_KIOSK_PROFILE=/tmp/luma-kiosk/profile \
    DISPLAY=:0
USER kiosk
ENTRYPOINT ["/entrypoint.sh"]
