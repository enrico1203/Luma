# sim-hostd

`luma-hostd` finto per lo stack di sviluppo. Parla lo stesso protocollo sullo stesso socket (`/run/luma/hostd.sock`) e restituisce risposte con la stessa forma: il backend non sa con chi parla. Il protocollo è descritto in `host/hostd/README.md`.

Il codice del protocollo non è copiato: l'immagine prende `protocol.py`, `server.py`, `errors.py` e `netstate.py` da `host/hostd/luma_hostd`. Per questo il contesto di build è la radice della repository.

## Stack di sviluppo

Da aggiungere a `compose.dev.yaml`:

```yaml
services:
  sim-hostd:
    build:
      context: .
      dockerfile: simulators/sim_hostd/Dockerfile
    environment:
      SIM_HOSTD_SCENARIO: normale
    volumes:
      - hostd-run:/run/luma
    ports:
      - "127.0.0.1:8091:8091"     # controllo HTTP, solo dal computer di sviluppo

  backend:
    volumes:
      - hostd-run:/run/luma
    depends_on:
      sim-hostd:
        condition: service_healthy

volumes:
  hostd-run:
```

In sviluppo il socket ha permessi `0666`, quindi il backend non ha bisogno di `group_add`. Con `SIM_HOSTD_SOCKET_MODE=0660` e `SIM_HOSTD_SOCKET_GROUP=<gid>` si riproducono i permessi veri.

## Cambiare lo stato

Con l'endpoint HTTP (porta 8091):

```sh
curl -s localhost:8091/state                                   # tutto lo stato
curl -s -X POST localhost:8091/scenario/cavo_staccato          # riparte da uno scenario
curl -s -X PATCH localhost:8091/state -d '{"internet": false}' # modifica una parte
curl -s -X PATCH localhost:8091/state -d '{"grace_s": 5}'      # attesa di no_link più breve
curl -s localhost:8091/events                                  # ultimi comandi ricevuti
curl -s -X POST localhost:8091/reset
```

Oppure con un file JSON, riletto ogni secondo quando cambia (`SIM_HOSTD_STATE_FILE=/stato/sim.json`). La chiave `scenario` riparte da quello scenario, il resto si applica sopra:

```json
{"scenario": "prima_accensione", "connect_delay_s": 5}
```

Chiavi sconosciute o tipi sbagliati vengono rifiutati con un errore 400, così un errore di battitura non passa inosservato.

### Scenari

| Scenario | Cosa simula |
|---|---|
| `normale` | cavo collegato, internet presente, WiFi disponibile ma non usato |
| `cavo_staccato` | cavo staccato: `state` resta quello di prima per 30 s, poi `no_link` (o `online` via WiFi, se c'è una rete salvata in portata) |
| `senza_internet` | collegato ma senza internet (`no_internet`) |
| `solo_wifi` | nessuna porta Ethernet, collegato alla rete `Casa` |
| `prima_accensione` | niente cavo, nessuna rete salvata: `no_link` subito |
| `wifi_assente` | WiFi disattivato in `config.txt`: le operazioni WiFi rispondono `wifi_unavailable` |
| `aggiornamento_disponibile` | `update_check` trova immagini nuove, `update_apply` riesce |
| `aggiornamento_fallisce` | `update_apply` finisce con `rolled_back` |
| `luminosita_non_regolabile` | `display_brightness` risponde `unsupported`, come sul display vero (H-03) |

### Reti finte

| SSID | Sicurezza | Password | Note |
|---|---|---|---|
| `Casa` | WPA2 | `password-di-prova` | |
| `Casa 5G` | WPA2 WPA3 | `password-di-prova` | 5 GHz |
| `Ospiti` | aperta | | |
| `Vicino di casa` | WPA2 | `non-la-sai-123` | segnale debole |
| `Rete nascosta` | WPA2 | `nascosta-123` | non compare nella scansione, serve `hidden: true` |

Una password diversa da quella della tabella dà `wrong_password`. Una rete protetta senza password dà `wrong_password` subito. La connessione dura `connect_delay_s` (2 s), la scansione `scan_delay_s` (0,5 s). Le reti si possono sostituire con `PATCH /state` e la chiave `networks`.

Gli indirizzi restituiti sono nei blocchi riservati alla documentazione (192.0.2.0/24, 198.51.100.0/24).

## Variabili

| Variabile | Predefinito |
|---|---|
| `SIM_HOSTD_SOCKET` | `/run/luma/hostd.sock` |
| `SIM_HOSTD_SOCKET_MODE` | `0666` |
| `SIM_HOSTD_SOCKET_GROUP` | vuoto |
| `SIM_HOSTD_HTTP` | `0.0.0.0:8091` (vuoto per disattivarlo) |
| `SIM_HOSTD_SCENARIO` | `normale` |
| `SIM_HOSTD_STATE_FILE` | vuoto |
| `SIM_HOSTD_GRACE_S` | `30` |
| `SIM_HOSTD_LOG_LEVEL` | `INFO` |

## Test

```sh
python3 -m pytest -q simulators/sim_hostd/tests   # Python 3.13 o successivo
```
