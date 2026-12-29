# LUMA, panoramica

Questo documento descrive LUMA com'è oggi: l'hardware, i servizi, le funzioni e dove sta il codice. Serve a chi arriva sul progetto e vuole un'idea d'insieme prima di aprire `piano.md` (requisiti, decisioni, fasi) e `STATO.md` (cosa è provato, cosa manca, come si prova).

Ultimo aggiornamento: 18 dicembre 2026.

## Cos'è

LUMA è un hub per la casa che gira su un Raspberry Pi 5 con un display touch da 7" (1024 × 600). Mostra e comanda luci, sensori, telecamere, musica, calendario e servizi esterni; si usa dal display, dalla console web, dall'app iPhone e con la voce ("Hey Luma"). Da fuori casa si raggiunge solo attraverso un tunnel Cloudflare, senza porte aperte.

## Hardware

| Parte | Ruolo | Collegamento |
|---|---|---|
| Raspberry Pi 5 (8 GB) | hub: backend, database, interfaccia, webcam | Ethernet o WiFi |
| Display touch 7" | interfaccia del kiosk in Chromium | HDMI e USB |
| Webcam con microfono | movimento, persone, gesti, luce della stanza, "Hey Luma" | USB |
| Nodo 1, Pi Zero 2 W | sensori, e-ink, telecamera, ponte LoRa | WiFi verso l'hub, LoRa verso il nodo 2 |
| Nodo 2, Pi Zero 2 W | sensori all'esterno, senza schermo | solo LoRa, verso il nodo 1 |
| ESP32 (per ora una NodeMCU ESP8266) | striscia LED con WLED; la modalità suono con il microfono richiede l'ESP32 | WiFi |

L'hub non ha LoRa: il nodo 2 parla con il nodo 1, che inoltra all'hub via MQTT. Modelli, pin e valori ancora da verificare sull'hardware sono i punti H in `piano.md`.

## Come è fatto

```
                       internet
                          │ tunnel Cloudflare (cloudflared)
 ┌────────────────────────┼─────────────────────────────────────────┐
 │ Raspberry Pi 5         │                                         │
 │                    ┌───┴───┐  /           console web            │
 │  Chromium kiosk ──▶│ Caddy │  /hub/       display, per le prove  │
 │  (luma-kiosk)      │ (web) │  /api/v1     API e WebSocket        │
 │                    └───┬───┘                                     │
 │                        ▼                                         │
 │   ┌──────────┐   ┌───────────┐   ┌──────────┐   ┌────────────┐   │
 │   │PostgreSQL│◀──│  backend  │──▶│ Mosquitto│◀──│ nodi (WiFi)│◀── LoRa ── nodo 2
 │   │   (db)   │   │ (FastAPI) │   │  (mqtt)  │   └────────────┘   │
 │   └──────────┘   └─────┬─────┘   └──────────┘                    │
 │        ┌───────────────┼───────────────┬──────────────┐          │
 │        ▼               ▼               ▼              ▼          │
 │   ┌─────────┐    ┌──────────┐    ┌──────────┐   ┌───────────┐    │
 │   │  media  │    │  vision  │    │  voice   │   │ luma-hostd│    │
 │   │ (go2rtc)│    │(MediaPipe│    │("Hey     │   │ (sull'host│    │
 │   │         │    │ webcam)  │    │  Luma")  │   │  : rete,  │    │
 │   └─────────┘    └──────────┘    └──────────┘   │  display) │    │
 │                                                 └───────────┘    │
 └──────────────────────────────────────────────────────────────────┘
```

### Servizi Docker (`compose.yaml`)

| Servizio | Cosa fa | Codice |
|---|---|---|
| `backend` | API REST e WebSocket, routine, connettori, Luma Agent | `backend/` (Python 3.14, FastAPI) |
| `db` | PostgreSQL 18 | immagine ufficiale |
| `web` | Caddy: console, display, proxy dell'API, regole per il tunnel | `web/` e `frontend/` |
| `mqtt` | Mosquitto, per nodi e WLED | `mqtt/` |
| `media` | go2rtc: diretta delle telecamere (WebRTC, MJPEG) | `media/` |
| `vision` | analisi della webcam dell'hub | `vision/` |
| `voice` | parola di attivazione e trascrizione | `voice/` |
| `cloudflared` | tunnel verso `luma.nuvola.zip` | `cloudflared/` |

