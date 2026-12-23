# Convenzioni dell'API

Il contratto vero è `openapi.json`, generato dal backend (`python -m luma.api.export_openapi`). Questo file fissa solo le regole comuni, perché frontend e backend si sviluppano in parallelo.

- Base `/api/v1`. JSON, nomi dei campi in `snake_case`, tempi in ISO 8601 UTC nelle risposte REST.
- Errori: stato HTTP più `{"error":{"code":"node_not_found","message":"Nodo non trovato","details":{}}}`. I codici sono stabili, il testo è in italiano.
- Comandi: `POST` con intestazione `Idempotency-Key`. Risposta `202` con `{"command_id","status":"sent"|"confirmed"|"expired"|"failed"}`. L'esito finale arriva anche dal WebSocket.
- Elenchi: `?limit=&cursor=`, risposta `{"items":[],"next_cursor":null}`.
- Accesso: `POST /auth/login` restituisce `access_token` (15 minuti) e `refresh_token`. Il browser riceve invece i cookie `luma_access` e `luma_refresh` (`HttpOnly`, `SameSite=Strict`) più `luma_csrf`, da rimandare in `X-CSRF-Token` nelle richieste che modificano. iPhone e script usano `Authorization: Bearer`.
- Il kiosk entra senza password solo dall'ascoltatore locale di Caddy, che aggiunge `X-Luma-Listener: kiosk` dopo aver rimosso quello eventualmente presente nella richiesta. Ha il ruolo `display`.
- Ruoli: `admin`, `member`, `guest`, `display`.

## WebSocket `/api/v1/ws`

Autenticazione con cookie oppure `?token=`. Messaggi del server:

- `{"type":"snapshot","seq":120,"state":{...}}` alla connessione;
- `{"type":"patch","seq":121,"path":"devices/led/state/on","value":true}` per ogni modifica;
- `{"type":"event","seq":122,"event":{"kind":"command_result",...}}`.

Il client può mandare `{"type":"resume","seq":118}`: se il server ha ancora quelle modifiche le rimanda, altrimenti manda una nuova fotografia.

I numeri di sequenza crescono ma possono avere salti perché il server filtra gli eventi per ruolo e raggruppa le modifiche. Il client scarta le modifiche già applicate. Una nuova fotografia sostituisce lo stato locale e stabilisce la sequenza di partenza.

Lo stato di ciascuna routine comprende solo `id`, `name`, `enabled` e `updated_at`. La definizione completa si legge da `GET /routines/{routine_id}`.

Le sveglie sono in `alarms.items`, indicizzate per identificativo. La sveglia in corso è in `alarms.ringing`, altrimenti il valore è nullo. Per un dispositivo associato a un nodo si legge `source.node_id`. Il display consulta `system.setup`, `system.network`, `system.display` e `system.display_pin_set`. Dopo `layout_changed` rilegge la disposizione indicata da `layout_id`. Dopo `display_locked` chiude le impostazioni protette.

Chiavi principali dello stato: `devices`, `rooms`, `nodes`, `connectors`, `routines`, `system`, `media`, `alarms`, `calendar`.

## Dispositivi e capacità

```json
{
  "id": "led",
  "name": "Striscia LED",
  "room_id": "soggiorno",
  "kind": "light",
  "source": {"type": "wled"},
  "online": true,
  "capabilities": ["switch", "brightness", "color", "effect"],
  "state": {"on": true, "brightness": 70, "color": [255, 122, 0], "effect": "onda"},
  "updated_at": "2026-12-16T18:00:00Z"
}
```

Comando: `POST /devices/{id}/commands` con `{"capability":"brightness","value":70}`.

## Telecamera

Un nodo con il modulo `camera` attivo è un dispositivo con le capacità `camera` e `motion`. Nello stato: `motion`, `last_motion_at`, `last_clip_at`, `record_motion`. La capacità `camera` accetta il comando `{"record_motion": bool}`, che cambia la configurazione del nodo.

