"""Prima accensione: lingua, account amministratore, posizione, token del tunnel.

Finché la prima accensione non è conclusa, il display (kiosk) ha i permessi
di amministratore, così può guidare tutti i passaggi senza PIN. L'account
amministratore si crea senza accesso solo se non ne esiste già uno.
"""

from __future__ import annotations

from typing import Any

from luma.auth.service import AuthService
from luma.core.permissions import Role
from luma.core.settings_store import SettingsStore
from luma.core.state import StateStore
from luma.errors import LumaError
from luma.system.tunnel import TunnelService

COMPLETED = "setup_completed"
LOCATION = "location"
LANGUAGE = "language"
HOME_NAME = "home_name"


class SetupService:
    def __init__(self, store: SettingsStore, auth: AuthService, tunnel: TunnelService, state: StateStore) -> None:
        self._store = store
        self._auth = auth
        self._tunnel = tunnel
        self._state = state
        self._has_admin = False

    async def load(self) -> None:
        self._has_admin = await self._auth.count_admins() > 0
        self._publish()

    @property
    def completed(self) -> bool:
        return bool(self._store.get(COMPLETED, False))

    async def status(self) -> dict[str, Any]:
        self._has_admin = await self._auth.count_admins() > 0
        location = self._store.get(LOCATION)
        return {
            "completed": self.completed,
            "has_admin": self._has_admin,
            "language": self._store.get(LANGUAGE, "it"),
            "home_name": self._store.get(HOME_NAME),
            "location": location,
            "tunnel_configured": self._tunnel.configured,
            "steps": {
                "admin": self._has_admin,
                "location": location is not None,
                "tunnel": self._tunnel.configured,
            },
        }

    async def create_admin(self, username: str, password: str, display_name: str | None) -> Any:
        if await self._auth.count_admins() > 0:
            raise LumaError("setup_already_done")
        user = await self._auth.create_user(username, password, Role.admin, display_name)
        self._has_admin = True
        self._publish()
        return user

    async def set_location(self, name: str | None, latitude: float, longitude: float) -> dict[str, Any]:
        loc = {"name": name, "latitude": latitude, "longitude": longitude}
        await self._store.set(LOCATION, loc)
        self._publish()
        return loc

    async def set_general(self, language: str | None, home_name: str | None) -> None:
        if language is not None:
            await self._store.set(LANGUAGE, language)
        if home_name is not None:
            await self._store.set(HOME_NAME, home_name)

    async def complete(self) -> None:
        if await self._auth.count_admins() == 0:
            raise LumaError("conflict", "Prima crea l'account amministratore", details={"step": "admin"})
        await self._store.set(COMPLETED, True)
        self._publish()

    def _publish(self) -> None:
        steps = {
            "admin": self._has_admin,
            "location": self._store.get(LOCATION) is not None,
            "tunnel": self._tunnel.configured,
        }
        self._state.set("system/setup", {"completed": self.completed, "has_admin": self._has_admin, "steps": steps})
