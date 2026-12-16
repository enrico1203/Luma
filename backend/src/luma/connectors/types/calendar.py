"""Google Calendar e altri calendari, in lettura dall'indirizzo iCal segreto (D-14)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from luma.connectors.base import Connector, ConnectorManifest
from luma.connectors.ical import read_events
from luma.connectors.registry import register_connector_type


@register_connector_type
class CalendarConnector(Connector):
    manifest = ConnectorManifest(
        type="calendar",
        name="Calendario",
        description="Legge Google Calendar dall’indirizzo segreto in formato iCal. "
        "Si trova in Google Calendar, nelle impostazioni del calendario. Più indirizzi: uno per riga.",
        config_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "days": {"type": "integer", "title": "Giorni da leggere", "minimum": 1, "maximum": 60, "default": 14}
            },
        },
        secret_fields=("ical_urls",),
        refresh_interval_s=600,
    )

    async def start(self) -> None:
        self.urls = [u.strip() for u in self.secrets.get("ical_urls", "").splitlines() if u.strip()]
        if not self.urls:
            raise RuntimeError("Manca l’indirizzo iCal del calendario")

    async def stop(self) -> None:
        return None

    async def refresh(self) -> None:
        today = datetime.now(self.ctx.timezone).date()
        end = today + timedelta(days=self.config["days"])
        events = []
        async with self.ctx.http() as http:
            for i, url in enumerate(self.urls, start=1):
                response = await http.get(url, follow_redirects=True)
                if response.is_error:  # l'indirizzo è segreto: non va nel messaggio
                    raise RuntimeError(f"Il calendario {i} risponde con errore {response.status_code}")
                events += await asyncio.to_thread(read_events, response.content, today, end, self.ctx.timezone)
        self.ctx.publish({"events": sorted(events, key=lambda e: e["start"])[:200]})
