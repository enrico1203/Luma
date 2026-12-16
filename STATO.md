# Stato dei lavori

Aggiornato il 16 dicembre 2026, sera. Questo file serve a chi riprende il lavoro, persona o agente, anche con uno strumento diverso da Claude Code. Va aggiornato alla fine di ogni sessione, nello stesso commit del codice.

Regole e requisiti stanno in `AGENTS.md` e `piano.md`. I contratti condivisi stanno in `contracts/`.

## Come si lavora

- Test Python: una cartella alla volta, perché ognuna ha il suo `conftest` (vedi il job `python313` in `.github/workflows/ci.yml`). Il backend solo con `sh backend/scripts/test-docker.sh`.
- Stile: `ruff check .` e `ruff format --check .` (configurazione in `ruff.toml`).

- Sul Mac non c'è Docker e il Python di sistema è il 3.9: build Docker e test Python si fanno sul Raspberry Pi 5 di sviluppo (`ssh luma-hub`, utente root; l'indirizzo non va mai scritto nella repository).
- Si sincronizza la repository sul Pi con rsync, senza `node_modules`, `.venv`, `dist` e `.git`:
  `rsync -a --delete --exclude node_modules --exclude .venv --exclude __pycache__ --exclude dist --exclude .git ./ luma-hub:/root/luma-dev/main/`
- Il frontend si compila e si prova sul Mac (Node 26, npm workspaces in `frontend/`).
- Sul Pi: Debian 13 (DietPi), Python 3.13.5, Docker 29 con compose v5 e senza buildx (`DOCKER_BUILDKIT=0`). C'è lightdm con Xorg `:0` e utente `dietpi`. Il WiFi è disattivato in `config.txt` e NetworkManager non è installato.
- `/root/test` era uno stack di prova che occupava il display. Il 16/12 l'abbiamo fermato senza cancellarlo; non va riavviato.

## Decisioni prese in questa sessione

- D-10: Svelte 5 con Vite e TypeScript.
- D-04: PostgreSQL 18 (`postgres:18-alpine`, servizio `db`) al posto di SQLite. Backup con `pg_dump` e `pg_restore`.
- D-01: solo Python 3.14 (`python:3.14-alpine`) per backend e simulatori. I nodi restano sul 3.13 di Raspberry Pi OS.
- D-11: un solo nome host, `luma.nuvola.zip`, con console su `/` e API su `/api/v1`, anche per l'iPhone.
- Cloudflare è pronto. Esiste un tunnel `luma` con un Public Hostname, `luma.nuvola.zip` → `http://web:8090`. Il token sta sul Pi in `/etc/luma/tunnel-token` (root, permessi 600). Il 16/12 la connessione del tunnel è stata provata: quattro connessioni registrate, nessuna origine dietro.

## Stato per parte

I numeri dei test vengono da esecuzioni reali del 16/12 sera. Il codice l'hanno scritto agenti che sono stati interrotti, quindi alcune parti sono incomplete: le voci "da fare" elencano quello che manca.

### `shared/luma_proto`: protocollo LoRa e modelli comuni

Pronto. 97 test passati, 1 saltato (Python 3.13 sul Pi).
Contiene: pacchetto radio con AES-CCM, payload (telemetria con mappa dei sensori, conferma, comando, presenza), `config_diff`, contatore a blocchi, finestra anti-replay, tempo di trasmissione e duty cycle, validazione dello schema della configurazione, topic MQTT, modelli dell'abbinamento.

### `nodes/`: programma `luma-node`

In gran parte pronto. 48 test passati e 1 saltato, compresa l'integrazione con un Mosquitto reale.
Contiene: driver reali e simulati (Environment HAT, SX1262 via UART, e-ink), rendering delle pagine e-ink, uplink MQTT e LoRa, ponte LoRa, configurazione a revisioni, abbinamento, `install.sh`.
Da fare:
- verificare che il test della fase 2 copra tutto il criterio: 20% di perdita, nessun duplicato, cambio dei sensori via radio;
- capire quale test viene saltato e perché;
- il modulo `camera` va scritto nella fase 7.

### `simulators/`

