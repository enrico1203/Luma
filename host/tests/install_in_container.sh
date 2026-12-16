#!/bin/sh
# Prova install.sh in un container Debian usa e getta, con systemctl e
# systemd-tmpfiles finti. Controlla installazione, idempotenza e disinstallazione.
#
#   sh host/tests/install_in_container.sh      (dalla radice della repository, con Docker)
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
IMAGE="${IMAGE:-debian:trixie-slim}"

docker run --rm -i -v "$ROOT:/src:ro" "$IMAGE" bash -s <<'EOF'
set -euo pipefail
mkdir -p /stub /var/log/stub
for c in systemctl systemd-tmpfiles python3; do
  cat > /stub/$c <<STUB
#!/bin/sh
echo "$c \$*" >> /var/log/stub/calls
exit 0
STUB
  chmod +x /stub/$c
done
export PATH=/stub:$PATH
useradd -m -u 1000 schermo
mkdir -p /etc/lightdm/lightdm.conf.d
printf '[Seat:*]\nautologin-user=schermo\n' > /etc/lightdm/lightdm.conf.d/10-autologin.conf
groupadd -r video 2>/dev/null || true; groupadd -r render 2>/dev/null || true; groupadd -r input 2>/dev/null || true

fail() { echo "FALLITO: $*"; exit 1; }

echo "== prova"
bash /src/host/install.sh --dry-run > /tmp/dry.txt
grep -q '^\[prova\] groupadd --system luma' /tmp/dry.txt || fail "dry-run senza groupadd"
[ ! -e /opt/luma ] || fail "dry-run ha creato /opt/luma"
getent group luma >/dev/null && fail "dry-run ha creato il gruppo"
[ ! -s /var/log/stub/calls ] || fail "dry-run ha chiamato systemctl"

echo "== prima installazione"
bash /src/host/install.sh > /tmp/1.txt
getent group luma >/dev/null || fail "gruppo luma mancante"
getent passwd luma | grep -q nologin || fail "utente luma"
[ -f /opt/luma/host/hostd/luma_hostd/protocol.py ] || fail "hostd non copiato"
[ -x /opt/luma/host/kiosk/luma-kiosk.sh ] || fail "kiosk non copiato"
[ -f /opt/luma/host/kiosk/token.css ] || fail "token.css mancante"
grep -q '^User=schermo$' /etc/systemd/system/luma-kiosk.service || fail "utente del kiosk"
grep -q 'XAUTHORITY=/home/schermo/.Xauthority' /etc/systemd/system/luma-kiosk.service || fail "XAUTHORITY"
grep -q 'PYTHONPATH=/opt/luma/host/hostd' /etc/systemd/system/luma-hostd.service || fail "PYTHONPATH"
grep -q '@' /etc/systemd/system/luma-hostd.service && grep -q '@[A-Z_]*@' /etc/systemd/system/luma-hostd.service && fail "segnaposto rimasto"
[ "$(stat -c '%a %G' /etc/luma)" = "750 luma" ] || fail "permessi di /etc/luma"
[ "$(stat -c %a /etc/luma/hostd.env)" = "640" ] || fail "permessi di hostd.env"
id -nG schermo | grep -qw video || fail "gruppo video"
grep -q 'systemctl restart luma-hostd.service' /var/log/stub/calls || fail "hostd non avviato"
grep -q 'systemctl enable --quiet luma-kiosk.service' /var/log/stub/calls || fail "kiosk non abilitato"

echo "== seconda installazione (nessun cambiamento)"
echo "# modifica locale" >> /etc/luma/hostd.env
: > /var/log/stub/calls
bash /src/host/install.sh > /tmp/2.txt
grep -q '^scritto' /tmp/2.txt && fail "la seconda installazione ha riscritto file: $(grep '^scritto' /tmp/2.txt)"
grep -q '# modifica locale' /etc/luma/hostd.env || fail "hostd.env sovrascritto"
grep -q 'systemctl restart' /var/log/stub/calls && fail "riavvio inutile"
grep -q 'daemon-reload' /var/log/stub/calls && fail "daemon-reload inutile"
grep -q 'systemctl start luma-hostd.service' /var/log/stub/calls || fail "start mancante"

echo "== disinstallazione"
bash /src/host/install.sh --uninstall > /tmp/3.txt
[ ! -e /etc/systemd/system/luma-hostd.service ] || fail "unità rimasta"
[ -d /opt/luma ] || fail "ha cancellato /opt/luma"

echo "== utente inesistente"
if bash /src/host/install.sh --kiosk-user nessuno > /tmp/4.txt 2>&1; then fail "accettato utente inesistente"; fi
if bash /src/host/install.sh --kiosk-user root > /tmp/5.txt 2>&1; then fail "accettato root"; fi
if bash /src/host/install.sh --prefix 'rel/x' > /tmp/6.txt 2>&1; then fail "accettato prefisso relativo"; fi
echo "TUTTO OK"
EOF
