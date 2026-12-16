#!/bin/sh
# Compila il frontend dentro l'immagine web e prepara /out/kiosk e /out/console.
# Se un'applicazione non esiste ancora, al suo posto va la pagina provvisoria.
#
# FRONTEND_REQUIRED=1 (predefinito): una build del frontend che fallisce fa
# fallire l'immagine. Con 0 si usa la pagina provvisoria e si va avanti, utile
# per provare l'infrastruttura mentre il frontend è a metà.
set -eu
FRONTEND_REQUIRED="${FRONTEND_REQUIRED:-1}"

out=/out
mkdir -p "$out"

if [ -f package.json ]; then
    # node_modules copiati dal computer di sviluppo avrebbero binari sbagliati.
    find . -name node_modules -type d -prune -exec rm -rf {} +
    if [ -f package-lock.json ]; then
        npm ci --no-audit --no-fund
    else
        echo "build-frontend: manca package-lock.json, uso npm install" >&2
        npm install --no-audit --no-fund
    fi
    build_ok=1
    if node -e 'process.exit(require("./package.json").scripts?.build ? 0 : 1)'; then
        npm run build || build_ok=0
    else
        npm run build --workspaces --if-present || build_ok=0
    fi
    if [ "$build_ok" = 0 ]; then
        if [ "$FRONTEND_REQUIRED" = 1 ]; then
            echo "build-frontend: la build del frontend è fallita" >&2
            exit 1
        fi
        echo "build-frontend: ATTENZIONE, build fallita, uso le pagine provvisorie (FRONTEND_REQUIRED=0)" >&2
        rm -rf apps/*/dist
    fi
else
    echo "build-frontend: frontend/package.json non c'è, uso solo le pagine provvisorie" >&2
fi

for app in kiosk console; do
    if [ -f "apps/$app/dist/index.html" ]; then
        cp -a "apps/$app/dist" "$out/$app"
        echo "build-frontend: $app compilato"
    else
        cp -a "/placeholder/$app" "$out/$app"
        mkdir -p "$out/$app/assets"
        cp -a /placeholder/assets/. "$out/$app/assets/"
        cp /placeholder/token.css "$out/$app/assets/token.css"
        echo "build-frontend: $app non compilato, uso la pagina provvisoria"
    fi
done
