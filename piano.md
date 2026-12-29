# LUMA: piano di sviluppo

Stato: bozza 1, 16 dicembre 2026. Repository: `enrico1203/Luma` (pubblica, oggi contiene solo README, LICENSE e .gitignore).

Questo documento copre backend, frontend e codice dei nodi. L'app iPhone in Swift vive in una repository separata e qui compare solo come client dell'API.

Come leggerlo:

- **R-xx** è un requisito, **D-xx** una decisione, **H-xx** un punto che si chiude solo con l'hardware in mano.
- Dove un'informazione non è ancora provata sul dispositivo c'è scritto. Nessun punto H va dato per risolto prima della prova descritta nella sezione 13.

## 1. Sintesi

1. Il Pi 5 fa da hub: backend Python in container Alpine, interfaccia web servita in locale, Chromium a schermo intero sul display da 7".
2. L'hub non ha LoRa. Il nodo 1 ha WiFi e LoRa e fa da ponte: riceve i pacchetti del nodo 2 e li manda all'hub via MQTT.
3. Il nodo 2 sta fuori e ha solo LoRa. Si configura comunque dall'hub: la nuova configurazione scende via radio attraverso il nodo 1.
4. Tutti i client usano la stessa API: display, console web e iPhone. La console web copre ogni funzione e ogni configurazione.
5. Dall'esterno si entra solo tramite `cloudflared`. Il display parla con il backend in locale, quindi continua a funzionare senza internet.
6. Senza hardware si può sviluppare quasi tutto: nodi, radio, camera, striscia LED e rete dell'hub hanno un simulatore.
7. Luma Agent è un assistente AI che usa la stessa API dei client, quindi può fare tutto ciò che fanno loro, con i permessi di chi lo usa. Si attiva da console, iPhone e voce ("Hey Luma").

## 2. Requisiti

Fonti: **C** chat del 16/12, **F** pagina Infrastruttura e note di Figma, **M** mail al professore, **S** schermate, esportate da Figma in `docs/design`.

### Hub

| ID | Requisito | Fonte | Fase |
|---|---|---|---|
| R-01 | Raspberry Pi 5 con display touch da 7", 1024×600, orizzontale | F | 3, 9 |
| R-02 | Backend in Python su immagine Alpine (`python:3.14-alpine`) | C | 0 |
| R-03 | L'interfaccia parte sul display tramite X server, in Chromium a schermo intero | C | 9 |
| R-04 | Fluidità in stile Apple Home: trascinamenti, molle, transizioni continue | C, F | 3, 9 |
| R-05 | Hub collegato via Ethernet o WiFi. Senza rete, il display mostra la schermata per configurare il WiFi | C | 4 |
| R-06 | Webcam con microfono | F | 8 |
| R-07 | Stand stampato in 3D e alimentazione di riserva | F, M | 9 |
| R-08 | Tema chiaro ("non colori troppo scuri"), con variante scura per la sera | F, S | 3 |

### Piattaforma

| ID | Requisito | Fonte | Fase |
|---|---|---|---|
| R-10 | Frontend separato dal backend, con API pubblica riusabile dall'app iPhone | C | 1 |
| R-11 | Accesso esterno solo tramite `cloudflared`, nessuna porta aperta | C, F | 5 |
| R-12 | Console web da cui si controlla e si configura tutto: nodi, connettori, Telegram, utenti, rete, routine, aggiornamenti | C | 4 |
| R-13 | Più account con permessi diversi | F, M | 1 |
| R-14 | App iPhone in Swift, in una repository separata | C | dopo |
| R-15 | Nella repository Luma: backend, frontend, codice dei nodi | C | 0 |

### Nodi e dispositivi

| ID | Requisito | Fonte | Fase |
|---|---|---|---|
| R-20 | Nodo 1: Pi Zero 2 W con WiFi, LoRa, e-ink e telecamera. Manda i dati all'hub | C, F | 2, 7 |
| R-21 | Nodo 2: Pi Zero 2 W all'esterno, solo LoRa, con Environment Sensor HAT (l'e-ink è stato tolto il 23/12) | C, F | 2 |
| R-22 | Configurazione semplice e dinamica dei nodi: si aggiungono dall'hub e si scelgono i sensori attivi | C, F, M | 2, 4 |
| R-23 | E-ink sul nodo 1, con modalità debug che mostra almeno l'indirizzo IP | C | 2 |
| R-24 | Rilevamento del movimento e registrazione automatica sull'hub o su un server esterno | F, M | 7 |
| R-25 | ESP32 con striscia LED via WiFi: accensione, colore, animazioni RGB, modalità suono con microfono sull'ESP32 | F | 6 |

### Routine e servizi

| ID | Requisito | Fonte | Fase |
|---|---|---|---|
| R-30 | Routine "SE sensore ALLORA azione" | F, S | 6 |
| R-31 | Routine da obiettivo: scelgo cosa voglio ottenere e LUMA propone cosa collegare | F | 6 |
| R-40 | Meteo, indice UV e pollini | F | 6 |
| R-41 | Notizie del giorno | F | 6 |
| R-42 | Tracking dei pacchi | F | 6 |
| R-43 | To-do e lista della spesa | F | 6 |
| R-44 | Sveglie e promemoria | F | 6 |
| R-45 | Raccolta differenziata del proprio comune | F | 6 |
| R-46 | Bot Telegram facoltativo, configurabile da app o web e usabile nelle routine | F | 6 |
| R-47 | Google Calendar | F | 6 |
| R-48 | Spotify, con l'hub come dispositivo di riproduzione | F, S | 8 |

### Luma Agent

Richiesto il 16/12 con la massima priorità.

| ID | Requisito | Fonte | Fase |
|---|---|---|---|
| R-50 | Luma Agent: assistente AI configurabile nelle impostazioni, collegato a un modello cloud scelto dall'utente (per esempio DeepSeek) | C | 6 |
| R-51 | L'agente può fare tutto ciò che fa l'API: creare e modificare routine, cambiare impostazioni, comandare dispositivi, mandare foto della telecamera su Telegram | C | 6 |
| R-52 | Attivazione con la voce dicendo "Hey Luma", tramite il microfono della webcam dell'hub. L'hub non parla: risponde a testo sullo schermo ed esegue l'azione | C | 8 |
| R-53 | L'agente si usa anche dall'app iPhone e dalla console web. Sull'iPhone può rispondere anche a voce, con la sintesi vocale del telefono | C | 6 |

### Cose che i requisiti non coprono ancora

- **Temperatura in casa.** L'unico Environment HAT è sul nodo 2, all'esterno. Per mostrare l'interno serve un altro sensore, per esempio sul nodo 1.
- **Sensore di movimento.** Non c'è un PIR. Il piano ricava il movimento dalle immagini della telecamera del nodo 1.
- **CO₂ e rumore.** L'Environment HAT misura i VOC, non la CO₂ né il rumore. La mail al professore li cita come esempi.
- **Uscita audio.** Sveglie e Spotify hanno bisogno di un altoparlante e il Pi 5 non ha il jack da 3,5 mm (H-05).
- **Alimentazione del nodo 2.** Il Pi Zero 2 W non ha uno sleep profondo da microcontrollore: con una batteria va fatto un calcolo serio (H-09).

### Da correggere in Figma

- Lo schema di rete è giusto: il nodo esterno parla con l'altro nodo.
- La landing invece attribuisce la radio LoRa all'hub e dice che il nodo comunica con l'hub via LoRa. Va riscritta: il LoRa arriva al nodo 1.

## 3. Architettura

```mermaid
flowchart LR
  subgraph fuori[Esterno]
    N2[Nodo 2<br/>solo LoRa<br/>Environment HAT, e-ink]
  end
  subgraph lan[Rete di casa]
    N1[Nodo 1<br/>WiFi e LoRa<br/>telecamera, e-ink]
    ESP[ESP32<br/>striscia LED]
    subgraph hub[Raspberry Pi 5]
      K[Chromium sul display]
      W[Caddy<br/>frontend e proxy]
      B[Backend Python]
      M[Mosquitto]
      H[luma-hostd]
      CF[cloudflared]
    end
  end
  NET((Cloudflare))
  IP[iPhone e browser]

  N2 <-->|LoRa 868 MHz| N1
  N1 <-->|MQTT| M
  N1 -->|video| B
  ESP <-->|MQTT| M
  M <--> B
  K --> W
  W --> B
  B --> H
  CF --> W
  CF --> NET
  NET --- IP
```

