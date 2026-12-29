#!/bin/sh
# Prova cloudflared senza un tunnel vero:
#  1. senza token resta in attesa, sano, con un solo messaggio nel registro;
#  2. un token scritto come lo scrive il backend (gruppo 65532, umask 027)
#     viene letto e cloudflared prova ad avviarsi;
#  3. tolto il token, il container riparte e torna in attesa.
#
#   COMPOSE_CMD   comando compose dello stack
#   TUNNEL_VOLUME nome del volume docker del token (es. luma_tunnel)
set -eu

: "${COMPOSE_CMD:?serve COMPOSE_CMD}"
: "${TUNNEL_VOLUME:?serve TUNNEL_VOLUME}"
HELPER_IMAGE="${HELPER_IMAGE:-alpine:3.25}"
fails=0
ok() { echo "ok    $1"; }
ko() { echo "ERR   $1${2:+ ($2)}"; fails=$((fails + 1)); }

cid="$($COMPOSE_CMD ps -q cloudflared)"
[ -n "$cid" ] || { echo "tunnel-wait: cloudflared non è avviato" >&2; exit 1; }

as_backend() {
    # Stesso utente e gruppi che il backend ha in compose.yaml.
    docker run --rm --user 10001:10001 --group-add 65532 -v "$TUNNEL_VOLUME:/run/luma-tunnel" "$HELPER_IMAGE" sh -c "$1"
}

as_backend 'rm -f /run/luma-tunnel/token'
sleep 12
logs="$(docker logs "$cid" 2>&1)"
waits="$(printf '%s\n' "$logs" | grep -c 'in attesa del token' || true)"
if [ "$waits" -ge 1 ] && [ "$waits" -le 2 ]; then ok "senza token: in attesa, messaggio non ripetuto ($waits)"; else ko "senza token: messaggio di attesa" "$waits volte"; fi
if printf '%s\n' "$logs" | grep -qi 'error\|ERR '; then ko "senza token: nessun errore nel registro"; else ok "senza token: nessun errore nel registro"; fi
restarts="$(docker inspect -f '{{.RestartCount}}' "$cid")"
if [ "$restarts" = 0 ]; then ok "senza token: nessun riavvio del container"; else ko "senza token: nessun riavvio" "$restarts"; fi
if docker exec "$cid" /usr/local/bin/luma-cloudflared-healthcheck; then ok "senza token: controllo di salute superato"; else ko "senza token: controllo di salute"; fi
perm="$(docker exec "$cid" stat -c '%u:%g %a' /run/luma-tunnel)"
if [ "$perm" = "65532:65532 2770" ]; then ok "cartella del token 65532:65532 2770"; else ko "cartella del token" "$perm"; fi

# Token finto nel formato giusto (base64 di un JSON), scritto dal "backend".
fake="$(printf '{"a":"%s","t":"%s","s":"%s"}' 00000000000000000000000000000000 00000000-0000-0000-0000-000000000000 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA= | base64 | tr -d '\n')"
as_backend "umask 027; printf '%s' '$fake' > /run/luma-tunnel/token.tmp && mv /run/luma-tunnel/token.tmp /run/luma-tunnel/token && stat -c '%u:%g %a' /run/luma-tunnel/token"
sleep 10
if docker exec "$cid" pgrep -x cloudflared >/dev/null; then ok "con token: il tunnel parte"; else ko "con token: il tunnel parte" "$(docker logs --since 15s "$cid" 2>&1 | tail -5)"; fi
if docker exec -u 65532:65532 "$cid" test -r /run/luma-tunnel/token; then ok "con token: il file del backend è leggibile da cloudflared"; else ko "con token: il file del backend è leggibile da cloudflared"; fi
if docker exec "$cid" /usr/local/bin/luma-cloudflared-healthcheck 2>/dev/null; then ko "con token finto: il controllo di salute fallisce"; else ok "con token finto: il controllo di salute fallisce"; fi

# Tolto il token lo script termina e Docker riavvia il container.
as_backend 'rm -f /run/luma-tunnel/token'
i=0
until docker logs "$cid" 2>&1 | tail -1 | grep -q 'in attesa del token' || [ "$i" -ge 45 ]; do i=$((i + 1)); sleep 1; done
if docker logs "$cid" 2>&1 | tail -1 | grep -q 'in attesa del token'; then ok "token tolto: di nuovo in attesa"; else ko "token tolto: di nuovo in attesa" "$(docker logs "$cid" 2>&1 | tail -3)"; fi
if docker exec "$cid" pgrep -x cloudflared >/dev/null; then ko "token tolto: cloudflared fermo"; else ok "token tolto: cloudflared fermo"; fi

if [ "$fails" -gt 0 ]; then echo "tunnel-wait: $fails controlli falliti"; exit 1; fi
echo "tunnel-wait: tutto a posto"
