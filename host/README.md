# host

Quello che di LUMA gira sull'host del Pi 5 e non in un container.

| Cartella | Cosa contiene |
|---|---|
| `hostd/` | `luma-hostd`, servizio systemd con socket Unix per il backend. Protocollo e comandi in `hostd/README.md` |
| `kiosk/` | avvio di Chromium a schermo intero sul display, unità systemd, misure di H-01 e H-04 in `kiosk/MISURE.md` |
| `install.sh` | installazione sull'host |

Il simulatore di `luma-hostd` per lo sviluppo è in `simulators/sim_hostd`.

## Installazione

Requisiti: Debian 13 (o Raspberry Pi OS Trixie), systemd, Python 3.13, Docker con compose, lightdm con accesso automatico per il display.

```sh
sudo host/install.sh --dry-run      # mostra cosa farebbe
sudo host/install.sh                # installa e avvia hostd e kiosk
sudo host/install.sh --packages     # installa anche chromium, xset e unclutter se mancano
sudo host/install.sh --no-kiosk     # solo hostd
sudo host/install.sh --uninstall    # toglie le unità, lascia dati e configurazione
```

Cosa fa:

1. crea il gruppo e l'utente di sistema `luma` (senza shell né cartella personale);
2. copia `hostd/luma_hostd` e i file del kiosk in `/opt/luma/host/` (`--prefix` per cambiarla), più `docs/design/token.css` per la pagina d'attesa;
3. scrive `/etc/luma/hostd.env` e `/etc/luma/kiosk.env` solo se non esistono;
4. installa `/etc/tmpfiles.d/luma.conf` (cartella `/run/luma`, `root:luma`, 0750);
5. installa `luma-hostd.service` e `luma-kiosk.service` in `/etc/systemd/system`, sostituendo cartella e utente del display, poi li abilita e li avvia;
6. aggiunge l'utente del display ai gruppi `video`, `render` e `input`.

L'utente del display è quello di `autologin-user` in `/etc/lightdm`, oppure `--kiosk-user`. Il kiosk non parte mai come root.

Si può rilanciare: i file uguali non vengono riscritti e un servizio si riavvia solo se i suoi file sono cambiati. Alla fine lo script stampa il gid del gruppo `luma`, da mettere nel `group_add` del backend (vedi `hostd/README.md`).

Lo script non tocca la rete, NetworkManager, `config.txt` né la configurazione di lightdm.
