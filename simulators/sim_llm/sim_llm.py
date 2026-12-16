"""Modello AI finto con un'API compatibile con OpenAI, per provare Luma Agent senza chiave.

Riconosce poche frasi e risponde con le stesse chiamate che farebbe un modello
vero. Dopo l'esito di uno strumento risponde con una frase e si ferma.

    python sim_llm.py [porta]
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MODEL = "sim-luma"


def api(method: str, path: str, summary: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"method": method, "path": path, "summary": summary, **({"body": body} if body is not None else {})}


def command(value: bool) -> dict[str, Any]:
    verb = "Accendo" if value else "Spengo"
    return api("POST", "/devices/led/commands", f"{verb} la striscia LED", {"capability": "switch", "value": value})


GOODNIGHT = {
    "name": "Buonanotte",
    "definition": {
        "triggers": [{"type": "time", "params": {"at": "23:00"}}],
        "actions": [{"type": "device_command", "params": {"device_id": "led", "capability": "switch", "value": False}}],
    },
}

# parole che devono esserci tutte -> chiamata
PHRASES: list[tuple[tuple[str, ...], dict[str, Any]]] = [
    (("routine",), api("POST", "/routines", "Creo la routine Buonanotte, che spegne la striscia alle 23", GOODNIGHT)),
    (("tema", "scuro"), api("PATCH", "/settings", "Imposto il tema scuro", {"display": {"theme": "dark"}})),
    (("accendi",), command(True)),
    (("spegni",), command(False)),
    (("meteo",), api("GET", "/connectors/weather/data", "Leggo il meteo")),
    (
        ("foto", "telegram"),
        api("POST", "/connectors/telegram/actions/send_photo", "Mando la foto", {"params": {"text": "Ingresso"}}),
    ),
]


def reply(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Messaggio del modello: testo oppure una chiamata a uno strumento."""
    last = messages[-1]
    if last["role"] == "tool":
        text = last["content"]
        if text.startswith("HTTP 2"):
            return {"content": "Fatto."}
        return {"content": f"Non è riuscito: {text[:120]}"}
    phrase = last["content"].lower()
    for words, args in PHRASES:
        if all(w in phrase for w in words):
            call = {
                "index": 0,
                "id": f"call_{len(messages)}",
                "type": "function",
                "function": {"name": "api_call", "arguments": json.dumps(args, ensure_ascii=False)},
            }
            return {"tool_calls": [call]}
    return {"content": "Sono il modello di prova: capisco solo poche frasi, per esempio “accendi la striscia”."}


def chunks(message: dict[str, Any]) -> list[dict[str, Any]]:
    """Spezza la risposta come fa lo streaming vero."""
    if calls := message.get("tool_calls"):
        call = calls[0]
        arguments = call["function"]["arguments"]
        half = len(arguments) // 2
        head = {**call, "function": {"name": call["function"]["name"], "arguments": arguments[:half]}}
        return [{"tool_calls": [head]}, {"tool_calls": [{"index": 0, "function": {"arguments": arguments[half:]}}]}]
    return [{"content": word + " "} for word in message["content"].split()]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path.endswith("/models"):
            self._json({"data": [{"id": MODEL}]})
        else:
            self._json({"ok": True})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for delta in chunks(reply(body["messages"])):
            self._event({"choices": [{"delta": delta}]})
        self._event({"choices": [], "usage": {"total_tokens": 0}})
        self.wfile.write(b"data: [DONE]\n\n")

    def _event(self, data: dict[str, Any]) -> None:
        self.wfile.write(f"data: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
        self.wfile.flush()

    def _json(self, data: dict[str, Any]) -> None:
        payload = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        return None


def serve(port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("0.0.0.0", port), Handler)


if __name__ == "__main__":
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8092).serve_forever()
