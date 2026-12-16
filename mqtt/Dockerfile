# Mosquitto 2 con Dynamic Security, configurato al primo avvio.
ARG MOSQUITTO_VERSION=2.1.4-alpine
FROM eclipse-mosquitto:${MOSQUITTO_VERSION}

COPY mqtt/mosquitto.conf /mosquitto/config/mosquitto.conf
COPY mqtt/luma-entrypoint.sh /usr/local/bin/luma-entrypoint.sh
COPY mqtt/healthcheck.sh /usr/local/bin/luma-mqtt-healthcheck
RUN chmod 0755 /usr/local/bin/luma-entrypoint.sh /usr/local/bin/luma-mqtt-healthcheck

EXPOSE 1883
VOLUME ["/mosquitto/data"]
HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD ["/usr/local/bin/luma-mqtt-healthcheck"]
ENTRYPOINT ["/usr/local/bin/luma-entrypoint.sh"]