### Componenti sull'hub

| Componente | Dove gira | Compito |
|---|---|---|
| `backend` | container `python:3.14-alpine` | API, WebSocket, routine, connettori, storico |
| `web` | container Caddy su Alpine | serve i due frontend e inoltra `/api` al backend |
| `mqtt` | container Mosquitto | messaggi con nodi ed ESP32, solo in rete locale |
| `cloudflared` | container ufficiale | unica via d'accesso dall'esterno |
| `media` | container go2rtc | video della telecamera verso display, web e iPhone |
| `vision` | container senza dispositivi: legge l'MJPEG della webcam da go2rtc | movimento, persone, volti, mani e gesti della webcam dell'hub (MediaPipe), clip. Vedi `vision/README.md` |
| `voice` | container con accesso al microfono | parola di attivazione "Hey Luma" e trascrizione del parlato. Il backend legge il testo e lo manda al display, che interroga l'agente e mostra la risposta |
| `kiosk` | sull'host (H-01) | X server e Chromium |
| `luma-hostd` | servizio systemd sull'host | le poche operazioni che richiedono l'host: WiFi, luminosità, riavvii, aggiornamenti |

Sistema dell'host: Raspberry Pi OS Lite a 64 bit basato su Debian Trixie, con Docker e NetworkManager.

### Perché `luma-hostd`

Il backend è raggiungibile da internet, quindi non deve avere container privilegiati né accesso al socket di Docker. `luma-hostd` ascolta su un socket Unix montato nel solo container `backend` e accetta un elenco chiuso di comandi. Se qualcuno compromette il backend non ottiene una shell sull'hub.

Comandi previsti: stato rete, scansione WiFi, connessione, rimozione rete, luminosità e spegnimento display, riavvio kiosk, riavvio di un servizio dell'elenco, temperatura e disco, aggiornamento, riavvio e spegnimento del Pi.

### Regole di funzionamento

- Il display carica tutto da `localhost`. Internet assente significa connettori fermi, non interfaccia ferma.
- Il backend è l'unico a scrivere lo stato. Display, console e iPhone mandano comandi e ricevono aggiornamenti.
- Ogni comando ha un esito: inviato, confermato, scaduto. Per il nodo 2 può passare un minuto, e l'interfaccia lo mostra come "in attesa".

## 4. Decisioni

### Prese

| ID | Decisione | Motivo |
|---|---|---|
| D-01 | `python:3.14-alpine` per backend e simulatori, una sola versione | Scelto il 16/12 per semplicità: una versione da provare, nessuna variabile da tenere allineata. Il 3.15 si valuterà quando servirà |
| D-02 | Il codice condiviso con i nodi deve girare anche su Python 3.13 | È la versione di Raspberry Pi OS Trixie, dove girano i nodi |
| D-03 | Nodo 1 come ponte LoRa, e il ponte è un modulo attivabile da configurazione | Il modulo LoRa funziona solo sul Pi Zero 2 W. Se un giorno funzionasse sul Pi 5, si sposta il ruolo senza riscrivere nulla |
| D-04 | PostgreSQL in un container (`db`), con SQLAlchemy e asyncpg | Scelto dall'utente il 16/12 al posto di SQLite in WAL. Il Pi 5 ha memoria a sufficienza; backup con `pg_dump` |
| D-05 | Sui nodi il codice gira in Docker (`nodes/compose.yaml`), con avvio automatico. Cambiata il 23/12: prima era un servizio systemd | Stesso modo di installare e aggiornare dell'hub. `luma-node` usa circa 30 MB, ma anche Docker occupa memoria: con la telecamera va misurato (H-11) |
| D-06 | Alpine 3.15 come sistema operativo è escluso | È fuori supporto dal 1° novembre 2023 ed è precedente a Mesa 23.3, la prima versione con la GPU del Pi 5 |
| D-07 | Il riferimento per l'interfaccia è `docs/design`, non Figma | Chi sviluppa sul Raspberry, persona o agente, deve trovare tutto nella repository. Se Figma cambia, si esporta di nuovo |
| D-10 | Frontend in Svelte 5 con Vite e TypeScript, workspace npm | Proposta accettata il 16/12 |
| D-11 | Un solo nome host, `luma.nuvola.zip`, tramite `cloudflared`: console su `/`, API su `/api/v1` per console e iPhone. Se si usa Cloudflare Access sulla console, `/api` ha una policy Bypass | Un nome solo: niente CORS, un certificato gratuito, una sola regola nel tunnel. Scelto il 16/12 |

### Da confermare

Ogni riga ha una proposta: se non c'è obiezione si procede con quella.

| ID | Domanda | Proposta | Serve entro |
|---|---|---|---|
| D-12 | Video da fuori casa | Fotogrammi aggiornati ogni pochi secondi nel tunnel. Per il video continuo, WebRTC con Cloudflare Realtime TURN (sezione 9) | fase 7 |
| D-13 | Firmware dell'ESP32 | WLED, controllato via MQTT. Da chiedere al professore, perché la mail dice "sviluppato da zero". Provato il 29/12 su un ESP8266, che non basta per la modalità suono di R-25 | fase 6 |
| D-14 | Calendario | Calendario locale dell'hub sempre presente. Google e Microsoft con OAuth (PKCE), in lettura e scrittura, anche insieme; gli indirizzi iCal restano in sola lettura. Il backend unisce gli eventi in `calendar.events` | fase 6, rivista il 18/12 |
| D-15 | Riproduzione Spotify | La Web API controlla i dispositivi Spotify già accesi (fatto). Per suonare dall'hub: Spotify Soloist, il client ufficiale, installato sull'host. Richiede un altoparlante (H-05), PipeWire e una chiave personale; non si può mettere in un'immagine Docker. Alternativa: librespot | con l'altoparlante |
| D-16 | Obiettivi delle routine guidate | Elenco iniziale nella sezione 8 | fase 6 |
| D-17 | Uso di webcam e microfono dell'hub | Il microfono serve a "Hey Luma" (fatto). La webcam dell'hub è il dispositivo `hub` (se `LUMA_HUB_CAMERA` è impostata): diretta, movimento, clip, persone, volti, mani e gesti con il servizio `vision`. Un gesto, una mano o una persona possono far partire una routine (trigger `camera_detection`), che può mandare su Telegram la clip dell'evento; una persona fa uscire il display dal riposo. In casa la diretta è MJPEG senza ricodifica, perché il Pi 5 non codifica H.264 in hardware | presa il 18/12 |
| D-18 | Servizio per i pacchi | Inserimento manuale del codice con un fornitore sostituibile | fase 6 |
| D-19 | Dove finiscono le registrazioni | Disco dell'hub con cancellazione automatica dopo 14 giorni, modificabile dalla console, e un limite di 10 GB. L'FTP esterno resta facoltativo e non è scritto | fase 7 |
| D-20 | Modelli per Luma Agent | API compatibile con OpenAI (chat completions con strumenti): copre DeepSeek e la maggior parte dei provider. Indirizzo, modello e chiave si scelgono nelle impostazioni | fase 6 |
| D-21 | Parola di attivazione "Hey Luma" | Lo stesso modello della trascrizione (D-22) legge i primi due secondi di ogni frase e cerca "Hey Luma". Un modello piccolo in inglese (sherpa-onnx KWS) ne riconosceva 3 su 27 con voci italiane. openWakeWord avrebbe richiesto un addestramento. Nessun audio esce dall'hub | presa il 17/12 |
| D-22 | Dal parlato al testo sull'hub | Parakeet TDT 0.6B v3 con sherpa-onnx, in locale. Sul Pi 5 trascrive 4,4 secondi in 1,2–1,4; Whisper small ne impiegava circa 5 e sbagliava di più. Usa circa 900 MB di memoria. Sull'iPhone riconoscimento e voce sono quelli del telefono | presa il 17/12 |

## 5. Struttura della repository

