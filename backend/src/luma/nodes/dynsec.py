"""Credenziali MQTT dei nodi con il plugin Dynamic Security di Mosquitto.

Permessi come contracts/mqtt.md:
- nodo <id>: scrive luma/nodes/<id>/# tranne config/set e cmd, legge config/set e cmd;
- ponte: in più i ruoli dei propri peer e luma/gateways/<id>/#.

Contiene anche `bootstrap_config`, che genera il file iniziale del plugin
con l'utente `backend` (python -m luma dynsec-init).
"""

from __future__ import annotations

from typing import Any

import structlog

from luma.errors import LumaError
from luma.mqtt import MqttManager

log = structlog.get_logger(__name__)

IGNORABLE = ("not found", "already exists", "Client not found", "Role not found")


def node_role(node_id: str) -> str:
    return f"node-{node_id}"


def gateway_role(node_id: str) -> str:
    return f"gateway-{node_id}"


def node_acls(node_id: str) -> list[dict[str, Any]]:
    base = f"luma/nodes/{node_id}"
    return [
        {"acltype": "publishClientSend", "topic": f"{base}/config/set", "priority": 10, "allow": False},
        {"acltype": "publishClientSend", "topic": f"{base}/cmd", "priority": 10, "allow": False},
        {"acltype": "publishClientSend", "topic": f"{base}/#", "priority": 0, "allow": True},
        {"acltype": "subscribeLiteral", "topic": f"{base}/config/set", "priority": 0, "allow": True},
        {"acltype": "subscribeLiteral", "topic": f"{base}/cmd", "priority": 0, "allow": True},
        {"acltype": "publishClientReceive", "topic": f"{base}/config/set", "priority": 0, "allow": True},
        {"acltype": "publishClientReceive", "topic": f"{base}/cmd", "priority": 0, "allow": True},
        {"acltype": "unsubscribePattern", "topic": f"{base}/#", "priority": 0, "allow": True},
    ]


def gateway_acls(node_id: str) -> list[dict[str, Any]]:
    base = f"luma/gateways/{node_id}"
    return [
        {"acltype": "publishClientSend", "topic": f"{base}/peers", "priority": 10, "allow": False},
        {"acltype": "publishClientSend", "topic": f"{base}/#", "priority": 0, "allow": True},
        {"acltype": "subscribeLiteral", "topic": f"{base}/peers", "priority": 0, "allow": True},
        {"acltype": "publishClientReceive", "topic": f"{base}/peers", "priority": 0, "allow": True},
        {"acltype": "unsubscribePattern", "topic": f"{base}/#", "priority": 0, "allow": True},
    ]


class DynSec:
    def __init__(self, mqtt: MqttManager, enabled: bool) -> None:
        self._mqtt = mqtt
        self.enabled = enabled

    async def _run(self, commands: list[dict[str, Any]], *, tolerate: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        responses = await self._mqtt.dynsec(commands)
        for cmd, resp in zip(commands, responses, strict=True):
            err = resp.get("error")
            if err and not any(t.lower() in str(err).lower() for t in tolerate):
                log.warning("dynsec_error", command=cmd.get("command"), error=err)
                raise LumaError("mqtt_dynsec_failed", details={"command": cmd.get("command"), "reason": err})
        return responses

    async def create_node(self, node_id: str, username: str, password: str, *, gateway: bool) -> None:
        if not self.enabled:
            return
        await self._run(
            [
                {"command": "deleteClient", "username": username},
                {"command": "deleteRole", "rolename": node_role(node_id)},
                {"command": "deleteRole", "rolename": gateway_role(node_id)},
            ],
            tolerate=IGNORABLE,
        )
        roles = [{"rolename": node_role(node_id)}]
        cmds: list[dict[str, Any]] = [
            {"command": "createRole", "rolename": node_role(node_id), "acls": node_acls(node_id)},
        ]
        if gateway:
            cmds.append({"command": "createRole", "rolename": gateway_role(node_id), "acls": gateway_acls(node_id)})
            roles.append({"rolename": gateway_role(node_id)})
        cmds.append({"command": "createClient", "username": username, "password": password, "roles": roles})
        await self._run(cmds)

    async def set_gateway(self, node_id: str, username: str, enabled: bool) -> None:
        """Aggiunge o toglie il ruolo di ponte a un nodo esistente."""
        if not self.enabled:
            return
        if enabled:
            await self._run(
                [{"command": "createRole", "rolename": gateway_role(node_id), "acls": gateway_acls(node_id)}],
                tolerate=("already exists",),
            )
            # un'assegnazione doppia restituisce "Internal error": si controlla prima
            if gateway_role(node_id) not in await self.client_roles(username):
                await self._run([{"command": "addClientRole", "username": username, "rolename": gateway_role(node_id)}])
        else:
            await self._run(
                [{"command": "removeClientRole", "username": username, "rolename": gateway_role(node_id)}],
                tolerate=IGNORABLE + ("not",),
            )

    async def set_peers(self, gateway_username: str, current: set[str], wanted: set[str]) -> None:
        """Il ponte riceve i ruoli dei nodi LoRa che serve."""
        if not self.enabled:
            return
        cmds: list[dict[str, Any]] = []
        for peer in sorted(wanted - current):
            cmds.append({"command": "addClientRole", "username": gateway_username, "rolename": node_role(peer)})
        for peer in sorted(current - wanted):
            cmds.append({"command": "removeClientRole", "username": gateway_username, "rolename": node_role(peer)})
        if cmds:
            await self._run(cmds, tolerate=IGNORABLE + ("already", "not"))

    async def delete_node(self, node_id: str, username: str) -> None:
        if not self.enabled:
            return
        await self._run(
            [
                {"command": "deleteClient", "username": username},
                {"command": "deleteRole", "rolename": node_role(node_id)},
                {"command": "deleteRole", "rolename": gateway_role(node_id)},
            ],
            tolerate=IGNORABLE,
        )

    async def client_roles(self, username: str) -> list[str]:
        resp = await self._run([{"command": "getClient", "username": username}])
        client = (resp[0].get("data") or {}).get("client") or {}
        return [r.get("rolename") for r in client.get("roles", [])]
