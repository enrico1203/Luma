"""Pacchi (D-18): i codici si inseriscono a mano; con una chiave 17TRACK lo stato si aggiorna da solo."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from luma.connectors.base import Connector, ConnectorManifest
from luma.connectors.registry import register_connector_type
from luma.storage.db import utcnow
from luma.storage.models import Parcel

TRACK17_URL = "https://api.17track.net/track/v2.2"

# stato principale di 17TRACK -> stato di LUMA
TRACK17_STATUS = {
    "OutForDelivery": "in_consegna",
    "AvailableForPickup": "in_consegna",
    "Delivered": "consegnato",
    "DeliveryFailure": "problema",
    "Exception": "problema",
    "Expired": "problema",
}


def parse_track17(info: dict[str, Any]) -> dict[str, Any]:
    track = info.get("track_info") or {}
    status = (track.get("latest_status") or {}).get("status", "")
    eta = ((track.get("time_metrics") or {}).get("estimated_delivery_date") or {}).get("to")
    providers = (track.get("tracking") or {}).get("providers") or [{}]
    return {
        "status": TRACK17_STATUS.get(status, "in_transito"),
        "eta": eta[:10] if eta else None,
        "carrier": (providers[0].get("provider") or {}).get("name", ""),
    }


@register_connector_type
class ParcelsConnector(Connector):
    manifest = ConnectorManifest(
        type="parcels",
        name="Pacchi",
        description="I pacchi in arrivo. Senza chiave lo stato si aggiorna a mano, con una chiave 17TRACK da solo.",
        secret_fields=("track17_key",),
        refresh_interval_s=3600,
        requires_internet=False,
    )

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None

    async def refresh(self) -> None:
        async with self.ctx.sessions() as s:
            rows = (await s.execute(select(Parcel).order_by(Parcel.created_at.desc()))).scalars().all()
            waiting = {r.code: r for r in rows if r.status != "consegnato"}
            if self.secrets.get("track17_key") and waiting:
                for code, fields in (await self._track(list(waiting))).items():
                    for key, value in fields.items():
                        setattr(waiting[code], key, value or getattr(waiting[code], key))
                    waiting[code].updated_at = utcnow()
                await s.commit()
        self.ctx.publish(
            {
                "items": [
                    {"id": r.id, "label": r.label or r.code, "carrier": r.carrier, "status": r.status, "eta": r.eta}
                    for r in rows
                ]
            }
        )

    async def _track(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        numbers = [{"number": code} for code in codes[:40]]
        async with self.ctx.http() as http:
            http.headers["17token"] = self.secrets["track17_key"]
            # Registrare di nuovo un codice già noto non è un errore: finisce tra i rifiutati.
            (await http.post(f"{TRACK17_URL}/register", json=numbers)).raise_for_status()
            response = await http.post(f"{TRACK17_URL}/gettrackinfo", json=numbers)
            response.raise_for_status()
        accepted = (response.json().get("data") or {}).get("accepted") or []
        return {info["number"]: parse_track17(info) for info in accepted if info["number"] in codes}
