"""Client per i modelli con un'API compatibile con OpenAI (D-20), con risposte in streaming."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from luma.errors import LumaError

TIMEOUT = httpx.Timeout(10, read=90)


class ChatModel:
    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._model = model

    async def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[str | dict[str, Any]]:
        """Restituisce i pezzi di testo man mano e, per ultimo, il messaggio completo."""
        body = {"model": self._model, "messages": messages, "tools": tools, "stream": True}
        text, reasoning = "", ""
        calls: dict[int, dict[str, Any]] = {}
        try:
            async with (
                httpx.AsyncClient(timeout=TIMEOUT, headers=self._headers) as http,
                http.stream("POST", f"{self._base_url}/chat/completions", json=body) as response,
            ):
                if response.is_error:
                    await response.aread()
                    raise provider_error(response)
                async for line in response.aiter_lines():
                    if not line.startswith("data:") or line.endswith("[DONE]"):
                        continue
                    choices = json.loads(line[5:]).get("choices")
                    if not choices:  # l'ultimo pezzo può contenere solo i consumi
                        continue
                    delta = choices[0].get("delta") or {}
                    if piece := delta.get("content"):
                        text += piece
                        yield piece
                    reasoning += delta.get("reasoning_content") or ""
                    for part in delta.get("tool_calls") or []:
                        _merge_call(calls, part)
        except (httpx.HTTPError, ValueError) as exc:
            raise LumaError("agent_provider_unreachable", details={"reason": type(exc).__name__}) from exc

        message: dict[str, Any] = {"role": "assistant", "content": text}
        if reasoning:  # i modelli che ragionano lo rivogliono durante le chiamate agli strumenti
            message["reasoning_content"] = reasoning
        if calls:
            message["tool_calls"] = [calls[i] for i in sorted(calls)]
        yield message

    async def models(self) -> list[str]:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, headers=self._headers) as http:
                response = await http.get(f"{self._base_url}/models")
            if response.is_error:
                raise provider_error(response)
            return sorted(m["id"] for m in response.json()["data"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise LumaError("agent_provider_unreachable", details={"reason": type(exc).__name__}) from exc


def _merge_call(calls: dict[int, dict[str, Any]], part: dict[str, Any]) -> None:
    """Una chiamata a uno strumento arriva a pezzi: nome nel primo, argomenti in quelli dopo."""
    index = part.get("index", 0)
    call = calls.setdefault(index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
    call["id"] = part.get("id") or call["id"] or f"call_{index}"
    function = part.get("function") or {}
    call["function"]["name"] += function.get("name") or ""
    call["function"]["arguments"] += function.get("arguments") or ""


def provider_error(response: httpx.Response) -> LumaError:
    if response.status_code in (401, 403):
        return LumaError("agent_key_rejected")
    if response.status_code == 429:
        return LumaError("agent_provider_busy")
    return LumaError("agent_provider_error", details={"status": response.status_code, "body": response.text[:300]})
