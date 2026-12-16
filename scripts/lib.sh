# shellcheck shell=sh
# Funzioni comuni agli script. Da includere con: . "$(dirname "$0")/lib.sh"

# Legge .env senza sovrascrivere le variabili già impostate nell'ambiente
# (quelle passate sulla riga di comando vincono). Le variabili vuote in .env
# non contano come impostate.
load_env() {
    [ -f "${1:-.env}" ] || return 0
    while IFS= read -r line || [ -n "$line" ]; do
        case "$line" in ''|\#*) continue ;; esac
        key="${line%%=*}"
        val="${line#*=}"
        case "$key" in
            *[!A-Za-z0-9_]*|[0-9]*|'') continue ;;
        esac
        [ -n "$val" ] || continue
        eval "cur=\${$key:-}"
        # shellcheck disable=SC2154 # cur è assegnata da eval
        [ -n "$cur" ] || export "$key=$val"
    done < "${1:-.env}"
}
