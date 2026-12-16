"""Stato di una striscia WLED e applicazione dei comandi, senza rete.

Riproduce il sottoinsieme dell'API di WLED che LUMA usa via MQTT
(contracts/mqtt.md): JSON su ``<topic>/api``, comandi brevi su ``<topic>`` e
colore su ``<topic>/col``. Le risposte sono quelle che WLED pubblica: ``g``
(luminosità), ``c`` (colore) e ``v`` (stato XML).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from importlib import resources
from typing import Any
from urllib.parse import parse_qsl
from xml.sax.saxutils import escape

MAX_SEGMENTS = 1


def load_effects(path: str | None = None) -> list[dict[str, Any]]:
    """Elenco degli effetti ``[{"id": 0, "name": "Solid"}, ...]``."""
    if path:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    else:
        data = json.loads(resources.files("sim_wled").joinpath("effects.json").read_text("utf-8"))
    effects = data["effects"] if isinstance(data, dict) else data
    return sorted(({"id": int(e["id"]), "name": str(e["name"])} for e in effects), key=lambda e: e["id"])


def _clamp(value: Any, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(value)))


def _parse_color(value: Any) -> list[int] | None:
    """Accetta [r,g,b], [r,g,b,w], "RRGGBB", "#RRGGBB"."""
    if isinstance(value, list) and len(value) >= 3:
        return [_clamp(v, 0, 255) for v in value[:3]]
    if isinstance(value, str):
        s = value.strip().lstrip("#")
        if len(s) == 8:  # WWRRGGBB di WLED: il bianco si ignora
            s = s[2:]
        if len(s) == 6:
            try:
                return [int(s[i : i + 2], 16) for i in (0, 2, 4)]
            except ValueError:
                return None
    return None


@dataclass
class Segment:
    col: list[list[int]] = field(default_factory=lambda: [[255, 160, 80], [0, 0, 0], [0, 0, 0]])
    fx: int = 0
    sx: int = 128
    ix: int = 128
    pal: int = 0
    on: bool = True
    bri: int = 255

    def as_json(self, seg_id: int, length: int) -> dict[str, Any]:
        return {
            "id": seg_id,
            "start": 0,
            "stop": length,
            "len": length,
            "on": self.on,
            "bri": self.bri,
            "col": [list(c) for c in self.col],
            "fx": self.fx,
            "sx": self.sx,
            "ix": self.ix,
            "pal": self.pal,
        }


@dataclass
class WledState:
    name: str = "LUMA LED"
    led_count: int = 60
    on: bool = False
    bri: int = 128
    transition: int = 7
    ps: int = -1
    effects: list[dict[str, Any]] = field(default_factory=list)
    seg: list[Segment] = field(default_factory=lambda: [Segment()])
    version: str = "0.15.0-sim"

    # --- comandi ---------------------------------------------------------

    @property
    def effect_ids(self) -> set[int]:
        return {e["id"] for e in self.effects}

    def apply_json(self, cmd: dict[str, Any]) -> bool:
        """Applica un comando JSON di WLED. Restituisce True se lo stato cambia."""
        before = self.snapshot()
        if "on" in cmd:
            self.on = (not self.on) if cmd["on"] == "t" else bool(cmd["on"])
        if "bri" in cmd:
            bri = _clamp(cmd["bri"], 0, 255)
            if bri == 0:
                self.on = False
            else:
                self.bri = bri
        if "transition" in cmd:
            self.transition = _clamp(cmd["transition"], 0, 65535)
        if "ps" in cmd:
            self.ps = _clamp(cmd["ps"], -1, 250)
        seg_cmd = cmd.get("seg")
        if isinstance(seg_cmd, dict):
            seg_cmd = [seg_cmd]
        if isinstance(seg_cmd, list):
            for i, s in enumerate(seg_cmd):
                if not isinstance(s, dict):
                    continue
                idx = _clamp(s.get("id", i), 0, 31)
                if idx >= len(self.seg):
                    continue  # la striscia simulata ha un solo segmento
                self._apply_segment(self.seg[idx], s)
        return self.snapshot() != before

    def _apply_segment(self, seg: Segment, s: dict[str, Any]) -> None:
        if "col" in s and isinstance(s["col"], list):
            for slot, value in enumerate(s["col"][:3]):
                color = _parse_color(value)
                if color is not None:
                    seg.col[slot] = color
        if "fx" in s:
            fx = s["fx"]
            if fx == "r":
                ids = sorted(self.effect_ids) or [0]
                fx = ids[(seg.fx + 7) % len(ids)]
            fx = int(fx)
            # WLED ignora un effetto che non esiste.
            if not self.effects or fx in self.effect_ids:
                seg.fx = fx
        for key in ("sx", "ix", "pal"):
            if key in s:
                setattr(seg, key, _clamp(s[key], 0, 255))
        if "on" in s:
            seg.on = (not seg.on) if s["on"] == "t" else bool(s["on"])
        if "bri" in s:
            seg.bri = _clamp(s["bri"], 0, 255)

    def apply_http_api(self, query: str) -> bool:
        """Applica la vecchia API HTTP di WLED (``T=1&A=128&R=255``)."""
        before = self.snapshot()
        params = dict(parse_qsl(query.lstrip("?&"), keep_blank_values=True))
        seg = self.seg[0]
        if "T" in params:
            t = params["T"]
            self.on = (not self.on) if t == "2" else t == "1"
        if "A" in params:
            self.apply_json({"bri": params["A"]})
        rgb = list(seg.col[0])
        for i, key in enumerate(("R", "G", "B")):
            if key in params:
                rgb[i] = _clamp(params[key], 0, 255)
        seg.col[0] = rgb
        if "FX" in params:
            self._apply_segment(seg, {"fx": int(params["FX"])})
        if "SX" in params:
            seg.sx = _clamp(params["SX"], 0, 255)
        if "IX" in params:
            seg.ix = _clamp(params["IX"], 0, 255)
        if "FP" in params:
            seg.pal = _clamp(params["FP"], 0, 255)
        return self.snapshot() != before

    def apply_api_payload(self, payload: str) -> bool:
        """Contenuto di ``<topic>/api``: JSON se inizia con ``{`` o ``[``, altrimenti API HTTP."""
        text = payload.strip()
        if text.startswith(("{", "[")):
            cmd = json.loads(text)
            if not isinstance(cmd, dict):
                raise ValueError("comando JSON non valido")
            return self.apply_json(cmd)
        return self.apply_http_api(text)

    def apply_topic_command(self, payload: str) -> bool:
        """Contenuto di ``<topic>``: ON, OFF, T (inverti) oppure una luminosità."""
        text = payload.strip().upper()
        if text == "ON":
            return self.apply_json({"on": True})
        if text == "OFF":
            return self.apply_json({"on": False})
        if text == "T":
            return self.apply_json({"on": "t"})
        if text.isdigit():
            bri = int(text)
            if bri == 0:
                return self.apply_json({"on": False})
            return self.apply_json({"on": True, "bri": bri})
        raise ValueError(f"comando sconosciuto: {payload!r}")

    def apply_color_command(self, payload: str) -> bool:
        color = _parse_color(payload)
        if color is None:
            raise ValueError(f"colore non valido: {payload!r}")
        return self.apply_json({"seg": [{"col": [color]}]})

    # --- uscite ----------------------------------------------------------

    def snapshot(self) -> tuple[Any, ...]:
        s = self.seg[0]
        return (
            self.on,
            self.bri,
            self.transition,
            self.ps,
            tuple(map(tuple, s.col)),
            s.fx,
            s.sx,
            s.ix,
            s.pal,
            s.on,
            s.bri,
        )

    @property
    def effective_bri(self) -> int:
        return self.bri if self.on else 0

    def color_hex(self) -> str:
        r, g, b = self.seg[0].col[0]
        return f"#{r:02X}{g:02X}{b:02X}"

    def effect_name(self, fx: int | None = None) -> str:
        fx = self.seg[0].fx if fx is None else fx
        for e in self.effects:
            if e["id"] == fx:
                return str(e["name"])
        return f"Effetto {fx}"

    def state_json(self) -> dict[str, Any]:
        return {
            "on": self.on,
            "bri": self.bri,
            "transition": self.transition,
            "ps": self.ps,
            "pl": -1,
            "nl": {"on": False, "dur": 60, "mode": 1, "tbri": 0},
            "udpn": {"send": False, "recv": True},
            "lor": 0,
            "mainseg": 0,
            "seg": [s.as_json(i, self.led_count) for i, s in enumerate(self.seg)],
        }

    def info_json(self) -> dict[str, Any]:
        return {
            "ver": self.version,
            "name": self.name,
            "brand": "WLED",
            "product": "LUMA simulatore",
            "leds": {"count": self.led_count, "rgbw": False, "fps": 42, "maxseg": MAX_SEGMENTS},
            "fxcount": len(self.effects),
            "palcount": 1,
            "arch": "sim",
            "live": False,
        }

    def xml(self) -> str:
        """Stato XML come lo pubblica WLED su ``<topic>/v``."""
        s = self.seg[0]
        prim, sec = s.col[0], s.col[1]
        parts = [f"<ac>{self.effective_bri}</ac>"]
        parts += [f"<cl>{v}</cl>" for v in prim]
        parts += [f"<cs>{v}</cs>" for v in sec]
        parts += [
            "<ns>0</ns>",
            "<nr>1</nr>",
            "<nl>0</nl>",
            "<nf>1</nf>",
            "<nd>60</nd>",
            "<nt>0</nt>",
            f"<fx>{s.fx}</fx>",
            f"<sx>{s.sx}</sx>",
            f"<ix>{s.ix}</ix>",
            f"<fp>{s.pal}</fp>",
            "<wv>-1</wv>",
            "<ws>0</ws>",
            f"<ps>{max(self.ps, 0)}</ps>",
            "<cy>0</cy>",
            f"<ds>{escape(self.name)}</ds>",
            "<ss>0</ss>",
        ]
        return '<?xml version="1.0" ?><vs>' + "".join(parts) + "</vs>"

    def mqtt_outputs(self) -> dict[str, str]:
        """Sottotopic e contenuto da pubblicare dopo ogni cambio."""
        return {"g": str(self.effective_bri), "c": self.color_hex(), "v": self.xml()}
