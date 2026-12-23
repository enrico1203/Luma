# luma-node per i Raspberry Pi Zero 2 W (arm64).
# Python 3.13 come Raspberry Pi OS (D-02). Contesto di build: radice della repository.

# lgpio e spidev si compilano qui: il compilatore non finisce nell'immagine del nodo.
# PYPI=1 fa usare a lgpio la libreria C inclusa nel suo pacchetto.
FROM python:3.13-slim AS librerie
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev swig
COPY shared /src/shared
COPY nodes /src/nodes
RUN PYPI=1 pip wheel --no-cache-dir --wheel-dir /wheel /src/shared "/src/nodes[hardware,discovery]"

FROM python:3.13-slim AS nodo
RUN apt-get update \
    && apt-get install -y --no-install-recommends dbus-bin fonts-dejavu-core tzdata \
    && rm -rf /var/lib/apt/lists/*
COPY --from=librerie /wheel /wheel
RUN pip install --no-cache-dir --root-user-action=ignore --no-index --find-links /wheel "luma-node[hardware,discovery]" \
    && rm -r /wheel
ENV PYTHONUNBUFFERED=1 LUMA_DATA_DIR=/data
VOLUME /data
WORKDIR /data
CMD ["luma-node", "run"]

# Con la telecamera: rpicam-vid arriva dal deposito di Raspberry Pi, ffmpeg da Debian.
#   docker build -f nodes/Dockerfile --target telecamera -t luma/nodo-telecamera:dev .
FROM nodo AS telecamera
# Chiave pubblica dal pacchetto raspberrypi-archive-keyring: quella sul sito ha ancora una
# firma SHA-1, che Debian trixie rifiuta. L'impronta è la stessa.
COPY nodes/raspberrypi-archive-keyring.pgp /etc/apt/keyrings/
RUN echo "deb [signed-by=/etc/apt/keyrings/raspberrypi-archive-keyring.pgp] https://archive.raspberrypi.com/debian trixie main" \
        > /etc/apt/sources.list.d/raspberrypi.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends rpicam-apps ffmpeg \
    && rm -rf /var/lib/apt/lists/*
