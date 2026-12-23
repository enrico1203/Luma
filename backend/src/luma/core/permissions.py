"""Ruoli e permessi.

- admin: tutto.
- member (persona di casa): dispositivi, routine, liste, sveglie, storico.
- guest (ospite): solo i dispositivi scelti dall'amministratore.
- display (kiosk): uso quotidiano del display; le impostazioni chiedono il PIN,
  che sblocca temporaneamente i permessi di amministratore.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Role(StrEnum):
    admin = "admin"
    member = "member"
    guest = "guest"
    display = "display"


class P(StrEnum):
    devices_read = "devices.read"
    devices_control = "devices.control"
    devices_manage = "devices.manage"
    rooms_read = "rooms.read"
    rooms_manage = "rooms.manage"
    nodes_read = "nodes.read"
    nodes_manage = "nodes.manage"
    history_read = "history.read"
    routines_read = "routines.read"
    routines_write = "routines.write"
    connectors_read = "connectors.read"
    connectors_manage = "connectors.manage"
    lists_read = "lists.read"
    lists_write = "lists.write"
    alarms_read = "alarms.read"
    alarms_write = "alarms.write"
    alarms_ack = "alarms.ack"
    reminders_read = "reminders.read"
    reminders_write = "reminders.write"
    calendar_read = "calendar.read"
    calendar_write = "calendar.write"
    layouts_read = "layouts.read"
    layouts_write = "layouts.write"
    system_read = "system.read"
    system_manage = "system.manage"
    settings_manage = "settings.manage"
    users_manage = "users.manage"
    audit_read = "audit.read"
    self_manage = "self.manage"  # propri dati, sessioni, chiavi API
    pairing_create = "pairing.create"
    notifications = "notifications"
    agent_use = "agent.use"
    media = "media"


_ALL = frozenset(P)

ROLE_PERMISSIONS: dict[Role, frozenset[P]] = {
    Role.admin: _ALL,
    Role.member: frozenset(
        {
            P.devices_read,
            P.devices_control,
            P.rooms_read,
            P.nodes_read,
            P.history_read,
            P.routines_read,
            P.routines_write,
            P.connectors_read,
            P.lists_read,
            P.lists_write,
            P.alarms_read,
            P.alarms_write,
            P.alarms_ack,
            P.reminders_read,
            P.reminders_write,
            P.calendar_read,
            P.calendar_write,
            P.layouts_read,
            P.system_read,
            P.self_manage,
            P.pairing_create,
            P.notifications,
            P.agent_use,
            P.media,
        }
    ),
    Role.guest: frozenset({P.devices_read, P.devices_control, P.rooms_read, P.layouts_read, P.self_manage}),
    Role.display: frozenset(
        {
            P.devices_read,
            P.devices_control,
            P.rooms_read,
            P.nodes_read,
            P.history_read,
            P.routines_read,
            P.routines_write,
            P.connectors_read,
            P.lists_read,
            P.lists_write,
            P.alarms_read,
            P.alarms_ack,
            P.reminders_read,
            P.calendar_read,
            P.calendar_write,
            P.layouts_read,
            P.layouts_write,
            P.system_read,
            P.notifications,
            P.agent_use,
            P.media,
        }
    ),
}


@dataclass(slots=True)
class Principal:
    """Chi sta facendo la richiesta."""

    user_id: str
    username: str
    role: Role
    kind: str  # browser | app | api_key | kiosk | agent
    session_id: str | None = None
    via_cookie: bool = False
    allowed_device_ids: list[str] = field(default_factory=list)
    unlocked: bool = False  # kiosk sbloccato con il PIN
    token_exp: int | None = None  # scadenza del token di accesso (secondi Unix)
    api_key_id: str | None = None
    via: str | None = None  # chi agisce per conto suo, per esempio Luma Agent

    @property
    def permissions(self) -> frozenset[P]:
        if self.role == Role.display and self.unlocked:
            return ROLE_PERMISSIONS[Role.admin]
        return ROLE_PERMISSIONS[self.role]

    def has(self, perm: P) -> bool:
        return perm in self.permissions

    @property
    def is_guest(self) -> bool:
        return self.role == Role.guest

    def require(self, perm: P) -> None:
        if not self.has(perm):
            from luma.errors import LumaError

            raise LumaError("forbidden", details={"permission": perm.value})

    def can_see_device(self, device_id: str) -> bool:
        return not self.is_guest or device_id in self.allowed_device_ids

    @property
    def actor(self) -> str:
        name = self.username
        if self.kind == "kiosk":
            name = "display (PIN)" if self.unlocked else "display"
        return f"{name} ({self.via})" if self.via else name

    @property
    def key(self) -> str:
        """Chiave per l'idempotenza dei comandi."""
        return f"{self.kind}:{self.user_id}"


KIOSK_USER_ID = "kiosk"
