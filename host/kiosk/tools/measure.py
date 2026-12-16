"""Misure del kiosk via DevTools: stato della GPU e tempi dei fotogrammi.

Uso (sul Pi, con Chromium avviato con --remote-debugging-port=9222):

    python3 measure.py --port 9222 --url http://127.0.0.1:8099/ --label host \
        --seconds 15 --scenarios fermo,css,pagine,tutto --trace --out risultati.json

Per ogni scenario apre la pagina di prova, aspetta che si assesti, poi:
- registra gli intervalli di requestAnimationFrame (thread principale);
- se --trace, registra una traccia e conta i fotogrammi disegnati dal
  compositore (`DrawFrame`) e quelli scartati (`DroppedFrame`, `PipelineReporter`);
- misura la CPU usata da tutti i processi di Chromium e la temperatura.
"""

from __future__ import annotations

import argparse
import base64
import itertools
import json
import os
import sys
import time
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cdp import CDP, wait_for_port  # noqa: E402

TRACE_CATEGORIES = [
    "devtools.timeline",
    "disabled-by-default-devtools.timeline.frame",
    "benchmark",
    "viz",
]


def chromium_pids() -> list[int]:
    out = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/cmdline", "rb") as f:
                # Chromium riscrive argv nei processi figli: unisce tutto con spazi.
                cmd = f.read().split(b"\0")[0].split(b" ")[0]
        except OSError:
            continue
        if cmd.endswith((b"/chromium", b"/chromium-browser", b"/chrome_crashpad_handler")) or cmd == b"chromium":
            out.append(int(d))
    return out


def cpu_ticks(pids: list[int]) -> dict[int, int]:
    t = {}
    for p in pids:
        try:
            with open(f"/proc/{p}/stat") as f:
                parts = f.read().rsplit(")", 1)[1].split()
            t[p] = int(parts[11]) + int(parts[12])
        except (OSError, IndexError, ValueError):
            pass
    return t


def temp_c() -> float | None:
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return int(f.read()) / 1000
    except OSError:
        return None


def gpu_info(port: int) -> dict[str, Any]:
    b = CDP.browser(port)
    try:
        info = b.call("SystemInfo.getInfo")
    finally:
        b.close()
    gpu = info.get("gpu", {})
    aux = gpu.get("auxAttributes", {})
    return {
        "feature_status": gpu.get("featureStatus", {}),
        "devices": [
            {k: d.get(k) for k in ("vendorString", "deviceString", "driverVendor", "driverVersion")}
            for d in gpu.get("devices", [])
        ],
        "gl_renderer": aux.get("glRenderer"),
        "gl_version": aux.get("glVersion"),
        "gl_implementation": aux.get("glImplementationParts") or aux.get("glImplementation"),
        "display_type": aux.get("displayType"),
        "workarounds": gpu.get("driverBugWorkarounds", []),
        "model": info.get("modelName"),
        "command_line": info.get("commandLine", ""),
    }


def stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {}
    s = sorted(values)

    def pct(p: float) -> float:
        return round(s[min(len(s) - 1, int(p * len(s)))], 2)

    period = 1000 / 60.04
    return {
        "n": len(s),
        "p50_ms": pct(0.5),
        "p95_ms": pct(0.95),
        "p99_ms": pct(0.99),
        "max_ms": round(s[-1], 2),
        "entro_16_7_pct": round(100 * sum(1 for x in s if x <= 17.7) / len(s), 1),
        "oltre_50_ms": sum(1 for x in s if x > 50),
        "persi_stimati": sum(max(0, round(x / period) - 1) for x in s),
    }


