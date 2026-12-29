# Stato dei lavori

Aggiornato il 29 dicembre 2026. Le fasi 6 e 7 sono complete con i simulatori. La fase 8 è scritta: restano le prove con una persona che parla, con un account Spotify e con un altoparlante. L'app iPhone è scritta e provata nel simulatore. Il registro delle prove è in fondo a `piano.md`.

Servono dati che può dare solo chi possiede la casa: chiave del modello per Luma Agent, token del bot Telegram, Client ID di Spotify, ID client di Google (con chiave segreta) o di Microsoft per il calendario. Si inseriscono dalla console.

L'idea d'insieme sta in `docs/panoramica.md`. Regole e requisiti stanno in `AGENTS.md` e `piano.md`. I contratti condivisi stanno in `contracts/`.

## Come si lavora

- Test Python: una cartella alla volta, perché ognuna ha il suo `conftest` (vedi il job `python313` in `.github/workflows/ci.yml`). Il backend solo con `sh backend/scripts/test-docker.sh`.
- Stile: `ruff check .` e `ruff format --check .` (configurazione in `ruff.toml`).
- Tipi del backend: `mypy backend/src` dalla radice, con Python 3.14 (configurazione in `mypy.ini`).

- Sul Mac non c'è Docker e il Python di sistema è il 3.9: build Docker e test Python si fanno sul Raspberry Pi 5 di sviluppo (`ssh luma-hub`, utente root; l'indirizzo non va mai scritto nella repository).
- I due nodi Pi Zero 2 W sono accesi e si raggiungono con `ssh luma-nodo-1` e `ssh luma-nodo-2`. Hanno Debian 13 a 64 bit e Python 3.13.5. Seriale, I2C e SPI sono attivi su entrambi, senza la console di sistema sulla seriale (copie dei file originali con suffisso `.prima-di-luma` in `/boot/firmware`). `luma-node` gira in Docker: `~/luma/nodes/compose.yaml` sul nodo, installato con `sh nodes/install.sh INDIRIZZO_HUB [DRIVER_EINK]`; registri con `sudo docker logs luma-nodo-nodo-1`. L'immagine `luma/nodo:dev` si compila sull'hub (`docker build -f nodes/Dockerfile -t luma/nodo:dev .`) e si porta sul nodo con `docker save` e `docker load`. Sulle schede LoRa il selettore UART sta su B e i ponticelli M0 e M1 sono tolti. Indirizzi e utenti di hub e nodi stanno in `locale/dispositivi.md`, fuori da git.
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

