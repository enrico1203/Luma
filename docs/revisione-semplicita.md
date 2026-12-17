# Revisione della semplicità del codice

Revisione del 16 dicembre 2026, fatta sul commit `64405ec`. Nel frattempo era in corso il passaggio a PostgreSQL (D-04), quindi i numeri di riga di `backend/src/luma/nodes/service.py`, `storage/db.py` e `history/service.py` possono essere cambiati: per questo gli interventi citano anche i nomi delle funzioni.

Ho letto tutto il codice scritto a mano. Sono rimasti fuori `node_modules`, `dist`, i file generati e `docs/design`.

## Sintesi

Nel complesso il codice è ordinato: i nomi sono chiari, i commenti in italiano spiegano il perché e non il cosa, e non ci sono metaprogrammazione o trucchi gratuiti. La complessità viene soprattutto da tre cose:

1. la stessa informazione scritta in più posti (configurazione dei nodi, topic, comandi, permessi MQTT, servizi);
2. impalcature pensate per fasi future o per casi che oggi non esistono (connettori, motore delle routine, nodi sconosciuti, file di bootstrap di dynsec);
3. un frontend che parla con un'API diversa da quella del backend e la copre con un backend finto molto grande.

Giudizio per parte:

| Parte | Leggibilità | Note |
|---|---|---|
| `shared/luma_proto` | buona | Codec compatto, pacchetto e anti-replay sono complessi, ma la complessità serve: lo richiede LoRa (sezione 11 del piano). Il difetto è un validatore JSON Schema scritto a mano e i valori predefiniti ripetuti |
| `nodes/` | discreta | `runtime.py`, `uplink/lora.py` e `modules/lora_gateway.py` sono lunghi (460-590 righe) ma seguono il protocollo. Un client MQTT finto per i test sta dentro il codice di produzione |
| `backend/` | discreta | Struttura a servizi chiara e rotte leggibili. `nodes/service.py` (~1000 righe, 10 dipendenze) è il file più difficile del progetto. Il backend installa `luma_proto` ma non lo usa, e riscrive per conto suo modelli, topic e comandi |
| `host/` | buona | `hostd` ha un protocollo chiuso e semplice e `sim_hostd` lo riusa bene. Poche duplicazioni |
| `simulators/` | buona | Piccoli e diretti. Manca il `Dockerfile` di `sim_node` |
| `frontend/packages` | buona | `motion` (molle, gesti) è complesso, ma lo giustifica la sezione 7 del piano |
| `frontend/apps/kiosk` | discreta | Schermate lunghe (Home 625 righe, Routine 676), ma il codice è lineare. Il problema vero è il contratto con l'API (intervento 1) |
| Infrastruttura (`compose`, `web`, `mqtt`, `cloudflared`, `scripts`, CI) | discreta | Caddy è ben commentato e gli ascoltatori separati servono alla sicurezza. Ci sono però script di avvio troppo elaborati, variabili d'ambiente mai impostate e un `ci.yml` con un job duplicato |

## Stato al 17 dicembre

- Fatti: 1, 5, 6, 7, 8, 9, 10, 11, 13.
- Fatto in parte: 14. Connettori, motore e obiettivi ora sono usati davvero.
- Non si fa il 4: `jsonschema` darebbe gli errori in inglese, e quelli di `jsonschema_lite.py` si leggono nella console.
- Aperti: 2, 3, 12, 15, 16. Nessuno blocca il lavoro.

## Complessità giustificata (da non toccare)

- `shared/luma_proto/compact.py`, `packet.py`, `replay.py`, `counter.py`, `dutycycle.py`: formato radio a byte, AES-CCM, anti-replay e limite dell'1%. Sono requisiti della sezione 11.
- `nodes/src/luma_node/uplink/lora.py` e `modules/lora_gateway.py`: conferme, ritrasmissioni e finestre di ricezione servono a superare il criterio della fase 2 (20% di perdita, nessun duplicato).
- `frontend/packages/motion` e la gestione diretta di `transform` in `Home.svelte`: è la regola di fluidità della sezione 7.
- `web/Caddyfile`, con ascoltatori separati per kiosk, casa e tunnel e l'intestazione `X-Luma-Listener` tolta e rimessa: è il modello di sicurezza del kiosk e del tunnel.
- `compose.yaml`, con reti `core`, `lan`, `egress` ed `edge`, `read_only` e `cap_drop`: richiesto dal piano, sezione 3.
- Le interfacce dei driver (`nodes/.../drivers/radio.py`, `factory.py`): il piano chiede che il codice non sappia se usa un simulatore.

