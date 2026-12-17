# luma-hostd

Servizio systemd sull'host del Pi 5. Fa le poche operazioni che il backend non può fare da dentro il suo container: rete, display, riavvii, aggiornamenti. Il motivo è nella sezione 3 del piano ("Perché `luma-hostd`").

- Python 3.13 di sistema, solo libreria standard.
- Ascolta su `/run/luma/hostd.sock` e non apre porte di rete.
- Accetta un elenco chiuso di comandi con argomenti validati. Non usa mai la shell: ogni programma esterno parte con una lista di argomenti fissa.
- Il backend deve trattarlo come facoltativo: se il socket non c'è, risponde `hostd_unavailable`.

Lo stesso protocollo è implementato da `simulators/sim_hostd`, che si usa in sviluppo.

## Avvio

```sh
sudo host/install.sh            # installa e avvia (vedi host/README.md)
systemctl status luma-hostd
journalctl -u luma-hostd -f
```

Prova a mano, senza installare (non serve root per i comandi di sola lettura):

```sh
cd host/hostd
LUMA_HOSTD_SOCKET=/tmp/hostd.sock LUMA_HOSTD_SOCKET_GROUP= LUMA_HOSTD_STATE_DIR=/tmp/hostd-state \
  python3 -m luma_hostd serve &
LUMA_HOSTD_SOCKET=/tmp/hostd.sock python3 -m luma_hostd call network_status
LUMA_HOSTD_SOCKET=/tmp/hostd.sock python3 -m luma_hostd call display_power '{"on": false}'
```

Test (servono Python 3.13 e pytest):

```sh
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/python -m pytest -q host/hostd/tests
```

## Permessi del socket

| Oggetto | Proprietario | Permessi |
|---|---|---|
| `/run/luma/` (da `luma.tmpfiles`) | `root:luma` | `0750` |
| `/run/luma/hostd.sock` | `root:luma` | `0660` |

Il processo gira come root, perché deve usare NetworkManager, `systemctl` e Docker, con il resto del sistema in sola lettura (`ProtectSystem=full`, `ProtectHome=read-only`, `NoNewPrivileges`).

Solo chi appartiene al gruppo `luma` può aprire il socket. `install.sh` crea il gruppo e stampa il suo gid. Nel `compose.yaml` solo il servizio `backend` riceve il socket:

```yaml
services:
  backend:
    volumes:
      - /run/luma:/run/luma          # la cartella, non il file: il socket si ricrea a ogni riavvio
    group_add:
      - "${LUMA_HOSTD_GID}"          # gid del gruppo luma, stampato da install.sh
```

Gli altri container non montano `/run/luma`.

## Protocollo

Una connessione Unix stream e un oggetto JSON per riga, in UTF-8. Le risposte arrivano nell'ordine delle richieste.

```json
{"id": "42", "cmd": "display_power", "args": {"on": false}}
{"id": "42", "ok": true, "result": {"on": false, "method": "x11-dpms"}}
{"id": "43", "ok": false, "error": {"code": "invalid_args", "message": "Argomento 'on' non valido: deve essere true o false", "details": {"field": "on"}}}
```

- `id`: testo da 1 a 64 caratteri oppure intero. Torna uguale nella risposta.
- `cmd`: uno dei comandi qui sotto. `args` è facoltativo (`{}`).
- Campi in più, argomenti in più o di tipo sbagliato: errore, niente valori corretti in silenzio.
- Riga massima 16 KiB, al massimo 16 connessioni, una connessione inattiva si chiude dopo 300 s.
- `message` è in italiano e si può mostrare all'utente. `code` è stabile.

### Comandi

| Comando | Argomenti | Risultato | Tempo massimo |
|---|---|---|---|
| `network_status` | | vedi sotto | 5 s |
| `wifi_scan` | | `{"networks":[{"ssid","signal","security","secure","frequency_mhz","in_use","saved"}]}` | 35 s |
| `wifi_connect` | `ssid` (1–32 byte), `password` (vuota per rete aperta, 8–63 ASCII o 64 esadecimali), `hidden` (false) | `{"connected":true,"ssid","interface"}` | 120 s |
| `wifi_forget` | `ssid` | `{"forgotten":true,"ssid","profiles"}` | 20 s |
| `display_brightness` | `percent` 0–100, assente per leggere | `{"percent","method"}` | 15 s |
| `display_power` | `on` true/false, assente per leggere | `{"on","method"}` | 10 s |
| `kiosk_restart` | | `{"restarting":true,"unit"}` | 20 s |
| `service_restart` | `name`: `backend`, `web`, `mqtt`, `media`, `voice`, `cloudflared` | `{"service","status":"restarted"\|"scheduled"}` | 120 s |
| `host_info` | | modello, sistema, temperatura, memoria, dischi, uptime, limitazioni di frequenza | 5 s |
| `update_check` | | `{"checked_at","update_available","services":[...],"last_update"}` | 90 s |
| `update_apply` | | stato del lavoro, che continua in background | 5 s |
| `reboot`, `shutdown` | | `{"action","in_s"}`: parte dopo 2 s, così la risposta arriva | 5 s |