```text
Luma/
├── piano.md
├── AGENTS.md                  regole per chi scrive codice, persone e agenti
├── CLAUDE.md                  rimanda ad AGENTS.md per Claude Code
├── .agents/skills/unslop/     revisione dei testi destinati a persone
├── compose.yaml               stack dell'hub
├── compose.dev.yaml           stack di sviluppo con i simulatori
├── .env.example
├── contracts/
│   ├── openapi.json           generato dal backend, usato da frontend e iPhone
│   └── schemas/               configurazione dei nodi, messaggi MQTT, manifest dei connettori
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── src/luma/
│   │   ├── api/               rotte REST e WebSocket
│   │   ├── core/              eventi, stato, comandi, permessi
│   │   ├── devices/           registro dispositivi e capacità
│   │   ├── nodes/             enrollment, configurazione, telemetria
│   │   ├── routines/          motore, modelli a obiettivo
│   │   ├── connectors/        uno per cartella
│   │   ├── media/             camera, clip, conservazione
│   │   ├── system/            client di luma-hostd, backup, aggiornamenti
│   │   └── storage/           modelli, migrazioni, storico
│   └── tests/
├── frontend/
│   ├── apps/kiosk/            display 1024×600
│   ├── apps/console/          console web, anche da telefono
│   └── packages/
│       ├── api-client/        tipi generati da openapi.json
│       ├── ui/                token e componenti da Figma
│       └── motion/            molle, gesti, trascinamento
├── nodes/
│   ├── src/luma_node/
│   │   ├── main.py
│   │   ├── modules/           env_hat, eink, camera, lora_gateway
│   │   ├── uplink/            mqtt, lora
│   │   └── drivers/           sx126x_uart, bme280, sgp40, ...
│   ├── install.sh
│   └── tests/
├── shared/luma_proto/         modelli e codec LoRa usati da backend e nodi
├── host/
│   ├── hostd/                 servizio sull'host
│   ├── kiosk/                 X server e Chromium
│   └── install.sh
├── simulators/                nodi, canale LoRa, WLED, telecamera, hostd finto
└── docs/
    └── design/                schermate, misure, colori, icone e immagini esportati da Figma
```

`shared`, `host` e `simulators` si aggiungono alle tre parti richieste perché senza non si può né avviare il display né lavorare senza hardware.

La repository è pubblica. Token, password, chiavi dei nodi e indirizzi privati restano fuori da git: `.env` ignorato, `.env.example` senza valori reali, controllo automatico dei segreti in CI.

## 6. Backend e API

### Librerie

FastAPI, uvicorn con uvloop, Pydantic, SQLAlchemy e Alembic, aiosqlite, aiomqtt, httpx, APScheduler, argon2-cffi, PyJWT, cryptography, aiogram, icalendar, feedparser, structlog.

### Modello a capacità

Display, routine e app non ragionano per modello di dispositivo ma per capacità: `switch`, `brightness`, `color`, `effect`, `temperature`, `humidity`, `pressure`, `illuminance`, `uv_index`, `voc_index`, `motion`, `camera`. Un dispositivo nuovo che espone capacità note compare nell'interfaccia e nelle routine senza toccare il frontend.

### API pubblica

Base `/api/v1`. Il contratto è `contracts/openapi.json`: la CI fallisce se il file non corrisponde al codice. L'app iPhone ha un client scritto a mano, perché usa poche chiamate e tiene lo stato come JSON.

| Gruppo | Contenuto |
|---|---|
| `/auth`, `/users`, `/sessions` | accesso, rinnovo, account, ruoli, dispositivi collegati |
| `/rooms`, `/devices` | stanze, dispositivi, stato, comandi |
| `/nodes` | enrollment, configurazione desiderata e applicata, diagnostica, pagina e-ink |
| `/history` | serie storiche con aggregazione |
| `/routines` | routine, modelli a obiettivo, prova, cronologia |
| `/connectors` | catalogo, configurazione, collegamento OAuth, stato, ultimo errore |
| `/lists`, `/alarms`, `/reminders`, `/calendar` | dati personali |
| `/camera` | fotogramma, clip, avvio sessione video |
| `/layouts` | disposizione delle schede sul display |
| `/system` | rete, display, servizi, aggiornamenti, backup, registro |

Regole:

- I comandi accettano una chiave di idempotenza, così un doppio tocco o una rete instabile non esegue due volte.
- Gli errori hanno un codice stabile oltre al testo, perché l'iPhone deve poterli tradurre.
- Dentro `v1` si può solo aggiungere. Una modifica incompatibile apre `v2`.

### Aggiornamenti in tempo reale

Una sola connessione WebSocket, `/api/v1/ws`. Alla connessione arriva una fotografia dello stato, poi solo le differenze, ognuna con un numero progressivo. Chi si ricollega chiede da quale numero ripartire e non ricarica tutto.

### Accesso e permessi

- Password con argon2id. Token di accesso di 15 minuti e token di rinnovo a rotazione, revocabili per dispositivo.
- Console web con cookie `HttpOnly` e protezione CSRF. iPhone con token nel Keychain.
- Collegamento dell'iPhone con un QR sul display: contiene l'indirizzo dell'API e un codice monouso.
- Ruoli: **amministratore** (tutto), **persona di casa** (dispositivi, routine, liste), **ospite** (dispositivi scelti), **display** (account del kiosk).
- Sul display le impostazioni chiedono un PIN. Le routine no: si creano, si modificano e si eliminano liberamente (deciso il 23/12).
- Registro di chi ha cambiato cosa, visibile in console.

### Dati

- Lettura grezza per 6 mesi (si cambia dalla console), media di 15 minuti per almeno un anno, media giornaliera senza scadenza. Le letture grezze stanno in partizioni settimanali di PostgreSQL, senza estensioni.
- Scritture raggruppate per consumare meno la memoria dell'hub.
- Segreti dei connettori cifrati nel database, con la chiave in un file dell'host. La console può sovrascriverli ma non rileggerli.
- Backup cifrato scaricabile e ripristinabile dalla console.

## 7. Frontend

Due applicazioni separate che condividono componenti, client dell'API e libreria dei movimenti.

### Display (kiosk)

Parte dalle schermate in `docs/design`, versione chiara. La cartella contiene tutto il necessario e non richiede l'accesso a Figma:

- **Già disegnate:** Home, Striscia LED, Clima, Telecamera, Routine, Musica, Aggiungi un nodo.
- **Da disegnare:** configurazione WiFi, prima accensione, impostazioni, PIN, sveglia che suona, liste, calendario, notizie, notifiche, schermo a riposo.

Colori da `docs/design/token.css`, con tema chiaro e scuro. Font Plus Jakarta Sans e Aboreto e icone Lucide incluse nel pacchetto, senza richieste esterne.

Chromium a schermo intero non offre una tastiera: serve una tastiera a schermo in italiano dentro l'interfaccia, usata per WiFi, PIN e ricerche.

### Fluidità

È il requisito più importante del display. Le regole valgono dal primo componente, perché recuperarla alla fine costa molto di più.

Come si scrive:

1. Durante un gesto o una transizione si animano solo `transform` e `opacity`. Niente ombre, sfocature, larghezze o posizioni animate. `backdrop-filter` è vietato nel kiosk.
2. Il trascinamento scrive direttamente la trasformazione sull'elemento, fuori dalla reattività del framework. Lo stato si aggiorna al rilascio.
3. Ogni movimento è una molla interrompibile che eredita la velocità del dito. Toccare un elemento in movimento lo ferma e lo riprende da lì.
4. Le schermate principali restano montate e nascoste, quindi il cambio non costruisce nulla.
5. Gli aggiornamenti dei sensori si accumulano e si applicano una volta per fotogramma. Durante un gesto aspettano.
6. I comandi sono ottimistici: l'interruttore si muove subito e torna indietro solo se il comando fallisce.
7. Le immagini arrivano già ridimensionate alla misura della scheda.
8. L'effetto della striscia LED usa strati di luce trasparenti spostati con `transform`, come descritto in `docs/design/README.md`.

Gesti previsti:

- pressione lunga su una scheda per entrare in modifica;
- trascinamento per riordinare, con le altre schede che si spostano;
- tre dimensioni di scheda, cambiate trascinando l'angolo;
- cursori per luminosità e volume grandi quanto la scheda;
- scorrimento orizzontale tra le pagine della Home;
- apertura di una scheda a pieno schermo e chiusura trascinandola in basso.

Obiettivi, da confermare sul Pi 5 (H-02):

