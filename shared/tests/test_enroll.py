import base64

import pytest
from luma_proto.enroll import Credentials, EnrollClaim, EnrollFormatError, EnrollRequest, EnrollStatus, new_code


def test_code():
    for _ in range(100):
        c = new_code()
        assert len(c) == 6 and c.isdigit()


def test_request_json():
    assert EnrollRequest("012345", "sim", "0.1.0", None).to_json() == {
        "code": "012345",
        "hardware": "sim",
        "version": "0.1.0",
        "mac_hint": None,
    }
    with pytest.raises(EnrollFormatError):
        EnrollRequest("12a456", "sim", "0.1.0").to_json()


def test_claim():
    assert EnrollClaim.from_json({"claim_id": "abc", "poll_after_s": 2}).poll_after_s == 2
    with pytest.raises(EnrollFormatError):
        EnrollClaim.from_json({})


def test_approved(base_config):
    key = base64.b64encode(bytes(16)).decode()
    st = EnrollStatus.from_json(
        {
            "status": "approved",
            "credentials": {
                "node_id": "n2",
                "mqtt": {"host": "hub.example", "port": 1883, "username": "n2", "password": "x"},
                "lora": {"network": 1, "addr": 2, "key_b64": key},
                "config": base_config,
            },
        }
    )
    assert st.credentials.node_id == "n2"
    assert st.credentials.lora.key == bytes(16)
    again = Credentials.from_json(st.credentials.to_json())
    assert again == st.credentials


def test_legacy_key_field_and_errors(base_config):
    key = base64.b64encode(bytes(16)).decode()
    c = Credentials.from_json(
        {"node_id": "n1", "mqtt": None, "lora": {"network": 1, "addr": 3, "key": key}, "config": None}
    )
    assert c.lora.addr == 3
    with pytest.raises(EnrollFormatError):
        Credentials.from_json({"node_id": "n1", "lora": {"network": 1, "addr": 3, "key_b64": "AAAA"}})
    with pytest.raises(EnrollFormatError):
        Credentials.from_json({"node_id": "n/1"})
    with pytest.raises(EnrollFormatError):
        EnrollStatus.from_json({"status": "approved"})
    with pytest.raises(EnrollFormatError):
        EnrollStatus.from_json({"status": "boh"})
    with pytest.raises(EnrollFormatError):
        Credentials.from_json({"node_id": "n1", "config": dict(base_config, rev=0)})
