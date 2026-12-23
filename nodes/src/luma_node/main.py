"""Avvio di ``luma-node``.

::

    luma-node                 avvia il nodo (abbinamento al primo avvio)
    luma-node --config FILE   file di impostazioni diverso da /etc/luma-node/node.toml
    luma-node status          identità (senza segreti) e configurazione attiva
    luma-node render PAGINA FILE.png   disegna una pagina dell'e-ink con dati di prova
    luma-node forget --yes    dimentica l'abbinamento (servirà un nuovo codice)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import signal
import sys

from . import __version__
from .drivers.eink import EinkDisplay
from .drivers.factory import Drivers
from .eink_render import render_page
from .enroll import EnrollClient, EnrollRejected, discover_hub
from .identity import Identity, identity_from_preset, load_identity, save_identity
from .runtime import NodeRuntime
from .settings import Settings
from .storage import DataDir, read_json, write_json
from .system import RealSystem, SimSystem, System

log = logging.getLogger("luma_node")

__all__ = ["main", "run_node", "enroll_flow"]


async def enroll_flow(settings: Settings, data: DataDir, drivers: Drivers, system: System) -> Identity:
    display = None
    try:
        display = drivers.eink()
        display.open()
    except Exception as exc:
        log.warning("e-ink non disponibile per l'abbinamento: %s", exc)
        display = None
    try:
        return await _enroll(settings, data, system, display)
    finally:
        if display:  # i pin servono al modulo e-ink, che parte subito dopo
            await asyncio.to_thread(display.close)


async def _enroll(settings: Settings, data: DataDir, system: System, display: EinkDisplay | None) -> Identity:
    hub = None
    delay = 5.0
    while hub is None:
        hub = await discover_hub(settings.hub_url)
        if hub is None:
            log.warning("hub non trovato: riprovo tra %.0f s", delay)
            if display:
                img = render_page(
                    "error",
                    {"name": "Abbinamento", "last_error": "Hub non trovato nella rete locale"},
                    display.width,
                    display.height,
                )
                await asyncio.to_thread(display.show, img)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)

    async def show(code: str) -> None:
        if display:
            img = render_page("pairing", {"code": code, "hub": hub.split("//")[-1][:24]}, display.width, display.height)
            await asyncio.to_thread(display.show, img)

    client = EnrollClient(hub, settings.hardware or system.hardware(), __version__, system.mac_hint())
    creds = await client.run(show)
    identity = Identity(creds.node_id, creds.mqtt, creds.lora, hub, creds.api_token)
    save_identity(data, identity)
    if creds.config:
        write_json(data.config, creds.config)
    log.info("abbinato come %s", identity.node_id)
    return identity


async def run_node(
    settings: Settings,
    stop: asyncio.Event | None = None,
    drivers: Drivers | None = None,
    system: System | None = None,
    mqtt_factory=None,
) -> None:
    data = DataDir(settings.data_dir)
    system = system or (SimSystem() if settings.simulated else RealSystem(settings.wifi_off))
    drivers = drivers or Drivers(settings)
    stop = stop or asyncio.Event()
    identity = load_identity(data)
    if identity is None and settings.preset_identity:
        identity, cfg = identity_from_preset(settings.preset_identity)
        save_identity(data, identity)
        if cfg and not data.config.exists():
            write_json(data.config, cfg)
    if identity is None:
        try:
            identity = await enroll_flow(settings, data, drivers, system)
        except EnrollRejected as exc:
            log.error("%s", exc)
            return
    while not stop.is_set():
        rt = NodeRuntime(settings, identity, data, drivers, system, mqtt_factory=mqtt_factory)
        await rt.start()
        log.info("nodo %s avviato: uplink %s, revisione %s", identity.node_id, rt.config.uplink_type, rt.config.rev)
        run_task = asyncio.create_task(rt.run())
        stop_task = asyncio.create_task(stop.wait())
        done, _ = await asyncio.wait({run_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)
        for t in (run_task, stop_task):
            if t not in done:
                t.cancel()
        await rt.stop()
        identity = rt.identity  # può avere ricevuto le credenziali radio
        if run_task in done and not stop.is_set():
            log.info("ripartenza: %s", run_task.result())
            await asyncio.sleep(0.5)


def _cmd_status(settings: Settings) -> int:
    data = DataDir(settings.data_dir)
    ident = read_json(data.identity)
    if ident:
        if ident.get("mqtt"):
            ident["mqtt"]["password"] = "***"
        if ident.get("lora"):
            ident["lora"]["key_b64"] = "***"
    out = {"version": __version__, "identity": ident, "config": read_json(data.config), "trial": read_json(data.trial)}
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


def _cmd_render(settings: Settings, page: str, path: str) -> int:
    info = {
        "name": "Giardino",
        "node_id": "n2",
        "now": None,
        "uplink": "lora",
        "version": __version__,
        "rev": 12,
        "uptime_s": 7380,
        "rssi": -97,
        "snr": 6.5,
        "code": "482913",
        "last_error": "nessun errore",
        "wifi_ip": "192.0.2.10",
        "hub": True,
        "tailscale": True,
        "radio": "ok",
        "peers": [
            {
                "name": "Esterno",
                "online": True,
                "rssi": -87,
                "values": {
                    "temperature": 7.4,
                    "humidity": 81.2,
                    "pressure": 1016.3,
                    "illuminance": 5400,
                    "uv_index": 0.4,
                    "voc_index": 104,
                },
            }
        ],
        "values": {"temperature": 7.4, "humidity": 81.2, "pressure": 1016.3, "illuminance": 5400, "voc_index": 104},
    }
    import time

    info["now"] = info["last_sent_ts"] = info["last_ack_ts"] = time.time()
    img = render_page(page, info, settings.eink_width, settings.eink_height)
    img.save(path)
    print(path)
    return 0


def _cmd_forget(settings: Settings, yes: bool) -> int:
    data = DataDir(settings.data_dir)
    if not yes:
        print("Questo cancella identità, credenziali e configurazione del nodo. Ripeti con --yes per confermare.")
        return 1
    for p in (data.identity, data.config, data.config_prev, data.trial):
        if p.exists():
            p.unlink()
    print("Abbinamento dimenticato: al prossimo avvio il nodo mostrerà un nuovo codice.")
    return 0


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="luma-node", description="Programma dei nodi LUMA")
    ap.add_argument("--config", help="file di impostazioni (predefinito /etc/luma-node/node.toml)")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("run")
    sub.add_parser("status")
    r = sub.add_parser("render")
    r.add_argument("page", choices=["normal", "status", "debug", "pairing", "error"])
    r.add_argument("path")
    f = sub.add_parser("forget")
    f.add_argument("--yes", action="store_true")
    args = ap.parse_args(argv)
    settings = Settings.load(args.config)
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if args.cmd == "status":
        sys.exit(_cmd_status(settings))
    if args.cmd == "render":
        sys.exit(_cmd_render(settings, args.page, args.path))
    if args.cmd == "forget":
        sys.exit(_cmd_forget(settings, args.yes))

    async def runner() -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop.set)
            except NotImplementedError:  # pragma: no cover
                pass
        await run_node(settings, stop)

    asyncio.run(runner())


if __name__ == "__main__":
    main()
