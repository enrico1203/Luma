"""Riassume in una tabella Markdown i risultati di confronto.sh.

python3 tabella.py /tmp/luma-kt/risultati/*.json
"""

from __future__ import annotations

import json
import sys


def main(paths: list[str]) -> None:
    print(
        "| Prova | Scenario | GPU | rAF fps | rAF p95 ms | rAF max ms | entro 16,7 ms | "
        "DrawFrame p95 ms | DrawFrame max | persi | CPU Chromium % | °C |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for p in paths:
        with open(p) as f:
            d = json.load(f)
        fs = d["gpu"]["feature_status"]
        gpu = f"{fs.get('gpu_compositing', '?')}/{fs.get('rasterization', '?')}"
        for s in d["scenari"]:
            r = s["raf"]
            t = (s.get("trace") or {}).get("draw_frame") or {}
            temp = s.get("temp_c") or [None, None]
            print(
                f"| {d['label']} | {s['scenario']} | {gpu} | {r['fps']:.1f} | {r['p95_ms']:.1f} | {r['max_ms']:.1f} | "
                f"{r['entro_16_7_pct']:.1f}% | {t.get('p95_ms', '-')} | {t.get('max_ms', '-')} | "
                f"{r['persi_stimati']} | {s['cpu_chromium_pct_un_core']} | {temp[1]} |"
            )


if __name__ == "__main__":
    main(sys.argv[1:])
