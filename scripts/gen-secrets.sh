#!/bin/sh
# Crea i segreti locali dell'hub, se non esistono già. Non sovrascrive nulla.
#
#   scripts/gen-secrets.sh          segreti di compose.yaml
#   scripts/gen-secrets.sh --dev    anche le password dei client simulati
#
# Cartella: $LUMA_SECRETS_DIR, predefinita locale/secrets (ignorata da git).
# La cartella è 0700 e i file 0644: fuori dai container li legge solo il
# proprietario della cartella, dentro i container li legge l'utente del
# servizio qualunque sia il suo uid.
set -eu

cd "$(dirname "$0")/.."
# shellcheck source=scripts/lib.sh
. scripts/lib.sh
load_env
DIR="${LUMA_SECRETS_DIR:-./locale/secrets}"
DEV=0
[ "${1:-}" = "--dev" ] && DEV=1

umask 077
mkdir -p "$DIR"
chmod 0700 "$DIR"

random_secret() {
    # 32 caratteri alfanumerici: vanno bene anche nei file di configurazione.
    LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c "${1:-32}"
}

make_secret() {
    file="$1"; len="${2:-32}"
    if [ -s "$file" ]; then
        echo "c'è già:  $file"
        return
    fi
    random_secret "$len" > "$file"
    chmod 0644 "$file"
    echo "creato:   $file"
}

make_secret "$DIR/luma_secret_key" 64
make_secret "$DIR/db_password" 32
if [ "$DEV" = 1 ]; then
    LUMA_SECRETS_DIR="$DIR" sh scripts/gen-mqtt-secrets.sh --dev
else
    LUMA_SECRETS_DIR="$DIR" sh scripts/gen-mqtt-secrets.sh
fi