Il backend usa il tempo massimo della tabella per comando, non uno unico.

`service_restart` con `backend` risponde `scheduled` e riavvia dopo un secondo, perché il chiamante è proprio il backend.

`update_apply` annota le immagini attuali, esegue `docker compose pull` e `up -d`, poi aspetta che i servizi siano `healthy` (o `running` se non hanno healthcheck) per al massimo 180 s. Se un servizio diventa `unhealthy` o si ferma, rimette le immagini precedenti e rilancia `up -d`. L'esito si legge in `update_check.last_update.state`: `running`, `up_to_date`, `succeeded`, `rolled_back`, `rollback_failed`, `failed`, `interrupted`. Lavora sul progetto compose `luma` in `/opt/luma` (`LUMA_HOSTD_COMPOSE_DIR`, `LUMA_HOSTD_COMPOSE_PROJECT`, `LUMA_HOSTD_COMPOSE_FILES`).

### `network_status`

```json
{
  "state": "online",
  "state_since": "2026-12-16T17:10:06Z",
  "state_for_s": 3.0,
  "raw_state": "online",
  "raw_since": "2026-12-16T17:10:06Z",
  "pending": null,
  "grace_s": 30.0,
  "primary": "ethernet",
  "backend": "sysfs",
  "ethernet": {"present": true, "connected": true,
               "interfaces": [{"name": "eth0", "carrier": true, "operstate": "up", "speed_mbps": 1000, "addresses": ["192.0.2.10/24"]}]},
  "wifi": {"available": false, "managed": false, "reason": "disabled_in_config", "interface": null,
           "connected": false, "ssid": null, "signal": null, "saved": []},
  "internet": {"reachable": true, "checked_at": "2026-12-16T17:10:06Z", "latency_ms": 10.4, "target": "1.1.1.1:443"}
}
```

`state` segue la tabella "Primo avvio e rete" del piano:

| `state` | Significato | Il display |
|---|---|---|
| `no_link` | né cavo né WiFi | schermata WiFi |
| `no_internet` | collegato, internet non risponde | interfaccia con avviso |
| `online` | internet raggiungibile | nessun avviso per la rete |

- `state` passa a `no_link` solo dopo 30 s senza collegamento (`grace_s`). Nel frattempo `raw_state` è già `no_link` e `pending` dice da quanto: `{"state":"no_link","for_s":12.0,"after_s":30}`.
- Se da quando hostd è partito non c'è mai stato collegamento (prima accensione, avvio senza cavo) `no_link` vale subito.
- `state_since` e `state_for_s` dicono da quando vale lo stato. Quando `no_link` scatta dopo l'attesa, contano dal momento in cui il collegamento è sparito.
- Internet si prova con connessioni TCP a indirizzi pubblici (1.1.1.1:443, 9.9.9.9:443, 8.8.8.8:53), senza DNS, ogni 10 s. Lo stato del tunnel non è qui: lo conosce il backend.
- hostd ricampiona da solo ogni 5 s, così i 30 s scorrono anche senza richieste.
- `wifi.reason` quando `available` è false: `disabled_in_config`, `no_interface`. Con `managed:false` e `available:true` il WiFi esiste ma manca NetworkManager (`network_manager_missing`).

### Codici di errore

| Codice | Quando |
|---|---|
| `invalid_request` | riga non JSON, troppo lunga, `id` o `cmd` mancanti, campi in più |
| `unknown_command` | comando fuori dall'elenco |
| `invalid_args` | argomento mancante, in più o non valido; `details.field` dice quale |
| `busy` | troppe connessioni, oppure un aggiornamento già in corso |
| `timeout` | un programma dell'host non ha risposto in tempo |
| `command_failed` | un programma dell'host ha restituito un errore; `details.detail` ha il messaggio originale |
| `unsupported` | funzione non disponibile su questo hardware (per esempio la luminosità, H-03) |
| `wifi_unavailable` | niente WiFi gestibile; `details.reason` come sopra |
| `network_not_found` | rete non visibile o non salvata |
| `wrong_password` | password errata o mancante |
| `connect_failed` | connessione WiFi non riuscita per altri motivi |
| `display_unavailable` | lo schermo X non risponde |
| `internal_error` | errore imprevisto di hostd, finisce nel registro |