In sviluppo `compose.dev.yaml` aggiunge i simulatori (nodi, LoRa, WLED, modello per l'agente, hostd), che stanno in `simulators/`. `compose.hub.yaml` collega il backend al `luma-hostd` vero.

### Fuori da Docker, sull'host

- `luma-hostd` (`host/hostd/`): servizio di sistema con un elenco chiuso di comandi su un socket Unix: WiFi con NetworkManager, luminosità e accensione del display, backup, aggiornamenti.
- `luma-kiosk.service` (`host/kiosk/`): apre Chromium a schermo intero a ogni accensione. Una pagina d'attesa locale aspetta che il server risponda.
- `install.sh` (`host/`): installa hostd, il kiosk e i pacchetti di sistema.

### Nodi (`nodes/`, `shared/`)

Il programma `luma-node` gira sui Pi Zero. Legge i sensori scelti dalla console, aggiorna l'e-ink e manda telemetria e clip. L'e-ink del nodo 1 è un Waveshare 2.13" (B) V4: il driver è in `nodes/src/luma_node/drivers/eink_2in13b.py` e si sceglie con `LUMA_EINK=waveshare-2in13b-v4`. Un aggiornamento dura circa 21 secondi, quindi quelli automatici sono distanziati di almeno 3 minuti.

Il calore del Raspberry alza la temperatura letta dall'Environment HAT. Nella pagina Nodi della console si imposta una correzione in gradi, da ricavare con un termometro vicino al nodo. Il nodo la somma alla temperatura e ricalcola l'umidità relativa di conseguenza (`modules/env_hat.py`). Lo storico già salvato non cambia.

La pagina **Stato** dell'e-ink mostra WiFi e indirizzo IP, collegamento all'hub (anche via Tailscale), radio e ultimi dati del nodo 2 ricevuti via radio. Compare all'accensione, poi si aggiorna ogni 30 minuti o quando un collegamento cade o torna. La disegna `eink_render.py`; quando ridisegnarla lo decide `modules/eink.py`; lo stato della radio viene da `modules/lora_gateway.py`.

Sui nodi il programma gira in Docker e parte da solo: `nodes/Dockerfile`, `nodes/compose.yaml` e `nodes/install.sh`, che prepara il Raspberry (bus, Docker, impostazioni in `nodes/.env`). `scripts/aggiorna-nodo.sh NOME_SSH` manda al nodo solo il codice nuovo, senza l'immagine intera. Sul nodo con la telecamera si aggiunge `nodes/compose.telecamera.yaml`, con `rpicam-vid` e `ffmpeg`.

Un nodo abbinato via WiFi può passare a LoRa dalla console: chiede all'hub la chiave radio con il suo token (`GET /nodes/{id}/radio`), prova il collegamento e, se non riceve conferma, torna al WiFi. `LUMA_WIFI_OFF=false` lascia acceso il WiFi per SSH.

Il protocollo radio comune (pacchetti cifrati AES-CCM, anti-replay, duty cycle) è in `shared/luma_proto` e funziona da Python 3.13 in su.

## Interfacce

- **Display** (`frontend/apps/kiosk`): tema chiaro o scuro, anche automatico (stanza buia per la webcam, altrimenti dopo il tramonto). Home a pagine di schede, Musica, Luci, Clima, Telecamera, Routine, Calendario, Impostazioni protette dal PIN. Si animano solo `transform` e `opacity`; i colori vengono da `docs/design/token.css`.
- **Console web** (`frontend/apps/console`): tutto quello che fa l'API, compresa la configurazione (nodi, connettori, utenti, rete, backup). Ogni pagina ha lo stesso schema: elenco a sinistra e dettaglio a destra, con gli elementi comuni di `src/stile.css` descritti in `docs/design/README.md`. Il pulsante in alto a destra apre il display in una scheda, per provarlo da remoto.
- **App iPhone**: repository separata `Luma-IOS`, in SwiftUI, da iOS 26.1. Usa la stessa API e copre le funzioni della console con schermate native: Casa, Telecamere, Routine, Luma e Altro. I moduli di routine, connettori e nodi si costruiscono dagli schemi dell'hub. Restano fuori solo la disposizione del display e la prima accensione. Ha 14 widget con pulsanti e grafici, tre controlli per il Centro di Controllo e le azioni per Siri e Comandi rapidi; widget e Siri usano una sessione dell'hub separata da quella dell'app.
- **API**: `/api/v1`, contratto in `contracts/openapi.json`, regole comuni in `contracts/api.md`. Un test della console controlla che ogni operazione sia raggiungibile da una pagina.

### Ruoli

| Ruolo | Può |
|---|---|
| `admin` | tutto |
| `member` | dispositivi, routine, liste, sveglie, calendario, musica, agente |
| `guest` | solo i dispositivi scelti dall'amministratore |
| `display` | uso quotidiano del display, routine comprese; il PIN sblocca per poco i permessi di amministratore |

## Funzioni

### Casa

- Dispositivi con capacità (`switch`, `brightness`, `color`, `temperature`...), stanze.
- Storico delle misure. In console i grafici sono nella pagina Casa, uno per misura, da 6 ore a un anno (`componenti/Sensori.svelte`, `Andamento.svelte`). Sul display sono in Clima: toccando una misura, il suo grafico passa nella scheda grande. Le letture stanno in una tabella PostgreSQL divisa per settimane (`history/partitions.py`). Si conservano 6 mesi, durata che si cambia nella pagina Casa; poi restano le medie.
- Striscia LED WLED: accensione, colore, effetti, modalità suono.
- Nodi: abbinamento con QR, sensori attivabili dalla console, segnale LoRa.

### Telecamere

- Nodo 1: movimento e clip caricate sull'hub.
- Con più telecamere si vedono tutte insieme e un tocco ne apre una (`componenti/Mosaico.svelte`, in console e sul display). Sul display, con due telecamere, sotto ci sono gli ultimi movimenti.
- Webcam dell'hub, con il servizio `vision`: movimento, clip di almeno 30 secondi, persone, volti, mani e gesti. Una persona, una mano o un gesto possono far partire una routine (trigger `camera_detection`, `camera/hub.py` e `routines/engine.py`), che può mandare su Telegram il messaggio, la foto o il video dell'evento (`routines/actions.py`). Vede qualcuno e accende lo schermo; stima la luce della stanza e, con il tema automatico, rende scuro il display quando la stanza è buia. Lo schermo di sviluppo non permette di regolare la luminosità via software: si usano i suoi tasti. "Mostra debug" disegna i riquadri di quello che riconosce.
- Audio nelle clip della webcam dell'hub: spento finché non si accende dalla pagina Telecamera, in console o sul display. Il microfono lo apre il servizio `voice`, che lo divide tra "Hey Luma" e `vision` (`GET /audio`). Con l'opzione accesa il microfono resta aperto, ma l'audio sta in memoria per meno di due minuti e si salva solo quello delle clip. La diretta è senza audio.
- Diretta: WebRTC o MJPEG in casa, un fotogramma ogni due secondi da fuori. Il video sostituisce i fotogrammi solo quando avanza davvero (`packages/ui/src/componenti/Diretta.svelte`).

### Routine

"SE trigger ALLORA azioni", con condizioni. In console le routine sono elencate a sinistra e l'editor è a destra: ogni blocco si aggiunge da un catalogo con icone e le scelte brevi, come il gesto da aspettare, sono pulsanti (`pagine/Routine.svelte`, `componenti/ModuloSchema.svelte`). Trigger: sensore, movimento, orario, alba e tramonto, evento del calendario, gesto, persona o mano davanti alla webcam, messaggio Telegram, dispositivo non raggiungibile. Si possono anche creare da un obiettivo ("voglio sapere se piove prima di uscire"): LUMA propone cosa collegare.

Un trigger su un sensore può chiedere che il valore duri alcuni minuti, oppure una variazione in un certo tempo. Ci sono anche il ritorno in linea di un dispositivo e le condizioni su collegamento, luce del giorno e meteo. Le condizioni possono valere tutte o ne può bastare una; se arriva un altro evento la routine lo ignora o ricomincia. Nei testi si possono usare `{valore}`, `{dispositivo}`, `{meteo}`, `{impegni}` o una misura come `{n2.temperature}`.

Sul display le routine si creano, si modificano, si spengono e si eliminano senza PIN (`schermate/Routine.svelte`).

### Calendario

Il calendario dell'hub funziona senza nessun account: gli eventi si creano, si modificano e si eliminano dal display, dalla console o con l'API, e restano nel database.

Si possono collegare Google Calendar e il calendario Microsoft (Outlook, Microsoft 365), anche tutti e due insieme, più indirizzi iCal in sola lettura. Gli eventi di tutti i calendari si vedono insieme, ciascuno con il suo colore. Un evento nuovo va nel calendario scelto; modificare o eliminare un evento di Google o Microsoft lo cambia anche lì. I calendari collegati si rileggono ogni 10 minuti.

Codice: `backend/src/luma/calendar/` (servizio che unisce gli eventi), `connectors/types/cloud_calendar.py` (Google e Microsoft con OAuth), `api/routes/calendar.py`, `frontend/apps/kiosk/src/schermate/Calendario.svelte`, `frontend/apps/console/src/pagine/Calendario.svelte`.

### Servizi collegati (connettori)

Ogni connettore si configura dalla console e pubblica i suoi dati nello stato condiviso.

| Connettore | Cosa porta |
|---|---|
| Meteo | condizioni, previsioni, UV, pollini, alba e tramonto (Open-Meteo) |
| Notizie | titoli da feed RSS |
| Calendario iCal | eventi da indirizzi iCal, in sola lettura |
| Google Calendar, Calendario Microsoft | eventi in lettura e scrittura |
| Raccolta differenziata | i giorni di raccolta del comune |
| Pacchi | stato delle spedizioni (17TRACK facoltativo) |
| Telegram | uno o più bot per avvisi e foto in chat private, gruppi e canali, trigger delle routine (`connectors/types/telegram.py`) |
| Spotify | musica sui dispositivi Spotify. A ogni play display e console chiedono dove ascoltare e con che volume partire, 30% se non si cambia (`componenti/SceltaUscita.svelte`) |
| Speed test | velocità di internet ogni 30 minuti, la prima volta 5 minuti dopo l'accensione |

Lo speed test usa i server di Cloudflare: ogni misura scarica fino a 25 MB e ne carica fino a 10, circa 1,7 GB al giorno.

### Widget della Home

Le schede della Home si aggiungono e si spostano dal display. Oltre a dispositivi e servizi ci sono: meteo animato, previsioni, orologio analogico, digitale e a parole, orologi del mondo, alba e tramonto, fase lunare, calendario del mese, aria fuori (UV, umidità, vento), velocità di internet.

### Personali

Liste (cose da fare e spesa), sveglie, promemoria, notifiche.

### Luma Agent

Assistente collegato a un modello cloud scelto dall'utente. Usa l'API come strumenti, quindi può fare quello che fa l'utente; le azioni che cambiano qualcosa chiedono conferma. Si usa a testo dal display, dalla console e dall'iPhone, e a voce sul display dopo "Hey Luma" (l'hub risponde a testo).

## Dove sono le cose

| Cartella | Contenuto |
|---|---|
| `backend/` | API, servizi, connettori, test (`sh backend/scripts/test-docker.sh`) |
| `frontend/` | console, display e pacchetti condivisi (`ui`, `api-client`) |
| `contracts/` | OpenAPI generato dal backend e convenzioni dell'API |
| `nodes/`, `shared/` | programma dei nodi e protocollo LoRa |
| `host/` | hostd, kiosk, installazione |
| `vision/`, `voice/`, `media/` | servizi della webcam, della voce e della diretta |
| `simulators/` | simulatori per lavorare senza hardware |
| `web/`, `mqtt/`, `cloudflared/` | configurazione di Caddy, Mosquitto, tunnel |
| `docs/design/` | schermate di riferimento, token dei colori, icone |
| `scripts/` | segreti di sviluppo e utilità |

## Come si lavora

- Prima di cominciare: `AGENTS.md`, poi `STATO.md` e `piano.md`. Per l'interfaccia, `docs/design/README.md`.
- Test e build Docker si fanno sul Pi di sviluppo; il frontend si compila e si prova anche sul Mac. I comandi esatti sono in `STATO.md`.
- La repository è pubblica: niente segreti, indirizzi privati o dati personali nei commit.
- Ogni funzione nuova si aggiunge a questo documento, oltre che a `STATO.md` e, se cambia l'API, a `contracts/api.md`.
