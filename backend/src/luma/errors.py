"""Errori con codici stabili.

Ogni errore dell'API ha la forma {"error": {"code", "message", "details"}}.
Il codice non cambia mai dentro v1; il testo è in italiano e può cambiare.
"""

from __future__ import annotations

from typing import Any

# codice -> (stato HTTP, messaggio in italiano)
ERROR_CATALOG: dict[str, tuple[int, str]] = {
    # generici
    "validation_error": (422, "Dati non validi"),
    "bad_request": (400, "Richiesta non valida"),
    "not_found": (404, "Risorsa non trovata"),
    "method_not_allowed": (405, "Metodo non consentito"),
    "conflict": (409, "Conflitto con lo stato attuale"),
    "payload_too_large": (413, "Dati troppo grandi"),
    "rate_limited": (429, "Troppi tentativi, riprova più tardi"),
    "internal_error": (500, "Errore interno"),
    "not_implemented": (501, "Funzione non ancora disponibile"),
    # accesso
    "auth_required": (401, "Accesso richiesto"),
    "invalid_credentials": (401, "Nome utente o password errati"),
    "token_expired": (401, "Sessione scaduta"),
    "token_invalid": (401, "Credenziali non valide"),
    "session_revoked": (401, "Sessione revocata"),
    "forbidden": (403, "Permesso negato"),
    "csrf_failed": (403, "Controllo CSRF non superato"),
    "origin_not_allowed": (403, "Origine non consentita"),
    "pin_not_set": (409, "PIN del display non impostato"),
    "pin_invalid": (401, "PIN errato"),
    "pairing_code_invalid": (400, "Codice di abbinamento non valido o scaduto"),
    "session_not_found": (404, "Sessione non trovata"),
    "api_key_not_found": (404, "Chiave API non trovata"),
    # utenti
    "user_not_found": (404, "Utente non trovato"),
    "username_taken": (409, "Nome utente già in uso"),
    "last_admin": (409, "Deve restare almeno un amministratore"),
    "password_too_short": (422, "La password deve avere almeno 8 caratteri"),
    # primo avvio
    "setup_already_done": (409, "Esiste già un amministratore"),
    # dispositivi e comandi
    "device_not_found": (404, "Dispositivo non trovato"),
    "device_readonly": (409, "Il dispositivo non è modificabile"),
    "capability_not_supported": (422, "Il dispositivo non ha questa capacità"),
    "invalid_value": (422, "Valore non valido per la capacità"),
    "command_not_found": (404, "Comando non trovato"),
    "idempotency_conflict": (409, "Chiave di idempotenza già usata con dati diversi"),
    "device_offline": (409, "Dispositivo non raggiungibile"),
    "room_not_found": (404, "Stanza non trovata"),
    "room_exists": (409, "Esiste già una stanza con questo identificativo"),
    # nodi
    "node_not_found": (404, "Nodo non trovato"),
    "node_command_unknown": (422, "Comando del nodo sconosciuto"),
    "node_config_invalid": (422, "Configurazione del nodo non valida"),
    "gateway_invalid": (422, "Il ponte indicato non esiste o non ha il modulo LoRa attivo"),
    "enrollment_not_found": (404, "Richiesta di abbinamento non trovata"),
    "enrollment_not_pending": (409, "La richiesta di abbinamento non è più in attesa"),
    "enrollment_code_mismatch": (422, "Il codice non corrisponde a quello mostrato dal nodo"),
    "lora_address_exhausted": (409, "Indirizzi LoRa esauriti"),
    # servizi
    "mqtt_unavailable": (503, "Broker MQTT non raggiungibile"),
    "mqtt_dynsec_failed": (502, "Il broker MQTT ha rifiutato la creazione delle credenziali"),
    "hostd_unavailable": (503, "Servizio di sistema dell'hub non raggiungibile"),
    "hostd_error": (502, "Il servizio di sistema dell'hub ha restituito un errore"),
    "service_unknown": (422, "Servizio sconosciuto"),
    "hostd_busy": (409, "Il servizio di sistema dell'hub è occupato, riprova tra poco"),
    "hostd_unsupported": (501, "Operazione non disponibile su questo hub"),
    "hostd_timeout": (504, "Il servizio di sistema dell'hub non ha risposto in tempo"),
    "wifi_wrong_password": (422, "Password della rete WiFi errata"),
    "wifi_network_not_found": (404, "Rete WiFi non trovata"),
    "wifi_unavailable": (503, "WiFi non disponibile sull'hub"),
    "wifi_connect_failed": (502, "Collegamento alla rete WiFi non riuscito"),
    "display_unavailable": (503, "Display non disponibile"),
    # storico
    "history_series_not_found": (404, "Serie storica non trovata"),
    "history_range_invalid": (422, "Intervallo di tempo non valido"),
    # dati personali
    "list_not_found": (404, "Lista non trovata"),
    "item_not_found": (404, "Elemento non trovato"),
    "alarm_not_found": (404, "Sveglia non trovata"),
    "reminder_not_found": (404, "Promemoria non trovato"),
    "calendar_event_not_found": (404, "Evento non trovato"),
    "calendar_not_found": (404, "Calendario non trovato o non collegato"),
    "calendar_read_only": (409, "Questo calendario si può solo leggere"),
    "calendar_range_invalid": (422, "L'evento deve finire dopo l'inizio"),
    "layout_not_found": (404, "Disposizione non trovata"),
    # connettori e routine
    "connector_type_unknown": (422, "Tipo di connettore sconosciuto"),
    "connector_not_found": (404, "Connettore non trovato"),
    "connector_config_invalid": (422, "Configurazione del connettore non valida"),
    "routine_not_found": (404, "Routine non trovata"),
    "routine_invalid": (422, "Routine non valida"),
    "goal_not_found": (404, "Obiettivo non trovato"),
    "connector_inactive": (409, "Il servizio richiesto non è collegato"),
    "connector_action_failed": (502, "Il servizio collegato ha rifiutato la richiesta"),
    "parcel_not_found": (404, "Pacco non trovato"),
    # Luma Agent
    "agent_disabled": (409, "Luma Agent non è attivo. Si configura dalla console"),
    "agent_key_rejected": (502, "Il provider del modello ha rifiutato la chiave"),
    "agent_provider_busy": (503, "Il provider del modello ha raggiunto il suo limite, riprova tra poco"),
    "agent_provider_error": (502, "Il provider del modello ha restituito un errore"),
    "agent_provider_unreachable": (503, "Il modello non è raggiungibile. Senza internet l’agente non funziona"),
    "agent_daily_limit": (429, "Raggiunto il limite di richieste di oggi"),
    "agent_too_many_steps": (502, "L’agente non è arrivato a una risposta"),
    "agent_confirmation_expired": (409, "La conferma non è più valida"),
    "conversation_not_found": (404, "Conversazione non trovata"),
    # telecamera
    "clip_not_found": (404, "Registrazione non trovata"),
    "camera_unavailable": (503, "Telecamera non raggiungibile"),
    # backup
    "backup_invalid": (422, "File di backup non valido"),
    "backup_failed": (500, "Backup non riuscito"),
    "upstream_unavailable": (503, "Servizio esterno non raggiungibile"),
    "backup_passphrase_wrong": (422, "Frase di cifratura errata"),
    "upload_not_found": (404, "Caricamento non trovato o scaduto"),
    # tunnel
    "tunnel_token_invalid": (422, "Token del tunnel non valido"),
    "tunnel_token_write_failed": (500, "Impossibile salvare il token del tunnel"),
}


class LumaError(Exception):
    """Errore applicativo con codice stabile."""

    def __init__(
        self,
        code: str,
        message: str | None = None,
        *,
        status: int | None = None,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        if code not in ERROR_CATALOG:
            raise ValueError(f"codice di errore sconosciuto: {code}")
        default_status, default_message = ERROR_CATALOG[code]
        self.code = code
        self.status = status or default_status
        self.message = message or default_message
        self.details = details or {}
        self.headers = headers
        super().__init__(f"{code}: {self.message}")

    def to_body(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


def error_body(code: str, message: str | None = None, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message or ERROR_CATALOG[code][1], "details": details or {}}}
