# sim-camera: la telecamera del nodo 1, per lo sviluppo senza hardware.
# Genera durante la build un video di prova con movimento noto e lo pubblica
# in RTSP verso go2rtc (servizio media), in ciclo continuo.
#
# Parte dalla stessa immagine di media, che contiene già ffmpeg: i livelli
# sono condivisi e sul disco questa immagine pesa pochi kB in più.
# Contesto di build: radice della repository.
ARG GO2RTC_VERSION=1.10.0
FROM alexxit/go2rtc:${GO2RTC_VERSION}
COPY simulators/sim_camera/make-video.sh /usr/local/bin/sim-camera-make-video
COPY simulators/sim_camera/run.sh /usr/local/bin/sim-camera
RUN chmod 0755 /usr/local/bin/sim-camera /usr/local/bin/sim-camera-make-video \
    && adduser -S -D -H -u 10002 sim \
    && sim-camera-make-video /opt/sim-camera
USER 10002
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
    CMD ["sh", "-c", "pgrep -x ffmpeg >/dev/null"]
ENTRYPOINT ["/sbin/tini", "--", "/usr/local/bin/sim-camera"]
CMD []
