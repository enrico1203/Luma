# Backend dell'hub LUMA.
# Contesto di build: la radice della repository (serve ../shared/luma_proto).
#   docker build -f backend/Dockerfile -t luma-backend .
# Per passare a Python 3.14 basta cambiare l'ARG (D-01).
ARG PYTHON_VERSION=3.15

# --- dipendenze e pacchetti --------------------------------------------------
FROM python:${PYTHON_VERSION}-alpine AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PYTHONDONTWRITEBYTECODE=1
RUN python -m venv /opt/venv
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
WORKDIR /src/backend
ENV LUMA_OPENAPI_PATH=/src/contracts/openapi.json
CMD ["python", "-m", "pytest", "-q"]

# --- immagine finale ---------------------------------------------------------
FROM python:${PYTHON_VERSION}-alpine AS runtime
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LUMA_DATA_DIR=/data
RUN addgroup -S -g 10001 luma \
 && adduser -S -D -H -u 10001 -G luma luma \
 && mkdir -p /data /run/luma \
 && chown luma:luma /data
COPY --from=build /opt/venv /opt/venv
USER luma
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os,sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/api/v1/health' % os.environ.get('LUMA_PORT','8000'), timeout=4).status == 200 else 1)"]
ENTRYPOINT ["luma-backend"]
CMD ["serve"]