| Misura | Obiettivo |
|---|---|
| Fotogrammi durante trascinamenti e transizioni | 95% entro 16,7 ms |
| Blocchi oltre 50 ms durante un gesto | nessuno |
| Dal tocco al primo movimento | entro 50 ms |
| JavaScript per fotogramma durante un gesto | entro 4 ms |
| JavaScript iniziale compresso | entro 150 KB |
| Fluidità dopo 24 ore di accensione | uguale all'avvio, memoria stabile |

Senza Pi si misura così: Playwright ripete gli stessi gesti a 1024×600 con la CPU rallentata di 6 volte e registra i tempi dei fotogrammi. La CI blocca un peggioramento. Questa prova scopre il JavaScript lento, non i limiti della GPU: per quelli serve il Pi.

### Console web

Copre tutto, senza eccezioni nascoste. Ogni operazione dell'API è associata a una pagina della console in un file di copertura, e un test fallisce se ne manca una.

| Sezione | Contenuto |
|---|---|
| Casa | dispositivi, stanze, storico, telecamera |
| Nodi | aggiunta, sensori attivi, intervalli, ruolo, pagina e-ink, segnale, diagnostica |
| Luma Agent | conversazioni, conferme, provider, modello, chiave, limite giornaliero |
| Notifiche e pacchi | avvisi dell'hub, elenco dei pacchi |
| Routine | editor SE/ALLORA, obiettivi, prova, cronologia |
| Connettori | Telegram, Google Calendar, Spotify, meteo, notizie, pacchi, raccolta, WLED |
| Persone | account, ruoli, dispositivi collegati, chiavi API |
| Display | disposizione delle schede, tema, luminosità, orari di riposo |
| Sistema | rete, tunnel, aggiornamenti, backup, servizi, registri |

I moduli di configurazione di nodi e connettori si generano dal loro schema. Aggiungere un connettore non richiede una pagina nuova.

### Primo avvio e rete

Il display si comporta in base allo stato della rete:

| Stato | Cosa mostra |
|---|---|
| Nessun collegamento | Schermata WiFi: elenco reti, password, rete nascosta, suggerimento di collegare il cavo |
| Collegato ma senza internet | Interfaccia normale con avviso, e accesso alla schermata WiFi |
| Internet presente ma tunnel fermo | Interfaccia normale, avviso nelle impostazioni |
| Tutto attivo | Nessun avviso |

- Ethernet ha la precedenza. Se si stacca il cavo, l'hub passa al WiFi salvato.
- Un'interruzione breve non fa comparire la schermata WiFi: serve un'assenza di collegamento di almeno 30 secondi, oppure la prima accensione.
- La password va dal display a NetworkManager e non viene salvata nel database.
- Prima accensione: lingua, rete, account amministratore, posizione, token del tunnel. Dopo la rete, un QR permette di continuare dal browser di un computer in casa.

## 8. Connettori e routine

### Come è fatto un connettore

Una cartella con un manifest (nome, schema della configurazione, capacità, trigger e azioni offerti alle routine) e una classe con avvio, arresto, controllo di salute e aggiornamento. Un connettore che va in errore si ferma da solo, mostra l'ultimo errore in console e riprova con attese crescenti. Gli altri continuano.

| Connettore | Accesso | Note |
|---|---|---|
| Meteo, UV, pollini | Open-Meteo, senza chiave | Posizione scelta nella prima accensione |
| Notizie | feed RSS | ANSA come predefinito, elenco modificabile |
| Pacchi | da scegliere (D-18) | Fornitore sostituibile |
| To-do, spesa, sveglie, promemoria | interni | Nessun servizio esterno |
| Raccolta differenziata | regole ricorrenti, eccezioni e file ICS | Non ho trovato un'API del gestore locale: i calendari sono PDF |
| Telegram | token del bot, uno per bot | Interrogazione in uscita, quindi nessun indirizzo pubblico. Più bot possibili. Accetta solo chat abbinate con un codice o aggiunte per ID dalla console (privati, gruppi, canali) |
| Google Calendar | OAuth, oppure iCal segreto in sola lettura | Con l'app Google in stato "Testing" l'autorizzazione scade dopo 7 giorni |
| Calendario Microsoft | OAuth con Microsoft Graph | Serve un'app registrata su Entra per account personali e aziendali |
| Spotify | OAuth, account Premium | Accesso con PKCE, senza chiave segreta; dura sei mesi e poi va ripetuto. Si torna sull'indirizzo pubblico della console, perché Spotify non accetta http fuori da 127.0.0.1. Limiti: cinque utenti oltre al proprietario e una quota di richieste che Spotify non dichiara; l'hub legge lo stato ogni 10 secondi con la musica accesa, ogni minuto a musica ferma |
| Striscia LED | MQTT verso WLED | Le animazioni con il suono sono effetti separati, non un'opzione che si somma a ogni animazione |

### Motore delle routine

