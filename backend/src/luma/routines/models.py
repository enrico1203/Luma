"""Struttura di una routine: trigger, condizioni, azioni e i loro parametri.

Ogni tipo di blocco ha un modello Pydantic. Gli stessi modelli validano le
routine al salvataggio e descrivono i parametri a console e agente
(GET /routines/blocks).
"""

from __future__ import annotations

from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from luma.devices.capabilities import CAPABILITIES, SENSOR_METRICS, matches_type
from luma.errors import LumaError

TIME = r"^([01]\d|2[0-3]):[0-5]\d$"
SensorName = Literal["temperature", "humidity", "pressure", "illuminance", "uv_index", "voc_index"]
assert set(get_args(SensorName)) == set(SENSOR_METRICS)


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Held(Params):
    """Per i trigger che possono aspettare che la situazione duri."""

    for_min: int = Field(0, ge=0, le=1440, title="Da almeno (minuti)", description="0 = subito")


# --- trigger e condizioni sui dispositivi -----------------------------------


class SensorValue(Params):
    """Valore di un sensore"""

    device_id: str = Field(title="Dispositivo")
    capability: SensorName = Field(title="Misura")
    op: Literal["lt", "gt"] = Field(title="Confronto", description="lt = sotto la soglia, gt = sopra")
    value: float = Field(title="Soglia")


class DeviceState(Params):
    """Stato di un dispositivo"""

    device_id: str = Field(title="Dispositivo")
    capability: str = Field("switch", title="Capacità")
    value: Any = Field(True, title="Valore")


class SensorValueTrigger(SensorValue, Held):
    """Valore di un sensore"""


class DeviceStateTrigger(DeviceState, Held):
    """Stato di un dispositivo"""


class SensorChange(Params):
    """Variazione di un sensore"""

    device_id: str = Field(title="Dispositivo")
    capability: SensorName = Field(title="Misura")
    direction: Literal["up", "down"] = Field("down", title="Verso")
    delta: float = Field(gt=0, title="Di almeno")
    minutes: int = Field(30, ge=5, le=360, title="In quanti minuti")


class DeviceOnline(Params):
    """Dispositivo tornato in linea"""

    device_id: str | None = Field(None, title="Dispositivo", description="Vuoto = qualsiasi dispositivo")


class Motion(Params):
    """Movimento"""

    device_id: str | None = Field(None, title="Dispositivo", description="Vuoto = qualsiasi telecamera")


class Gesture(Params):
    """Webcam dell'hub: gesto tenuto"""

    gesture: Literal["pollice_su", "pollice_giu", "mano_aperta", "pugno", "indice_su", "vittoria", "ti_amo"] = Field(
        title="Gesto", description="Va tenuto per circa mezzo secondo"
    )


Detectable = Literal[
    "persona", "mano", "pollice_su", "pollice_giu", "mano_aperta", "pugno", "indice_su", "vittoria", "ti_amo"
]


class CameraDetection(Params):
    """Webcam dell'hub: persona, mano o gesto"""

    object: Detectable = Field(
        "persona",
        title="Cosa",
        description="Persona (dopo almeno 30 secondi senza nessuno), una mano qualsiasi o un gesto",
    )


class Time(Params):
    """Orario"""

    at: str = Field(pattern=TIME, title="Ora")
    days: list[int] = Field(default_factory=list, title="Giorni", description="0 = lunedì. Vuoto = ogni giorno")


class Sun(Params):
    """Alba o tramonto"""

    event: Literal["sunrise", "sunset"] = Field("sunset", title="Momento")
    offset_min: int = Field(0, ge=-180, le=180, title="Anticipo o ritardo (minuti)")


class CalendarEvent(Params):
    """Evento del calendario"""

    contains: str = Field("", max_length=64, title="Il titolo contiene")
    before_min: int = Field(0, ge=0, le=1440, title="Minuti di anticipo")


class Waste(Params):
    """Raccolta differenziata, la sera prima"""

    at: str = Field("21:30", pattern=TIME, title="Ora")