def run_trace(port: int, fn: Any) -> tuple[Any, dict[str, Any]]:
    b = CDP.browser(port)
    events: list[dict[str, Any]] = []

    def on(msg: dict[str, Any]) -> None:
        if msg.get("method") == "Tracing.dataCollected":
            events.extend(msg["params"]["value"])

    b.listeners.append(on)
    try:
        b.call(
            "Tracing.start",
            {
                "traceConfig": {"includedCategories": TRACE_CATEGORIES, "recordMode": "recordContinuously"},
                "transferMode": "ReportEvents",
            },
        )
        result = fn()
        b.call("Tracing.end")
        b.wait_event("Tracing.tracingComplete", timeout=60)
    finally:
        b.close()
    draws = sorted(e["ts"] for e in events if e.get("name") == "DrawFrame" and e.get("ph") in ("I", "i", "X", "B", "n"))
    dropped = sum(1 for e in events if e.get("name") == "DroppedFrame")
    states: dict[str, int] = {}
    for e in events:
        if e.get("name") == "PipelineReporter" and e.get("ph") in ("b", "X"):
            st = (e.get("args", {}).get("chrome_frame_reporter", {}) or {}).get("state")
            if st:
                states[st] = states.get(st, 0) + 1
    intervals = [(b2 - a) / 1000 for a, b2 in itertools.pairwise(draws)]
    return result, {
        "eventi": len(events),
        "draw_frame": stats(intervals),
        "dropped_frame": dropped,
        "pipeline_reporter": states,
    }


def measure_scenario(
    port: int, page: CDP, url: str, scenario: str, seconds: float, trace: bool, settle: float
) -> dict[str, Any]:
    sep = "&" if "?" in url else "?"
    page.call("Page.navigate", {"url": f"{url}{sep}scenario={scenario}"})
    time.sleep(settle)
    pids = chromium_pids()
    t0 = time.monotonic()
    c0 = cpu_ticks(pids)
    temp0 = temp_c()

    def raf() -> Any:
        return page.evaluate(f"window.lumaMisura({seconds})", timeout=seconds + 30)

    if trace:
        raf_result, trace_result = run_trace(port, raf)
    else:
        raf_result, trace_result = raf(), None
    dt = time.monotonic() - t0
    c1 = cpu_ticks(pids)
    hz = os.sysconf("SC_CLK_TCK")
    used = sum(c1.get(p, 0) - c0.get(p, 0) for p in c0) / hz
    for k, v in list(raf_result.items()):
        if isinstance(v, float):
            raf_result[k] = round(v, 2)
    return {
        "scenario": scenario,
        "raf": raf_result,
        "trace": trace_result,
        "cpu_chromium_pct_un_core": round(100 * used / dt, 1),
        "processi_chromium": len(pids),
        "temp_c": [temp0, temp_c()],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--url", default="http://127.0.0.1:8099/")
    ap.add_argument("--label", default="")
    ap.add_argument("--seconds", type=float, default=15)
    ap.add_argument("--settle", type=float, default=3)
    ap.add_argument("--scenarios", default="fermo,css,pagine,tutto")
    ap.add_argument("--trace", action="store_true")
    ap.add_argument("--screenshot", default="")
    ap.add_argument("--out", default="")
    ns = ap.parse_args()

    ver = wait_for_port(ns.port)
    out: dict[str, Any] = {
        "label": ns.label,
        "browser": ver.get("Browser"),
        "user_agent": ver.get("User-Agent"),
        "gpu": gpu_info(ns.port),
        "scenari": [],
    }
    page = CDP.page(ns.port)
    try:
        page.call("Page.enable")
        out["schermo"] = page.evaluate(
            "({w: screen.width, h: screen.height, iw: innerWidth, ih: innerHeight, dpr: devicePixelRatio})"
        )
        for sc in [s for s in ns.scenarios.split(",") if s]:
            r = measure_scenario(ns.port, page, ns.url, sc, ns.seconds, ns.trace, ns.settle)
            out["scenari"].append(r)
            print(json.dumps(r, ensure_ascii=False), file=sys.stderr)
        if ns.screenshot:
            page.call("Page.navigate", {"url": ns.url})
            time.sleep(2)
            shot = page.call("Page.captureScreenshot", {"format": "png"})
            with open(ns.screenshot, "wb") as f:
                f.write(base64.b64decode(shot["data"]))
    finally:
        page.close()
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if ns.out:
        with open(ns.out, "w") as f:
            f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