- **Trigger:** valore di un sensore, movimento, gesto, persona o mano riconosciuta dalla webcam dell'hub, orario, alba e tramonto, evento del calendario, messaggio Telegram, dispositivo non raggiungibile.
- **Condizioni:** fascia oraria, stato di un dispositivo, presenza.
- **Azioni:** comando a un dispositivo, notifica, Telegram (testo, foto o video dell'evento), musica, registrazione, attesa.
- **Protezioni:** soglia con margine per non scattare a ripetizione, tempo minimo tra due esecuzioni, blocco dei cicli tra routine.
- **Prova:** esegue le azioni subito e mostra quali condizioni sarebbero state vere.

### Routine da obiettivo

L'utente sceglie un obiettivo. LUMA controlla quali capacità servono, quali ci sono già e cosa va collegato, poi compila una routine normale e modificabile. Elenco iniziale proposto (D-16):

- avvisami quando qualcuno è all'ingresso;
- accendi la luce quando fa buio;
- ricordami di portare fuori i rifiuti la sera prima;
- svegliami con meteo e calendario;
- avvisami se in giardino sta per gelare;
- avvisami se un nodo smette di rispondere.

### Luma Agent

L'agente vive nel backend (`backend/src/luma/agent/`) e parla con un modello cloud tramite un'API compatibile con OpenAI (D-20). Non ha un accesso privilegiato: usa la stessa API pubblica dei client.

- **Strumenti.** Il modello riceve l'elenco delle operazioni di OpenAPI e due strumenti: `api_details` per leggere i parametri di un'operazione, `api_call` per chiamarla. Una funzione nuova dell'API è subito disponibile. Uno strumento per ogni operazione avrebbe richiesto di spedire più di 130 schemi a ogni frase. Accesso, chiavi, backup, token e PIN sono esclusi: si inseriscono dalla console.
- **Permessi.** L'agente agisce come la persona che gli parla e ha i suoi permessi. Sul display, a voce o con la tastiera, vale l'account del display oppure uno scelto nelle impostazioni. In quel caso non serve il PIN.
- **Conferme.** Le azioni che cambiano impostazioni, account, rete, accesso esterno o che cancellano qualcosa chiedono conferma prima di partire, con un pulsante sul display, in console e su iPhone. Lo decide il backend in base all'operazione, non il modello. La richiesta mostra anche l'operazione dell'API, perché il riassunto è scritto dal modello.
- **Registro.** Ogni chiamata dell'agente finisce nel registro di chi ha cambiato cosa, con la frase che l'ha causata.
- **Configurazione.** Nelle impostazioni: attivo o no, indirizzo del provider, modello, chiave (cifrata come i segreti dei connettori), ascolto di "Hey Luma", account usato sul display, limite di richieste al giorno.
- **Dove si usa.** `/api/v1/agent/conversations` per console e iPhone, con le risposte in streaming. Il display ha un pannello dell'agente con la tastiera, che si apre anche quando sente "Hey Luma". Le risposte sono sempre a testo; l'app iPhone può leggerle a voce.
- **Senza internet.** L'agente non funziona e lo dice; il resto dell'hub continua normalmente.

Voce (R-52): quando la voce è attiva, il backend si collega al servizio `voice`, che apre il microfono della webcam. `voice` riconosce "Hey Luma" in locale (D-21), ascolta fino alla pausa, trascrive la frase (D-22) e la passa al backend, che la manda al display. Il display apre il pannello dell'agente con la frase trascritta e la risposta. L'hub non ha voce in uscita.

## 9. Accesso dall'esterno

- `cloudflared` inoltra solo a Caddy, su un ascoltatore diverso da quello del display. Il kiosk è riconosciuto perché usa l'ascoltatore locale, mai in base all'indirizzo dichiarato nella richiesta.
- MQTT, video interno e `luma-hostd` non sono mai pubblicati.
- WebSocket passa nel tunnel senza configurazioni particolari.
- L'API non può stare dietro il login interattivo di Cloudflare Access, perché l'app iPhone deve autenticarsi da sola. La console invece può averlo come secondo livello.
- Limite di tentativi su accesso e abbinamento, nel backend e nelle regole di Cloudflare.
- Il token del tunnel si inserisce dal display o dalla console e finisce in un file leggibile solo da `cloudflared`.

**Interpretazione da confermare:** "tutto deve passare da cloudflared" vale per ogni accesso da fuori dell'hub. Il display resta in locale, altrimenti si spegnerebbe con internet e la schermata per configurare il WiFi non potrebbe comparire.

**Video.** Cloudflare, sui piani Free, Pro e Business, chiede un servizio a pagamento dedicato per distribuire video attraverso il proxy. Per questo nel tunnel passano fotogrammi singoli e non un flusso continuo. Il video continuo usa WebRTC: il tunnel trasporta solo la negoziazione e il media passa diretto o da Cloudflare Realtime TURN, che include 1.000 GB al mese.

## 10. Nodi

Un solo programma, `luma-node`, per tutti i nodi. Cosa fa dipende dalla configurazione, non dal nome del nodo.

```json
{
  "rev": 12,
  "name": "Giardino",
  "uplink": { "type": "lora", "gateway": 1 },
  "modules": {
    "env_hat": {
      "enabled": true,
      "sensors": ["temperature", "humidity", "pressure", "illuminance", "voc_index"],
      "interval_s": 60
    },
    "eink": { "enabled": true, "page": "debug", "refresh_s": 300 },
    "camera": { "enabled": false },
    "lora_gateway": { "enabled": false }
  }
}
```

| | Nodo 1 | Nodo 2 |
|---|---|---|
| Uplink | `mqtt` via WiFi | `lora` verso il nodo 1 |
| Moduli | `lora_gateway`, `camera`, `eink` | `env_hat` |

### Configurazione dinamica

1. La console salva la configurazione desiderata con un numero di revisione.
2. L'hub la pubblica. Per un nodo LoRa il ponte la traduce in un messaggio compatto con le sole differenze.
3. Il nodo la valida, la applica e risponde con la revisione attiva.
4. Se un modulo non parte, il nodo torna alla revisione precedente e riferisce l'errore.
5. La console mostra desiderata e applicata, e "in attesa" finché non coincidono.

Una configurazione sbagliata non deve isolare il nodo 2: i parametri radio cambiano in due tempi e, se il ponte non risponde entro 10 minuti, il nodo ripristina quelli vecchi.

### Aggiunta di un nodo

Anche il nodo 2 ha il WiFi integrato nel Pi Zero 2 W, quindi l'abbinamento si fa sempre in casa e via WiFi. Il LoRa serve solo durante l'uso.

1. Si prepara la scheda SD con Raspberry Pi Imager, inserendo il WiFi di casa, e si lancia `install.sh`.
2. Il nodo cerca l'hub nella rete locale e mostra un codice sull'e-ink.
3. Sul display o in console si conferma il codice e si scelgono i moduli.
4. L'hub consegna identità, credenziali MQTT e chiave radio.
5. Per un nodo esterno si seleziona "solo LoRa". Il WiFi si spegne dopo la prima conferma ricevuta via radio.

### E-ink

Lo schermo c'è solo sul nodo 1. Pagine: **normale** (valori principali, ora dell'ultimo invio), **stato** (WiFi con indirizzo, hub, radio e ultimi dati ricevuti via radio), **debug**, **abbinamento** (codice), **errore**. La pagina debug mostra nome, indirizzo IP o "solo LoRa", uplink, segnale, ultimo invio confermato, versione, revisione della configurazione, tempo di accensione, ultimo errore. Si attiva dalla console, anche via LoRa.

La pagina di stato si ridisegna ogni `refresh_s` (30 minuti sul nodo 1) oppure quando cambia un collegamento: WiFi, hub, radio. Il nuovo stato deve reggere 10 secondi. Una variazione dei sensori o del segnale non basta. La radio si considera persa dopo tre letture mancate e comunque non prima di 5 minuti.

### Telecamera sul nodo 1

- Un solo flusso H.264, con un fotogramma chiave al secondo. Il nodo non lo ricodifica mai: lo manda in diretta all'hub, lo tiene a pezzi da un secondo per le clip e decodifica solo i fotogrammi chiave, rimpiccioliti a 64 × 36 in grigio, per cercare il movimento. Il carico sul Pi Zero 2 W va misurato con H-11.
- Il movimento si ricava dalla differenza tra fotogrammi, con zone da ignorare disegnate in console. Un cambio di luce generale non conta come movimento.
- Video e clip arrivano all'hub attraverso l'API, con un token del nodo ricavato dalla chiave dell'hub e consegnato all'abbinamento. Nella rete di casa non si apre nessuna porta RTSP.
- La clip include qualche secondo prima dell'evento e si salva sull'hub. Se l'hub non risponde, il nodo la conserva e la invia dopo.

### Aggiornamento del software

- Nodo 1: dall'hub, via rete locale, con ritorno alla versione precedente se non riparte.
- Nodo 2: il LoRa non ha banda per un aggiornamento. Un comando via radio riaccende il WiFi per 15 minuti: si porta il nodo vicino a casa e si aggiorna come l'altro.

## 11. Collegamento LoRa

Il modulo è il Waveshare SX1262 868M LoRa HAT: si comporta come una seriale senza fili, usa un protocollo proprietario e non LoRaWAN. Serve quindi un protocollo nostro sopra la seriale.

### Parametri iniziali

| Parametro | Valore | Motivo |
|---|---|---|
| Seriale | 9600 baud, `/dev/serial0` | Predefinito del modulo |
| M0, M1 | GPIO 22 e 27 | Pin dell'HAT, controllati dal software togliendo i ponticelli |
| Canale | 18, circa 868,1 MHz | Sottobanda 868,0–868,6 MHz. Il canale 19 cade dove il limite di trasmissione è dieci volte più stretto |
| Potenza | 13 dBm | Il limite è 25 mW ERP (14 dBm). Il valore massimo del modulo, 22 dBm, lo supera |
| Velocità radio | 2,4 kbps | Valore della demo, da rivedere dopo la prova di portata |
| Tempo di trasmissione | massimo 1% | 36 secondi ogni ora per ciascun dispositivo, conteggiati dal software |

### Formato del pacchetto

| Campo | Byte |
|---|---|
| Versione e tipo | 1 |
| Rete | 1 |
| Destinatario | 1 |
| Mittente | 1 |
| Contatore | 4 |
| Contenuto cifrato | variabile, fino a 224 |
| Codice di autenticazione | 8 |

Una lettura completa occupa 30 byte: 8 di intestazione, 14 di contenuto, 8 di autenticazione. Il contenuto inizia con una mappa di 2 byte che dice quali sensori sono presenti, così disattivarne uno accorcia il messaggio senza cambiare formato.

| Dato | Codifica | Byte |
|---|---|---|
| Mappa dei sensori | bit | 2 |
| Temperatura | centesimi di grado | 2 |
| Umidità | centesimi di punto | 2 |
| Pressione | decimi di hPa | 2 |
| Luce | lux | 3 |
| UV | decimi di indice | 1 |
| VOC | indice | 2 |

Stima prudente di 0,3 secondi a messaggio: una lettura al minuto usa 18 secondi l'ora, metà del limite. Il valore reale va misurato (H-07).

### Regole

- Tipi: telemetria, evento, conferma, configurazione, comando, presenza.
- AES-CCM a 128 bit con una chiave per nodo. La chiave interna del modulo è di soli 2 byte e non basta.
- Il contatore blocca la ripetizione dei pacchetti vecchi. Si salva a blocchi, così un riavvio non riusa numeri già spesi.
- Conferma per configurazioni, comandi ed eventi. La telemetria ordinaria chiede conferma ogni dieci letture.
- Se il ponte non risponde, il nodo 2 conserva le letture e le recupera quando torna, restando nel limite dell'1%.
- Valori estremi ed eventi partono subito, senza aspettare l'intervallo.

