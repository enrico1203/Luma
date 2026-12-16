"""Strumenti dell'agente, ricavati dallo schema OpenAPI dell'hub.

Il modello riceve l'elenco di tutte le operazioni e due strumenti: uno per
leggere i parametri di un'operazione, uno per chiamarla. Così una funzione
nuova dell'API è subito disponibile, senza spedire ogni volta 130 schemi.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

import httpx

from luma.core.permissions import Principal

if TYPE_CHECKING:
    from fastapi import FastAPI

PREFIX = "/api/v1"
PRINCIPAL_SCOPE = "luma.principal"
MAX_RESULT_CHARS = 8000

# Credenziali, accesso e file: non passano mai dal modello cloud.
EXCLUDED = re.compile(
    r"^(/auth|/api-keys|/setup(?!/places)|/agent|/health|/system/(backup|restore|tunnel)"
    r"|/settings/display-pin|/users/me/password|/connectors/[^/]+/secrets|/nodes/enroll(/|$)|/nodes/[^/]+/(video|clips)$"
    r"|/camera/([^/]+/(frame|webrtc)|clips/[^/]+/(video|thumbnail))$)"
)
# Modifiche che chiedono conferma, oltre a tutte le cancellazioni.
CONFIRMED = re.compile(r"^/(settings|users|sessions|system|connectors|nodes|routines|rooms|layouts)(/|$)")
# Azioni immediate dentro quei gruppi, senza effetti duraturi.
IMMEDIATE = re.compile(
    r"^/(connectors/[^/]+/(refresh|actions/send_(message|photo))|nodes/[^/]+/eink|system/display/(brightness|power)"
    r"|routines/goals/[^/]+/draft)$"
)

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "api_details",
            "description": "Parametri e corpo di una o più operazioni dell'API. Da usare prima di api_call "
            "se l'operazione ha un corpo che non conosci.",
            "parameters": {
                "type": "object",
                "required": ["operations"],
                "properties": {
                    "operations": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": 'Come nell\'elenco, per esempio "POST /routines"',
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "api_call",
            "description": "Esegue un'operazione dell'API con i permessi della persona che parla.",
            "parameters": {
                "type": "object",
                "required": ["method", "path", "summary"],
                "properties": {
                    "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
                    "path": {
                        "type": "string",
                        "description": "Percorso con i valori, per esempio /devices/led/commands",
                    },
                    "query": {"type": "object"},
                    "body": {"type": "object"},
                    "summary": {"type": "string", "description": "Cosa fa questa chiamata, in una frase breve"},
                },
            },
        },
    },
]


@dataclass(frozen=True)
class Operation:
    method: str
    path: str
    summary: str
    spec: dict[str, Any]
    pattern: re.Pattern[str]

    @property
    def id(self) -> str:
        return f"{self.method} {self.path}"


@dataclass(frozen=True)
class ApiCall:
    operation: Operation
    path: str
    query: dict[str, Any]
    body: dict[str, Any] | None
    summary: str

    @property
    def needs_confirmation(self) -> bool:
        if self.operation.method == "GET":
            return False
        if self.operation.method == "DELETE":
            return True
        return bool(CONFIRMED.match(self.path)) and not IMMEDIATE.match(self.path)

    def describe(self) -> dict[str, Any]:
        return {
            "operation": self.operation.summary,
            "summary": self.summary,
            "method": self.operation.method,
            "path": self.path,
            "body": self.body,
        }


class ToolError(Exception):
    """Errore da restituire al modello, che può correggersi."""


class _AsPrincipal:
    """Passa all'applicazione chi sta chiedendo, senza token. La chiave dello scope
    esiste solo dentro il processo: una richiesta HTTP non può impostarla."""

    def __init__(self, app: FastAPI, principal: Principal) -> None:
        self._app = app
        self._principal = principal

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        await self._app({**scope, PRINCIPAL_SCOPE: self._principal}, receive, send)


class ApiTools:
    def __init__(self, app: FastAPI) -> None:
        self._app = app
        schema = app.openapi()
        self._components = schema["components"]["schemas"]
        self.operations = [
            Operation(
                method=method.upper(),
                path=(path := full_path.removeprefix(PREFIX)),
                summary=spec.get("summary", ""),
                spec=spec,
                pattern=re.compile(re.sub(r"\\{\w+\\}", "[^/]+", re.escape(path))),
            )
            for full_path, methods in schema["paths"].items()
            for method, spec in methods.items()
            if not EXCLUDED.match(full_path.removeprefix(PREFIX))
        ]

    def index(self) -> str:
        return "\n".join(f"{op.id} — {op.summary}" for op in self.operations)

    # --- api_details -------------------------------------------------------

    def details(self, operations: list[str]) -> dict[str, Any]:
        by_id = {op.id: op for op in self.operations}
        return {name: self._describe(by_id[name]) if name in by_id else "operazione sconosciuta" for name in operations}

    def _describe(self, op: Operation) -> dict[str, Any]:
        out: dict[str, Any] = {"summary": op.summary}
        params = [p for p in op.spec.get("parameters", []) if p["in"] != "header"]
        if params:
            out["parameters"] = [{"name": p["name"], "in": p["in"], **self._resolve(p["schema"])} for p in params]
        if body := op.spec.get("requestBody"):
            out["body"] = self._resolve(body["content"]["application/json"]["schema"])
        return out

    def _resolve(self, node: Any) -> Any:
        """Espande i riferimenti, così ogni schema si legge da solo."""
        if isinstance(node, list):
            return [self._resolve(n) for n in node]
        if not isinstance(node, dict):
            return node
        if ref := node.get("$ref"):
            return self._resolve(self._components[ref.rsplit("/", 1)[-1]])
        return {k: self._resolve(v) for k, v in node.items() if not (k == "title" and isinstance(v, str))}

    # --- api_call ----------------------------------------------------------

    def parse_call(self, args: dict[str, Any]) -> ApiCall:
        method = str(args.get("method", "")).upper()
        path = "/" + str(args.get("path", "")).removeprefix(PREFIX).strip("/")
        if "?" in path or ".." in path or "%" in path:
            raise ToolError("Percorso non valido: i parametri di ricerca vanno in query")
        matches = [op for op in self.operations if op.method == method and op.pattern.fullmatch(path)]
        if not matches:
            raise ToolError(f"Operazione non disponibile: {method} {path}")
        # "/alarms/ringing" corrisponde anche a "/alarms/{alarm_id}": vince il percorso esatto
        operation = min(matches, key=lambda op: op.path.count("{"))
        return ApiCall(operation, path, args.get("query") or {}, args.get("body"), str(args.get("summary", "")))

    async def execute(self, call: ApiCall, principal: Principal) -> tuple[int, str]:
        """Stato HTTP e risposta, accorciata se è troppo lunga per il modello."""
        app = _AsPrincipal(self._app, replace(principal, via="Luma Agent", via_cookie=False))
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://hub") as http:
            response = await http.request(
                call.operation.method, PREFIX + call.path, params=call.query, json=call.body, timeout=60
            )
        text = response.text or "fatto"
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + "… (risposta accorciata: usa limit o filtri)"
        return response.status_code, text


def parse_arguments(raw: str) -> dict[str, Any]:
    try:
        args = json.loads(raw or "{}")
    except ValueError as exc:
        raise ToolError("Gli argomenti non sono JSON valido") from exc
    if not isinstance(args, dict):
        raise ToolError("Gli argomenti devono essere un oggetto JSON")
    return args
