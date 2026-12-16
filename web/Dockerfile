# Immagine "web": compila il frontend con Node e lo serve con Caddy su Alpine.
# Contesto di build: radice della repository.
ARG NODE_VERSION=22
ARG CADDY_VERSION=2.11.9

FROM node:${NODE_VERSION}-alpine AS build
ARG FRONTEND_REQUIRED=1
ENV FRONTEND_REQUIRED=${FRONTEND_REQUIRED}
WORKDIR /src/frontend
COPY web/placeholder /placeholder
COPY docs/design/token.css /placeholder/token.css
COPY web/build-frontend.sh /usr/local/bin/build-frontend
# Il frontend legge token e contratto dai percorsi della repository.
COPY docs/design /src/docs/design
COPY contracts /src/contracts
COPY frontend /src/frontend
RUN sh /usr/local/bin/build-frontend

FROM caddy:${CADDY_VERSION}-alpine
COPY web/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /out/kiosk /srv/kiosk
COPY --from=build /out/console /srv/console
RUN caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
EXPOSE 8080 8081 8082 8083
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8099/health"]