## Interventi, dal più conveniente

Effort: piccolo = meno di un'ora, medio = mezza giornata, grande = più di una giornata.

### 1. Allineare il client del frontend all'API vera (grande, guadagno molto alto)

`frontend/packages/api-client/src/endpoints.ts` e `schema.ts` sono scritti a mano e in buona parte non coincidono con `contracts/openapi.json`. Alcuni esempi:

| Frontend | Backend |
|---|---|
| `/state` | non esiste: la fotografia arriva dal WebSocket |
| `/auth/pin` | `/auth/kiosk/unlock` |
| `/nodes/pending`, `/nodes/pending/{id}/confirm` | `/nodes/enrollments`, `/nodes/enrollments/{id}/approve` |
| `/system/setup/*` | `/setup/*` |
| `/system/wifi/networks` | `/system/network/wifi` |
| `/alarms/{id}/snooze` | `/alarms/ringing/snooze` |
| `/routines/test` | `/routines/{id}/test` |
| `/media/*` | fatto nella fase 8 |

Il kiosk funziona solo in demo perché `src/demo/index.ts` (566 righe) e `demo/dati.ts` (444) implementano l'API immaginata dal frontend. Il commento in cima a `schema.ts` dice "quando esisterà contracts/openapi.json": il file ora esiste. Lo script `genera-tipi` citato in `package.json` non esiste.

Cosa fare: generare i tipi da `openapi.json` con `openapi-typescript` e scrivere `endpoints.ts` sui percorsi veri. Il backend finto deve rispondere sugli stessi percorsi, solo per le rotte che il kiosk usa. Le rotte delle fasi 7 e 8 vanno segnate come "solo demo" in un elenco a parte. Finché le due API restano diverse, ogni schermata va scritta e provata due volte.

### 2. Una sola definizione della configurazione dei nodi (medio, guadagno alto)

Oggi la forma della configurazione sta in cinque posti, e chi aggiunge un campo deve toccarli tutti:

- `contracts/schemas/node-config.schema.json`;
- la sua copia `shared/luma_proto/schemas/node-config.schema.json`, tenuta allineata da un test;
- `shared/luma_proto/config.py`: dataclass con i valori predefiniti scritti due volte, nel campo e in `from_dict` (per esempio `channel=18` alle righe 35 e 44);
- `backend/src/luma/nodes/config.py`: modelli Pydantic con gli stessi limiti e predefiniti;
- `shared/luma_proto/compact.py`: tabella `KEYS`. Questa va tenuta, perché fa parte del formato radio.

Cosa fare: il backend usa `luma_proto.config` e `luma_proto.schema` per validare. In alternativa, i modelli Pydantic restano l'unica fonte e lo schema JSON si genera da quelli. In `config.py` di `shared`, `from_dict` legge i predefiniti dai campi della dataclass (`dataclasses.fields`) invece di ripeterli.

### 3. Il backend usa `luma_proto` oppure smette di installarlo (piccolo, guadagno alto)

`backend/pyproject.toml` dichiara `luma-proto` tra le dipendenze e il `Dockerfile` lo installa, ma nessun file di `backend/src` lo importa. Il commento nella stessa `pyproject.toml` dice "il backend non decodifica LoRa e non lo importa". Intanto il backend riscrive:

- i topic: stringhe `f"luma/nodes/{id}/..."` in `nodes/service.py`, mentre esiste `luma_proto/topics.py`;
- l'elenco dei comandi: `COMMANDS` in `nodes/service.py`, mentre esiste `topics.COMMAND_NAMES`;
- la configurazione (intervento 2).

Cosa fare: importare `luma_proto.topics` nel backend e tenere in `shared` anche i limiti degli argomenti dei comandi. Basta decidere una volta sola e scriverlo nel piano.

### 4. Due validatori JSON Schema scritti a mano: sostituirli con `jsonschema` (piccolo, guadagno alto)

- `shared/luma_proto/schema.py`, righe 41-150;
- `backend/src/luma/core/jsonschema_lite.py`, tutto il file (91 righe).

I due file fanno quasi la stessa cosa in modi un po' diversi. Per esempio, solo il secondo gestisce `pattern` e solo il primo `uniqueItems` e `anyOf`. Il backend ha già `jsonschema` tra le dipendenze di test.

