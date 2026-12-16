# go2rtc con la configurazione di LUMA.
ARG GO2RTC_VERSION=1.10.0
FROM alexxit/go2rtc:${GO2RTC_VERSION}
# Non in /config: nell'immagine di partenza è un volume, e la configurazione
# vecchia resterebbe anche dopo un aggiornamento.
COPY media/go2rtc.yaml /etc/go2rtc.yaml
CMD ["go2rtc", "-config", "/etc/go2rtc.yaml"]
EXPOSE 1984 8555/tcp 8555/udp
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:1984/api"]
