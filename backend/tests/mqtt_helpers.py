"""Client MQTT sincroni (paho) per simulare nodi e WLED nei test con il broker vero."""

from __future__ import annotations

import json
import queue
import threading
import time
import uuid
from typing import Any

import paho.mqtt.client as mqtt


class SyncClient:
    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        *,
        client_id: str | None = None,
        will: tuple[str, Any] | None = None,
    ) -> None:
        self.messages: queue.Queue[tuple[str, bytes, bool]] = queue.Queue()
        self.connected = threading.Event()
        self.rc: Any = None
        # Dynamic Security disconnette un client quando ne cambiano i ruoli:
        # al ricollegamento le iscrizioni vanno rifatte, come fa un nodo vero.
        self.topics: list[str] = []
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=client_id or f"t-{uuid.uuid4().hex[:8]}", protocol=mqtt.MQTTv311
        )
        self.client.username_pw_set(username, password)
        if will:
            self.client.will_set(will[0], json.dumps(will[1]), qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_message = lambda c, u, m: self.messages.put((m.topic, m.payload, bool(m.retain)))
        self.client.connect(host, port, keepalive=5)
        self.client.loop_start()
        if not self.connected.wait(5):
            raise AssertionError("connessione MQTT non riuscita")
        if self.rc is not None and getattr(self.rc, "is_failure", False):
            raise PermissionError(f"connessione rifiutata: {self.rc}")

    def _on_connect(self, client: Any, userdata: Any, flags: Any, rc: Any, props: Any = None) -> None:
        self.rc = rc
        for topic in self.topics:
            client.subscribe(topic, qos=1)
        self.connected.set()

    def subscribe(self, topic: str) -> None:
        self.topics.append(topic)
        result, mid = self.client.subscribe(topic, qos=1)
        assert result == mqtt.MQTT_ERR_SUCCESS

    def publish(self, topic: str, payload: Any, retain: bool = False) -> None:
        data = payload if isinstance(payload, (bytes, str)) else json.dumps(payload)
        info = self.client.publish(topic, data, qos=1, retain=retain)
        info.wait_for_publish(5)

    def expect(self, topic: str, timeout: float = 5.0, pred: Any = None) -> tuple[str, Any, bool]:
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise AssertionError(f"nessun messaggio su {topic}")
            try:
                t, payload, retain = self.messages.get(timeout=left)
            except queue.Empty:
                continue
            if t != topic:
                continue
            try:
                value = json.loads(payload) if payload else None
            except ValueError:
                value = payload.decode()
            if pred is None or pred(value):
                return t, value, retain

    def close(self, *, clean: bool = True) -> None:
        if clean:
            self.client.disconnect()
        else:
            sock = self.client.socket()
            if sock is not None:
                sock.close()
        self.client.loop_stop()


def dynsec(host: str, port: int, username: str, password: str, commands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    c = SyncClient(host, port, username, password)
    try:
        c.subscribe("$CONTROL/dynamic-security/v1/response")
        time.sleep(0.2)
        c.publish("$CONTROL/dynamic-security/v1", {"commands": commands})
        _, resp, _ = c.expect("$CONTROL/dynamic-security/v1/response")
        return resp.get("responses", [])
    finally:
        c.close()


def prepare_broker(host: str, port: int, username: str, password: str) -> None:
    """Stessa configurazione che fa mqtt/luma-entrypoint.sh al primo avvio."""
    acls = [
        {"acltype": t, "topic": "luma/#", "allow": True}
        for t in ("publishClientSend", "publishClientReceive", "subscribePattern", "unsubscribePattern")
    ]
    dynsec(host, port, username, password, [{"command": "createRole", "rolename": "luma-backend", "acls": acls}])
    info = dynsec(host, port, username, password, [{"command": "getClient", "username": username}])
    roles = [r["rolename"] for r in ((info[0].get("data") or {}).get("client") or {}).get("roles", [])]
    cmds: list[dict[str, Any]] = []
    if "luma-backend" not in roles:
        cmds.append({"command": "addClientRole", "username": username, "rolename": "luma-backend", "priority": 10})
    cmds += [
        {
            "command": "setDefaultACLAccess",
            "acls": [
                {"acltype": "publishClientSend", "allow": False},
                {"acltype": "publishClientReceive", "allow": False},
                {"acltype": "subscribe", "allow": False},
                {"acltype": "unsubscribe", "allow": True},
            ],
        },
    ]
    dynsec(host, port, username, password, cmds)
