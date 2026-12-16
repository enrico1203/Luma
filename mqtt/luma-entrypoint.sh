#!/bin/sh
# Avvio di Mosquitto per LUMA.
#
# 1. Al primo avvio crea il file di Dynamic Security con l'utente del backend
#    (amministratore di dynsec più lettura/scrittura su luma/#) e i ruoli fissi.
# 2. A ogni avvio riallinea la password del backend al file segreto, così basta
#    cambiare il file e riavviare il container per ruotarla.
# 3. Se LUMA_MQTT_SEED_FILE è impostato (solo sviluppo), crea o aggiorna i
#    client elencati, con le password lette da LUMA_MQTT_CLIENT_SECRETS_DIR.
#
# Il broker vero parte solo alla fine, con exec, come utente mosquitto.
set -eu

DYNSEC_FILE="${LUMA_DYNSEC_FILE:-/mosquitto/data/dynamic-security.json}"
ADMIN_USER="${LUMA_MQTT_BACKEND_USERNAME:-backend}"
ADMIN_PASSWORD_FILE="${LUMA_MQTT_BACKEND_PASSWORD_FILE:-/run/secrets/mqtt_backend_password}"
SEED_FILE="${LUMA_MQTT_SEED_FILE:-}"
CLIENT_SECRETS_DIR="${LUMA_MQTT_CLIENT_SECRETS_DIR:-/run/secrets/mqtt-clients}"
BOOT_PORT=18830

log() { echo "luma-mqtt: $*"; }
die() { echo "luma-mqtt: errore: $*" >&2; exit 1; }

read_secret() {
    # Legge un file segreto togliendo spazi e a capo finali.
    [ -r "$1" ] || return 1
    tr -d '\r\n' < "$1"
}

[ -r "$ADMIN_PASSWORD_FILE" ] || die "manca il file con la password del backend ($ADMIN_PASSWORD_FILE). Esegui scripts/gen-secrets.sh"
ADMIN_PASSWORD="$(read_secret "$ADMIN_PASSWORD_FILE")"
[ "${#ADMIN_PASSWORD}" -ge 16 ] || die "la password del backend deve avere almeno 16 caratteri"

mkdir -p "$(dirname "$DYNSEC_FILE")"

# Il broker gira come utente mosquitto e deve poter leggere il file, altrimenti
# il plugin ne genera uno predefinito con password casuali.
fix_owner() {
    if [ "$(id -u)" = 0 ]; then chown mosquitto:mosquitto "$DYNSEC_FILE"; fi
}

# mosquitto_ctrl esce sempre con 0: l'esito si legge dall'output. Un comando
# riuscito non stampa nulla, a parte l'avviso sulla connessione in chiaro.
ctl() {
    out="$(mosquitto_ctrl -h 127.0.0.1 -p "$BOOT_PORT" -u "$ADMIN_USER" -P "$ADMIN_PASSWORD" \
        dynsec "$@" 2>&1 | grep -v -e '^Warning: You are running' -e '^This means all of' -e '^$' || true)"
    case "$out" in
        *rror*|*"not authori"*|*"Not authori"*) echo "$out"; return 1 ;;
    esac
    [ -z "$out" ] || echo "$out"
    return 0
}

# Come ctl, ma "esiste già" non è un errore: la procedura si può ripetere.
ctl_soft() {
    res="$(ctl "$@")" && return 0
    case "$res" in
        *"already exists"*) return 0 ;;
    esac
    echo "luma-mqtt: dynsec $*: $res" >&2
    return 1
}

# Assegna un ruolo solo se il client non lo ha già: a un'assegnazione doppia
# dynsec risponde "Internal error".
add_client_role() {
    info="$(ctl getClient "$1")" || return 1
    if echo "$info" | grep -q "[[:space:]]$2 (priority"; then
        return 0
    fi
    ctl addClientRole "$@" >/dev/null
}

role_acls() {
    # role_acls <ruolo> <acltype topic allow|deny [priorità]>...
    role="$1"; shift
    ctl_soft createRole "$role" >/dev/null
    while [ "$#" -gt 0 ]; do
        # shellcheck disable=SC2086
        ctl_soft addRoleACL "$role" $1 >/dev/null
        shift
    done
}

# Ruoli previsti da contracts/mqtt.md. Il backend crea gli stessi ruoli per i
# nodi abbinati: node-<id> e gateway-<id>.
ensure_backend_role() {
    role_acls luma-backend \
        "publishClientSend luma/# allow" \
        "publishClientReceive luma/# allow" \
        "subscribePattern luma/# allow" \
        "unsubscribePattern luma/# allow"
    add_client_role "$ADMIN_USER" luma-backend 10 >/dev/null
}

ensure_wled_role() {
    role_acls wled \
        "publishClientSend luma/led/# allow" \
        "publishClientReceive luma/led/# allow" \
        "subscribePattern luma/led/# allow" \
        "unsubscribePattern luma/led/# allow"
}

