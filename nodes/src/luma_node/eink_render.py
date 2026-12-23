"""Pagine dell'e-ink disegnate con Pillow su un'immagine monocromatica.

Pagine (piano, sezione 10): normale, stato, debug, abbinamento, errore. Le misure
sono relative alla dimensione dell'immagine, così il cambio di modello (H-08)
non richiede di riscrivere le pagine.
"""

from __future__ import annotations

import time
from functools import cache
from typing import Any

from PIL import Image, ImageDraw, ImageFont

__all__ = ["render_page", "LABELS", "format_uptime"]

BLACK = 0
WHITE = 255

LABELS = {
    "temperature": ("Temp.", "°C", 1),
    "humidity": ("Umidità", "%", 0),
    "pressure": ("Pressione", "hPa", 0),
    "illuminance": ("Luce", "lx", 0),
    "uv_index": ("UV", "", 1),
    "voc_index": ("VOC", "", 0),
}


@cache
def _font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size)  # il carattere di Pillow non ha le lettere accentate
    except OSError:
        pass
    try:
        return ImageFont.load_default(size=size)
    except (TypeError, OSError):  # Pillow senza FreeType
        return ImageFont.load_default()


def format_uptime(seconds: float | int | None) -> str:
    if seconds is None:
        return "-"
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    if d:
        return f"{d} g {h} h"
    if h:
        return f"{h} h {m} min"
    return f"{m} min"


def _time(ts: float | None) -> str:
    if not ts:
        return "-"
    return time.strftime("%H:%M", time.localtime(ts))


def _fmt_value(name: str, value: Any) -> str:
    _, unit, digits = LABELS.get(name, (name, "", 1))
    try:
        text = f"{float(value):.{digits}f}".replace(".", ",")
    except (TypeError, ValueError):
        text = str(value)
    return f"{text} {unit}".strip()


