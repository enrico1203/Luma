"""Alba e tramonto calcolati in locale: le routine col sole funzionano anche senza internet."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import sunrise, sunset


def sun_times(location: dict[str, Any], day: date, tz: ZoneInfo) -> dict[str, datetime]:
    observer = Observer(location["latitude"], location["longitude"])
    out: dict[str, datetime] = {}
    for name, compute in (("sunrise", sunrise), ("sunset", sunset)):
        try:
            out[name] = compute(observer, date=day, tzinfo=tz)
        except ValueError:  # oltre i circoli polari il sole può non sorgere o non tramontare
            continue
    return out