- `sim_lora`: pronto, 5 test passati.
- `sim_hostd`, `sim_wled`, `sim_camera`: scritti, non ancora provati insieme in `compose.dev.yaml`.
- `sim_node`: manca `simulators/sim_node/Dockerfile`, anche se `compose.dev.yaml` lo usa. Va scritto con `python:3.13-alpine`, la versione dei nodi.

### `host/`: `luma-hostd`, kiosk, installazione

- `hostd`: pronto, 135 test passati. Protocollo JSON a righe su `/run/luma/hostd.sock`, elenco chiuso di comandi. La rete passa da NetworkManager se c'è, altrimenti resta in sola lettura con errore `wifi_unavailable`.
- `kiosk`: script, unità systemd, variante in container e strumenti di misura in `host/kiosk/tools`. Manca `host/kiosk/MISURE.md` con i risultati di H-01: la prova delle due varianti (Chromium sull'host oppure in container) va rifatta e annotata.
- `install.sh`: scritto, mai eseguito sul Pi.

### `backend/`

Il nucleo è pronto. In Docker con Python 3.14 e PostgreSQL 18 tutta la suite passa (16/12 sera, container dei test uscito con codice 0). Ogni test crea un database nuovo sul Postgres di `backend/tests/docker/compose.yaml`.
Contiene: auth (argon2id, JWT, refresh a rotazione, CSRF, ruoli, kiosk tramite intestazione), dispositivi a capacità, driver WLED, nodi (abbinamento, Dynamic Security di Mosquitto, configurazioni a revisioni, deduplica), storico, WebSocket con snapshot, patch e resume, liste, sveglie e promemoria, sistema (client di hostd, backup, tunnel), prima accensione, migrazioni Alembic, `contracts/openapi.json`. In `routines/` ci sono già motore e obiettivi, ancora da verificare.
Test: `sh backend/scripts/test-docker.sh`, dalla radice della repository e sul Pi. Per file o opzioni: `sh backend/scripts/test-docker.sh "tests/test_ws.py -x"`.
Da fare:
- scrivere i connettori concreti della fase 6;
- scrivere il pacchetto `media` della fase 7.

### `frontend/`

- `packages/ui`, `packages/motion`, `packages/api-client`: scritti, 60 test vitest passati.
- `apps/kiosk`: si compila, `svelte-check` senza errori (restano 5 avvertenze), JavaScript iniziale 78,6 KB compressi su 150. Il 16/12 sera ho aggiunto `main.ts` e le schermate `Dettaglio`, `PrimaAccensione`, `Sveglia` e `Riposo`. In demo (`?demo=1`, scenari con `&scenario=firstboot`, `alarm` o `nolink`) Home, Luci e Prima accensione corrispondono al design. Le altre schermate non sono ancora state confrontate una per una.
- Prova sul display: `sh host/kiosk/avvia-demo.sh` sul Pi apre Chromium su `http://127.0.0.1:8081/?demo=1`, servito da Caddy. Chromium deve girare come `dietpi`, l'utente della sessione X, e non come root; lo script del kiosk viene copiato in `/opt/luma-dev`. Quando il client sarà allineato all'API, l'URL diventa quello senza `?demo=1` e l'avvio passa all'unità systemd.
- `apps/console` (fase 4, in corso dal 16/12 notte): Svelte, accesso con cookie, barra laterale con le sezioni del piano, navigazione con `#/pagina`. Le chiamate usano `createApi()` di `@luma/api-client` (openapi-fetch, tipizzato su `contracts/openapi.json`). Fatte: guscio, accesso, Casa (dispositivi, comandi, effetti, stanze, storico, ultimi comandi). Da fare: Nodi, Routine, Connettori, Liste e sveglie, Persone, Display, Sistema, prima accensione dal browser, file di copertura `src/copertura.ts` con il test che controlla che ogni operazione dell'API abbia una pagina (escluse con motivo: `/nodes/enroll*` usati dai nodi, `/auth/refresh`, `/auth/pairing/redeem` dell'iPhone, `/auth/kiosk/*` del display, `/health`).
- I test Playwright di interfaccia e fluidità non esistono ancora. Il job della CI che li chiamava passava senza provare niente ed è stato tolto: va rimesso quando i test ci sono.

### Infrastruttura

