#!/bin/sh
# Password MQTT: quella del backend (amministratore di Dynamic Security) e,
# con --dev, quelle dei client elencati in mqtt/seed.dev.txt.
# Non sovrascrive file esistenti. Per ruotare la password del backend:
# cancellare il file, rieseguire e riavviare mqtt e backend.
set -eu

cd "$(dirname "$0")/.."
DIR="${LUMA_SECRETS_DIR:-./locale/secrets}"
umask 077
mkdir -p "$DIR"

make_secret() {
    file="$1"
    if [ -s "$file" ]; then
        echo "c'è già:  $file"
        return
    fi
    LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 32 > "$file"
    chmod 0644 "$file"
    echo "creato:   $file"
}

make_secret "$DIR/mqtt_backend_password"

if [ "${1:-}" = "--dev" ]; then
    mkdir -p "$DIR/mqtt-clients"
    chmod 0755 "$DIR/mqtt-clients"
    grep -v '^[[:space:]]*\(#\|$\)' mqtt/seed.dev.txt | while read -r user _roles; do
        make_secret "$DIR/mqtt-clients/$user"
    done
fi
