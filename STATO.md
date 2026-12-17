# Stato dei lavori

Aggiornato il 17 dicembre 2026, notte. Le fasi 6 e 7 sono complete con i simulatori. La fase 8 è scritta: restano le prove con una persona che parla, con un account Spotify e con un altoparlante. L'app iPhone è scritta e provata nel simulatore. Il registro delle prove è in fondo a `piano.md`.

Servono dati che può dare solo chi possiede la casa: chiave del modello per Luma Agent, token del bot Telegram, indirizzo iCal del calendario, Client ID di Spotify. Si inseriscono dalla console.

Regole e requisiti stanno in `AGENTS.md` e `piano.md`. I contratti condivisi stanno in `contracts/`.

## Come si lavora

- Test Python: una cartella alla volta, perché ognuna ha il suo `conftest` (vedi il job `python313` in `.github/workflows/ci.yml`). Il backend solo con `sh backend/scripts/test-docker.sh`.
- Stile: `ruff check .` e `ruff format --check .` (configurazione in `ruff.toml`).

- Sul Mac non c'è Docker e il Python di sistema è il 3.9: build Docker e test Python si fanno sul Raspberry Pi 5 di sviluppo (`ssh luma-hub`, utente root; l'indirizzo non va mai scritto nella repository).
- Per le prove di prima accensione usare una directory temporanea sul Pi. Escludere dalla copia `.env`, `locale`, `.git`, `node_modules`, `.venv`, `dist` e i risultati di Playwright. Generare i segreti di prova con `sh scripts/gen-secrets.sh --dev`.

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

I risultati riportati qui si riferiscono alle prove del 16 e 17 dicembre. Le verifiche hardware restano separate da quelle con i simulatori.

### `shared/luma_proto`: protocollo LoRa e modelli comuni

Pronto. 97 test passati, 1 saltato (Python 3.13 sul Pi).
Contiene: pacchetto radio con AES-CCM, payload (telemetria con mappa dei sensori, conferma, comando, presenza), `config_diff`, contatore a blocchi, finestra anti-replay, tempo di trasmissione e duty cycle, validazione dello schema della configurazione, topic MQTT, modelli dell'abbinamento.

### `nodes/`: programma `luma-node`

Sul Pi sono passati tutti i 55 test con Python 3.13, compresa l’integrazione con Mosquitto. Senza `LUMA_TEST_MQTT` la prova del broker viene saltata. La CI avvia un broker temporaneo e imposta la variabile. Il test usa una radio simulata con perdita del 20%, corruzione del 2% e duplicazione del 5%. Verifica il recupero delle letture, il cambio dei sensori e un comando.

Con due nodi in Compose ho abbinato il ponte e il nodo 2, attivato l’umidità dalla console e verificato la revisione applicata e le due serie nello storico. Il nodo 2 parla via radio con il nodo 1, che inoltra i dati via MQTT. 

