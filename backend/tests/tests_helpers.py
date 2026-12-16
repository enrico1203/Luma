"""Funzioni condivise tra i file di test."""

from fastapi.testclient import TestClient

from test_nodes import GARDEN_CFG, GATEWAY_CFG, approve, enroll


def approve_lora_pair(client: TestClient, admin: dict) -> None:
    approve(client, admin, enroll(client), GATEWAY_CFG)
    approve(client, admin, enroll(client, "222222"), GARDEN_CFG, "222222")
