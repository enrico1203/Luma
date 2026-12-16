# cloudflared per LUMA: aspetta il token scritto dal backend, poi avvia il
# tunnel. L'immagine ufficiale non ha una shell, quindi il binario viene
# copiato su Alpine insieme allo script di attesa.
ARG CLOUDFLARED_VERSION=2026.12.0
ARG ALPINE_VERSION=3.25

FROM cloudflare/cloudflared:${CLOUDFLARED_VERSION} AS upstream

FROM alpine:${ALPINE_VERSION}
RUN apk add --no-cache ca-certificates su-exec tini \
    && addgroup -S -g 65532 cloudflared \
    && adduser -S -D -H -u 65532 -G cloudflared cloudflared
COPY --from=upstream /usr/local/bin/cloudflared /usr/local/bin/cloudflared
COPY cloudflared/entrypoint.sh /usr/local/bin/luma-cloudflared
COPY cloudflared/healthcheck.sh /usr/local/bin/luma-cloudflared-healthcheck
RUN chmod 0755 /usr/local/bin/luma-cloudflared /usr/local/bin/luma-cloudflared-healthcheck \
    && cloudflared --version
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["/usr/local/bin/luma-cloudflared-healthcheck"]
ENTRYPOINT ["/sbin/tini", "--", "/usr/local/bin/luma-cloudflared"]