## Rete

Due backend, scelti da soli e ricontrollati ogni 30 s:

- **NetworkManager**, quando `nmcli` c'è e il servizio è attivo: scansione, connessione, rimozione. La password non passa sulla riga di comando: hostd scrive un profilo keyfile con permessi 0600 in `/etc/NetworkManager/system-connections/` (nome `luma-wifi-<hash>`) e lo carica con `nmcli connection load`. Se la connessione fallisce, il profilo torna com'era. Ethernet ha la precedenza perché NetworkManager le dà una metrica più bassa; il WiFi salvato resta in `autoconnect`.
- **sysfs**, di sola lettura: stato di Ethernet da `/sys/class/net` e indirizzi da `ip -j addr`. Le operazioni WiFi rispondono `wifi_unavailable`.

Sul Pi di sviluppo (DietPi su Debian 13) oggi NetworkManager non è installato e il WiFi è spento da `dtoverlay=disable-wifi` in `config.txt`, quindi hostd usa sysfs e risponde `wifi_unavailable` con `reason: disabled_in_config`. Il passaggio da Ethernet a WiFi va provato con NetworkManager installato (H-06); fino ad allora si usa `sim-hostd`.

## Display

Cosa ho trovato sul Pi di sviluppo il 16/12 (H-03):

- Display 7" HDMI, EDID `MPI7002` (Mediatrix Peripherals), 1024×600 a 60,04 Hz su `HDMI-2`. Tocco USB `0484:5750`.
- `/sys/class/backlight` è vuoto.
- `ddcutil detect` vede l'EDID su `/dev/i2c-14`, ma risponde `DDC communication failed`, anche con 15 tentativi: il monitor non supporta DDC/CI.
- `vcgencmd display_power` risponde `Command not registered` con il driver KMS.
- `kmsblank` esiste, ma con Xorg attivo il DRM è di X.

Quindi:

- `display_brightness` risponde `unsupported` (codice stabile, `details.hint: "H-03"`). Con `LUMA_HOSTD_BRIGHTNESS=auto` usa `/sys/class/backlight` se un giorno compare (per esempio con un display DSI), oppure `ddcutil` se si imposta `LUMA_HOSTD_BRIGHTNESS=ddcutil` e `LUMA_HOSTD_DDC_BUS`.
- `display_power` usa il DPMS di X: `xset dpms force off` spegne il segnale HDMI (in `/sys/class/drm/card1-HDMI-A-2/dpms` si legge `Off`), `on` lo riaccende e toglie lo spegnimento automatico. Da verificare a occhio se il pannello spegne anche la retroilluminazione senza segnale. Un tocco sullo schermo riaccende il segnale: il frontend deve decidere se rispegnerlo.

## Variabili

In `/etc/luma/hostd.env` (esempio in `hostd.env.example`):

| Variabile | Predefinito |
|---|---|
| `LUMA_HOSTD_SOCKET` | `/run/luma/hostd.sock` |
| `LUMA_HOSTD_SOCKET_GROUP` | `luma` |
| `LUMA_HOSTD_SOCKET_MODE` | `0660` |
| `LUMA_HOSTD_GRACE_S` | `30` |
| `LUMA_HOSTD_POLL_S` | `5` |
| `LUMA_HOSTD_PROBE_TARGETS` | `1.1.1.1:443,9.9.9.9:443,8.8.8.8:53` |
| `LUMA_HOSTD_PROBE_INTERVAL_S` | `10` |
| `LUMA_HOSTD_X_DISPLAY` | `:0` |
| `LUMA_HOSTD_XAUTHORITY` | `.Xauthority` dell'utente del kiosk |
| `LUMA_HOSTD_BRIGHTNESS` | `auto` (`sysfs`, `ddcutil`, `none`) |
| `LUMA_HOSTD_KIOSK_UNIT` | `luma-kiosk.service` |
| `LUMA_HOSTD_COMPOSE_DIR` | `/opt/luma` |
| `LUMA_HOSTD_COMPOSE_PROJECT` | `luma` |
| `LUMA_HOSTD_COMPOSE_FILES` | `compose.yaml` (più file separati da `:`) |
| `LUMA_HOSTD_HEALTH_TIMEOUT_S` | `180` |
| `LUMA_HOSTD_LOG_LEVEL` | `INFO` |
