"""Notizie da feed RSS o Atom."""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from xml.etree import ElementTree

import httpx

from luma.connectors.base import Connector, ConnectorManifest
from luma.connectors.registry import register_connector_type

ATOM = "{http://www.w3.org/2005/Atom}"


def _date(text: str | None) -> str | None:
    if not text:
        return None
    for parse in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            return parse(text.strip()).astimezone(UTC).isoformat()
        except ValueError:
            continue
    return None


def parse_feed(xml: bytes) -> list[dict[str, Any]]:
    root = ElementTree.fromstring(xml)
    if root.tag == f"{ATOM}feed":
        source = root.findtext(f"{ATOM}title", "").strip()
        return [
            {
                "title": e.findtext(f"{ATOM}title", "").strip(),
                "url": link.get("href") if (link := e.find(f"{ATOM}link")) is not None else None,
                "source": source,
                "published_at": _date(e.findtext(f"{ATOM}updated")),
            }
            for e in root.iter(f"{ATOM}entry")
        ]
    source = root.findtext("channel/title", "").strip()
    return [
        {
            "title": item.findtext("title", "").strip(),
            "url": item.findtext("link", "").strip() or None,
            "source": source,
            "published_at": _date(item.findtext("pubDate")),
        }
        for item in root.iter("item")
    ]


@register_connector_type
class NewsConnector(Connector):
    manifest = ConnectorManifest(
        type="news",
        name="Notizie",
        description="I titoli del giorno dai feed RSS che scegli.",
        config_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "feeds": {
                    "type": "array",
                    "title": "Indirizzi dei feed",
                    "items": {"type": "string", "pattern": "^https?://"},
                    "minItems": 1,
                    "maxItems": 10,
                    "default": ["https://www.ansa.it/sito/ansait_rss.xml"],
                },
                "max_items": {
                    "type": "integer",
                    "title": "Titoli da mostrare",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 15,
                },
            },
        },
        refresh_interval_s=1800,
    )

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None

    async def refresh(self) -> None:
        items: list[dict[str, Any]] = []
        errors: list[str] = []
        async with self.ctx.http() as http:
            for url in self.config["feeds"]:
                try:
                    response = await http.get(url, follow_redirects=True)
                    response.raise_for_status()
                    items += parse_feed(response.content)
                except (httpx.HTTPError, ElementTree.ParseError) as exc:
                    errors.append(f"{url}: {exc}")
        if not items and errors:
            raise RuntimeError("; ".join(errors))
        items.sort(key=lambda i: i["published_at"] or "", reverse=True)
        self.ctx.publish({"items": [i for i in items if i["title"]][: self.config["max_items"]]})
