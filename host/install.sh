#!/bin/bash
# Installa sull'host del Pi la parte di LUMA che non sta nei container:
# luma-hostd (socket per il backend) e il kiosk (Chromium sul display).
#
#   sudo host/install.sh [opzioni]
#
# Opzioni:
#   --dry-run            mostra cosa farebbe, senza cambiare nulla
#   --prefix DIR         cartella di installazione (/opt/luma)
#   --kiosk-user UTENTE  utente della sessione X (predefinito: autologin di lightdm)
#   --no-kiosk           non installa il kiosk
#   --no-hostd           non installa luma-hostd
#   --no-start           installa e abilita, ma non avvia né riavvia i servizi
#   --packages           installa con apt i pacchetti mancanti (chromium, xset, unclutter)
#   --uninstall          toglie unità e file di sistema; lascia $PREFIX e /var/lib/luma
#   -h, --help
#
# Si può rilanciare quante volte si vuole: copia solo i file cambiati e
# riavvia solo i servizi i cui file sono cambiati.
set -euo pipefail

SRC="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX=/opt/luma
KIOSK_USER=""
DRY=0
DO_KIOSK=1
DO_HOSTD=1
START=1
PACKAGES=0
UNINSTALL=0
CHANGED_HOSTD=0
CHANGED_KIOSK=0
CHANGED_UNITS=0

say() { printf '%s\n' "$*"; }
warn() { printf 'attenzione: %s\n' "$*" >&2; }
die() { printf 'errore: %s\n' "$*" >&2; exit 1; }

usage() { sed -n '2,20p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY=1 ;;
        --prefix) PREFIX="${2:?manca la cartella}"; shift ;;
        --kiosk-user) KIOSK_USER="${2:?manca il nome utente}"; shift ;;
        --no-kiosk) DO_KIOSK=0 ;;
        --no-hostd) DO_HOSTD=0 ;;
        --no-start) START=0 ;;
        --packages) PACKAGES=1 ;;
        --uninstall) UNINSTALL=1 ;;
        -h|--help) usage; exit 0 ;;
        *) die "opzione sconosciuta: $1 (vedi --help)" ;;
    esac
    shift
done

