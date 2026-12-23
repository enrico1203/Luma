"""Cuore del nodo: configurazione a revisioni, moduli, comandi, ``seq``.

Configurazione (piano, sezione 10):

1. arriva una configurazione completa (MQTT) o una differenza (LoRa);
2. si valida contro lo schema;
3. si riavviano solo i moduli la cui sezione è cambiata;
4. se un modulo non parte si torna alla revisione precedente e si riferisce l'errore;
5. per i nodi LoRa un cambio dei parametri radio (o dell'uplink) è una prova:
   il nodo risponde sui parametri vecchi, passa ai nuovi e aspetta una conferma
   dal ponte. Se entro 10 minuti non arriva torna alla revisione precedente.
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import logging
import time
from dataclasses import dataclass
from ipaddress import ip_address, ip_network
from typing import Any

from luma_proto.config import MODULE_NAMES, NodeConfig
from luma_proto.counter import PersistentCounter
from luma_proto.schema import iter_errors
from luma_proto.topics import COMMAND_NAMES

from . import __version__
from .drivers.factory import Drivers
from .drivers.radio import RadioParams
from .hub_upload import fetch_radio_credentials
from .identity import Identity, save_identity
from .modules import Module, ModuleError
from .modules.camera import CameraModule
from .modules.eink import EinkModule
from .modules.env_hat import EnvHatModule
from .settings import Settings
from .storage import DataDir, read_json, write_json
from .system import RestartRequested, System

TAILSCALE = ip_network("100.64.0.0/10")
log = logging.getLogger(__name__)

__all__ = ["NodeRuntime", "ApplyResult", "default_config"]


@dataclass
class ApplyResult:
    ok: bool
    rev: int  # revisione attiva dopo il tentativo
    failed_rev: int | None = None
    error: str | None = None
    radio_switch: bool = False  # nodo LoRa: passare ai nuovi parametri dopo la risposta
    restart: bool = False  # cambio di uplink: il programma riparte

    def applied_message(self) -> dict[str, Any]:
        if self.ok:
            return {"rev": self.rev, "ok": True}
        return {"rev": self.rev, "ok": False, "failed_rev": self.failed_rev, "error": self.error}


def default_config(identity: Identity) -> dict[str, Any]:
    """Configurazione minima prima che l'hub ne mandi una (revisione 0, fuori schema)."""
    uplink = {"type": "mqtt"} if identity.mqtt else {"type": "lora", "gateway": ""}
    return {"rev": 0, "name": identity.node_id, "uplink": uplink, "modules": {}}


def _radio_params(cfg: NodeConfig) -> RadioParams:
    return RadioParams.from_config(cfg.radio)


