"""Catalogo dei tipi di connettore disponibili."""

from __future__ import annotations

from luma.connectors.base import Connector

_TYPES: dict[str, type[Connector]] = {}


def register_connector_type(cls: type[Connector]) -> type[Connector]:
    """Si usa come decoratore sulla classe del connettore."""
    _TYPES[cls.manifest.type] = cls
    return cls


def unregister_connector_type(type_id: str) -> None:
    _TYPES.pop(type_id, None)


def get_connector_type(type_id: str) -> type[Connector] | None:
    return _TYPES.get(type_id)


def connector_types() -> list[type[Connector]]:
    return [cls for _, cls in sorted(_TYPES.items())]
