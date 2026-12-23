#!/bin/sh
# Aggiorna il programma di un nodo senza rimandargli tutta l'immagine Docker.
#
#   sh scripts/aggiorna-nodo.sh NOME_SSH
#
# Manda solo il codice Python e lo mette in un nuovo strato sopra l'immagine già
# presente sul nodo. Se cambiano le librerie o nodes/Dockerfile serve invece
# l'immagine intera (vedi STATO.md).
set -eu

nodo=${1:?uso: aggiorna-nodo.sh NOME_SSH}
cd "$(dirname "$0")/.."

tar --exclude __pycache__ -cf - \
    -C "$PWD/nodes" compose.yaml compose.telecamera.yaml install.sh \
    -C "$PWD/nodes/src" luma_node \
    -C "$PWD/shared" luma_proto |
    ssh "$nodo" '
        set -eu
        cd ~/luma/nodes
        rm -rf codice && mkdir codice
        tar xf - -C codice 2>/dev/null
        mv codice/compose.yaml codice/compose.telecamera.yaml codice/install.sh .
        immagine=$(sudo docker compose config --images)
        libreria=$(sudo docker run --rm "$immagine" python -c "import luma_node, pathlib; print(pathlib.Path(luma_node.__file__).parents[1])")
        printf "FROM %s\nCOPY . %s/\n" "$immagine" "$libreria" >codice/Dockerfile
        sudo docker build -q -t "$immagine" codice
        rm -rf codice
        sudo docker compose up -d --no-build
        sudo docker image prune -f >/dev/null
    '
echo "aggiorna-nodo: $nodo aggiornato"
