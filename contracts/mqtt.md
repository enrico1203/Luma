# Messaggi MQTT

Broker: Mosquitto sull'hub, solo rete locale, porta 1883 con utente e password per ogni client. Tutti i contenuti sono JSON in UTF-8, tempi in secondi Unix (`ts`, numero decimale).

`<id>` è l'identificativo del nodo assegnato all'abbinamento (`n1`, `n2`, ...). L'ESP32 usa il prefisso `luma/led`.

## Nodi

| Topic | Verso | Retained | Contenuto |
|---|---|---|---|
| `luma/nodes/<id>/state` | nodo → hub | sì | `{"online":true,"ts","version","rev","uplink":"mqtt"\|"lora","ip"?,"uptime_s","rssi"?,"snr"?,"last_error"?,"modules":{"<nome>":"ok"\|"error"\|"off"}}`. Testamento (LWT): `{"online":false}` |
| `luma/nodes/<id>/telemetry` | nodo → hub | no | `{"ts","seq","values":{"temperature":21.4,...},"via"?:{"gateway":"n1","rssi","snr"}}` |
| `luma/nodes/<id>/event` | nodo → hub | no | `{"ts","seq","type":"motion"\|"sensor_error"\|"extreme"\|"boot","data":{}}` |
| `luma/nodes/<id>/config/set` | hub → nodo | sì | configurazione completa, schema `schemas/node-config.schema.json` |
| `luma/nodes/<id>/config/applied` | nodo → hub | sì | `{"rev","ok":true}` oppure `{"rev":<attiva>,"ok":false,"failed_rev","error"}` |
| `luma/nodes/<id>/cmd` | hub → nodo | no | `{"id":"<uuid>","name","args":{},"expires_ts"}` |
| `luma/nodes/<id>/cmd/result` | nodo → hub | no | `{"id","status":"done"\|"failed"\|"rejected","detail"?}` |

Nomi dei comandi: `eink_page` (`{"page":"normal"\|"status"\|"debug"\|"pairing"\|"error"}`), `eink_refresh`, `reboot`, `wifi_window` (`{"minutes":15}`, solo nodi LoRa), `read_now`, `camera_record` (`{"seconds":15}`, da 5 a 60).

`seq` cresce a ogni messaggio del nodo e sopravvive ai riavvii. L'hub scarta un `(id, seq)` già visto: è questo che impedisce i duplicati quando il ponte ritrasmette.

## Ponte LoRa

Il nodo con `lora_gateway.enabled` pubblica a nome dei nodi LoRa sugli stessi topic `luma/nodes/<id>/...`, aggiungendo `via`. L'elenco dei nodi da servire lo riceve qui:

| Topic | Verso | Retained | Contenuto |
|---|---|---|---|
| `luma/gateways/<id>/peers` | hub → ponte | sì | `{"network":1,"peers":[{"id":"n2","addr":2,"key":"<base64 16 byte>"}]}` |
| `luma/gateways/<id>/stats` | ponte → hub | no | `{"ts","airtime_s_last_hour","rx","tx","crc_errors","replays"}` |

Il ponte si iscrive a `luma/nodes/<peer>/config/set` e `luma/nodes/<peer>/cmd` per ogni peer e li traduce nel formato radio di `shared/luma_proto`. La configurazione scende come differenza rispetto all'ultima revisione confermata.

## Striscia LED (WLED)

| Topic | Verso | Contenuto |
|---|---|---|
| `luma/led/api` | hub → ESP32 | JSON dell'API di WLED, per esempio `{"on":true}`, `{"bri":178}`, `{"seg":[{"col":[[255,122,0]],"fx":0}]}` |
| `luma/led/status` | ESP32 → hub | `online` o `offline` (testamento di WLED) |
| `luma/led/g` | ESP32 → hub | luminosità 0–255 |
| `luma/led/c` | ESP32 → hub | colore `#RRGGBB` |
| `luma/led/v` | ESP32 → hub | stato XML di WLED |

## Permessi del broker

- `backend`: tutto sotto `luma/#`.
- nodo `<id>`: scrive `luma/nodes/<id>/#` tranne `config/set` e `cmd`, legge `luma/nodes/<id>/config/set` e `luma/nodes/<id>/cmd`. Un ponte riceve anche i permessi dei propri peer e `luma/gateways/<id>/#`.
- `wled`: `luma/led/#`.
