# sim-wled: un ESP32 con WLED, per lo sviluppo senza hardware.
# Contesto di build: radice della repository.
ARG PYTHON_VERSION=3.15
FROM python:${PYTHON_VERSION}-alpine
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY simulators/sim_wled/pyproject.toml ./
COPY simulators/sim_wled/sim_wled ./sim_wled
RUN pip install --no-cache-dir . && adduser -S -D -H -u 10001 sim
USER 10001
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/health"]
CMD ["sim-wled"]
