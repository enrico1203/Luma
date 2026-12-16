"""Lettura dei calendari in formato iCal, con le ricorrenze già espanse."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import icalendar
import recurring_ical_events


def read_events(ics: bytes, start: date, end: date, tz: ZoneInfo) -> list[dict[str, Any]]:
    """Eventi tra due date, in ordine. Gli eventi di un giorno intero iniziano alla mezzanotte locale."""
    calendar = icalendar.Calendar.from_ical(ics)
    out = []
    for event in recurring_ical_events.of(calendar).between(start, end):
        first = event["DTSTART"].dt
        last = event["DTEND"].dt if "DTEND" in event else first
        out.append(
            {
                "id": f"{event.get('UID', '')}@{first.isoformat()}",
                "title": str(event.get("SUMMARY", "Senza titolo")),
                "location": str(event.get("LOCATION", "")) or None,
                "start": _local(first, tz).isoformat(),
                "end": _local(last, tz).isoformat(),
                "all_day": not isinstance(first, datetime),
                "kind": "event",
            }
        )
    return sorted(out, key=lambda e: e["start"])


def _local(value: date | datetime, tz: ZoneInfo) -> datetime:
    if not isinstance(value, datetime):
        return datetime(value.year, value.month, value.day, tzinfo=tz)
    return value.astimezone(tz) if value.tzinfo else value.replace(tzinfo=tz)
