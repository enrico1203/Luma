"""Raccolta differenziata: giorni fissi, eccezioni e, se c'è, il calendario ICS del gestore."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from typing import Any

from luma.connectors.base import Connector, ConnectorManifest
from luma.connectors.ical import read_events
from luma.connectors.registry import register_connector_type

DAYS_AHEAD = 28
DATE = r"^\d{4}-\d{2}-\d{2}$"
WEEKDAYS = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]


def collections(config: dict[str, Any], start: date, days: int) -> dict[date, list[str]]:
    """Giorno -> rifiuti, dalle regole ricorrenti e dalle eccezioni."""
    out: dict[date, list[str]] = {}
    for offset in range(days):
        day = start + timedelta(days=offset)
        types = [r["type"] for r in config["rules"] if _applies(r, day)]
        if types:
            out[day] = types
    for exception in config["exceptions"]:
        day = date.fromisoformat(exception["date"])
        if start <= day < start + timedelta(days=days):
            out[day] = exception["types"]
    return {day: types for day, types in sorted(out.items()) if types}


def _applies(rule: dict[str, Any], day: date) -> bool:
    if WEEKDAYS[day.weekday()] not in rule["days"]:
        return False
    first = rule.get("from")
    if not first:
        return True
    start = date.fromisoformat(first)
    if day < start:
        return False
    weeks = (day - timedelta(days=day.weekday()) - (start - timedelta(days=start.weekday()))).days // 7
    return weeks % rule.get("every_weeks", 1) == 0


@register_connector_type
class WasteConnector(Connector):
    manifest = ConnectorManifest(
        type="waste",
        name="Raccolta differenziata",
        description="I giorni di raccolta del tuo comune, da regole fisse o da un calendario ICS.",
        config_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "rules": {
                    "type": "array",
                    "title": "Giorni di raccolta",
                    "default": [],
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type", "days"],
                        "properties": {
                            "type": {"type": "string", "title": "Rifiuto", "minLength": 2, "maxLength": 32},
                            "days": {
                                "type": "array",
                                "title": "Giorni",
                                "minItems": 1,
                                "items": {"type": "string", "enum": WEEKDAYS},
                            },
                            "every_weeks": {
                                "type": "integer",
                                "title": "Ogni quante settimane",
                                "minimum": 1,
                                "maximum": 8,
                                "default": 1,
                            },
                            "from": {
                                "type": "string",
                                "format": "date",
                                "title": "A partire dal",
                                "pattern": DATE,
                            },
                        },
                    },
                },
                "exceptions": {
                    "type": "array",
                    "title": "Eccezioni",
                    "description": "Sostituiscono la raccolta di quel giorno. Nessun rifiuto = niente raccolta.",
                    "default": [],
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["date", "types"],
                        "properties": {
                            "date": {"type": "string", "format": "date", "title": "Giorno", "pattern": DATE},
                            "types": {"type": "array", "title": "Rifiuti", "items": {"type": "string"}, "default": []},
                        },
                    },
                },
                "ics_url": {"type": "string", "title": "Calendario ICS (facoltativo)", "default": ""},
            },
        },
        refresh_interval_s=3600,
        requires_internet=False,
    )

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None

    async def refresh(self) -> None:
        today = datetime.now(self.ctx.timezone).date()
        days = collections(self.config, today, DAYS_AHEAD)
        if url := self.config["ics_url"].strip():
            async with self.ctx.http() as http:
                response = await http.get(url, follow_redirects=True)
                response.raise_for_status()
            end = today + timedelta(days=DAYS_AHEAD)
            events = await asyncio.to_thread(read_events, response.content, today, end, self.ctx.timezone)
            for event in events:
                days.setdefault(datetime.fromisoformat(event["start"]).date(), []).append(event["title"])
        self.ctx.publish({"next": [{"date": d.isoformat(), "types": t} for d, t in sorted(days.items())]})