class TelegramMessage(Params):
    """Messaggio Telegram"""

    contains: str = Field("", max_length=64, title="Il testo contiene")
    connector_id: str | None = Field(None, max_length=32, title="Bot", description="Vuoto = qualsiasi bot")


class DeviceUnreachable(Held):
    """Dispositivo non raggiungibile"""

    device_id: str | None = Field(None, title="Dispositivo", description="Vuoto = qualsiasi dispositivo")


# --- condizioni ------------------------------------------------------------


class TimeRange(Params):
    """Fascia oraria"""

    after: str | None = Field(None, pattern=TIME, title="Dopo le")
    before: str | None = Field(None, pattern=TIME, title="Prima delle")
    days: list[int] = Field(default_factory=list, title="Giorni", description="0 = lunedì. Vuoto = ogni giorno")


class Presence(Params):
    """Movimento recente"""

    minutes: int = Field(15, ge=1, le=1440, title="Negli ultimi minuti")
    present: bool = Field(True, title="Qualcuno in casa")


class DeviceConnected(Params):
    """Dispositivo in linea"""

    device_id: str = Field(title="Dispositivo")
    online: bool = Field(True, title="In linea")


class Daylight(Params):
    """Giorno o notte"""

    is_day: bool = Field(True, title="Di giorno", description="Dall'alba al tramonto. Spento = di notte")


class Weather(Params):
    """Meteo"""

    field: Literal["temperature_c", "humidity", "wind_kmh", "rain_percent", "uv_index", "max_c", "min_c"] = Field(
        "rain_percent", title="Dato"
    )
    op: Literal["lt", "gt"] = Field("gt", title="Confronto")
    value: float = Field(50, title="Soglia")


# --- azioni ----------------------------------------------------------------

TEXT_HELP = "Può contenere {meteo}, {impegni}, {rifiuti}, {ora}, {dispositivo}, {valore} e misure come {n2.temperature}"


class DeviceCommand(Params):
    """Comando a un dispositivo"""

    device_id: str = Field(title="Dispositivo")
    capability: str = Field(title="Capacità")
    value: Any = Field(title="Valore")


class Notify(Params):
    """Notifica"""

    text: str = Field(min_length=1, max_length=500, title="Testo", description=TEXT_HELP)


class Telegram(Params):
    """Messaggio Telegram"""

    text: str = Field(min_length=1, max_length=1000, title="Testo", description=TEXT_HELP)
    photo: bool = Field(False, title="Allega il fotogramma della telecamera")
    video: bool = Field(
        False,
        title="Allega il video",
        description="La clip che la telecamera sta registrando, o una nuova se non registra",
    )
    video_seconds: int = Field(15, ge=5, le=60, title="Durata del video, se va registrato (secondi)")
    camera_id: str | None = Field(None, max_length=32, title="Telecamera", description="Vuoto = quella dell'hub")
    connector_id: str | None = Field(None, max_length=32, title="Bot", description="Vuoto = tutti i bot Telegram")
    chat_id: int | None = Field(None, title="Chat", description="Vuoto = tutte le chat collegate al bot")


class Music(Params):
    """Musica"""

    action: Literal["play", "pause"] = Field("play", title="Azione")
    uri: str | None = Field(None, max_length=200, title="Playlist o brano (indirizzo Spotify)")
    name: str | None = Field(None, max_length=100, title="Nome mostrato")


class Record(Params):
    """Registrazione della telecamera"""

    device_id: str | None = Field(None, title="Telecamera", description="Vuoto = la prima")
    seconds: int = Field(15, ge=5, le=60, title="Durata (secondi)")


class Wait(Params):
    """Attesa"""

    seconds: int = Field(ge=1, le=3600, title="Secondi")


class NodeCommand(Params):
    """Comando a un nodo"""

    node_id: str = Field(title="Nodo")
    command: str = Field(title="Comando")
    args: dict[str, Any] = Field(default_factory=dict, title="Argomenti")