- **Webcam dell'hub**: se `LUMA_HUB_CAMERA` è impostata, c'è il dispositivo `hub` con le capacità `camera` e `motion`, come un nodo. In più, nello stato: `gesture` (il gesto appena visto, torna `null` dopo 2 secondi), `last_gesture_at`, `detected` (`persona`, `mano` o il nome di un gesto, torna `null` dopo 2 secondi; fa partire il trigger `camera_detection`), `last_detected_at`, `last_presence_at`, `vision_error`, `record_audio` (le clip hanno anche l'audio; `false` se non si cambia) e `audio_error`. La capacità `camera` accetta anche `{"record_audio": bool}`, un'opzione per comando. Solo per questa webcam:
  - `GET /camera/hub/stream.mjpeg`: diretta MJPEG per `<img>`, senza ricodifica. Il tunnel risponde 403 `video_local_only`.
  - `POST /camera/hub/debug` con `{"seconds": 5–120}`: per quel tempo arrivano sul WebSocket gli eventi `camera_detections` con `device_id` e `items` (ogni elemento: `kind` tra person, object, face, hand; `label`; `score`; `box` [x, y, larghezza, altezza] in frazioni dell'immagine; per le mani `points`). Va rinnovato finché il debug resta aperto.
  - Quando vede qualcuno e `display.wake_on_presence` è vero, manda l'evento `display_wake` e chiede a hostd di accendere lo schermo.
  - `ambient_light` (0–100) stima la luce della stanza ogni 10 secondi. `room_dark` diventa vero quando la luce smorzata scende sotto 25 e falso quando supera 40. Con `display.theme` uguale ad `auto` il display usa il tema scuro finché `room_dark` è vero; senza webcam conta il tramonto.
  - `GET /system/display/brightness` risponde `unsupported` se lo schermo non regola la luminosità: in quel caso il display non mostra il cursore.
- **Diretta in casa**: `POST /camera/{id}/webrtc` riceve l'offerta SDP completa di candidati e restituisce la risposta. Un solo scambio, senza trickle ICE. Il video passa dalla porta 8555 dell'hub.
- **Fuori casa**: `GET /camera/{id}/frame` ogni due secondi. Dal tunnel il video non passa.
- **Clip**: `GET /camera/{id}/clips`, dalla più recente. `video_url` accetta le richieste parziali (`Range`). Si conservano per `clips_keep_days` giorni (`/settings`) e comunque entro lo spazio di `LUMA_CLIPS_MAX_MB`.
- **Registrazione**: `POST /camera/{id}/record`, da 5 a 60 secondi.

Il nodo usa `Authorization: Bearer <api_token>`, il token ricevuto all'abbinamento:

- `POST /nodes/{id}/video`: corpo MPEG-TS senza fine, aperto finché la telecamera è accesa;
- `GET /nodes/{id}/radio`: indirizzo e chiave LoRa, per un nodo abbinato via WiFi che passa alla radio;
- `POST /nodes/{id}/clips`: modulo `multipart` con `id`, `started_at`, `duration_s`, `video`, `thumbnail`. La stessa clip si può rimandare: resta una sola.

## Routine

`GET /routines/blocks` elenca trigger, condizioni e azioni con lo schema JSON dei parametri. Ogni blocco è `{"type","params"}`. Un errore nei parametri restituisce `routine_invalid` con `details.errors`, un elenco di `{"path","message"}`.

`POST /routines/goals/{goal_id}/draft` compila una routine da un obiettivo senza salvarla. Se manca qualcosa, `missing` dice cosa e `definition` è nullo.

## Connettori, notifiche e promemoria

I connettori che esistono in un solo esemplare hanno per `id` il loro tipo; per quelli che ne ammettono più di uno, come Telegram, vale per il primo: il meteo sta in `connectors.weather.data`. Lo stesso contenuto si legge da `GET /connectors/{id}/data`. Le azioni si chiamano con `POST /connectors/{id}/actions/{action}`.

Ogni notifica arriva dal WebSocket come evento `notification` con `title`, `text` e `level`. `notifications_read` dice che sono state lette o cancellate. I promemoria da fare con una scadenza sono in `alarms.reminders`.

Lo speed test (`connectors.speedtest.data`) ha `download_mbps`, `upload_mbps`, `ping_ms`, `measured_at`, `running` e `history`, le ultime 48 misure con gli stessi campi. Misura ogni 30 minuti; la prima volta 5 minuti dopo l'avvio del backend.

## Telegram

Si possono collegare più bot. Il primo ha `id` `telegram`, gli altri un id generato; `GET /connectors` li elenca. `connectors.<id>.data` ha `bot` (il nome utente del bot), `pair_code` e `chats`, ognuna con `id` e `name`.

- Una chat si collega scrivendo `pair_code` al bot: in privato da solo, in un gruppo come `/abbina <codice>`, in un canale come post (il bot deve essere amministratore). Oppure con l'azione `add_chat` e `{"chat": "-100…"}` o `{"chat": "@nomecanale"}`: il bot controlla con `getChat` di vedere la chat. Se non la vede, risponde `connector_action_failed`.
- `send_message` e `send_photo` hanno `text` e `chat_id` facoltativo: senza, il messaggio va a tutte le chat del bot. `send_video` ha in più `clip_id` e manda una clip salvata. `forget_chat` scollega una chat.
- Nelle routine l'azione `telegram` ha `connector_id` e `chat_id` facoltativi: vuoti, il messaggio va a tutti i bot attivi e a tutte le loro chat. Con `video: true` allega la clip dell'evento: se la telecamera (`camera_id`, predefinita `hub`) sta registrando il movimento si aspetta quella clip, altrimenti se ne registra una di `video_seconds` secondi; il messaggio parte quando la clip è salvata, al massimo dopo 3 minuti. Il trigger `telegram_message` accetta `connector_id` per ascoltare un solo bot.

## Calendario

Il calendario dell'hub (`local`) esiste sempre. Google Calendar (`google_calendar`) e il calendario Microsoft (`microsoft_calendar`) sono connettori che si possono collegare anche insieme; il connettore `calendar` legge indirizzi iCal in sola lettura.

- `GET /calendar/events` restituisce `calendars` (ognuno con `id`, `type`, `name`, `writable`, `connected`) e `items`, gli eventi di tutti i calendari da 35 giorni fa a 120 giorni da oggi. `start` ed `end` filtrano il periodo.
- Un evento ha `id`, `calendar`, `title`, `start`, `end`, `all_day`, `location`, `notes`, `editable`. `end` è esclusa: un evento di tutto il giorno va dalla mezzanotte locale alla mezzanotte del giorno dopo.
- `POST /calendar/events` crea un evento; `calendar` dice dove (predefinito `local`). `PATCH` e `DELETE /calendar/{calendar_id}/events/{event_id}` lo modificano e lo eliminano. Un calendario in sola lettura risponde `calendar_read_only`; una fine non successiva all'inizio, `calendar_range_invalid`.
- Nello stato: `calendar.calendars` e `calendar.events`, con lo stesso contenuto. Il trigger delle routine `calendar_event` guarda questi eventi.

Google e Microsoft si collegano come Spotify: `connectors.<id>.data.login_url` apre l'accesso e l'indirizzo di ritorno va all'azione `connect`. Il parametro `state` comincia con l'id del connettore e un punto, così la console sa a chi passarlo. Dopo l'accesso `data` ha `connected: true` ed `events`. Le azioni `create_event`, `update_event` e `delete_event` le usa il servizio del calendario: dall'esterno si passa da `/calendar`.

## Musica

Il brano in riproduzione è nello stato, sotto `media`; `null` vuol dire che non suona niente. I comandi vanno a `POST /media/command`, con `action` e il suo valore. `play` accetta `output_id` (da `/media/outputs`) e `volume`: la musica si ferma, passa su quel dispositivo, il volume si regola e poi riparte. Senza `output_id` si usa il dispositivo attivo. `GET /media/queue`, `/media/outputs` e `/media/search` leggono coda, dispositivi e catalogo. La posizione nel brano si calcola da `position_ms` e `position_at`.

Spotify si collega dalla console: `connectors.spotify.data.login_url` apre l'accesso, e l'indirizzo a cui si torna va passato all'azione `connect` del connettore.

## Luma Agent

`system.agent.enabled` dice se l'agente si può usare. Una conversazione si crea con `POST /agent/conversations`, poi si scrive a `POST /agent/conversations/{id}/messages`. La risposta è `text/event-stream`, una riga `data: {...}` per evento:

| `type` | Campi | Significato |
|---|---|---|
| `text` | `text` | pezzo della risposta, da aggiungere al precedente |
| `tool` | `summary`, `status` | chiamata all'API: `running`, poi `done` o `failed` |
| `confirm` | `id`, `summary`, `operation`, `method`, `path`, `body` | azione in attesa di conferma |
| `error` | `code`, `message` | la risposta si è interrotta |
| `done` | | fine |

A `confirm` si risponde con `POST /agent/conversations/{id}/confirm` e `{"confirmation_id","approve"}`; la risposta è un'altra sequenza di eventi. Un nuovo messaggio annulla l'azione in attesa. Se il client si scollega, l'agente finisce comunque il lavoro e il risultato si legge dalla conversazione. Chi mostra una conferma deve far vedere `operation` e `path`, perché `summary` è scritto dal modello.

`system.voice` dice se l'hub ascolta "Hey Luma": `status` vale `off`, `starting`, `ok` o `error`. Solo il display riceve gli eventi `voice`, con `phase` uguale a `listening` (ha sentito "Hey Luma"), `phrase` (con il testo in `text`) oppure `idle` (nessuno ha parlato). Il display manda poi la frase all'agente come se fosse stata scritta. Se nella configurazione c'è `display_user_id`, l'agente sul display agisce con quell'account.

## Storico

`GET /history` restituisce le letture di un dispositivo per una misura. Le letture grezze restano per `history_keep_days` giorni (`/settings`, da 7 a 3650, 180 se non si cambia), le medie di 15 minuti almeno un anno, quelle giornaliere senza scadenza. Le letture più vecchie dell'abbinamento di un nodo non compaiono: gli id si riusano.
