#!/bin/sh
# Il broker è sano se l'utente del backend riesce a leggere il proprio $SYS.
set -eu
pw_file="${LUMA_MQTT_BACKEND_PASSWORD_FILE:-/run/secrets/mqtt_backend_password}"
# shellcheck disable=SC2016 # $SYS è un topic, non una variabile
exec mosquitto_sub -h 127.0.0.1 -p 1883 \
    -u "${LUMA_MQTT_BACKEND_USERNAME:-backend}" -P "$(tr -d '\r\n' < "$pw_file")" \
    -i luma-healthcheck -t '$SYS/broker/version' -C 1 -W 5 >/dev/null