Cosa fare: nel backend usare `jsonschema.Draft202012Validator` (una dipendenza in più nell'immagine, che è piccola) e cancellare `jsonschema_lite.py`. Basta tenere `apply_defaults`, che sono quattro righe, in `connectors/service.py`. Sui nodi `jsonschema` esiste anche come pacchetto apt (`python3-jsonschema`): se lo si accetta, si cancella anche il validatore di `shared`. Altrimenti lo si tiene e il backend lo importa da lì: un solo validatore in ogni caso.

### 5. Togliere il bootstrap di dynsec dal backend (piccolo, guadagno medio)

`backend/src/luma/nodes/dynsec.py`, righe 165-210 (`_hash_password`, `bootstrap_config`, `write_bootstrap`, più `backend_acls` e `wled_acls`), e il comando `dynsec-init` in `backend/src/luma/__main__.py`. Nessuno li usa, nemmeno i test. Il file iniziale lo crea già `mqtt/luma-entrypoint.sh`, con un'impostazione predefinita diversa (`publishClientReceive` è `deny` nello script e `True` nel Python). Due fonti in disaccordo su un punto di sicurezza.

Cosa fare: cancellare il codice morto. I permessi dei ruoli `node-<id>` e `gateway-<id>` restano scritti due volte, in `dynsec.py` (`node_acls`, `gateway_acls`) e in `luma-entrypoint.sh` (`ensure_node_role`, `ensure_gateway_role`). Lo script li usa solo per il client `n1` di `mqtt/seed.dev.txt`, ma in `compose.dev.yaml` i nodi simulati chiedono l'abbinamento e non usano `n1`. Si può togliere `n1` dal seed insieme alle due funzioni dello script: in sviluppo resta solo `wled`.

### 6. Semplificare `cloudflared/entrypoint.sh` (piccolo, guadagno medio)

120 righe per avviare un binario: sorveglianza del token con `sha256sum`, attese crescenti, file di stato letto da `healthcheck.sh`, messaggi non ripetuti, quattro variabili d'ambiente mai impostate da nessuno (`LUMA_TUNNEL_POLL_S`, `LUMA_TUNNEL_STATE_FILE`, `LUMA_CLOUDFLARED_METRICS`, `LUMA_CLOUDFLARED_LOGLEVEL`).

Cosa fare: aspettare il token, avviare `cloudflared` in background e controllare ogni 5 secondi se il token è cambiato. Se è cambiato o se `cloudflared` esce, lo script termina e il riavvio lo fa Docker (`restart: unless-stopped`, che ha già le sue attese crescenti). Bastano circa 30 righe. La parte da root (`chown` e `chmod 2770` della cartella) resta.

### 7. Correggere `ci.yml`: job duplicato e condizioni di impalcatura (piccolo, guadagno medio)

- Il job `nodi` è definito due volte (righe 63 e 112). In YAML la seconda chiave sostituisce la prima, o il file viene rifiutato. In ogni caso uno dei due non è mai girato.
- I simulatori girano con Python 3.13 nel secondo `nodi`, mentre D-01 dice 3.14. Fa eccezione `sim_node`, che usa il 3.13 dei nodi.
- Le condizioni `if: hashFiles('backend/pyproject.toml') != ''` e simili risalgono a quando le cartelle non esistevano ancora: ora sono sempre vere.
- `test:perf` non esiste in nessun `package.json`, quindi le prove di fluidità passano senza fare niente.
- `NODE_VERSION: "22"` qui, in `.env.example` e in `web/Dockerfile`; sul Mac si usa Node 26.

Cosa fare: un solo job per il 3.13 (`shared`, `nodes`, `sim_lora`), uno per il 3.14 (backend, `host`, gli altri simulatori), niente `hashFiles` e una sola versione di Node. Se le prove di fluidità non ci sono ancora, meglio un passo che fallisce di uno che passa senza provare niente.

### 8. Togliere la modalità "nodi sconosciuti" dal backend (piccolo, guadagno medio)

`accept_unknown_nodes` in `backend/src/luma/config.py` e i rami relativi in `nodes/service.py`: `_known`, `_register_unknown`, i due blocchi in `_apply_values` e il ciclo "capacità viste nella telemetria" in `_sync_device`. Servivano ai simulatori prima dell'abbinamento. `compose.dev.yaml` non imposta `LUMA_ACCEPT_UNKNOWN_NODES`, e i simulatori ormai si abbinano come i nodi veri.

Cosa fare: cancellare l'opzione e i rami. `_apply_values` passa da circa 30 righe a 10, e la telemetria di un nodo non abbinato si scarta sempre.

### 9. Dividere `backend/src/luma/nodes/service.py` (medio, guadagno alto)

Circa 1000 righe con dieci dipendenze nel costruttore. Dentro ci sono abbinamento, revisioni della configurazione, ponti e peer, comandi, gestori MQTT e deduplica. Cose da sistemare:

- Lo schema `try: data = msg.json() except ValueError: return; if not isinstance(data, dict): return` si ripete in cinque gestori (`_on_state`, `_on_telemetry`, `_on_event`, `_on_applied`, `_on_cmd_result`, `_on_gateway_stats`). Un metodo `Incoming.json_dict()` che restituisce `None` lo riduce a una riga.
- `validate_command` riconosce il tipo di regola guardando dentro una tupla: tupla di stringhe vuol dire elenco ammesso, tupla di due numeri vuol dire intervallo. Due dizionari separati (`ALLOWED` e `RANGES`), o un piccolo modello Pydantic per comando, si leggono meglio.
- In `set_config`, la condizione `is_gateway(old) and not body.modules.lora_gateway or (is_gateway(old) and body.modules.lora_gateway and not body.modules.lora_gateway.enabled)` equivale a `is_gateway(old) and not is_gateway(nuova_config)`.
- Codice morto: `code_fingerprint`, il parametro `ts` di `_mark_seen`, il parametro `index` di `_node_from_topic`, `_now_ts` (è solo `time.time`).

Cosa fare: dividere in `nodes/enrollment.py` (abbinamento e richieste), `nodes/gateways.py` (peer e ruoli del ponte) e `nodes/service.py` (configurazione, messaggi, comandi). Prima conviene fare l'intervento 8, che toglie già molte righe.

### 10. Variabili d'ambiente e impostazioni incoerenti o inutili (piccolo, guadagno medio)

- `LUMA_MEDIA_URL` in `compose.yaml`: nessuna impostazione del backend la legge (`extra="ignore"` la scarta senza dire niente).
- `public_api_url` e `public_console_url` in `backend/src/luma/config.py`: con D-11 sono lo stesso indirizzo. Ne basta una, `public_url`.
- `tunnel_token_file` vale `/run/luma/tunnel/token` nel codice e `/run/luma-tunnel/token` in compose. Conviene un solo valore predefinito, quello vero.
- `tunnel_token_file_mode: str = "640"`, poi convertito con `int(..., 8)` in `context.py`: non è mai configurato. Basta una costante `0o640` in `tunnel.py`.
- `mqtt_enabled`, `mqtt_dynsec`, `wled_enabled`, `trust_listener_header`: servono solo ai test. Si possono tenere, ma conviene segnarlo nel commento.
- `AppContext.extra` in `context.py`: non è mai usato.
- `cloudflared_metrics_url` vale `http://cloudflared:20241` nel codice e `http://web:8083` in compose. Va bene il secondo (passa da Caddy per non mettere il backend sulla rete `edge`), ma il valore predefinito nel codice deve essere lo stesso.
- `LUMA_DYNSEC_FILE` in `mqtt/luma-entrypoint.sh` e `LUMA_PORT` nell'healthcheck di `backend/Dockerfile`: nessuno li imposta. Inoltre l'healthcheck è ripetuto anche in `compose.yaml`.

### 11. Il piano dice PostgreSQL, il codice usa ancora SQLite in più punti (medio, guadagno alto)

D-04 dice PostgreSQL, il codice è nato su SQLite. Il passaggio è in corso, ma oltre a `storage/db.py` restano legati a SQLite:

- `backend/src/luma/system/backup.py`: `sqlite3.connect`, `PRAGMA integrity_check`, `sqlite_master`. Tutto il backup e il ripristino vanno riscritti con `pg_dump`/`pg_restore`, come dice il piano;
- `context.py`: `apply_staged_restore(settings.sqlite_path, ...)`;
- `nodes/service.py`: `sqlalchemy.dialects.sqlite.insert ... on_conflict_do_nothing` in `flush`;
- `config.py`: `sqlite_path` ed `effective_database_url`.

Se il ripristino resta su SQLite mentre il database è PostgreSQL, il codice sembra funzionante e non lo è.

### 12. Script di shell: due `make_secret` e un `load_env` con `eval` (piccolo, guadagno basso)

- `scripts/gen-secrets.sh` e `scripts/gen-mqtt-secrets.sh` hanno ognuno la sua `make_secret`. Il secondo viene chiamato solo dal primo, quindi si possono unire in un file.
- `scripts/lib.sh` usa `eval "cur=\${$key:-}"` per non sovrascrivere le variabili già impostate. È un trucco: `set -a; . ./.env; set +a`, fatto prima di leggere gli argomenti, è più semplice da capire. L'eccezione delle variabili vuote si può documentare invece di gestirla nel codice.
- Nel `Makefile`, `DEV_PROFILES` accende i profili solo se esiste il `Dockerfile` (`$(wildcard ...)`). Quando esisterà `simulators/sim_node/Dockerfile` il trucco non serve più: i profili vanno scritti fissi.

### 13. `web/build-frontend.sh`: rami di riserva ormai inutili (piccolo, guadagno basso)

Lo script gestisce i casi "manca `package.json`", "manca `package-lock.json`", "build fallita con `FRONTEND_REQUIRED=0`" e lo script `build` al primo livello oppure nei workspace. Oggi il frontend e il lock ci sono e la build è un solo comando. Si può ridurre a `npm ci && npm run build` più la pagina provvisoria per la console, che non esiste ancora, e togliere `FRONTEND_REQUIRED` da compose e Dockerfile. Il commento in cima al `Caddyfile` dice "tre ascoltatori" e poi ne elenca cinque.

### 14. Impalcature delle fasi 6 e 8 nel backend (medio, guadagno medio)

`backend/src/luma/connectors/` (`base.py`, `registry.py`, `service.py`, circa 500 righe) e `backend/src/luma/routines/` (`engine.py` con classe astratta e `NullEngine`, `goals.py` con un registro senza obiettivi, `models.py` con `TRIGGER_TYPES`, `CONDITION_TYPES` e `ACTION_TYPES` mai usati). Non c'è ancora nessun connettore concreto e nessun motore. Le rotte servono alla console, ma la struttura (registro a decoratore, `ConnectorManifest` con 12 campi, `ActionSpec` e `TriggerSpec`, attese crescenti) è pensata prima di sapere cosa serve davvero.

Cosa fare: non cancellare, ma non estendere prima del primo connettore vero (meteo). A quel punto si tolgono i campi che nessuno usa. `unregister_connector_type` è usata solo dai test. Le tre tuple `*_TYPES` vanno cancellate oppure usate per validare.

### 15. Piccole duplicazioni e codice di test nel codice di produzione (piccolo, guadagno basso)

- `SERVICES = ("backend", "web", "mqtt", "media", "cloudflared")` è ripetuta in `host/hostd/luma_hostd/protocol.py`, `backend/src/luma/system/hostd.py` e `simulators/sim_hostd/sim_hostd/service.py` (`UPDATE_SERVICES`). `sim_hostd` può importarla da `luma_hostd`, il backend la può ricevere da hostd.
- `iso()` sta in `backend/src/luma/devices/registry.py`, ma la importano connettori, routine, persone e nodi. Il suo posto è `storage/db.py`, accanto a `utcnow`.
- `nodes/src/luma_node/uplink/mqtt_client.py` contiene `MemoryBroker` e `MemoryMqttClient`, che servono solo ai test: vanno spostati in `nodes/tests`.
- `nodes/src/luma_node/drivers/radio.py`: `RadioParams` copia `luma_proto.config.RadioConfig` campo per campo. Si può usare direttamente `RadioConfig`.
- `shared/luma_proto/compact.py`, righe 43-58: `_Delete` è un singleton con `__new__` e `__reduce__`. Basta `DELETE = object()`, perché nessuno lo serializza con pickle.
- `backend/src/luma/api/common.py`: il cursore delle pagine è un offset intero codificato in base64 con il prefisso `o:`. Ci sono anche due modi di paginare (`paginate` e `page_window` più `page_result`). Un cursore numerico in chiaro e un solo helper bastano.

### 16. Schermate lunghe nel kiosk (medio, guadagno medio)

`apps/kiosk/src/schermate/Routine.svelte` (676 righe), `Home.svelte` (625) e `Musica.svelte` (503). In `Home.svelte` la logica di pagine, trascinamento e ridimensionamento sta tutta nel componente. `lib/disposizione.ts` esiste già: si possono spostare in `lib/` anche i gestori dei gesti, per esempio `lib/home-gesti.ts`, e lasciare nel componente solo markup e collegamenti. Non c'è urgenza: il codice è lineare, è solo lungo.

## Ordine consigliato

Prima gli interventi piccoli che tolgono codice morto o incoerente: 5, 7, 8, 10, 3 e 4. Poi quelli che cambiano la struttura: 11 (già in corso), 2, 9 e 1. Il resto quando si tocca quella parte per altri motivi.
