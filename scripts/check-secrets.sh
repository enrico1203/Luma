#!/bin/sh
# Cerca segreti e indirizzi privati con gitleaks e .gitleaks.toml.
#
#   scripts/check-secrets.sh            modifiche in stage (pre-commit)
#   scripts/check-secrets.sh --all      tutta la storia git
#   scripts/check-secrets.sh --dir      file presenti nella cartella
#
# Le regole con tag "avvertenza" (indirizzi 192.168.x e Tailscale 100.x)
# vengono stampate ma non bloccano. Tutte le altre bloccano.
# Usa gitleaks locale se c'è, altrimenti l'immagine Docker ufficiale.
set -eu

cd "$(git rev-parse --show-toplevel)"
mode="${1:---staged}"
GITLEAKS_IMAGE="${GITLEAKS_IMAGE:-ghcr.io/gitleaks/gitleaks:v8.30.1}"
report="$(mktemp "${TMPDIR:-/tmp}/gitleaks.XXXXXX")"
trap 'rm -f "$report"' EXIT

gitleaks_run() {
    if command -v gitleaks >/dev/null 2>&1; then
        gitleaks "$@" --report-path "$report"
    elif command -v docker >/dev/null 2>&1; then
        docker run --rm -v "$PWD:/repo" -w /repo "$GITLEAKS_IMAGE" "$@" --report-path /dev/stdout > "$report"
    else
        echo "check-secrets: serve gitleaks oppure docker" >&2
        exit 2
    fi
}

common="--config .gitleaks.toml --redact --no-banner --exit-code 0 --report-format json --log-level warn"
case "$mode" in
    --staged) set -- git --staged ;;
    --all) set -- git ;;
    --dir) set -- dir ;;
    *) echo "uso: $0 [--staged|--all|--dir]" >&2; exit 2 ;;
esac
# shellcheck disable=SC2086
gitleaks_run "$@" $common .

[ -s "$report" ] || echo '[]' > "$report"

summarise() {
    # Stampa "B" o "A" (bloccante, avvertenza) seguito da regola, file e riga.
    if command -v jq >/dev/null 2>&1; then
        jq -r '.[] | ((if ((.Tags // []) | index("avvertenza")) then "A" else "B" end) + "\t" + .RuleID + "\t" + .File + ":" + (.StartLine|tostring))' "$report"
    elif command -v python3 >/dev/null 2>&1; then
        python3 -c '
import json, sys
for f in json.load(open(sys.argv[1])):
    kind = "A" if "avvertenza" in (f.get("Tags") or []) else "B"
    print(f"{kind}\t{f[\"RuleID\"]}\t{f[\"File\"]}:{f[\"StartLine\"]}")
' "$report"
    else
        echo "check-secrets: serve jq o python3 per leggere il rapporto" >&2
        exit 2
    fi
}

out="$(summarise)"
warnings="$(printf '%s\n' "$out" | grep '^A' || true)"
blocking="$(printf '%s\n' "$out" | grep '^B' || true)"

if [ -n "$warnings" ]; then
    echo "check-secrets: AVVERTENZA, indirizzi privati (controlla che non siano reali):"
    printf '%s\n' "$warnings" | cut -f2- | sed 's/^/  /'
fi
if [ -n "$blocking" ]; then
    echo "check-secrets: possibili segreti, commit bloccato:"
    printf '%s\n' "$blocking" | cut -f2- | sed 's/^/  /'
    exit 1
fi
echo "check-secrets: nessun segreto trovato"
