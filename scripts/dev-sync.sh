#!/bin/sh
# Copia la repository sul Raspberry di sviluppo con rsync.
#
#   LUMA_DEV_HOST=luma-hub LUMA_DEV_DIR=/root/luma-dev/mio scripts/dev-sync.sh
#
# LUMA_DEV_HOST è un nome di ~/.ssh/config o utente@host: l'indirizzo vero
# resta nella configurazione ssh, mai nella repository. Le due variabili si
# possono mettere in .env.
# Non copia locale/ (segreti e indirizzi): se servono sul Pi, li si crea lì
# con scripts/gen-secrets.sh. Con --secrets copia anche locale/secrets.
set -eu

cd "$(dirname "$0")/.."
# shellcheck source=scripts/lib.sh
. scripts/lib.sh
load_env

: "${LUMA_DEV_HOST:?imposta LUMA_DEV_HOST (nome ssh del Raspberry)}"
: "${LUMA_DEV_DIR:?imposta LUMA_DEV_DIR (cartella sul Raspberry)}"

case "$LUMA_DEV_DIR" in
    /|/root|/home|/home/*/|/etc*|/usr*|/var|/boot*) echo "dev-sync: cartella remota rifiutata: $LUMA_DEV_DIR" >&2; exit 1 ;;
esac

# shellcheck disable=SC2029 # la cartella va espansa qui, è voluto
ssh "$LUMA_DEV_HOST" "mkdir -p '$LUMA_DEV_DIR'"
rsync -a --delete \
    --exclude .git/ \
    --exclude node_modules/ \
    --exclude .venv/ \
    --exclude __pycache__/ \
    --exclude .pytest_cache/ \
    --exclude .mypy_cache/ \
    --exclude .ruff_cache/ \
    --exclude .DS_Store \
    --exclude /locale/ \
    --exclude /.env \
    --exclude 'dist/' \
    ./ "$LUMA_DEV_HOST:$LUMA_DEV_DIR/"

if [ "${1:-}" = "--secrets" ] && [ -d locale/secrets ]; then
    # shellcheck disable=SC2029
    ssh "$LUMA_DEV_HOST" "mkdir -p '$LUMA_DEV_DIR/locale' && chmod 700 '$LUMA_DEV_DIR/locale'"
    rsync -a --delete locale/secrets/ "$LUMA_DEV_HOST:$LUMA_DEV_DIR/locale/secrets/"
fi
echo "dev-sync: copiato in $LUMA_DEV_HOST:$LUMA_DEV_DIR"