**Lo stack gira sul Pi** (16/12 sera) in `/root/luma-dev/main`, progetto compose `luma`, con i simulatori:
`docker compose -p luma -f compose.yaml -f compose.dev.yaml --profile hostd --profile nodi up -d --build` (con `DOCKER_BUILDKIT=0`). Tutti i servizi risultano sani. `https://luma.nuvola.zip/api/v1/health` risponde da internet. I segreti sono in `locale/secrets` sul Pi (`scripts/gen-secrets.sh --dev`); il token del tunnel è stato copiato nel volume `luma_tunnel`.
Sicurezza: sull'ascoltatore del tunnel Caddy blocca `/api/v1/setup*` con 403 (`setup_local_only`), altrimenti chiunque da internet potrebbe creare l'amministratore di un hub nuovo. La prima accensione è ancora da fare.
Il display mostra il kiosk in demo servito da Caddy: `sh host/kiosk/avvia-demo.sh` sul Pi.

`compose.yaml`, `compose.dev.yaml`, `web/` (Caddy), `mqtt/` (Mosquitto con Dynamic Security), `media/` (go2rtc), `cloudflared/`, `.github/workflows/ci.yml`, `.gitleaks.toml`, `scripts/`, `Makefile`. Lo stack completo non è ancora stato avviato.
Fatto il 16/12 sera: l'ascoltatore del tunnel in Caddy è passato da 8082 a 8090, come in Cloudflare, e il secondo nome host (`lumaapi`) è stato tolto da Caddy, compose, backend e script.
Da fare subito:
- Il token del tunnel arriva a `cloudflared` dal volume `tunnel` (file `token`), dove lo scrive il backend durante la prima accensione o dalla console. Al primo avvio sul Pi si può inserire dalla prima accensione, oppure copiare da `/etc/luma/tunnel-token` dentro il volume. L'entrypoint sistema i permessi per l'uid 65532.

## Allineamento del client del frontend al backend (in corso)

Decisioni prese il 16/12 notte:
- I tipi delle chiamate REST si generano da `contracts/openapi.json` (`openapi-typescript`) e le chiamate passano da `openapi-fetch`. Il file scritto a mano `endpoints.ts` sparisce.
- La modalità demo del frontend (`packages/api-client/src/demo`, circa 1000 righe) si toglie: per lavorare senza hardware si usa lo stack di sviluppo con i simulatori, e il kiosk in sviluppo si collega a quello (`LUMA_API=http://<pi>:80 npm run dev`).
- La forma dello stato del WebSocket si scrive in `contracts/api.md`. Il backend deve pubblicare `system/setup`, `system/network` e `system/display` già all'avvio (oggi compaiono solo dopo la prima modifica).

Fatto il 16/12 notte:
- backend: `system/setup.steps`, `system/display` all'avvio (con `idle_s`), `GET /setup/places`;
- `packages/api-client`: `client.ts` riscritto con i percorsi veri, controllati da `path()` sui tipi generati (`npm run genera-tipi -w packages/api-client`, che scrive `src/generati/api.ts`); tolti `endpoints.ts` e la demo; 18 test vitest passano.

Fatto anche il kiosk (16/12 notte): compila senza errori con il client nuovo, 50 test vitest passano, la demo non c'è più. Il display apre il kiosk vero con `sh host/kiosk/apri-display.sh` sul Pi. Ancora da verificare sul display: prima accensione, abbinamento di un nodo simulato, WiFi con sim-hostd.

Mappa delle chiamate del kiosk (sinistra) verso l'API vera (destra):