TRIGGERS: dict[str, type[Params]] = {
    "sensor_value": SensorValueTrigger,
    "sensor_change": SensorChange,
    "device_state": DeviceStateTrigger,
    "motion": Motion,
    "camera_detection": CameraDetection,
    "gesture": Gesture,
    "time": Time,
    "sun": Sun,
    "calendar_event": CalendarEvent,
    "waste": Waste,
    "telegram_message": TelegramMessage,
    "device_unreachable": DeviceUnreachable,
    "device_online": DeviceOnline,
}
CONDITIONS: dict[str, type[Params]] = {
    "time_range": TimeRange,
    "device_state": DeviceState,
    "sensor_value": SensorValue,
    "presence": Presence,
    "device_connected": DeviceConnected,
    "daylight": Daylight,
    "weather": Weather,
}
ACTIONS: dict[str, type[Params]] = {
    "device_command": DeviceCommand,
    "notify": Notify,
    "telegram": Telegram,
    "music": Music,
    "record": Record,
    "wait": Wait,
    "node_command": NodeCommand,
}


# --- definizione -----------------------------------------------------------


class Block(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)


class RoutineOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cooldown_s: int = Field(60, ge=0, le=86400, description="Tempo minimo tra due esecuzioni")
    hysteresis: float | None = Field(None, ge=0, description="Margine della soglia per non scattare a ripetizione")
    match: Literal["all", "any"] = Field("all", description="Condizioni: tutte vere, oppure almeno una")
    mode: Literal["single", "restart"] = Field(
        "single", description="Nuovo evento durante l'esecuzione: si ignora, oppure si ricomincia da capo"
    )


class RoutineDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    triggers: list[Block] = Field(min_length=1, max_length=10)
    conditions: list[Block] = Field(default_factory=list, max_length=20)
    actions: list[Block] = Field(min_length=1, max_length=20)
    options: RoutineOptions = Field(default_factory=RoutineOptions)
    goal: str | None = Field(None, description="Obiettivo da cui è stata generata, se c'è")


def normalize(definition: RoutineDefinition) -> dict[str, Any]:
    """Controlla i parametri di ogni blocco e aggiunge i valori predefiniti."""
    out = definition.model_dump(mode="json")
    errors: list[dict[str, str]] = []
    for group, types in (("triggers", TRIGGERS), ("conditions", CONDITIONS), ("actions", ACTIONS)):
        for i, block in enumerate(out[group]):
            where = f"{group}/{i}"
            model = types.get(block["type"])
            if model is None:
                errors.append({"path": where, "message": f"tipo sconosciuto: {block['type']}"})
                continue
            try:
                block["params"] = model.model_validate(block["params"]).model_dump(mode="json")
            except ValidationError as exc:
                errors += [{"path": "/".join([where, *map(str, e["loc"])]), "message": e["msg"]} for e in exc.errors()]
                continue
            if message := _capability_error(block["type"], block["params"]):
                errors.append({"path": f"{where}/{message[0]}", "message": message[1]})
    if errors:
        raise LumaError("routine_invalid", details={"errors": errors})
    return out


def _capability_error(kind: str, params: dict[str, Any]) -> tuple[str, str] | None:
    """Campo sbagliato e motivo, se il blocco usa una capacità che non esiste o un valore impossibile."""
    name = params.get("capability")
    if name is None:
        return None
    capability = CAPABILITIES.get(name)
    if capability is None:
        return "capability", f"capacità sconosciuta: {name}"
    if kind == "device_command" and not capability.writable:
        return "capability", f"{capability.label} si legge soltanto"
    if kind == "device_state" and not matches_type(capability, params["value"]):
        return "value", f"valore non valido per {capability.label}"
    return None


def describe_blocks() -> dict[str, list[dict[str, Any]]]:
    """Catalogo dei blocchi con lo schema dei parametri."""

    def describe(types: dict[str, type[Params]]) -> list[dict[str, Any]]:
        return [
            {"type": name, "name": (model.__doc__ or name).strip(), "params_schema": model.model_json_schema()}
            for name, model in types.items()
        ]

    return {"triggers": describe(TRIGGERS), "conditions": describe(CONDITIONS), "actions": describe(ACTIONS)}