ensure_node_role() {
    id="$1"
    base="luma/nodes/$id"
    role_acls "node-$id" \
        "publishClientSend $base/config/set deny 10" \
        "publishClientSend $base/cmd deny 10" \
        "publishClientSend $base/# allow" \
        "subscribeLiteral $base/config/set allow" \
        "subscribeLiteral $base/cmd allow" \
        "publishClientReceive $base/config/set allow" \
        "publishClientReceive $base/cmd allow" \
        "unsubscribePattern $base/# allow"
}

ensure_gateway_role() {
    id="$1"
    base="luma/gateways/$id"
    role_acls "gateway-$id" \
        "publishClientSend $base/peers deny 10" \
        "publishClientSend $base/# allow" \
        "subscribeLiteral $base/peers allow" \
        "publishClientReceive $base/peers allow" \
        "unsubscribePattern $base/# allow"
}

boot_pid=""
start_boot_broker() {
    conf="/tmp/luma-mqtt-boot.conf"
    cat > "$conf" <<CONF
allow_anonymous false
listener $BOOT_PORT 127.0.0.1
plugin /usr/lib/mosquitto_dynamic_security.so
plugin_opt_config_file $DYNSEC_FILE
persistence false
log_dest stderr
log_type error
CONF
    mosquitto -c "$conf" &
    boot_pid=$!
    i=0
    until ctl getDefaultACLAccess >/dev/null 2>&1; do
        i=$((i + 1))
        [ "$i" -le 50 ] || die "il broker di inizializzazione non risponde"
        kill -0 "$boot_pid" 2>/dev/null || die "il broker di inizializzazione si è fermato"
        sleep 0.2
    done
}

stop_boot_broker() {
    [ -n "$boot_pid" ] || return 0
    kill "$boot_pid" 2>/dev/null || true
    wait "$boot_pid" 2>/dev/null || true
    boot_pid=""
}
trap stop_boot_broker EXIT

seed_clients() {
    # Formato di ogni riga: <utente> <ruolo>...   ruoli: wled, node:<id>, gateway:<id>
    # Righe vuote e commenti (#) ignorati.
    grep -v '^[[:space:]]*\(#\|$\)' "$SEED_FILE" | while read -r user roles; do
        pw="$(read_secret "$CLIENT_SECRETS_DIR/$user")" || {
            log "salto $user: manca $CLIENT_SECRETS_DIR/$user"
            continue
        }
        if ctl getClient "$user" >/dev/null 2>&1; then
            ctl setClientPassword "$user" "$pw" >/dev/null
        else
            ctl createClient "$user" -p "$pw" >/dev/null
        fi
        for spec in $roles; do
            case "$spec" in
                wled) ensure_wled_role; role=wled ;;
                node:*) ensure_node_role "${spec#node:}"; role="node-${spec#node:}" ;;
                gateway:*) ensure_gateway_role "${spec#gateway:}"; role="gateway-${spec#gateway:}" ;;
                *) log "ruolo sconosciuto per $user: $spec"; continue ;;
            esac
            add_client_role "$user" "$role" >/dev/null
        done
        log "client di sviluppo pronto: $user"
    done
}

if [ ! -s "$DYNSEC_FILE" ]; then
    log "primo avvio: creo $DYNSEC_FILE con l'utente $ADMIN_USER"
    mosquitto_ctrl dynsec init "$DYNSEC_FILE" "$ADMIN_USER" "$ADMIN_PASSWORD" >/dev/null
    chmod 600 "$DYNSEC_FILE"
    fix_owner
    start_boot_broker
    ensure_backend_role
    ensure_wled_role
    # Chi non ha un ruolo non può né scrivere né iscriversi.
    ctl setDefaultACLAccess publishClientSend deny >/dev/null
    ctl setDefaultACLAccess subscribe deny >/dev/null
    ctl setDefaultACLAccess publishClientReceive deny >/dev/null
else
    # Riallinea la password del backend senza avviare il broker.
    mosquitto_ctrl -f "$DYNSEC_FILE" dynsec setClientPassword "$ADMIN_USER" "$ADMIN_PASSWORD" >/dev/null
    fix_owner
fi

if [ -n "$SEED_FILE" ]; then
    [ -r "$SEED_FILE" ] || die "LUMA_MQTT_SEED_FILE punta a un file che non esiste: $SEED_FILE"
    [ -n "$boot_pid" ] || start_boot_broker
    seed_clients
fi

stop_boot_broker
trap - EXIT
unset ADMIN_PASSWORD

if [ "$(id -u)" = 0 ]; then
    chown -R mosquitto:mosquitto /mosquitto/data
fi
log "avvio del broker"
exec mosquitto -c /mosquitto/config/mosquitto.conf
