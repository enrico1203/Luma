#!/bin/sh
# Prepara un Raspberry Pi e avvia luma-node in Docker. Si può rilanciare.
#
#   sh nodes/install.sh INDIRIZZO_HUB [DRIVER_EINK] [telecamera]
#
# INDIRIZZO_HUB è quello con cui il nodo raggiunge l'hub, anche via Tailscale.
# DRIVER_EINK è "none" (predefinito) oppure "waveshare-2in13b-v4".
# Con "telecamera" usa l'immagine che contiene rpicam-vid e ffmpeg.
# Se l'immagine è già stata caricata non la ricompila.
set -eu

hub=${1:?uso: install.sh INDIRIZZO_HUB [DRIVER_EINK] [telecamera]}
eink=${2:-none}
case ${3:-} in
    "") file=compose.yaml ;;
    telecamera) file=compose.yaml:compose.telecamera.yaml ;;
    *) echo "opzione sconosciuta: $3" >&2; exit 1 ;;
esac
cd "$(dirname "$0")"

sudo raspi-config nonint do_i2c 0
sudo raspi-config nonint do_spi 0
sudo raspi-config nonint do_serial_cons 1
sudo raspi-config nonint do_serial_hw 0

if ! command -v docker >/dev/null; then
    # shellcheck source=/dev/null
    . /etc/os-release
    sudo install -m 0755 -d /etc/apt/keyrings
    sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
    echo "deb [arch=arm64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $VERSION_CODENAME stable" |
        sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
    sudo apt-get update
    sudo apt-get install -y --no-install-recommends docker-ce docker-ce-cli containerd.io docker-compose-plugin
    sudo systemctl enable --now docker
fi

cat >.env <<FINE
COMPOSE_FILE=$file
LUMA_HUB_IP=$hub
LUMA_EINK=$eink
LUMA_HARDWARE=$(tr -d '\0' </proc/device-tree/model)
FINE

if [ ! -e /dev/serial0 ]; then
    echo "La seriale si attiva al riavvio: lancia 'sudo reboot', poi di nuovo questo script."
    exit 1
fi

sudo docker image inspect "$(sudo docker compose config --images)" >/dev/null 2>&1 || sudo docker compose build
sudo docker compose up -d
echo "Nodo avviato. Il codice di abbinamento è sull'e-ink e in: sudo docker compose logs"
