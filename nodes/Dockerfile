# luma-node per i Raspberry Pi Zero 2 W (arm64).
# Python 3.13 come Raspberry Pi OS (D-02). Contesto di build: radice della repository.

# lgpio e spidev si compilano qui: il compilatore non finisce nell'immagine del nodo.
# PYPI=1 fa usare a lgpio la libreria C inclusa nel suo pacchetto.
FROM python:3.13-slim AS librerie
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev swig
COPY shared /src/shared
COPY nodes /src/nodes
RUN PYPI=1 pip wheel --no-cache-dir --wheel-dir /wheel /src/shared "/src/nodes[hardware,discovery]"

FROM python:3.13-slim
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