## 12. Fasi

Le fasi da 0 a 8 si sviluppano senza hardware. Ogni fase finisce con qualcosa che si può avviare e mostrare.

| Fase | Cosa si costruisce | È finita quando |
|---|---|---|
| **0. Base** | Struttura, immagini ARM64, CI, `AGENTS.md`, skill `unslop`, controllo dei segreti | `docker compose up` parte da zero su un Mac Apple Silicon e la CI è verde |
| **1. Nucleo** | Dispositivi e capacità, eventi, comandi, account e ruoli, storico, WebSocket, OpenAPI | Un nodo simulato compare nell'API, un comando riceve l'esito, un ospite non può cambiare le impostazioni |
| **2. Nodi e radio** | `luma-node`, configurazione a revisioni, codec LoRa, ponte, e-ink simulato | Due nodi simulati con il 20% di pacchetti persi: nessun dato duplicato, cambio dei sensori dalla console applicato via radio |
| **3. Display** | Libreria dei movimenti, Home, schede, modifica della disposizione, Luci, Clima | I gesti rispettano i limiti con la CPU rallentata 6 volte |
| **4. Console e rete** | Console con copertura completa, aggiunta nodi, prima accensione, schermata WiFi con `hostd` finto | Il test di copertura passa e si configura un hub nuovo senza toccare un file |
| **5. Accesso esterno** | Tunnel, nomi host, limiti ai tentativi, abbinamento con QR | Da rete mobile si entra in console e un client di prova usa l'API. Una scansione dall'esterno non trova porte aperte |
| **6. Routine, servizi e Luma Agent** | Motore, obiettivi, WLED, meteo, notizie, liste, sveglie, raccolta, Telegram, calendario, pacchi. Luma Agent a testo con strumenti generati dall'API, conferme e registro | Ogni connettore si configura dalla console e le routine di esempio nelle schermate funzionano con i simulatori. Dalla console si chiede all'agente di creare una routine e di cambiare un'impostazione, e lo fa dopo la conferma |
| **7. Telecamera** | Movimento, clip, conservazione, video in casa e fuori | Un video di prova genera una clip visibile da display e browser |
| **8. Voce e musica** | Servizio `voice` con "Hey Luma" e trascrizione; Spotify; uscita audio per la musica | Dicendo "Hey Luma, accendi la striscia LED" vicino all'hub la striscia si accende e il display mostra la risposta. La schermata Musica controlla una riproduzione reale |
| **9. Sul dispositivo** | Punti H della sezione 13, in ordine | Sette giorni accesi senza interventi, obiettivi di fluidità misurati |

Per l'esame la linea minima è: fasi da 0 a 6 (compreso Luma Agent a testo), la 7 senza video da fuori casa, e i punti H-01, H-02, H-03, H-06, H-07 e H-08. Della fase 8 la voce dell'agente ha la precedenza su Spotify.

Appena arriva un pezzo di hardware conviene chiudere i suoi punti H senza aspettare la fase 9. Display e fluidità hanno la precedenza, perché possono cambiare il modo di scrivere il frontend.

### Simulatori

| Simulatore | Sostituisce | Cosa deve saper fare |
|---|---|---|
| `sim-node` | Nodi via MQTT | Valori realistici su 24 ore, scollegamenti, errori di un sensore |
| `sim-lora` | Coppia di moduli LoRa | Ritardo, perdita, pacchetti corrotti o ripetuti, conteggio del tempo di trasmissione |
| `sim-wled` | ESP32 | Comandi e stato come WLED |
| `sim-node-n1` | Telecamera | Video da file con movimento noto (`simulators/sim_node/make-video.sh`) |
| `sim-llm` | Modello AI in cloud | Poche frasi note, risposte in streaming, chiamate agli strumenti |
| `sim-hostd` | Host del Pi | Reti WiFi finte, password sbagliata, cavo staccato, assenza di internet |
| `sim-eink` | Display e-ink | Salva la pagina come PNG |

I driver stanno dietro un'interfaccia: il codice che li usa non sa se parla con un simulatore.

## 13. Punti aperti che richiedono l'hardware

| ID | Da capire | Come si prova | Fino ad allora |
|---|---|---|---|
| **H-01** | Come avviare X server e Chromium: tutto in un container Alpine, X sull'host e Chromium nel container, oppure entrambi sull'host | Le tre varianti con gli stessi gesti. Controllare in `chrome://gpu` che l'accelerazione sia attiva, poi confrontare i fotogrammi | Si apre il kiosk in un browser normale a 1024×600 |
| **H-02** | Se Chromium regge gli obiettivi di fluidità e se X11 ha tearing | Prove della sezione 7 sul Pi 5, anche dopo 24 ore e a caldo. Confronto con Wayland, che oggi è il predefinito di Raspberry Pi OS | Limiti con CPU rallentata |
| **H-03** | Modello del display, HDMI o DSI, come arriva il tocco, se la luminosità è regolabile | `xinput`, prova multitocco, ricerca del controllo della retroilluminazione | Tocco simulato, luminosità come comando senza effetto. Sul Pi di sviluppo (18/12): MPI7002 7" HDMI, niente `/sys/class/backlight`, DDC non risponde; `xrandr --brightness` non ha effetto (niente tabella gamma). La luminosità non si regola; il tema automatico diventa scuro con la stanza buia |
| **H-04** | Opzioni di Chromium: rasterizzazione su GPU, `zero-copy`, piattaforma grafica | Una alla volta, misurando | Nessuna opzione speciale |
| **H-05** | Uscita audio e microfono. Il microfono c'è: la webcam UGREEN compare come scheda audio USB (verificato il 16/12). Manca l'altoparlante: USB, HDMI o altro | Registrazione dal microfono della webcam a 1–3 metri, riproduzione con l'altoparlante scelto (serve solo a sveglie e musica: l'agente risponde a schermo) | Sveglia solo visiva |
| **H-06** | Passaggio da Ethernet a WiFi e comportamento di NetworkManager sul Pi 5 | Staccare il cavo, password errata, rete nascosta, router riavviato | `sim-hostd` |
| **H-07** | Portata LoRa, durata reale di un messaggio, segnale nel punto del nodo 2 | Prova sul posto con 500 pacchetti, misurando perdite e segnale | Valori prudenti della sezione 11 |
| **H-08** | Nodo 1 (23/12): Waveshare 2.13" (B) V4 a tre colori, 250 × 122, SPI con GPIO 8, 10, 11, 17, 18, 24 e 25, senza conflitti con il modulo LoRa (GPIO 4, 14, 15, 22 e 27). Un aggiornamento dura 21 secondi, non c'è quello parziale e tra due aggiornamenti automatici passano almeno 180 secondi, tranne quando nella pagina di stato cambia un collegamento. Il nodo 2 non avrà uno schermo (deciso il 23/12) | Fatto sul nodo 1 | |
| **H-09** | Alimentazione del nodo 2 e tenuta all'esterno | Assorbimento su 24 ore, temperatura nel contenitore | Si assume alimentazione da rete |
| **H-10** | Errore di temperatura dell'Environment HAT vicino al Pi | Confronto con un termometro, HAT montato e poi distanziato con un cavetto. Primo confronto in casa (26/12): 25,4 °C contro 21,9 °C. Da ripetere con un'altra temperatura e nel posto definitivo | Correzione configurabile, zero se non impostata; -3,5 °C sul nodo 2 |
| **H-11** | Se il Pi Zero 2 W regge insieme telecamera, movimento, LoRa ed e-ink con 512 MB | Un'ora di video e radio, misurando memoria, temperatura e pacchetti persi | Risoluzione massima 720p |
| **H-12** | Seriale del Pi Zero 2 W insieme al Bluetooth | Prova con 1.000 pacchetti su entrambe le configurazioni | Bluetooth disattivato |
| **H-13** | Alimentazione di riserva dell'hub e orologio senza rete | Distacco della corrente sotto carico. Il Pi 5 ha un orologio interno ma serve la sua batteria | Nessuna gestione |
| **H-14** | Facoltativo: se il modulo LoRa può funzionare anche sul Pi 5 | L'esempio Waveshare usa `RPi.GPIO`, che non supporta il Pi 5. Va riprovato con `lgpio` e la seriale giusta | Il ponte resta il nodo 1 |