La telecamera è in `modules/camera.py` (cattura, movimento, clip), `motion.py` (confronto dei fotogrammi), `hub_upload.py` (diretta e clip verso l'hub) e `drivers/camera.py` (`rpicam-vid` oppure un file). Serve `ffmpeg`. Il driver vero non è mai stato eseguito.

### `simulators/`

- `sim_lora`: pronto, 5 test passati.
- Ho usato `sim_hostd` per rete e backup, `sim_wled` per le luci e `sim_node` per i due nodi. Il Dockerfile del nodo è in `simulators/sim_node/`. `sim-node-n1` fa anche da telecamera, con un video in ciclo che si muove per 10 secondi ogni 30.

### `host/`: `luma-hostd`, kiosk, installazione

- `hostd`: pronto, 135 test passati. Protocollo JSON a righe su `/run/luma/hostd.sock`, elenco chiuso di comandi. La rete passa da NetworkManager se c'è, altrimenti resta in sola lettura con errore `wifi_unavailable`.
- `kiosk`: script, unità systemd, variante in container e strumenti di misura in `host/kiosk/tools`. Manca `host/kiosk/MISURE.md` con i risultati di H-01: la prova delle due varianti (Chromium sull'host oppure in container) va rifatta e annotata.
- `install.sh`: scritto, mai eseguito sul Pi.

### `backend/`

Sul Pi passano 106 test in Docker con Python 3.14 e PostgreSQL 18. Il backend gestisce accesso, ruoli, dispositivi, WLED, nodi, storico, WebSocket, liste, sveglie, promemoria, sistema e prima accensione. Dalla fase 6 ci sono anche:

- `routines/`: motore, blocchi con i loro parametri (`models.py`), obiettivi (`goals.py`), azioni (`actions.py`);
- `connectors/types/`: meteo, notizie, calendario, raccolta, pacchi, Telegram, Spotify (con le rotte in `api/routes/media.py`);
- `notifications/` e `parcels/`;
- `camera/`: diretta e fotogrammi attraverso go2rtc (`service.py`), clip sul disco in `/data/clips` (`clips.py`);
- `agent/`: client del modello (`llm.py`), strumenti ricavati da OpenAPI e regole delle conferme (`tools.py`), istruzioni (`prompt.py`), conversazioni (`service.py`), collegamento con `voice` (`voice.py`).

Test: `sh backend/scripts/test-docker.sh`, dalla radice della repository e sul Pi. Per file o opzioni: `sh backend/scripts/test-docker.sh "tests/test_ws.py -x"`.

### `voice/`

Riconosce "Hey Luma" e trascrive la frase; `voice/README.md` spiega come funziona e come si prova senza microfono. 15 test. La voce si attiva da Luma Agent → Configurazione.

### `frontend/`

Le chiamate usano il contratto OpenAPI. Per rigenerare i tipi eseguire `npm run genera-tipi -w packages/api-client` da `frontend/`. La demo è stata rimossa.

- La console comprende prima accensione, Casa, Luma Agent, Notifiche e pacchi, Telecamera, Musica, Nodi, Routine, Connettori, Liste e sveglie, Persone, Display e Sistema. `apps/console/src/copertura.ts` associa le pagine ai file. Il test confronta le chiamate con le operazioni di OpenAPI e ammette dieci eccezioni motivate per nodi, display, iPhone e per immagini e video letti da `<img>` e `<video>`. È un controllo statico. Connettori e blocchi delle routine usano `ModuloSchema.svelte`, che genera i campi dallo schema.
- Il kiosk usa lo stato WebSocket e le disposizioni salvate dall’API. Il PIN si conferma con OK dopo 4–8 cifre. Dopo la prima accensione le impostazioni WiFi richiedono un PIN impostato dalla console. Se manca il PIN e il WiFi è già assente, serve una connessione via Ethernet per configurarlo.
- Sul Mac sono passati 58 test Vitest, i controlli di token e icone e la compilazione. Svelte non segnala errori o avvertenze. Il kiosk carica 81,4 KB iniziali di JavaScript compresso su 150 KB disponibili.
- Playwright verifica prima accensione da telefono, rete nascosta, rinnovo e revoca della sessione, campi JSON, PIN e aggiornamento della Home. Sul cursore di luminosità a 1024 × 600, con CPU rallentata sei volte, cinque prove consecutive hanno dato 16,67 ms al 95° percentile e 21,94–23,84 ms al primo movimento. Il comando parte una volta al rilascio. Mancano le misure degli altri gesti e il confronto H-01 sul display fisico.

### Infrastruttura

**Lo stack gira sul Pi** (16/12 sera) in `/root/luma-dev/main`, progetto compose `luma`, con i simulatori:
`docker compose -p luma -f compose.yaml -f compose.dev.yaml --profile hostd --profile nodi up -d --build` (con `DOCKER_BUILDKIT=0`). Tutti i servizi risultano sani. `https://luma.nuvola.zip/api/v1/health` risponde da internet. I segreti sono in `locale/secrets` sul Pi (`scripts/gen-secrets.sh --dev`); il token del tunnel è stato copiato nel volume `luma_tunnel`.
Sicurezza: sull'ascoltatore del tunnel Caddy blocca `/api/v1/setup*` con 403 (`setup_local_only`), altrimenti chiunque da internet potrebbe creare l'amministratore di un hub nuovo. La prima accensione è ancora da fare.
Per aprire il display sul Pi si usa `sh host/kiosk/apri-display.sh`. Le immagini di sviluppo compilate per le prove hanno nomi separati da quelle dello stack principale.

### Come ripetere le prove del frontend

In `frontend/` eseguire `npm ci`, `npx playwright install chromium`, `npm run check`, `npm test` e `npm run build`. Per i test con risposte simulate eseguire i due comandi seguenti.

```sh
npm run test:e2e -w apps/console -- console.spec.ts agente.spec.ts musica.spec.ts
npm run test:e2e -w apps/kiosk -- display.spec.ts musica.spec.ts fluidita.spec.ts --workers=1
```

Per le prove con backend, PostgreSQL, Mosquitto, Caddy e simulatori usare il job `immagini` di `.github/workflows/ci.yml`. Ogni prova crea un amministratore e richiede un progetto Compose vuoto, con `compose.yaml`, `compose.dev.yaml`, `compose.avvio.yaml`, profilo `hostd` e servizi `backend web sim-wled sim-llm`. Se il browser gira sul Mac, inoltrare via SSH le porte locali 18426 e 18427 del Pi alle stesse porte sul Mac. Da `frontend/` eseguire un comando per progetto.

```sh
LUMA_TEST_HUB_VUOTO=1 npm run test:e2e -w apps/console -- hub.spec.ts
LUMA_TEST_KIOSK_VUOTO=1 npm run test:e2e -w apps/kiosk -- avvio.spec.ts
```

`telecamera.spec.ts` richiede anche il profilo `nodi` e la porta 18555. Il codice di abbinamento sta nel registro di `sim-node-n1`:

```sh
LUMA_TEST_HUB_VUOTO=1 LUMA_TEST_CODICE_NODO=<codice> npm run test:e2e -w apps/console -- telecamera.spec.ts
```

La prova della console scarica un backup cifrato e ne prepara il ripristino con sim-hostd. Non prova la sostituzione del database. La prova del kiosk aggiunge la prima scheda, ricarica la Home e verifica sull’API l’effetto audio di WLED.

## Prossimi passi, in ordine

1. Completare le prove dei gesti su Home e Clima e il confronto delle schermate con i riferimenti in `docs/design/`. Verificare anche la configurazione WiFi sul display con sim-hostd.

2. Revisione della semplicità (`docs/revisione-semplicita.md`). Fatti il 16/12 notte: 5 (bootstrap dynsec e client `n1` del seed), 7 (CI con due job Python chiari, senza `hashFiles`, Node 26), 8 (nodi sconosciuti), 10 (una sola `LUMA_PUBLIC_URL`, valori predefiniti allineati a compose), 11 (PostgreSQL). Aggiunto `ruff.toml` con poche regole: `ruff check` e `ruff format --check` sono puliti. Restano 1 (client generato da OpenAPI), 2, 3, 4, 6, 9 e da 12 a 16.
3. Fase 4. Estendere le prove per ruolo e verificare sul display fisico le modifiche della console. Le funzioni dei connettori dipendono dai servizi della fase 6.
4. Fase 5. Verifica da rete mobile e controllo dell’accesso esterno.
5. Fase 8: "Hey Luma" detto da persone vere, Spotify con un account Premium, altoparlante e Spotify Soloist sull'host.
6. App iPhone (`Luma-IOS`, accanto a questa cartella): prova su un telefono vero, poi decidere se servono le notifiche push.

## Cronologia

- 17/12 notte: app iPhone in SwiftUI, provata nel simulatore con un hub temporaneo sul Pi.
- 17/12 notte: fase 8, "Hey Luma" in locale e Spotify con la Web API; provati con audio sintetico e risposte simulate.
- 17/12 notte: fase 7 completa con il nodo simulato, dalla telecamera alla clip su display e console.
- 17/12 notte: fase 6 completa con i simulatori, Luma Agent a testo in console e sul display, stack sul Pi aggiornato.
- 16/12 notte: PostgreSQL 18 (D-04), stack completo avviato sul Pi, tunnel attivo con la prima accensione bloccata da fuori, revisione della semplicità in `docs/revisione-semplicita.md`.
- 16/12 sera: kiosk compilabile e acceso in demo sul display; suite del backend verde con Python 3.14; solo Python 3.14 (D-01); tunnel su `web:8090` con un solo nome host; Dockerfile del nodo simulato.
- 16/12: contratti in `contracts/`, D-10 e D-11, tunnel Cloudflare preparato, prima stesura di tutte le parti tranne la console.