case "$PREFIX" in /*) ;; *) die "--prefix deve essere un percorso assoluto" ;; esac
case "$PREFIX" in *[!A-Za-z0-9/._-]*) die "--prefix contiene caratteri non ammessi" ;; esac

# Esegue un comando, oppure lo mostra con --dry-run.
run() {
    if [ "$DRY" = 1 ]; then
        say "[prova] $*"
    else
        "$@"
    fi
}

# Copia un file solo se è diverso. Restituisce 0 se l'ha cambiato.
put() {
    local mode="$1" src="$2" dst="$3"
    if [ -f "$dst" ] && cmp -s "$src" "$dst"; then
        if [ "$(stat -c %a "$dst")" != "$mode" ]; then
            run chmod "$mode" "$dst"
        fi
        return 1
    fi
    if [ "$DRY" = 1 ]; then
        say "[prova] scrive $dst ($mode)"
    else
        install -D -m "$mode" "$src" "$dst.luma-new"
        mv -f "$dst.luma-new" "$dst"
        say "scritto $dst"
    fi
    return 0
}

# Come put, ma sostituisce prima i segnaposto @...@.
put_template() {
    local mode="$1" src="$2" dst="$3" tmp
    tmp="$(mktemp)"
    sed -e "s|@PREFIX@|$PREFIX|g" -e "s|@KIOSK_USER@|$KIOSK_USER|g" -e "s|@KIOSK_HOME@|$KIOSK_HOME|g" "$src" >"$tmp"
    if grep -q '@[A-Z_]*@' "$tmp"; then
        rm -f "$tmp"
        die "segnaposto non sostituito in $src"
    fi
    local rc=1
    put "$mode" "$tmp" "$dst" && rc=0
    rm -f "$tmp"
    return $rc
}

# Copia un file d'esempio solo se la destinazione non esiste.
put_once() {
    local mode="$1" src="$2" dst="$3"
    [ -e "$dst" ] && return 0
    put "$mode" "$src" "$dst" || true
}

detect_kiosk_user() {
    local u=""
    if [ -d /etc/lightdm ]; then
        u="$(grep -rhs '^[[:space:]]*autologin-user[[:space:]]*=' /etc/lightdm/lightdm.conf /etc/lightdm/lightdm.conf.d/ 2>/dev/null \
            | tail -n 1 | cut -d= -f2 | tr -d '[:space:]')" || true
    fi
    printf '%s' "$u"
}

check_python() {
    command -v python3 >/dev/null || die "python3 non trovato"
    python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 13) else 1)' \
        || die "serve Python 3.13 o successivo (trovato $(python3 -V 2>&1))"
}

# --- disinstallazione ---------------------------------------------------------------

uninstall() {
    for unit in luma-kiosk.service luma-hostd.service; do
        if systemctl list-unit-files "$unit" >/dev/null 2>&1 && [ -f "/etc/systemd/system/$unit" ]; then
            run systemctl disable --now "$unit" || true
            run rm -f "/etc/systemd/system/$unit"
        fi
    done
    run rm -f /etc/tmpfiles.d/luma.conf
    run systemctl daemon-reload
    say "Unità tolte. Restano $PREFIX, /etc/luma, /var/lib/luma e il gruppo luma."
}

# --- installazione ------------------------------------------------------------------

install_common() {
    if ! getent group luma >/dev/null; then
        run groupadd --system luma
    fi
    if ! getent passwd luma >/dev/null; then
        run useradd --system --gid luma --no-create-home --home-dir "$PREFIX" --shell /usr/sbin/nologin luma
    fi
    run install -d -m 0755 "$PREFIX" "$PREFIX/host"
    run install -d -m 0750 -o root -g luma /etc/luma
}

install_hostd() {
    check_python
    local f
    while IFS= read -r f; do
        put 0644 "$SRC/host/hostd/luma_hostd/$f" "$PREFIX/host/hostd/luma_hostd/$f" && CHANGED_HOSTD=1
    done < <(cd "$SRC/host/hostd/luma_hostd" && find . -name '*.py' -printf '%P\n' | sort)
    put 0644 "$SRC/host/hostd/README.md" "$PREFIX/host/hostd/README.md" || true
    put_once 0640 "$SRC/host/hostd/hostd.env.example" /etc/luma/hostd.env
    if put 0644 "$SRC/host/hostd/luma.tmpfiles" /etc/tmpfiles.d/luma.conf; then
        run systemd-tmpfiles --create /etc/tmpfiles.d/luma.conf
    fi
    if put_template 0644 "$SRC/host/hostd/luma-hostd.service.in" /etc/systemd/system/luma-hostd.service; then
        CHANGED_HOSTD=1
        CHANGED_UNITS=1
    fi
}

install_kiosk() {
    command -v xset >/dev/null || MISSING+=("x11-xserver-utils")
    command -v chromium >/dev/null || [ -x /usr/lib/chromium/chromium ] || MISSING+=("chromium")
    command -v unclutter >/dev/null || MISSING+=("unclutter-xfixes")
    if [ "${#MISSING[@]}" -gt 0 ]; then
        if [ "$PACKAGES" = 1 ]; then
            run apt-get install -y --no-install-recommends "${MISSING[@]}"
        else
            warn "mancano i pacchetti: ${MISSING[*]} (rilancia con --packages per installarli)"
        fi
    fi
    put 0755 "$SRC/host/kiosk/luma-kiosk.sh" "$PREFIX/host/kiosk/luma-kiosk.sh" && CHANGED_KIOSK=1
    put 0644 "$SRC/host/kiosk/attesa.html" "$PREFIX/host/kiosk/attesa.html" && CHANGED_KIOSK=1
    put 0644 "$SRC/docs/design/token.css" "$PREFIX/host/kiosk/token.css" && CHANGED_KIOSK=1
    put 0644 "$SRC/host/kiosk/README.md" "$PREFIX/host/kiosk/README.md" || true
    put_once 0644 "$SRC/host/kiosk/kiosk.env.example" /etc/luma/kiosk.env
    if put_template 0644 "$SRC/host/kiosk/luma-kiosk.service.in" /etc/systemd/system/luma-kiosk.service; then
        CHANGED_KIOSK=1
        CHANGED_UNITS=1
    fi
    # Il permesso sulla GPU arriva già dalla sessione di lightdm (ACL di logind);
    # i gruppi servono se il kiosk parte prima della sessione.
    local g
    for g in video render input; do
        if getent group "$g" >/dev/null && ! id -nG "$KIOSK_USER" | tr ' ' '\n' | grep -qx "$g"; then
            run usermod -aG "$g" "$KIOSK_USER"
        fi
    done
}

main() {
    if [ "$DRY" = 0 ] && [ "$(id -u)" != 0 ]; then
        die "va eseguito come root (oppure con --dry-run)"
    fi
    command -v systemctl >/dev/null || die "serve systemd"
    [ "$DRY" = 1 ] && say "Modalità prova: nessuna modifica al sistema."

    if [ "$UNINSTALL" = 1 ]; then
        uninstall
        return
    fi

    if [ "$DO_KIOSK" = 1 ]; then
        [ -n "$KIOSK_USER" ] || KIOSK_USER="$(detect_kiosk_user)"
        [ -n "$KIOSK_USER" ] || die "utente del display non trovato: usa --kiosk-user o --no-kiosk"
        case "$KIOSK_USER" in *[!a-z0-9_-]*) die "nome utente non valido: $KIOSK_USER" ;; esac
        getent passwd "$KIOSK_USER" >/dev/null || die "l'utente $KIOSK_USER non esiste"
        [ "$KIOSK_USER" != root ] || die "il kiosk non gira come root"
    else
        KIOSK_USER="${KIOSK_USER:-$(detect_kiosk_user)}"
    fi
    if [ -n "$KIOSK_USER" ] && getent passwd "$KIOSK_USER" >/dev/null; then
        KIOSK_HOME="$(getent passwd "$KIOSK_USER" | cut -d: -f6)"
    else
        KIOSK_USER=nobody
        KIOSK_HOME=/nonexistent
    fi
    command -v docker >/dev/null || warn "Docker non trovato: update_apply e service_restart non funzioneranno"

    MISSING=()
    install_common
    [ "$DO_HOSTD" = 1 ] && install_hostd
    [ "$DO_KIOSK" = 1 ] && install_kiosk

    if [ "$CHANGED_UNITS" = 1 ]; then
        run systemctl daemon-reload
    fi
    if [ "$DO_HOSTD" = 1 ]; then
        run systemctl enable --quiet luma-hostd.service
        if [ "$START" = 1 ]; then
            if [ "$CHANGED_HOSTD" = 1 ]; then
                run systemctl restart luma-hostd.service
            else
                run systemctl start luma-hostd.service
            fi
        fi
    fi
    if [ "$DO_KIOSK" = 1 ]; then
        run systemctl enable --quiet luma-kiosk.service
        if [ "$START" = 1 ]; then
            if [ "$CHANGED_KIOSK" = 1 ]; then
                run systemctl restart luma-kiosk.service
            else
                run systemctl start luma-kiosk.service
            fi
        fi
    fi

    local gid
    gid="$(getent group luma | cut -d: -f3 || true)"
    say ""
    say "Fatto."
    say "  luma-hostd: socket /run/luma/hostd.sock, gruppo luma (gid ${gid:-da creare})."
    say "  Nel compose il backend monta /run/luma e aggiunge il gruppo: group_add: [\"${gid:-<gid di luma>}\"]."
    [ "$DO_KIOSK" = 1 ] && say "  kiosk: utente $KIOSK_USER, pagina in /etc/luma/kiosk.env (predefinita http://127.0.0.1:8081/)."
    return 0
}

main