Se H-01 e H-02 mostrano che X11 non è abbastanza fluido, la prova successiva è Wayland con un compositore minimale. Il frontend non cambia: cambia solo `host/kiosk`.

## 14. Qualità e aggiornamenti

- **Test:** unitari su codec, routine e permessi. Integrazione con i simulatori. Interfaccia con Playwright a 1024×600 e su schermo di telefono.
- **Prove di guasto:** broker fermo, nodo 1 spento, internet assente, disco pieno, connettore che non risponde.
- **CI:** stile, tipi, test, contratto OpenAPI, copertura della console, fluidità, segreti, immagini ARM64.
- **Rilasci:** immagini con numero di versione su GitHub Container Registry. La console mostra la versione disponibile e aggiorna con un pulsante, con ritorno alla precedente se il controllo di salute fallisce.
- **Testi:** documenti, descrizioni delle pull request e testi dell'interfaccia passano da `.agents/skills/unslop`. Nessuno slogan nei testi di progetto.

## 15. Rischi

| Rischio | Effetto | Contromisura |
|---|---|---|
| Fluidità insufficiente sul Pi 5 | Manca il requisito principale | Regole dalla fase 3, misura in CI, H-01 e H-02 appena c'è il display |
| Nodo 1 spento | Si perdono telecamera e dati del giardino | Memoria sul nodo 2 con recupero, avviso immediato sul display |
| Troppe funzioni per i tempi dell'esame | Nessuna finita bene | Linea minima della sezione 12 |
| Cambio delle regole di Spotify o Google | Un connettore smette di funzionare | Connettori isolati, nessuna funzione di base dipende da loro |
| Client ufficiale Spotify | Ogni versione scade dopo 90 giorni, non si può ridistribuire ed è compilato per Debian, non per Alpine | Installazione sull'host con uno script e avviso prima della scadenza |
| Repository pubblica | Un segreto pubblicato per errore | Controllo prima del commit e in CI |
| Luma Agent fa un'azione sbagliata | Impostazioni cambiate o dati cancellati per un malinteso | Permessi di chi parla, conferma per le azioni delicate, registro, backup |
| Frase pronunciata vicino all'hub da chi non è di casa | Comandi non voluti | La voce usa un account con permessi limitati, scelto nelle impostazioni; le azioni delicate chiedono conferma sul display |
| Costi del provider cloud | Spesa non controllata | Limite di richieste al giorno nelle impostazioni, conteggio visibile in console |
| Licenza della skill `unslop` | Arriva da un progetto AGPL-3.0, mentre Luma è Apache-2.0 | Tenerla in una cartella separata con origine e licenza indicate, oppure scriverne una propria |

## 16. Primi passi

1. Confermare D-10 (Svelte o React) e D-11 (dominio). Le altre decisioni possono aspettare la fase indicata.
2. Chiedere al professore se WLED va bene sull'ESP32 (D-13).
3. Annotare i modelli esatti di display, e-ink e telecamera. Bastano per chiudere metà di H-03 e H-08 senza accendere nulla.
4. Avviare la fase 0.

## Fonti

Consultate il 16 dicembre 2026.

- Immagini Python ufficiali: https://hub.docker.com/_/python
- Supporto delle versioni di Alpine: https://endoflife.date/alpine-linux
- Supporto del Pi 5 in Mesa 23.3: https://lists.freedesktop.org/archives/mesa-dev/2023-October/226071.html
- Waveshare SX1262 868M LoRa HAT: https://waveshare.com/wiki/SX1262_868M_LoRa_HAT
- Waveshare Environment Sensor HAT: https://waveshare.com/wiki/Environment_Sensor_HAT
- Sottobande e limiti a 868 MHz: https://www.thethingsnetwork.org/docs/lorawan/regional-limitations-of-rf-use/
- Cloudflare Tunnel, WebSocket e video: https://developers.cloudflare.com/cloudflare-one/faq/tunnel/
- Cloudflare Realtime TURN, prezzi: https://developers.cloudflare.com/realtime/pricing/
- Spotify, limiti di febbraio 2026: https://developer.spotify.com/blog/2026-02-06-update-on-developer-access-and-platform-security
- Spotify Soloist: https://developer.spotify.com/documentation/soloist
- Google OAuth, stato "Testing": https://support.google.com/cloud/answer/15549945
- WLED, modalità audio: https://kno.wled.ge/advanced/audio-reactive/
- Passaggio di Raspberry Pi OS a Wayland: https://www.raspberrypi.com/news/a-new-release-of-raspberry-pi-os/

## 17. Registro di sviluppo

### 16 dicembre 2026, fase 4

- Ho ripreso il lavoro locale su prima accensione, rete e nodi. Ho aggiunto alla console liste, promemoria, sveglie, profili, account, sessioni, chiavi API, QR di abbinamento e configurazione dei connettori dal catalogo.
- Sul Pi ho avviato via SSH uno stack temporaneo con PostgreSQL vuoto e sim-hostd. La prova in Chromium ha completato la prima accensione senza modificare lo stack principale. Ho corretto un clic perso durante il caricamento delle liste e verificato la persistenza della spunta dopo il ricaricamento. La prova ha anche avviato e fermato una sveglia.
- Ho collegato le pagine Routine, Display e Sistema. L’editor SE/ALLORA salva i parametri in JSON. La console legge gli obiettivi e gli schemi dal backend. Motore e servizi concreti restano nella fase 6.
- Il controllo della console confronta le chiamate delle pagine con le 126 operazioni di OpenAPI. Ne trova 121 e documenta le cinque riservate ai nodi, al display e all’iPhone. In Chromium ho verificato anche rinnovo della sessione, QR, salvataggio della disposizione, download del backup cifrato e preparazione del ripristino con sim-hostd. Il database principale è rimasto invariato.
- Sul Raspberry ho compilato le immagini ARM64 del backend e del web. Sono passati 73 test del backend. Ho corretto la ripresa del WebSocket quando cambiano i dati durante l’invio e quando i permessi nascondono alcuni eventi.
- Ho verificato la fase 2 sul Pi con Mosquitto reale e radio simulata. I 50 test dei nodi sono passati. Con perdita impostata al 20%, il ponte ha ricevuto 47 letture distinte, senza duplicati. La conferma della presenza ora riporta anche le letture ricevute, così il nodo recupera l’ultima lettura persa anche se il sensore si ferma. In una seconda prova dalla console ho attivato l’umidità sul nodo 2 e verificato la revisione 2 e lo storico attraverso il nodo 1.
- Sul display ho corretto lo sblocco con PIN da 4 a 8 cifre, il blocco sul server, la lettura delle sveglie e il collegamento dei sensori ai nodi. La Home rilegge la disposizione dopo una nuova fotografia dello stato. Ho aggiunto la prima scheda anche quando la Home è vuota.
- Per la fase 3 ho misurato il cursore delle luci in Chromium a 1024 × 600 con CPU rallentata sei volte. Il timer ordinario ha restituito anche 16,8 ms. Con la pagina di prova isolata, che aumenta la precisione del timer, cinque esecuzioni consecutive hanno rispettato i limiti del piano. La prova riguarda questo gesto sul Mac. H-01 resta aperto.
- Ho messo in CI due prove di prima accensione con Caddy, ognuna su un hub vuoto. `compose.avvio.yaml` pubblica solo le porte locali della console e del display. Ho eseguito le due prove via SSH sul Pi. La console ha creato anche un ospite con accesso alla striscia LED. L’ospite ha visto solo Casa e Persone. In una sessione separata il display si è collegato alla rete simulata Ospiti dopo lo sblocco con il PIN.
- Ho corretto un blocco del kiosk dopo la creazione di una routine dalla console. Il WebSocket invia solo il riepilogo. Il client ora ricava da OpenAPI il tipo restituito da ogni chiamata REST e gestisce anche un elenco di obiettivi vuoto. La console rinnova la sessione alla scadenza del WebSocket e chiede di rientrare dopo una revoca.
- In Clima una lettura assente compare come un trattino. Se si cambia intervallo, la risposta precedente non può sostituire il grafico nuovo. Ho verificato in Chromium anche il segnale LoRa del nodo associato e lo scorrimento tra le pagine della Home.

### 17 dicembre 2026, fase 6

