# Riconoscimento di "Hey Luma" e trascrizione, tutto sull'hub.
# Modelli: Parakeet TDT 0.6B v3 di NVIDIA (CC BY 4.0) e Silero VAD (MIT), convertiti da sherpa-onnx.
FROM python:3.14-slim AS modelli
COPY voice/download.py /
RUN python /download.py /models

FROM python:3.14-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends alsa-utils \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir --root-user-action=ignore sherpa-onnx==2.0.4 numpy==2.5.5
COPY --from=modelli /models /models
COPY voice/luma_voice.py /app/
USER nobody
CMD ["python", "-u", "/app/luma_voice.py"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8093/health')"]
