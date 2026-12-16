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

Chiavi principali dello stato: `devices`, `rooms`, `nodes`, `connectors`, `routines`, `system`, `media`, `alarms`.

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