- Il motore delle routine esegue i blocchi della sezione 8, con margine sulla soglia, pausa tra due esecuzioni e blocco dei cicli. Ogni blocco ha un modello che valida i parametri e li descrive in `GET /routines/blocks`. Console e display leggono gli stessi blocchi, quindi la console non chiede più JSON.
- Gli obiettivi compilano una routine modificabile e dicono cosa manca, per esempio un sensore di luce.
- Sono pronti i connettori meteo, notizie, calendario, raccolta, pacchi e Telegram. I test usano risposte simulate. Telegram, Google Calendar e 17TRACK vanno ancora provati con un account vero.
- Luma Agent risponde dalla console e dal pannello del display. Ho provato il percorso completo su un hub vuoto sul Pi, con PostgreSQL, Caddy e il modello finto `sim-llm`: l'agente ha creato una routine dopo la conferma. Manca la prova con un provider vero, che richiede una chiave.
- Passano 97 test del backend, quelli del frontend e le due prove di prima accensione. Lo stack principale sul Pi è aggiornato alla fase 6. Una copia del database precedente è sul Pi in `/root/luma-dev/salvataggi`.
- L'azione "registrazione" delle routine arriva con la fase 7, la musica con la fase 8.

### 17 dicembre 2026, fase 7

- Il nodo 1 trasmette la diretta, riconosce il movimento e compone clip con qualche secondo prima e dopo. Se l'hub non risponde le clip restano sul nodo (al massimo 30) e partono dopo.
- L'hub salva clip e miniature, le cancella dopo i giorni scelti e le mostra su display e console. La diretta usa WebRTC in casa e un fotogramma ogni due secondi quando il video non arriva. Se il nodo riavvia la telecamera, il collegamento riprende da solo.
- La console ha la pagina Telecamera: diretta, clip, registrazione su richiesta, giorni di conservazione e zone da ignorare disegnate sull'immagine. L'azione "registrazione" delle routine è attiva.
- Criterio di uscita provato sul Pi con un hub vuoto e il nodo simulato: abbinamento, movimento, clip vista dalla console e dal display, zona salvata e confermata dal nodo (`telecamera.spec.ts`). Passano 103 test del backend e 55 dei nodi.
- Da fare con l'hardware: `rpicam-vid` sul nodo vero (il comando è scritto ma mai eseguito), H-03, H-11, video da rete mobile. Il movimento è tarato solo sul video di prova.

### 17 dicembre 2026, fase 8

- "Hey Luma" funziona sul Pi. Con nove voci sintetiche italiane il servizio ha riconosciuto 24 frasi su 27, senza attivazioni sbagliate sulle 18 frasi di controllo. Con volume molto basso e rumore scende a 16 su 27 e la trascrizione peggiora. Sono i numeri di un campione piccolo e senza persone vere: la prova a 1–3 metri dal microfono è in H-05.
- La prova completa parte da un file audio, "Hey Luma, accendi la striscia LED", su un hub vuoto sul Pi con il modello finto dell'agente e WLED simulato. La striscia si accende e il display mostra la frase e la risposta. Il microfono della webcam si apre e registra; senza voce il servizio usa circa il 2% di un core.
- La voce è spenta finché non si attiva dalla console. Solo allora il microfono si apre e il modello si carica.
- Spotify: accesso, brano corrente, comandi, coda, dispositivi, preferiti e ricerca, da display, console, routine e agente. I test usano risposte simulate costruite sulla documentazione. Manca la prova con un account Premium e un Client ID, quindi il criterio "controlla una riproduzione reale" resta aperto.
- La musica non passa più per un dispositivo `media_player`: ha le sue rotte, `/media/*`.
- Passano 106 test del backend, 15 della voce e 136 di hostd. Mancano la riproduzione dall'hub (D-15) e l'uscita audio delle sveglie, che aspettano l'altoparlante.

### 23 dicembre 2026, app iPhone allineata all'hub

- L'app parte da iOS 26.1 e usa barre, fogli e controlli di sistema con il Liquid Glass, al posto dei caratteri, delle icone e della barra disegnati sulle schermate `app-*` di Figma. Restano i colori di LUMA e le immagini delle luci.
- Dal telefono si creano e si modificano le routine e si gestiscono nodi, connettori, persone, display e sistema. I campi si leggono dagli schemi JSON dell'hub (`Luma/Design/SchemaForm.swift`), come nella console.
- Widget e Siri hanno una sessione propria, creata dall'app con un codice di abbinamento. Se usassero quella dell'app, due rinnovi con lo stesso token farebbero chiudere la sessione all'hub. Gli ospiti non possono creare codici e quindi non hanno i widget.
- Da widget e Siri la musica si mette in pausa o si cambia brano, ma non si avvia: l'app chiede sempre su quale dispositivo ascoltare.
- Resta valido il limite delle notifiche: immediate solo con le notifiche push, non ancora scritte.

### 17 dicembre 2026, app iPhone

- L'app è in una repository separata, `Luma-IOS`, per ora solo in locale. È in SwiftUI, senza librerie esterne, da iOS 18 in su. Segue le quattro schermate `app-*` di Figma e aggiunge Luma Agent, avvisi, musica, storico del clima e impostazioni.
- Nel simulatore ho percorso tutta l'app su un hub vuoto sul Pi: collegamento con il codice, luci, diretta WebRTC, clip, routine, agente con conferma, scollegamento. L'app si ricollega da sola dopo 25 secondi senza rete. Il rinnovo del token regge più richieste insieme.
- La diretta usa il WebRTC di WebKit dentro una vista web, quindi non serve una libreria. Fuori casa resta un'immagine ogni due secondi.
- Le notifiche arrivano con l'app aperta o quando iOS la aggiorna in background. Quelle immediate richiedono le notifiche push: un account Apple Developer e un invio dall'hub, che non c'è ancora.
- Da provare su un telefono: QR con la fotocamera, dettatura, lettura a voce, notifiche in background, accesso da rete mobile. Nel simulatore la dettatura chiude l'app, perché l'audio del Mac non risponde.
- Account, nodi, connettori e creazione delle routine restano nella console. Le routine si possono chiedere anche all'agente.
- Nel backend `media` ora parte da `null`, come dice il contratto, anche prima che Spotify sia collegato.

### 17 dicembre 2026, misure e pulizia

- H-01 misurato sul display: Chromium sull'host e in un container tengono entrambi i 60 fps con la pagina di prova, senza differenze chiare. Resta la variante sull'host. I numeri sono in `host/kiosk/MISURE.md`. Le prove con il dito (H-02) sono ancora da fare.
- Una prova percorre tutte le operazioni dell'API con ogni ruolo (`backend/tests/test_roles.py`) e fallisce se una rotta nuova non controlla i permessi. Ha trovato un errore: gli ospiti potevano comandare la musica. Ora serve il permesso `media`, che hanno persone di casa e display.
- Il servizio dei nodi è diviso in abbinamento, messaggi, comandi, duplicati e configurazione. Lo script di cloudflared è passato da 120 a circa 40 righe e lascia i riavvii a Docker. L'immagine web non ha più pagine provvisorie.
- Passano 108 test del backend, le prove su hub vuoto di console, display e telecamera, e il tunnel si ricollega. gitleaks su tutta la storia segnala solo due valori di esempio, ora tra le eccezioni.
- Ho confrontato le schermate del display con quelle in `docs/design/schermate/`. L'elenco delle routine ora dice quando partono, come nel riferimento. La Home piena e la Musica in riproduzione si confrontano quando ci sono i dati veri.

### 18 dicembre 2026, widget, speed test e calendario

- Dieci widget nuovi per la Home: meteo animato, previsioni, tre orologi, orologi del mondo, alba e tramonto, fase lunare, calendario del mese, aria fuori. Le animazioni del meteo muovono solo `transform` e `opacity`.
- Connettore Speed test: ogni 30 minuti, la prima volta 5 minuti dopo l'avvio, verso i server di Cloudflare. Sul Pi la prima misura ha dato 355 Mb/s in download, 191 in upload e 54 ms di ping.
- D-14 rivista: il calendario dell'hub funziona senza account; Google e Microsoft si collegano con OAuth in lettura e scrittura, anche insieme. Sul display: schermata Calendario con mese, giornata, creazione e modifica. In console: pagina Calendario. Provati sul display vero creazione, modifica ed eliminazione di un evento locale; Google e Microsoft solo con risposte simulate.