class NodeRuntime:
    def __init__(
        self,
        settings: Settings,
        identity: Identity,
        data: DataDir,
        drivers: Drivers,
        system: System,
        mqtt_factory=None,
        clock=time.time,
    ):
        self.settings = settings
        self.timing = settings.timing
        self.identity = identity
        self.node_id = identity.node_id
        self.data = data
        self.drivers = drivers
        self.system = system
        self.mqtt_factory = mqtt_factory
        self.clock = clock
        self.version = __version__
        self.seq = PersistentCounter(data.seq_counter, block=64, start=1)
        raw = read_json(data.config)
        if raw and not iter_errors(raw):
            self.config = NodeConfig.from_dict(raw)
        else:
            self.config = NodeConfig.from_dict(default_config(identity), validate=False)
        self.trial: dict[str, Any] | None = read_json(data.trial)
        self.modules: dict[str, Module] = {}
        self.uplink = None
        self.started_mono = time.monotonic()
        self.last_error: str | None = None
        self.last_error_ts: float | None = None
        self.last_sent_ts: float | None = None
        self.last_ack_ts: float | None = None
        self.values: dict[str, Any] = {}
        self.values_ts: float | None = None
        self.rssi: int | None = None
        self.snr: float | None = None
        self.restart_reason: str | None = None
        self._restart = asyncio.Event()
        self._tasks: set[asyncio.Task] = set()
        self._apply_lock = asyncio.Lock()
        self._wifi_off_done = False
        self.events_log: list[dict[str, Any]] = []  # ultimi eventi, per i test e la diagnostica

    # --- avvio e arresto ----------------------------------------------------

    def _make_modules(self) -> None:
        from .modules.lora_gateway import LoraGatewayModule

        self.modules = {
            "env_hat": EnvHatModule(self),
            "eink": EinkModule(self),
            "camera": CameraModule(self),
            "lora_gateway": LoraGatewayModule(self),
        }

    def _make_uplink(self):
        if self.config.uplink_type == "lora":
            from .uplink.lora import LoraUplink

            return LoraUplink(self)
        from .uplink.mqtt import MqttUplink

        return MqttUplink(self)

    async def start(self) -> None:
        self._make_modules()
        if self.trial and self.trial.get("deadline", 0) <= self.clock():
            # la prova è scaduta mentre il nodo era spento
            await self._restore_previous(self.trial, start_modules=False)
        self.uplink = self._make_uplink()
        await self.uplink.start()
        for name in MODULE_NAMES:
            if self.config.module(name).enabled:
                try:
                    await self.modules[name].start(self.config)
                except ModuleError as exc:
                    self.modules[name].status = "error"
                    self.modules[name].error = str(exc)
                    self.note_error(f"{name}: {exc}")
        self._spawn(self._trial_watch())
        await self.emit_event("boot", {"detail": f"versione {self.version}"})
        self.state_changed()

    async def stop(self) -> None:
        for t in list(self._tasks):
            t.cancel()
        for t in list(self._tasks):
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        for m in self.modules.values():
            try:
                await m.stop()
            except Exception:
                log.exception("arresto del modulo %s", m.name)
        if self.uplink is not None:
            await self.uplink.stop()

    async def run(self) -> str:
        """Gira finché non serve ripartire. Restituisce il motivo."""
        await self._restart.wait()
        return self.restart_reason or "riavvio"

    def request_restart(self, reason: str) -> None:
        log.warning("il programma riparte: %s", reason)
        self.restart_reason = reason
        self._restart.set()

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    # --- dati in uscita -----------------------------------------------------

    async def emit_reading(self, values: dict[str, Any]) -> dict[str, Any]:
        ts = round(self.clock(), 3)
        rec = {"kind": "telemetry", "seq": self.seq.next(), "ts": ts, "values": dict(values)}
        self.values = dict(values)
        self.values_ts = ts
        if self.uplink is not None:
            await self.uplink.send_telemetry(rec)
        return rec

    async def emit_event(self, etype: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        rec = {"kind": "event", "seq": self.seq.next(), "ts": round(self.clock(), 3), "type": etype, "data": data or {}}
        self.events_log.append(rec)
        del self.events_log[:-50]
        if self.uplink is not None:
            await self.uplink.send_event(rec)
        return rec

    def note_error(self, message: str) -> None:
        log.warning("%s", message)
        self.last_error = message[:120]
        self.last_error_ts = self.clock()

    def note_sent(self) -> None:
        self.last_sent_ts = self.clock()

    def note_ack(self, rssi: int | None = None, snr: float | None = None, confirm: bool = True) -> None:
        self.last_ack_ts = self.clock()
        if rssi is not None:
            self.rssi = rssi
        if snr is not None:
            self.snr = snr
        if confirm:
            self.uplink_confirmed()

    def state_changed(self) -> None:
        if self.uplink is not None:
            self.uplink.state_changed()
        eink = self.modules.get("eink")
        if isinstance(eink, EinkModule) and eink.running:
            eink.refresh_soon()

    # --- stato --------------------------------------------------------------

    def module_states(self) -> dict[str, str]:
        out = {}
        for name in MODULE_NAMES:
            m = self.modules.get(name)
            out[name] = m.status if m is not None and self.config.module(name).enabled else "off"
        return out

    def uptime_s(self) -> int:
        return int(time.monotonic() - self.started_mono)

    def ip(self) -> str | None:
        if self.config.uplink_type == "lora":
            return None
        host = self.identity.mqtt.host if self.identity.mqtt else None
        return self.system.ip_address(host)

    def state_message(self) -> dict[str, Any]:
        msg: dict[str, Any] = {
            "online": True,
            "ts": round(self.clock(), 3),
            "version": self.version,
            "rev": self.config.rev,
            "uplink": self.config.uplink_type,
            "uptime_s": self.uptime_s(),
            "modules": self.module_states(),
        }
        ip = self.ip()
        if ip:
            msg["ip"] = ip
        if self.rssi is not None:
            msg["rssi"] = self.rssi
        if self.snr is not None:
            msg["snr"] = self.snr
        if self.last_error:
            msg["last_error"] = self.last_error
        return msg

    def connections(self) -> dict[str, Any]:
        """WiFi, hub e radio per la pagina di stato."""
        wifi_ip = self.system.wifi_ip()
        client = getattr(self.uplink, "client", None)
        ip = self.ip()
        gateway = self.modules.get("lora_gateway")
        return {
            "wifi_ip": wifi_ip,
            "hub": bool(wifi_ip and client is not None and client.connected),
            "tailscale": bool(ip and ip_address(ip) in TAILSCALE),
            "radio": gateway.status if gateway else "off",
            "peers": gateway.peer_status() if gateway else [],
        }

    def snapshot(self) -> dict[str, Any]:
        """Dati per le pagine dell'e-ink."""
        return {
            **self.connections(),
            "name": self.config.name,
            "node_id": self.node_id,
            "now": self.clock(),
            "values": self.values,
            "last_sent_ts": self.last_sent_ts,
            "last_ack_ts": self.last_ack_ts,
            "pending": self.uplink.pending_count() if self.uplink is not None else 0,
            "uplink": self.config.uplink_type,
            "ip": self.ip(),
            "rssi": self.rssi,
            "snr": self.snr,
            "version": self.version,
            "rev": self.config.rev,
            "uptime_s": self.uptime_s(),
            "last_error": self.last_error,
        }

    # --- configurazione -----------------------------------------------------

    def _changed_modules(self, old: NodeConfig, new: NodeConfig) -> list[str]:
        changed = [m for m in MODULE_NAMES if old.module_section(m) != new.module_section(m)]
        if _radio_params(old) != _radio_params(new) and "lora_gateway" not in changed:
            changed.append("lora_gateway")  # il ponte usa i parametri radio del nodo
        return changed

    async def _start_modules(self, cfg: NodeConfig, names: list[str]) -> tuple[str, str] | None:
        for name in names:
            if cfg.module(name).enabled:
                try:
                    await self.modules[name].start(cfg)
                except ModuleError as exc:
                    return name, str(exc)
                except Exception as exc:  # un errore inatteso vale come modulo che non parte
                    log.exception("avvio del modulo %s", name)
                    return name, str(exc)
        return None

    async def _stop_modules(self, names: list[str]) -> None:
        for name in names:
            try:
                await self.modules[name].stop()
            except Exception:
                log.exception("arresto del modulo %s", name)

    def _check_constraints(self, new: NodeConfig) -> str | None:
        if new.uplink_type == "lora" and self.identity.lora is None:
            return "il nodo non ha credenziali radio: uplink lora non possibile"
        if new.uplink_type == "mqtt" and self.identity.mqtt is None:
            return "il nodo non ha credenziali MQTT: uplink mqtt non possibile"
        if new.lora_gateway.enabled and new.uplink_type != "mqtt":
            return "il ponte LoRa richiede l'uplink mqtt"
        return None

    async def apply_config(self, raw: dict[str, Any]) -> ApplyResult:
        async with self._apply_lock:
            return await self._apply_config(raw)

    async def _apply_config(self, raw: Any) -> ApplyResult:
        active = self.config.rev
        rev = raw.get("rev") if isinstance(raw, dict) else None
        failed_rev = rev if isinstance(rev, int) and not isinstance(rev, bool) else None
        errors = iter_errors(raw)
        if errors:
            return ApplyResult(False, active, failed_rev, "configurazione non valida: " + "; ".join(errors)[:200])
        assert isinstance(rev, int)
        if rev == active:
            return ApplyResult(True, active)
        if rev < active:
            return ApplyResult(False, active, rev, f"revisione {rev} più vecchia di quella attiva ({active})")
        if self.trial:
            return ApplyResult(False, active, rev, "prova dei nuovi parametri radio in corso: riprovare dopo")
        new = NodeConfig.from_dict(raw)
        if new.uplink_type == "lora" and self.identity.lora is None and self.identity.api_token:
            await self._get_radio_credentials()
        if err := self._check_constraints(new):
            return ApplyResult(False, active, rev, err)
        old = self.config
        # il nodo LoRa parla sempre con l'indirizzo 0 (il ponte): conta solo il tipo di uplink
        uplink_changed = old.uplink_type != new.uplink_type
        radio_changed = _radio_params(old) != _radio_params(new)
        changed = self._changed_modules(old, new)
        if uplink_changed:
            changed = list(MODULE_NAMES)  # si riparte comunque da capo
        else:
            await self._stop_modules(changed)
            failure = await self._start_modules(new, changed)
            if failure:
                name, message = failure
                await self._stop_modules(changed)
                again = await self._start_modules(old, changed)
                if again:
                    self.modules[again[0]].status = "error"
                    self.modules[again[0]].error = again[1]
                self.note_error(f"revisione {rev} non applicata, modulo {name}: {message}")
                self.state_changed()
                return ApplyResult(False, active, rev, f"modulo {name}: {message}"[:200])
        trial_kind = None
        if uplink_changed and old.rev > 0:
            trial_kind = "uplink"
        elif not uplink_changed and radio_changed and new.uplink_type == "lora" and old.rev > 0:
            trial_kind = "radio"
        if trial_kind:
            self.trial = {
                "kind": trial_kind,
                "rev": rev,
                "prev": old.to_dict(),
                "deadline": self.clock() + self.timing.radio_trial_s,
            }
            write_json(self.data.trial, self.trial)
        write_json(self.data.config_prev, old.to_dict())
        write_json(self.data.config, copy.deepcopy(raw))
        self.config = new
        log.info("configurazione: revisione %d attiva (moduli riavviati: %s)", rev, ", ".join(changed) or "nessuno")
        self.state_changed()
        radio_switch = not uplink_changed and radio_changed and new.uplink_type == "lora"
        return ApplyResult(True, rev, radio_switch=radio_switch, restart=uplink_changed)

    async def _get_radio_credentials(self) -> None:
        try:
            lora = await asyncio.to_thread(fetch_radio_credentials, self.identity)
        except (OSError, ValueError, KeyError) as exc:
            log.warning("credenziali radio non ricevute dall'hub: %s", exc)
            return
        self.identity = dataclasses.replace(self.identity, lora=lora)
        save_identity(self.data, self.identity)
        log.info("credenziali radio ricevute dall'hub")

    def uplink_confirmed(self) -> None:
        """L'uplink ha avuto una risposta: conferma la prova in corso."""
        if self.trial:
            log.info("revisione %s confermata (%s)", self.trial.get("rev"), self.trial.get("kind"))
            self.trial = None
            try:
                self.data.trial.unlink()
            except FileNotFoundError:
                pass
            self.state_changed()
        if self.config.uplink_type == "lora" and not self._wifi_off_done:
            self._wifi_off_done = True
            # piano, sezione 10: il WiFi di un nodo esterno si spegne dopo la prima conferma via radio
            self._spawn(self.system.wifi(False))

    async def _trial_watch(self) -> None:
        while True:
            await asyncio.sleep(min(1.0, max(0.05, self.timing.radio_trial_s / 20)))
            if self.trial and self.clock() >= self.trial.get("deadline", 0):
                await self.revert_trial()

    async def revert_trial(self) -> None:
        trial = self.trial
        if not trial:
            return
        async with self._apply_lock:
            await self._restore_previous(trial, start_modules=True)
        if trial.get("kind") == "uplink":
            self.request_restart("uplink nuovo non confermato: torno al precedente")
        elif self.uplink is not None:
            await self.uplink.radio_params_changed()
        self.state_changed()

    async def _restore_previous(self, trial: dict[str, Any], start_modules: bool) -> None:
        prev = trial.get("prev")
        failed = trial.get("rev")
        if not prev:
            self.trial = None
            return
        old = self.config
        new = NodeConfig.from_dict(prev, validate=False)
        if start_modules:
            changed = self._changed_modules(old, new)
            await self._stop_modules(changed)
            await self._start_modules(new, changed)
        write_json(self.data.config, prev)
        self.config = new
        self.trial = None
        try:
            self.data.trial.unlink()
        except FileNotFoundError:
            pass
        self.note_error(
            f"revisione {failed} non confermata entro {int(self.timing.radio_trial_s)} s: torno alla {new.rev}"
        )

    # --- comandi ------------------------------------------------------------

    async def handle_command(self, name: str, args: dict[str, Any] | None) -> tuple[str, str | None]:
        args = args or {}
        if name not in COMMAND_NAMES:
            return "rejected", f"comando {name!r} sconosciuto"
        if name == "reboot":
            self._spawn(self._reboot_later())
            return "done", None
        if name == "wifi_window":
            if self.config.uplink_type != "lora":
                return "rejected", "solo per i nodi con uplink lora"
            try:
                minutes = int(args.get("minutes", 15))
            except (TypeError, ValueError):
                return "rejected", "minuti non validi"
            minutes = max(1, min(120, minutes))
            await self.system.wifi(True)
            self._spawn(self._wifi_off_later(minutes * 60 * self.settings.interval_scale))
            return "done", f"WiFi acceso per {minutes} minuti"
        for module in self.modules.values():
            res = await module.command(name, args)
            if res is not None:
                self.state_changed()
                return res
        return "rejected", "modulo spento"

    async def _reboot_later(self) -> None:
        await asyncio.sleep(1.0 * min(1.0, self.settings.interval_scale * 10))
        try:
            await self.system.reboot()
        except RestartRequested as exc:
            self.request_restart(str(exc))

    async def _wifi_off_later(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        await self.system.wifi(False)
