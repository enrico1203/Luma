# Backend dell'hub LUMA.
# Contesto di build: la radice della repository (serve ../shared/luma_proto).
#   docker build -f backend/Dockerfile -t luma-backend .
# Python 3.14 su Alpine (D-01).

# --- dipendenze e pacchetti --------------------------------------------------
FROM python:3.14-alpine AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PYTHONDONTWRITEBYTECODE=1
# pg_dump e pg_restore per backup e ripristino, stessa versione del server (D-04)
RUN apk add --no-cache postgresql18-client && python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
WORKDIR /src
# prima solo i metadati, così lo strato delle dipendenze resta in cache
COPY shared/pyproject.toml /src/shared/pyproject.toml
COPY shared/luma_proto /src/shared/luma_proto
COPY backend/pyproject.toml /src/backend/pyproject.toml
COPY backend/src /src/backend/src
RUN pip install /src/shared /src/backend

# --- test (usato dalla CI e sul Pi: docker build --target test) ------------
FROM build AS test
RUN pip install "pytest>=8.4" "jsonschema>=4.23"
COPY backend/tests /src/backend/tests
COPY backend/alembic.ini /src/backend/alembic.ini
COPY contracts /src/contracts
COPY simulators/sim_llm /src/simulators/sim_llm
WORKDIR /src/backend
ENV LUMA_OPENAPI_PATH=/src/contracts/openapi.json PYTHONPATH=/src/simulators/sim_llm
CMD ["python", "-m", "pytest", "-q"]

# --- immagine finale ---------------------------------------------------------
FROM python:3.14-alpine AS runtime
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LUMA_DATA_DIR=/data
RUN apk add --no-cache postgresql18-client \
 && addgroup -S -g 10001 luma \
 && adduser -S -D -H -u 10001 -G luma luma \
 && mkdir -p /data /run/luma \
 && chown luma:luma /data
COPY --from=build /opt/venv /opt/venv
USER luma
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import sys,urllib.request; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status != 200)"]
ENTRYPOINT ["luma-backend"]
CMD ["serve"]