La telecamera è in `modules/camera.py` (cattura, movimento, clip), `motion.py` (confronto dei fotogrammi), `hub_upload.py` (diretta e clip verso l'hub) e `drivers/camera.py` (`rpicam-vid` oppure un file). Serve `ffmpeg`. Provata sul nodo 1 il 23/12 con una OV5647.

### `simulators/`

- `sim_lora`: pronto, 5 test passati.
- Ho usato `sim_hostd` per rete e backup, `sim_wled` per le luci e `sim_node` per i due nodi. Il Dockerfile del nodo è in `simulators/sim_node/`. `sim-node-n1` fa anche da telecamera, con un video in ciclo che si muove per 10 secondi ogni 30.

### Striscia LED

Provata il 29/12 su una NodeMCU con ESP8266 (4 MB) e WLED 16.1.0, comandata dall'hub via MQTT: accensione, luminosità, colore e animazioni. La striscia è una WS2812B da 5 V con 144 LED.

- Collegamento: rosso su VIN, bianco su GND, verde (dati) su D4, cioè GPIO2. Per la prova l'alimentazione arriva dalla USB, con il limite di WLED a 400 mA. Alla massima luminosità la striscia può assorbire circa 8,6 A e serve un alimentatore da 5 V separato, con la massa in comune.
- In WLED: broker MQTT dell'hub, utente `wled`, topic del dispositivo `luma/led`. La scheda deve stare sulla stessa rete dell'hub, a 2,4 GHz.
- Il pulsante FLASH (GPIO0) va disattivato in WLED, tipo 0 in `hw.btn`. Tenuto premuto oltre 10 secondi cancella la configurazione, e sulla NodeMCU può attivarlo anche la porta seriale del computer. Il 29/12 la scheda ha perso le impostazioni durante la prova, probabilmente per questo. Dopo la modifica, GPIO0 tenuto basso per 13 secondi via seriale non ha cancellato nulla.
- Prima di usare la scheda vera va fermato `sim-wled`, che risponde sugli stessi topic: `docker stop luma-sim-wled-1`. Un nuovo avvio dello stack di sviluppo lo riaccende.
- Mancano l'alimentatore e un segnale WiFi migliore: nel punto della prova era tra -82 e -89 dBm, con circa il 20% dei pacchetti persi. La modalità suono con il microfono sulla scheda richiede un ESP32.

### `host/`: `luma-hostd`, kiosk, installazione

- `hostd`: pronto, 136 test passati. Protocollo JSON a righe su `/run/luma/hostd.sock`, elenco chiuso di comandi. La rete passa da NetworkManager se c'è, altrimenti resta in sola lettura con errore `wifi_unavailable`. Senza retroilluminazione la luminosità non si regola: risponde `unsupported` e il display nasconde il cursore. `xrandr --brightness` è stato tolto: sul Pi 5 X ricordava il valore senza applicarlo.
- `kiosk`: script, unità systemd, variante in container e strumenti di misura in `host/kiosk/tools`. Le misure di H-01 e H-04 sono in `host/kiosk/MISURE.md`: host e container tengono 60 fps.
- `install.sh`: eseguito sul Pi il 18/12 con `--kiosk-user dietpi --packages`. Il kiosk parte da solo a ogni accensione con `luma-kiosk.service`, sopra la sessione MATE; provato con due riavvii. La pagina d'attesa (`file://`) non passava mai all'interfaccia, perché Caddy rispondeva con `Cross-Origin-Resource-Policy: same-origin`. Ora controlla `/api/v1/health`, che sull'ascoltatore del kiosk risponde `cross-origin`.

### `backend/`

Sul Pi passa tutta la suite in Docker con Python 3.14 e PostgreSQL 18 (ultima prova il 18/12 sera, con i test del calendario). Il backend gestisce accesso, ruoli, dispositivi, WLED, nodi, storico, WebSocket, liste, sveglie, promemoria, sistema e prima accensione. Dalla fase 6 ci sono anche:

- `routines/`: motore, blocchi con i loro parametri (`models.py`), obiettivi (`goals.py`), azioni (`actions.py`);
- `connectors/types/`: meteo, notizie, calendario iCal, Google Calendar e calendario Microsoft (`cloud_calendar.py`), raccolta, pacchi, Telegram, Spotify (con le rotte in `api/routes/media.py`), speed test;
- `calendar/`: calendario dell'hub. Tiene gli eventi locali nel database e li unisce a quelli dei calendari collegati in `calendar.events`; rotte in `api/routes/calendar.py`. Google e Microsoft sono provati solo con risposte simulate (`tests/test_calendar.py`);
- `nodes/`: configurazione e ponti (`service.py`), abbinamento (`enrollment.py`), messaggi MQTT (`messages.py`), duplicati (`seen.py`), comandi (`commands.py`);
- `notifications/` e `parcels/`;
- `camera/`: diretta e fotogrammi attraverso go2rtc (`service.py`), clip sul disco in `/data/clips` (`clips.py`), webcam dell'hub con il servizio `vision` (`hub.py`: movimento, clip, gesti, risveglio del display, luce della stanza e `room_dark` per il tema automatico);
- `agent/`: client del modello (`llm.py`), strumenti ricavati da OpenAPI e regole delle conferme (`tools.py`), istruzioni (`prompt.py`), conversazioni (`service.py`), collegamento con `voice` (`voice.py`).

Test: `sh backend/scripts/test-docker.sh`, dalla radice della repository e sul Pi. Per file o opzioni: `sh backend/scripts/test-docker.sh "tests/test_ws.py -x"`.

### `voice/`

Riconosce "Hey Luma" e trascrive la frase; `voice/README.md` spiega come funziona e come si prova senza microfono. 15 test. La voce si attiva da Luma Agent → Configurazione.

### `vision/`

Guarda la webcam dell'hub con MediaPipe: movimento, persone, volti, mani, gesti, luce della stanza e clip. `vision/README.md` riporta modelli, consumi e limiti. 9 test, che non richiedono i modelli. In console e sul display la pagina Telecamera ha "Mostra debug", che disegna i riquadri. Le soglie per le persone sono state provate su poche scene.

### `frontend/`

Le chiamate usano il contratto OpenAPI. Per rigenerare i tipi eseguire `npm run genera-tipi -w packages/api-client` da `frontend/`. La demo è stata rimossa.

- La console comprende prima accensione, Casa, Luma Agent, Notifiche e pacchi, Telecamera, Musica, Nodi, Routine, Connettori, Calendario, Liste e sveglie, Persone, Display e Sistema. `apps/console/src/copertura.ts` associa le pagine ai file. Il test confronta le chiamate con le operazioni di OpenAPI e ammette undici eccezioni motivate per nodi, display, iPhone e per immagini e video letti da `<img>` e `<video>`. È un controllo statico. Connettori e blocchi delle routine usano `ModuloSchema.svelte`, che genera i campi dallo schema.
- Il kiosk usa lo stato WebSocket e le disposizioni salvate dall’API. Widget della Home in `componenti/schede/` (calcoli in `lib/widget.ts`, cielo animato in `componenti/widget/ScenaMeteo.svelte`). La schermata Calendario si apre dalle schede del calendario; sul display vero sono provate creazione, modifica ed eliminazione di un evento locale. Sul Pi la Home ha due pagine di widget, disposte il 18/12. Il PIN si conferma con OK dopo 4–8 cifre. Dopo la prima accensione le impostazioni WiFi richiedono un PIN impostato dalla console. Se manca il PIN e il WiFi è già assente, serve una connessione via Ethernet per configurarlo.
- Sul Mac sono passati 73 test Vitest, i controlli di token e icone e la compilazione. Svelte non segnala errori o avvertenze. Il kiosk carica 81,4 KB iniziali di JavaScript compresso su 150 KB disponibili.
- Playwright verifica prima accensione da telefono, rete nascosta, rinnovo e revoca della sessione, campi JSON, PIN e aggiornamento della Home. Sul cursore di luminosità a 1024 × 600, con CPU rallentata sei volte, cinque prove consecutive hanno dato 16,67 ms al 95° percentile e 21,94–23,84 ms al primo movimento. Il comando parte una volta al rilascio. Mancano le misure degli altri gesti sul display fisico.

### Infrastruttura

**Lo stack gira sul Pi** (16/12 sera) in `/root/luma-dev/main`, progetto compose `luma`, con i nodi simulati e, dal 18/12, `luma-hostd` vero:
`docker compose -p luma -f compose.yaml -f compose.dev.yaml -f compose.hub.yaml --profile nodi up -d --build` (con `DOCKER_BUILDKIT=0`). Nel `.env` del Pi: `LUMA_HOSTD_GID=986` (gruppo `luma`) e `LUMA_HUB_CAMERA`. In `/etc/luma/hostd.env`: cartella del progetto e file compose.
Rete del Pi dal 18/12: NetworkManager gestisce la WiFi, eth0 resta a ifupdown (in NetworkManager risulta `unmanaged`). Sono stati tolti `dtoverlay=disable-wifi` e il blocco di `brcmfmac` di DietPi. Le copie dei file originali hanno il suffisso `.prima-di-luma`: `/etc/network/interfaces`, `/boot/firmware/config.txt`, `/etc/modprobe.d/dietpi-disable_wifi.conf`. Tutti i servizi risultano sani. `https://luma.nuvola.zip/api/v1/health` risponde da internet. I segreti sono in `locale/secrets` sul Pi (`scripts/gen-secrets.sh --dev`); il token del tunnel è stato copiato nel volume `luma_tunnel`.
Sicurezza: sull'ascoltatore del tunnel Caddy blocca `/api/v1/setup*` con 403 (`setup_local_only`), altrimenti chiunque da internet potrebbe creare l'amministratore di un hub nuovo. La prima accensione è ancora da fare.
Per riavviare il display sul Pi: `systemctl restart luma-kiosk`.
Il kiosk gira sopra la sessione MATE dell'utente `dietpi`. Il 18/12 il pannello MATE è stato nascosto e privato dell'orologio, perché toccando l'ora di LUMA si apriva il calendario di MATE. Per tornare indietro: `gsettings set org.mate.panel object-id-list "['menu-bar', 'notification-area', 'clock']"` e `auto-hide false` sul pannello `top`, come utente `dietpi`.
Se l'amministratore non ricorda la password: `docker exec -it luma-backend-1 python -m luma reset-password <utente>`. La password si scrive nel terminale e le sessioni aperte di quell'utente si chiudono. Le immagini di sviluppo compilate per le prove hanno nomi separati da quelle dello stack principale.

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

1. Provare i gesti con il dito sul display (H-02). Le schermate luci, clima, telecamera e routine corrispondono ai riferimenti nella disposizione; Home piena e Musica in riproduzione vanno riviste con i dati veri.

2. Webcam dell'hub: puntarla dove passano le persone e controllare di giorno e di sera le soglie di persone, gesti e luce. Per il tema automatico la stanza è buia sotto 25 e torna chiara sopra 40: da verificare la sera con le luci accese. La luce si stima da luminosità dell'immagine e fotogrammi al secondo, perché la webcam regola da sola l'esposizione e non dice quanto espone.
3. H-06: ora che sul Pi c'è NetworkManager si può provare il passaggio da Ethernet a WiFi.
4. Revisione della semplicità (`docs/revisione-semplicita.md`): restano 2, 3, 12, 15 e 16.
5. Fase 4. Verificare sul display fisico le modifiche fatte dalla console.
6. Fase 5. Verifica da rete mobile e controllo dell’accesso esterno.
7. Fase 8: "Hey Luma" detto da persone vere, Spotify con un account Premium, altoparlante e Spotify Soloist sull'host.
8. App iPhone (`Luma-IOS`, accanto a questa cartella): la prova su un telefono vero di Siri, dettatura, codice QR e Centro di Controllo. Le notifiche push non ci sono.

## Cronologia

- 29/12: il controllo di salute di `cloudflared` risultava sempre positivo nello stack, perché root non vedeva la cartella del token; corretto e installato sull'hub. Le prove in `scripts/smoke` seguono di nuovo lo script del tunnel e gli utenti MQTT attuali; i divieti dei nodi sul broker si provano in `test_mqtt_integration.py`.
- 29/12: corretti gli errori della CI su tipi, script e installazione di ffmpeg. Il modello della voce è stato ripubblicato il 25/12 con i pesi dell'encoder in un file a parte: aggiornati impronta e `voice/download.py`, trascrizione riprovata sul Mac con audio sintetico.
- 29/12: striscia LED vera al posto del simulatore, con WLED su una NodeMCU ESP8266. I numeri delle animazioni usati da Luma corrispondono a quelli di WLED 16.1.0.
- 26/12, taratura del nodo 2 (H-10): un termometro vicino al nodo segnava 21,9 °C, il BME280 25,4 °C (media di 5 letture). La correzione è -3,5 °C (`temperature_offset_c`). È un confronto solo, in casa: va ripetuto con un'altra temperatura e quando il nodo cambia posto. Corretti due bug. Cambiando la configurazione dei sensori il driver riusava un bus I2C già chiuso e le letture si fermavano fino al riavvio. L'umidità non teneva conto della correzione: ora è ricalcolata alla temperatura corretta. Test di `nodes` e `shared` verdi sul Pi, nodo 2 aggiornato. Lo storico precedente non è stato corretto. Il nodo 1 ha ancora il codice di prima, ma non ha l'Environment HAT.
- 23/12, app iPhone: su TestFlight per il solo gruppo interno, con il nome «LUMA Casa». La build 1 si installa su un iPhone 18 Pro; la 2 corregge l'icona invisibile nel pulsante «Inquadra il codice».
- 23/12, sera, audio nelle clip: la webcam dell'hub può registrare anche l'audio (spento se non si accende). Provato sull'hub: clip di 10 e 30 secondi con traccia AAC lunga come il video. Il microfono è diviso tra `voice` e `vision`; la prova con "Hey Luma" attivo insieme alle clip manca. Risolto il Nodo 1 senza immagini dopo ogni cambio di configurazione: la diretta si apriva prima del video e go2rtc non lo trovava più. Provato con due cambi di risoluzione. Il video nero o grigio dal web tornava perché il browser faceva avanzare il tempo senza immagini: ora contano i fotogrammi ricevuti (40 secondi di prova dal tunnel con due telecamere).
- 23/12, app iPhone: `Luma-IOS` riscritta con i controlli di sistema e il Liquid Glass, da iOS 26.1. Copre le funzioni della console tranne la disposizione del display e la prima accensione. Ha 14 widget, tre controlli per il Centro di Controllo e le azioni per Siri. Provata nel simulatore contro un hub temporaneo: 15 test unitari e le prove di interfaccia, compreso il pulsante di un widget che spegne la luce dalla schermata Home. Siri, dettatura, codice QR e Centro di Controllo non sono provati: serve un telefono vero.
- 23/12, sera, nodi veri: il nodo 2 manda le letture solo via radio, una al minuto, anche dopo un riavvio. Il passaggio da WiFi a LoRa era impossibile senza riabbinare: ora il nodo chiede la chiave all'hub. La telecamera del nodo 1 (OV5647) gira nel container con radio ed e-ink: diretta e clip a 1280 × 720, circa 29% di un core, 2,3 Mbit/s, 49 °C. A 480p banda e CPU sono uguali, quindi resta 720p. H-11 resta aperto: manca la prova di un'ora. Riconoscimento degli oggetti provato sul Pi Zero con EfficientDet-Lite0: 127 ms a immagine con 4 core, 218 con 2, 62 MB. Non è collegato al programma.
- 23/12, sera, hub: storico in partizioni settimanali con durata configurabile (migrazione 0005, provata prima su una copia dei dati), grafici in Casa e in Clima, vista di tutte le telecamere, nuovi blocchi delle routine, routine modificabili sul display senza PIN, scelta del dispositivo a ogni play di Spotify. Corretti: video grigio fuori casa, nome del dispositivo che non seguiva quello del nodo, uscita dalla console con due schede aperte. Da provare: Spotify con le casse vere, le routine nuove con i sensori veri, il video WebRTC del nodo in casa.
- 23/12, pagina di stato e Docker sui nodi: nuova pagina e-ink `status` (WiFi e indirizzo, hub, radio, ultimi dati ricevuti via radio) nello schema, nell'API, in console e nel codice radio. Si ridisegna ogni 30 minuti o quando cambia un collegamento, non per una variazione dei sensori. Il ponte ricorda l'elenco dei nodi anche senza hub (`peers.json`, permessi 0600). Un nodo LoRa senza risposta ora riprova al massimo ogni 2 minuti, non più ogni 10. Corretto l'abbinamento, che teneva occupati i pin dello schermo. Sui nodi si usa Docker (D-05 cambiata); il WiFi del nodo 2 resta acceso (`LUMA_WIFI_OFF=false`) finché serve accedere via SSH. Hub di sviluppo aggiornato (backend e web). Test verdi: nodi, protocollo, `test_nodes`, `test_contracts` e `test_mqtt_integration` del backend, console. Sul nodo 1 il programma parte e chiede l'abbinamento. Da provare dopo l'abbinamento: pagina di stato con dati veri, perdita di WiFi, hub e radio, tempo dall'accensione alla prima schermata.
- 23/12, e-ink del nodo 1: è un Waveshare 2.13" (B) V4 a tre colori. Nuovo driver `eink_2in13b.py` (`LUMA_EINK=waveshare-2in13b-v4`), provato sul nodo con la pagina normale: 21 secondi per aggiornamento, e il modulo LoRa risponde con lo schermo collegato. Gli aggiornamenti automatici sono distanziati di almeno 180 secondi; una pagina identica non si ridisegna. Durante l'abbinamento il disegno non blocca più il programma. Le pagine usano solo il nero. Test di `nodes` e `shared` verdi sul Pi con Python 3.13. Da provare: schermo e radio in uso insieme con `luma-node`, con il nodo 2.
- 23/12: primo accesso SSH ai due nodi Pi Zero 2 W e controllo in sola lettura di sistema e hardware. Sul nodo 1 non risulta nessuna telecamera.
- 23/12, nodo 2: l'Environment Sensor HAT risponde e il driver `env_sensors.py` legge BME280, TSL25911, LTR390 e SGP40 (indirizzi confermati; c'è anche un ICM-20948 a 0x68, non usato). Manca il confronto con un termometro (H-10). Il modulo LoRa risponde a 9600 baud con il selettore UART su B e i ponticelli M0 e M1 tolti. `sx126x_uart.py` lo configura (canale 18, 2,4 kbps, 13 dBm) e il modulo conferma i registri; accetta tre pacchetti di prova.
- 23/12, radio LoRa tra i due nodi con `sx126x_uart.py`: 20 pacchetti su 20 in ogni direzione, 31 byte, canale 18, 2,4 kbps, 13 dBm. Segnale mediano -32 dBm sul nodo 1 e -37 dBm sul nodo 2; la distanza non è stata misurata. Confermati la modalità trasparente, il byte RSSI in coda e la separazione dei pacchetti. Restano la prova sul posto con 500 pacchetti (H-07), quella con 1.000 e il Bluetooth (H-12) e il protocollo completo con `luma-node`.
- 21/12, notte: tutte le pagine della console ridisegnate come Routine: elenco a sinistra e dettaglio a destra, sezioni arancio, blocchi grigi, scelte come pulsanti tondi, azione pericolosa a sinistra nel piede. Gli elementi comuni sono in `frontend/apps/console/src/stile.css` e descritti in `docs/design/README.md`; su telefono la voce scelta porta in vista il dettaglio (`src/lib/dettaglio.ts`). Corretti anche dei bug: il Calendario ricaricava gli eventi senza fine e restava su "Attendi…"; ogni evento passato finiva sotto "Ieri"; su un hub nuovo il Display non proponeva più la disposizione `kiosk`. Cambi voluti: in Musica la barra del brano fa `seek`; togliere una stanza ed eliminare un evento chiedono conferma; in Casa un valore non JSON si manda come testo; le capacità di sola lettura non compaiono nei comandi; in Connettori la configurazione si apre subito e le chat Telegram si leggono da sole; nel menu Liste e sveglie ha l'icona `clock` e Persone `heart`. Le chiamate all'API sono le stesse (controllato pagina per pagina da una revisione separata). Sul Mac: `svelte-check` pulito, 7 test Vitest e gli e2e con risposte finte (`console`, `agente`, `musica`) verdi, schermate a 1280 e 390 px con dati finti. `hub.spec.ts` e `telecamera.spec.ts` sono aggiornati ma non rilanciati: servono un hub usa e getta e il nodo simulato.
- 21/12, sera: pagina Routine della console ridisegnata sul modello della schermata del display. Le routine sono in una colonna a sinistra, con gli obiettivi sotto; a destra ci sono SE, SOLO SE e ALLORA. Un blocco si aggiunge da un catalogo con icona e nome, al posto della tendina "Tipo" che partiva sempre da "Valore di un sensore". Le scelte brevi (cosa vede la webcam, gesto, alba o tramonto, sopra o sotto la soglia, giorni) sono pulsanti, con l'opzione `pulsanti` di `ModuloSchema`. Pausa e margine stanno in "Opzioni". Nel backend sono cambiati solo i nomi dei due trigger della webcam ("Webcam dell'hub: persona, mano o gesto" e "Webcam dell'hub: gesto tenuto") e il loro ordine. Il trigger `gesture` ora mostra i nomi dei gesti e non più `pollice_su`. Sul Mac `svelte-check` è pulito e i test Vitest della console sono verdi; la pagina è controllata con schermate a 1280 e 390 px con dati finti. Sul Pi sono verdi i test del backend di routine, camera, contratti e agente; backend e web sono ricostruiti e il kiosk riavviato. `hub.spec.ts` è aggiornato ma non rilanciato.
- 21/12, dopo: routine dalla webcam dell'hub con il video su Telegram. `vision` segnala anche una mano qualsiasi (`hand`). L'hub pubblica cosa ha riconosciuto in `devices.hub.state.detected` (`persona`, `mano` o un gesto). Il nuovo trigger `camera_detection` sceglie cosa aspettare. L'azione `telegram` ha `video`: si aspetta la clip del movimento in corso, oppure se ne registra una, e parte con `send_video` quando è salvata. L'azione `record` ora funziona anche con la webcam dell'hub. Sul display: "Telecamera" nel foglio Quando, "Telegram" (messaggio, foto o video) in Cosa fare. In console i campi arrivano dallo schema. Provato sul Pi: test del backend (camera, connettori, routine, contratti, agente) e di `vision` (9) verdi. Stack ricostruito (backend, web, vision) e kiosk riavviato. Da provare dal vivo: mano davanti alla webcam e video arrivato su Telegram.
- 21/12, dopo: Telegram con più bot e chat per ID. Il primo bot resta `telegram`, gli altri hanno un id generato. Una chat si collega con il codice (anche `/abbina <codice>` nei gruppi e come post nei canali) oppure dalla console con l'ID o il @nome (`add_chat`, verificato con `getChat`). Messaggi a una sola chat con `chat_id`; nelle routine si scelgono bot e chat. Test del backend verdi sul Pi; da provare con un gruppo e un canale veri.
- 21/12: due fogli e un cursore che perdevano la posizione. Nella schermata Luci la stanghetta della luminosità non seguiva il bordo del riempimento: misurava la larghezza con `getBoundingClientRect`, che include lo zoom d'ingresso della schermata e la scala del kiosk in remoto. Da web, a 1600 × 900, finiva fino a 213 px oltre il bordo. Ora disegna con `offsetWidth` e converte il dito con la larghezza sullo schermo. Nella creazione di una routine, scegliendo Avviso in "Cosa fare", il foglio cambiava altezza; Svelte riscriveva tutto l'attributo `style` e cancellava il `transform` della molla, così il pannello finiva sotto lo schermo e restava solo il velo. Ora l'altezza usa `style:height`, e lo stesso vale per le celle della Home quando cambia la misura di una scheda. Nuovi test Playwright `cursore.spec.ts` e `routine.spec.ts`, provati anche contro il codice vecchio, dove falliscono. Sul Mac: `npm run check` pulito, 74 test Vitest e 13 e2e verdi con `--workers=1`; in parallelo i test di fluidità a volte superano i 50 ms anche senza queste modifiche. Node 26 è installato in `~/.local/node`. Il display va ricaricato dopo ogni ricostruzione di `web` (`systemctl restart luma-kiosk`): il browser girava dal 18/12 con il codice vecchio.
- 18/12 sera: README con gli screenshot del display in `docs/screenshot/`. Sono l'interfaccia vera a 1024 × 600, compilata e aperta con Playwright, con stato e risposte dell'API simulati come nei test in `apps/kiosk/test/e2e/`; meteo e speed test sono i dati del Pi.
- 18/12 sera, dopo: la luminosità del display non cambiava, né manuale né automatica. Questo schermo non la permette (niente retroilluminazione, DDC muto) e xrandr ricordava il valore senza applicarlo, quindi il controllo riletto passava comunque. Tolti xrandr e la luminosità automatica; al loro posto, con il tema automatico il display diventa scuro quando la webcam vede la stanza buia. Provato sul Pi: luce 2 su 100, tema scuro.
- 18/12 sera: dieci widget per la Home e speed test (la prima misura automatica sul Pi: 355 Mb/s giù, 191 su, 54 ms). Calendario completo: eventi locali senza account, Google e Microsoft con OAuth anche insieme, iCal in sola lettura, schermata sul display e pagina in console. Il trigger `calendar_event` ora guarda tutti i calendari. Documento d'insieme in `docs/panoramica.md`. Lo speed test scarica fino a 25 MB e ne carica fino a 10 a misura, circa 1,7 GB al giorno.
- 18/12 pomeriggio: servizio `vision` e webcam dell'hub completa: movimento, clip di almeno 30 secondi, persone, volti, mani, gesti come trigger delle routine, risveglio del display, debug con i riquadri in console e sul display. Sul Pi, con la webcam ferma, vision usa circa il 2% di un core e go2rtc l'1%; durante un movimento vision sale al 35–70%. In casa la diretta della webcam dell'hub è MJPEG senza ricodifica (prima l'H.264 costava un core intero). Errore corretto: la fine del movimento (10 s) e quella della clip (5 s) non coincidevano, e in quei secondi a ogni fotogramma partiva una clip vuota; cancellate 296 clip da 0 secondi. `luma-hostd` vero installato al posto di sim-hostd. Luminosità con xrandr, provata sullo schermo: xrandr la applica ma esce con BadMatch, quindi hostd controlla il valore riletto. Luminosità automatica dalla webcam. WiFi riattivata con NetworkManager e Pi riavviato: la ricerca delle reti è reale (4 reti trovate) e cavo e Tailscale sono rimasti attivi. PIN delle impostazioni: il display spiega dove si imposta e mostra il QR della console.
- 18/12: prima accensione fatta dal display (utente `admin`, Pordenone). L'orologio del kiosk non partiva e restava sull'ora di caricamento della pagina; corretto. Comando `reset-password` nel backend. Microfono della webcam provato sul Pi: registra, la voce resta spenta finché non si attiva dalla console. Webcam dell'hub in diretta (dispositivo `hub`, `LUMA_HUB_CAMERA` nel `.env` del Pi): go2rtc ricodifica in software, circa 90% di un core mentre qualcuno guarda.

- 17/12 notte: misure H-01 sul display, prova dei ruoli su tutta l'API, servizio dei nodi diviso, cloudflared e immagine web più semplici.
- 17/12 notte: app iPhone in SwiftUI, provata nel simulatore con un hub temporaneo sul Pi.
- 17/12 notte: fase 8, "Hey Luma" in locale e Spotify con la Web API; provati con audio sintetico e risposte simulate.
- 17/12 notte: fase 7 completa con il nodo simulato, dalla telecamera alla clip su display e console.
- 17/12 notte: fase 6 completa con i simulatori, Luma Agent a testo in console e sul display, stack sul Pi aggiornato.
- 16/12 notte: PostgreSQL 18 (D-04), stack completo avviato sul Pi, tunnel attivo con la prima accensione bloccata da fuori, revisione della semplicità in `docs/revisione-semplicita.md`.
- 16/12 sera: kiosk compilabile e acceso in demo sul display; suite del backend verde con Python 3.14; solo Python 3.14 (D-01); tunnel su `web:8090` con un solo nome host; Dockerfile del nodo simulato.
- 16/12: contratti in `contracts/`, D-10 e D-11, tunnel Cloudflare preparato, prima stesura di tutte le parti tranne la console.