| Kiosk | Backend |
|---|---|
| `system.setup.admin` → `POST /system/setup/admin` | `POST /setup/admin` (`username`, `password`, `device_name`) |
| `system.setup.places(q)` | non esiste: da aggiungere `GET /setup/places?q=` con la geocodifica di Open-Meteo |
| `system.setup.location(placeId)` | `PUT /setup/location` (`latitude`, `longitude`, `name`) |
| `system.setup.tunnel` | `PUT /setup/tunnel` (`token`) |
| `system.setup.complete` | `POST /setup/complete` |
| `system.setup.qrUrl` | non esiste: il QR si genera nel frontend dall'indirizzo dell'hub |
| `system.wifiNetworks` / `wifiConnect` | `GET /system/network/wifi`, `POST /system/network/wifi/connect` |
| `system.display(patch)` | `PATCH /settings` con `display` |
| `auth.verifyPin` → `/auth/pin` | `POST /auth/kiosk/unlock` (`pin`) |
| `nodes.pending` → `/nodes/pending` | `GET /nodes/enrollments` |
| `nodes.confirm` | `POST /nodes/enrollments/{claim_id}/approve` (`code`, `name`, `uplink`, `modules`, `radio`) |
| `alarms.snooze(id)` / `dismiss(id)` | `POST /alarms/ringing/snooze` (`minutes`), `POST /alarms/ringing/dismiss` |
| `history(...)` | `GET /history` con `device_id`, `metric`, `from`, `to`, `resolution` |
| `layouts.get/put` (elenco di schede) | `GET/PUT /layouts/{id}`: il corpo ha `data` libero, le schede vanno in `data.cards` |
| `routines.test(bozza)` | `POST /routines/{id}/test` prova solo una routine salvata: nel kiosk si salva e poi si prova |
| `camera.*`, `media.*` | non esistono ancora: arrivano con le fasi 7 e 8. Fino ad allora le schermate mostrano "non disponibile" |

Forme dello stato da far coincidere: `alarms` nel backend è `{items, ringing}`, nel kiosk un elenco per id; `system` nel backend ha `setup`, `network`, `display`, `tunnel`, `mqtt`, `enrollments`, `version`.

## Prossimi passi, in ordine

**Nuovo requisito con la massima priorità (16/12): Luma Agent.** È nel piano: requisiti R-50–R-53, sezione 8 ("Luma Agent"), decisioni D-20–D-22, fasi 6 (agente a testo) e 8 (voce "Hey Luma"). Va costruito subito dopo l'allineamento del kiosk e la console, perché le sue funzioni passano dalla stessa API. L'hub non parla: sente "Hey Luma", risponde a testo sullo schermo ed esegue l'azione; la voce in uscita c'è solo sull'iPhone.

0. **Urgenti, trovati il 16/12 sera:**
   - Il client dell'API del frontend (`frontend/packages/api-client/src/endpoints.ts`) è stato scritto senza guardare il backend e molti percorsi non coincidono con `contracts/openapi.json`: per esempio `/system/setup/*` contro `/setup/*`, `/nodes/pending` contro `/nodes/enrollments` e `/alarms/{id}/snooze` contro `/alarms/ringing/snooze`. Con il backend vero il kiosk non funziona finché non vengono allineati. Va controllata anche la forma dello stato del WebSocket.
1. Kiosk: confrontare le altre schermate con il design e far girare i test Playwright di fluidità.
2. Revisione della semplicità (`docs/revisione-semplicita.md`). Fatti il 16/12 notte: 5 (bootstrap dynsec e client `n1` del seed), 7 (CI con due job Python chiari, senza `hashFiles`, Node 26), 8 (nodi sconosciuti), 10 (una sola `LUMA_PUBLIC_URL`, valori predefiniti allineati a compose), 11 (PostgreSQL). Aggiunto `ruff.toml` con poche regole: `ruff check` e `ruff format --check` sono puliti. Restano 1 (client generato da OpenAPI), 2, 3, 4, 6, 9 e da 12 a 16.
3. Fase 2: prova completa con due nodi simulati e perdita del 20%.
4. Fase 4: console web con il file di copertura dell'API.
5. Fase 5: kiosk sul display del Pi, prova del tunnel da rete mobile, scansione delle porte.
6. Fasi 6, 7 e 8, come da piano.

## Cronologia

- 16/12 notte: PostgreSQL 18 (D-04), stack completo avviato sul Pi, tunnel attivo con la prima accensione bloccata da fuori, revisione della semplicità in `docs/revisione-semplicita.md`.
- 16/12 sera: kiosk compilabile e acceso in demo sul display; suite del backend verde con Python 3.14; solo Python 3.14 (D-01); tunnel su `web:8090` con un solo nome host; Dockerfile del nodo simulato.
- 16/12: contratti in `contracts/`, D-10 e D-11, tunnel Cloudflare preparato, prima stesura di tutte le parti tranne la console.
