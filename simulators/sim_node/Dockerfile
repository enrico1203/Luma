# Nodo simulato: luma-node con driver finti, più il canale radio sim-lora.
# Python 3.13 come Raspberry Pi OS sui nodi veri (D-02).
# Contesto di build: radice della repository.
FROM python:3.13-alpine
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    LUMA_DATA_DIR=/data LUMA_EINK_DIR=/data/eink
RUN apk add --no-cache ffmpeg
COPY simulators/sim_node/make-video.sh /usr/local/bin/make-video
RUN sh /usr/local/bin/make-video /opt/sim-camera/video.mp4
COPY shared /src/shared
COPY simulators/sim_lora /src/sim_lora
COPY nodes /src/nodes
RUN pip install --root-user-action=ignore /src/shared /src/sim_lora /src/nodes \
    && adduser -D -u 10001 luma && install -d -o luma /data
USER luma
VOLUME /data
CMD ["luma-node", "run"]