def _fit(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> str:
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"


def render_page(page: str, info: dict[str, Any], width: int = 250, height: int = 122) -> Image.Image:
    img = Image.new("1", (width, height), WHITE)
    draw = ImageDraw.Draw(img)
    match page:
        case "pairing":
            _pairing(draw, info, width, height)
        case "error":
            _error(draw, info, width, height)
        case "status":
            _status(draw, info, width, height)
        case "debug":
            _debug(draw, info, width, height)
        case _:
            _normal(draw, info, width, height)
    return img


def _header(draw: ImageDraw.ImageDraw, title: str, right: str, width: int, height: int) -> int:
    size = max(10, height // 9)
    f = _font(size)
    pad = max(2, width // 60)
    draw.text((pad, pad), _fit(draw, title, f, width * 2 // 3), font=f, fill=BLACK)
    if right:
        w = draw.textlength(right, font=f)
        draw.text((width - pad - w, pad), right, font=f, fill=BLACK)
    y = pad + size + 3
    draw.line((0, y, width, y), fill=BLACK)
    return y + 3


def _normal(draw, info, width, height) -> None:
    y = _header(draw, info.get("name") or "LUMA", _time(info.get("now")), width, height)
    values: dict[str, Any] = info.get("values") or {}
    pad = max(2, width // 60)
    if not values:
        f = _font(max(10, height // 8))
        draw.text((pad, y + 4), "Nessuna lettura", font=f, fill=BLACK)
    else:
        items = list(values.items())[:6]
        cols = 2 if len(items) > 1 else 1
        rows = (len(items) + cols - 1) // cols
        footer = max(10, height // 10) + 4
        cell_h = max(12, (height - y - footer) // max(rows, 1))
        big = _font(max(10, min(cell_h * 5 // 9, height // 5)))
        small = _font(max(8, cell_h // 3))
        cell_w = width // cols
        for i, (name, value) in enumerate(items):
            cx = (i % cols) * cell_w + pad
            cy = y + (i // cols) * cell_h
            label = LABELS.get(name, (name,))[0]
            draw.text((cx, cy), label, font=small, fill=BLACK)
            draw.text(
                (cx, cy + cell_h // 3), _fit(draw, _fmt_value(name, value), big, cell_w - 2 * pad), font=big, fill=BLACK
            )
    f = _font(max(8, height // 10))
    status = f"Ultimo invio {_time(info.get('last_sent_ts'))}"
    if info.get("pending"):
        status += f" · {info['pending']} in attesa"
    draw.text((pad, height - max(8, height // 10) - 3), _fit(draw, status, f, width - 2 * pad), font=f, fill=BLACK)


def _status(draw, info, width, height) -> None:
    y = _header(draw, info.get("name") or "LUMA", f"agg. {_time(info.get('now'))}", width, height)
    pad = max(2, width // 60)
    size = max(9, height // 9)
    f = _font(size)
    peers = info.get("peers") or []
    ip = info.get("wifi_ip")
    rows = [
        ("WiFi", bool(ip), ip or "non collegato"),
        ("Hub", bool(info.get("hub")), _hub_text(info)),
        ("Radio", *_radio_text(info.get("radio"), peers)),
    ]
    for label, ok, text in rows:
        draw.text((pad, y), label, font=f, fill=BLACK)
        x = pad + width // 6
        text = _fit(draw, text, f, width - x - 2 * pad)
        if ok is False:  # un guasto si vede in negativo
            draw.rectangle((x - 3, y, x + draw.textlength(text, font=f) + 3, y + size + 2), fill=BLACK)
        draw.text((x, y), text, font=f, fill=WHITE if ok is False else BLACK)
        y += size + 4
    draw.line((0, y, width, y), fill=BLACK)
    y += 3
    values = next((p["values"] for p in peers if p["online"] and p["values"]), None)
    if not values:
        draw.text((pad, y + 4), "Nessun dato via radio", font=f, fill=BLACK)
        return
    left, cell_h = width * 5 // 9, (height - y) // 3  # a sinistra c'è la pressione, più lunga
    f = _font(max(8, min(cell_h - 3, height // 10)))
    for i, (name, value) in enumerate(list(values.items())[:6]):
        text = f"{LABELS.get(name, (name,))[0]} {_fmt_value(name, value)}"
        x, room = (pad, left - pad) if i % 2 == 0 else (left, width - left - pad)
        draw.text((x, y + (i // 2) * cell_h), _fit(draw, text, f, room), font=f, fill=BLACK)


def _hub_text(info: dict[str, Any]) -> str:
    if not info.get("hub"):
        return "non raggiungibile"
    return "collegato via Tailscale" if info.get("tailscale") else "collegato"


def _radio_text(module: str | None, peers: list[dict[str, Any]]) -> tuple[bool | None, str]:
    """Esito e testo della riga Radio. None: non si sa ancora."""
    if module == "error":
        return False, "modulo guasto"
    if lost := [p["name"] for p in peers if p["online"] is False]:
        return False, f"persa: {', '.join(lost)}"
    if not peers:
        return None, "nessun nodo"
    if waiting := [p["name"] for p in peers if p["online"] is None]:
        return None, f"in attesa di {', '.join(waiting)}"
    peer = peers[0]
    signal = f" ({peer['rssi']} dBm)" if peer.get("rssi") is not None else ""
    return True, ", ".join(p["name"] for p in peers) + (signal if len(peers) == 1 else "")


def _debug(draw, info, width, height) -> None:
    y = _header(draw, f"Debug · {info.get('name') or '-'}", info.get("node_id") or "", width, height)
    uplink = info.get("uplink") or "-"
    addr = info.get("ip") or ("solo LoRa" if uplink == "lora" else "-")
    signal = "-"
    if info.get("rssi") is not None:
        signal = f"{info['rssi']} dBm"
        if info.get("snr") is not None:
            signal += f" / {info['snr']} dB"
    lines = [
        f"IP: {addr}",
        f"Uplink: {uplink}   Segnale: {signal}",
        f"Ultimo confermato: {_time(info.get('last_ack_ts'))}",
        f"Versione {info.get('version') or '-'} · rev {info.get('rev') or '-'}",
        f"Acceso da {format_uptime(info.get('uptime_s'))}",
        f"Errore: {info.get('last_error') or 'nessuno'}",
    ]
    avail = height - y - 2
    size = max(8, min(height // 9, avail // len(lines) - 1))
    f = _font(size)
    pad = max(2, width // 60)
    for i, line in enumerate(lines):
        draw.text((pad, y + i * (size + 1)), _fit(draw, line, f, width - 2 * pad), font=f, fill=BLACK)


def _pairing(draw, info, width, height) -> None:
    y = _header(draw, "Abbinamento", info.get("hub") or "", width, height)
    code = str(info.get("code") or "------")
    spaced = f"{code[:3]} {code[3:]}"
    pad = max(2, width // 60)
    size = max(12, height // 3)
    f = _font(size)
    while size > 12 and draw.textlength(spaced, font=f) > width - 2 * pad:
        size -= 2
        f = _font(size)
    w = draw.textlength(spaced, font=f)
    draw.text(((width - w) / 2, y + 4), spaced, font=f, fill=BLACK)
    small = _font(max(8, height // 11))
    hint = info.get("hint") or "Conferma il codice sul display o nella console"
    draw.text(
        (pad, height - max(8, height // 11) - 4), _fit(draw, hint, small, width - 2 * pad), font=small, fill=BLACK
    )


def _error(draw, info, width, height) -> None:
    y = _header(draw, "Errore", info.get("name") or "", width, height)
    pad = max(2, width // 60)
    size = max(9, height // 9)
    f = _font(size)
    text = info.get("last_error") or "Errore sconosciuto"
    # a capo semplice per parole
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=f) <= width - 2 * pad:
            line = trial
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    max_lines = max(1, (height - y - 2) // (size + 2))
    for i, line in enumerate(lines[:max_lines]):
        draw.text((pad, y + i * (size + 2)), _fit(draw, line, f, width - 2 * pad), font=f, fill=BLACK)
