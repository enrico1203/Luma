"""Meteo, indice UV e pollini da Open-Meteo, senza chiave."""

from __future__ import annotations

import contextlib
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from luma.connectors.base import Connector, ConnectorManifest
from luma.connectors.registry import register_connector_type

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

POLLEN = {
    "alder_pollen": "ontano",
    "birch_pollen": "betulla",
    "grass_pollen": "graminacee",
    "mugwort_pollen": "artemisia",
    "olive_pollen": "olivo",
    "ragweed_pollen": "ambrosia",
}


def condition(code: int) -> str:
    """Codice WMO -> descrizione."""
    for limit, text in (
        (0, "sereno"),
        (2, "poco nuvoloso"),
        (3, "nuvoloso"),
        (48, "nebbia"),
        (57, "pioviggine"),
        (67, "pioggia"),
        (77, "neve"),
        (82, "rovesci"),
        (86, "rovesci di neve"),
    ):
        if code <= limit:
            return text
    return "temporale"


@register_connector_type
class WeatherConnector(Connector):
    manifest = ConnectorManifest(
        type="weather",
        name="Meteo",
        description="Temperatura, previsioni, indice UV e pollini per la posizione della casa. Dati di Open-Meteo.",
        refresh_interval_s=900,
    )

    async def start(self) -> None:
        if not self.ctx.location:
            raise RuntimeError("Imposta la posizione della casa in Sistema")

    async def stop(self) -> None:
        return None

    async def refresh(self) -> None:
        location = self.ctx.location or {}
        where = {"latitude": location["latitude"], "longitude": location["longitude"], "timezone": "auto"}
        async with self.ctx.http() as http:
            response = await http.get(
                FORECAST_URL,
                params={
                    **where,
                    "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max,uv_index_max,sunrise,sunset",
                    "forecast_days": 5,
                },
            )
            response.raise_for_status()
            forecast = response.json()
            pollen: list[dict[str, Any]] = []
            # Il servizio dei pollini è separato: se manca, il meteo resta valido.
            with contextlib.suppress(httpx.HTTPError, KeyError, ValueError):
                air = await http.get(AIR_URL, params={**where, "current": ",".join(POLLEN)})
                air.raise_for_status()
                current = air.json()["current"]
                pollen = [{"name": name, "grains_m3": current[key]} for key, name in POLLEN.items() if current.get(key)]
        self.ctx.publish(self.parse(forecast, pollen, location.get("name") or ""))

    @staticmethod
    def parse(forecast: dict[str, Any], pollen: list[dict[str, Any]], place: str) -> dict[str, Any]:
        tz = ZoneInfo(forecast["timezone"])
        current, daily = forecast["current"], forecast["daily"]

        def moment(text: str) -> str:
            return datetime.fromisoformat(text).replace(tzinfo=tz).isoformat()

        days = [
            {
                "date": day,
                "condition": condition(daily["weather_code"][i]),
                "min_c": daily["temperature_2m_min"][i],
                "max_c": daily["temperature_2m_max"][i],
                "rain_percent": daily["precipitation_probability_max"][i],
                "uv_index": daily["uv_index_max"][i],
            }
            for i, day in enumerate(daily["time"])
        ]
        return {
            "place": place,
            "temperature_c": current["temperature_2m"],
            "humidity": current["relative_humidity_2m"],
            "wind_kmh": current["wind_speed_10m"],
            "condition": condition(current["weather_code"]),
            "uv_index": days[0]["uv_index"],
            "sunrise": moment(daily["sunrise"][0]),
            "sunset": moment(daily["sunset"][0]),
            "pollen": pollen,
            "days": days,
        }
