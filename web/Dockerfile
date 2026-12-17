# Immagine "web": compila il frontend con Node e lo serve con Caddy su Alpine.
# Contesto di build: radice della repository.
ARG CADDY_VERSION=2.11.9

FROM node:26-alpine AS build
WORKDIR /src/frontend
# Il frontend legge token e contratto dai percorsi della repository.
COPY docs/design /src/docs/design
COPY contracts /src/contracts
COPY frontend /src/frontend
RUN npm ci --no-audit --no-fund && npm run build

FROM caddy:${CADDY_VERSION}-alpine
COPY web/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /src/frontend/apps/kiosk/dist /srv/kiosk
COPY --from=build /src/frontend/apps/console/dist /srv/console
RUN caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
EXPOSE 8080 8081 8090 8083
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8099/health"]
