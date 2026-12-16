"""Motore delle routine: trigger, condizioni, azioni, protezioni, obiettivi."""

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from conftest import ctx_of, run, setup_admin, wait_for
from fastapi.testclient import TestClient
from luma.routines.engine import in_time_range
from luma.routines.sun import sun_times

ROME = ZoneInfo("Europe/Rome")


def notify(text: str) -> dict[str, Any]:
    return {"type": "notify", "params": {"text": text}}


def create(client: TestClient, admin: dict[str, str], trigger: dict[str, Any], **definition: Any) -> str:
    body = {
        "name": "Prova",
        "definition": {
            "triggers": [trigger],
            "actions": [notify("scattata")],
            "options": {"cooldown_s": 0},
            **definition,
        },
    }
    r = client.post("/api/v1/routines", headers=admin, json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def add_sensor(client: TestClient, device_id: str = "n2", capabilities: tuple[str, ...] = ("illuminance",)) -> None:
    registry = ctx_of(client).registry

    async def add() -> None:
        await registry.upsert(device_id, name="Giardino", kind="sensor", source={}, capabilities=list(capabilities))

    run(client, add)


def feed(client: TestClient, device_id: str, **values: Any) -> None:
    async def update() -> None:
        ctx_of(client).registry.update_state(device_id, values)

    run(client, update)


def runs(client: TestClient, admin: dict[str, str], routine_id: str) -> list[dict[str, Any]]:
    return client.get(f"/api/v1/routines/{routine_id}/runs", headers=admin).json()


def settle(client: TestClient) -> None:
    """Lascia al motore il tempo di leggere le modifiche."""
    import time

    time.sleep(0.2)


def dark(value: float = 20) -> dict[str, Any]:
    params = {"device_id": "n2", "capability": "illuminance", "op": "lt", "value": value}
    return {"type": "sensor_value", "params": params}


def test_threshold_fires_once_until_margin_is_crossed(client: TestClient) -> None:
    admin = setup_admin(client)
    add_sensor(client)
    feed(client, "n2", illuminance=100)
    rid = create(client, admin, dark(), options={"cooldown_s": 0, "hysteresis": 5})
    for value in (19, 18, 21, 19):  # resta dentro il margine: una sola partenza
        feed(client, "n2", illuminance=value)
        settle(client)
    assert len(runs(client, admin, rid)) == 1
    feed(client, "n2", illuminance=26)
    settle(client)
    feed(client, "n2", illuminance=10)
    wait_for(lambda: len(runs(client, admin, rid)) == 2)
    assert runs(client, admin, rid)[0]["status"] == "done"
    texts = [n["text"] for n in client.get("/api/v1/notifications", headers=admin).json()["items"]]
    assert texts == ["scattata", "scattata"]


def test_does_not_fire_if_already_beyond_when_created(client: TestClient) -> None:
    admin = setup_admin(client)
    add_sensor(client)
    feed(client, "n2", illuminance=5)
    rid = create(client, admin, dark())
    feed(client, "n2", illuminance=4)
    settle(client)
    assert runs(client, admin, rid) == []


def test_threshold_waits_for_conditions(client: TestClient) -> None:
    """Buio, ma la striscia è accesa: parte appena la condizione diventa vera."""
    admin = setup_admin(client)
    add_sensor(client)
    feed(client, "n2", illuminance=100)
    feed(client, "led", on=True)
    off = {"type": "device_state", "params": {"device_id": "led", "capability": "switch", "value": False}}
    rid = create(client, admin, dark(), conditions=[off])
    for value in (10, 9, 8):
        feed(client, "n2", illuminance=value)
        settle(client)
    assert [r["status"] for r in runs(client, admin, rid)] == ["skipped"]
    feed(client, "led", on=False)
    feed(client, "n2", illuminance=7)
    wait_for(lambda: [r["status"] for r in runs(client, admin, rid)] == ["done", "skipped"])


def test_motion_cooldown_and_unreachable(client: TestClient) -> None:
    admin = setup_admin(client)
    add_sensor(client, "n1", ("motion",))
    motion = create(client, admin, {"type": "motion"}, options={"cooldown_s": 3600})
    offline = create(client, admin, {"type": "device_unreachable", "params": {"device_id": "n1"}})
    for value in (True, False, True):
        feed(client, "n1", motion=value)
        settle(client)
    assert len(runs(client, admin, motion)) == 1

    async def drop() -> None:
        ctx_of(client).registry.set_online("n1", True)
        ctx_of(client).registry.set_online("n1", False)

    run(client, drop)
    wait_for(lambda: len(runs(client, admin, offline)) == 1)


def test_cycle_between_routines_is_blocked(client: TestClient) -> None:
    """Due routine che si rincorrono: ognuna parte una volta sola."""
    admin = setup_admin(client)
    feed(client, "led", on=False)

    def led(kind: str, value: bool) -> dict[str, Any]:
        return {"type": kind, "params": {"device_id": "led", "capability": "switch", "value": value}}

    on = create(client, admin, led("device_state", True), actions=[led("device_command", False)])
    off = create(client, admin, led("device_state", False), actions=[led("device_command", True)])
    feed(client, "led", on=True)  # qualcuno accende la striscia
    wait_for(lambda: runs(client, admin, on))
    feed(client, "led", on=False)  # la striscia esegue il comando della prima routine
    wait_for(lambda: runs(client, admin, off))
    feed(client, "led", on=True)  # e quello della seconda
    settle(client)
    assert len(runs(client, admin, on)) == 1


def test_clock_triggers(client: TestClient) -> None:
    admin = setup_admin(client)
    ctx = ctx_of(client)
    client.patch("/api/v1/settings", headers=admin, json={"location": {"latitude": 45.96, "longitude": 12.98}})
    minute = datetime(2026, 12, 17, 21, 30, tzinfo=ROME)  # giovedì
    sunset = sun_times({"latitude": 45.96, "longitude": 12.98}, minute.date(), ROME)["sunset"]
    assert sunset.hour == 16
    event = {"title": "Palestra", "start": (minute + timedelta(minutes=10)).isoformat()}

    async def connectors_data() -> None:
        ctx.state.set("connectors/waste/data", {"next": [{"date": "2026-12-18", "types": ["plastica"]}]})
        ctx.state.set("connectors/calendar/data", {"events": [event]})

    run(client, connectors_data)
    at = create(client, admin, {"type": "time", "params": {"at": "21:30", "days": [3]}})
    other_day = create(client, admin, {"type": "time", "params": {"at": "21:30", "days": [0]}})
    waste = create(client, admin, {"type": "waste", "params": {"at": "21:30"}})
    gym = create(client, admin, {"type": "calendar_event", "params": {"contains": "palestra", "before_min": 10}})
    sun = create(client, admin, {"type": "sun", "params": {"event": "sunset", "offset_min": -15}})

    async def tick(moment: datetime) -> None:
        ctx.routines.engine.tick(moment)

    run(client, tick, minute)
    for rid in (at, waste, gym):
        wait_for(lambda rid=rid: len(runs(client, admin, rid)) == 1)
    assert runs(client, admin, other_day) == [] and runs(client, admin, sun) == []
    run(client, tick, (sunset - timedelta(minutes=15)).replace(second=0, microsecond=0))
    wait_for(lambda: len(runs(client, admin, sun)) == 1)


def test_time_range() -> None:
    now = datetime(2026, 12, 17, 23, 30, tzinfo=ROME)
    assert in_time_range(now, {"after": "22:00", "before": "06:00"})
    assert not in_time_range(now, {"after": "06:00", "before": "22:00"})
    assert in_time_range(now, {"after": "16:00"})
    assert not in_time_range(now, {"after": "16:00", "days": [0]})


def test_invalid_blocks_are_rejected_with_their_path(client: TestClient) -> None:
    admin = setup_admin(client)
    body = {
        "name": "Rotta",
        "definition": {
            "triggers": [{"type": "sensor_value", "params": {"device_id": "n2"}}],
            "actions": [{"type": "teletrasporto"}, {"type": "wait", "params": {"seconds": 0}}],
        },
    }
    r = client.post("/api/v1/routines", headers=admin, json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "routine_invalid"
    paths = {e["path"] for e in r.json()["error"]["details"]["errors"]}
    assert {"triggers/0/capability", "actions/0", "actions/1/seconds"} <= paths


def test_test_run_reports_conditions_and_failures(client: TestClient) -> None:
    admin = setup_admin(client)
    missing = {"type": "device_command", "params": {"device_id": "assente", "capability": "switch", "value": True}}
    rid = create(
        client,
        admin,
        {"type": "time", "params": {"at": "07:00"}},
        conditions=[{"type": "presence", "params": {}}],
        actions=[notify("Meteo: {meteo}"), {"type": "wait", "params": {"seconds": 600}}, missing],
    )
    report = client.post(f"/api/v1/routines/{rid}/test", headers=admin).json()
    assert [c["met"] for c in report["conditions"]] == [False]
    assert [a["status"] for a in report["actions"]] == ["done", "failed"]
    assert runs(client, admin, rid)[0]["status"] == "test"
    assert (
        client.get("/api/v1/notifications", headers=admin).json()["items"][0]["text"] == "Meteo: meteo non disponibile"
    )


def test_goals_draft(client: TestClient) -> None:
    admin = setup_admin(client)
    goals = {g["id"]: g for g in client.get("/api/v1/routines/goals", headers=admin).json()}
    assert goals["dark"]["missing"] == ["un sensore di luce"] and goals["silent_device"]["missing"] == []
    add_sensor(client, "n2", ("illuminance", "temperature"))
    for goal_id in ("dark", "frost", "silent_device"):
        draft = client.post(f"/api/v1/routines/goals/{goal_id}/draft", headers=admin).json()
        body = {"name": draft["name"], "definition": draft["definition"]}
        assert client.post("/api/v1/routines", headers=admin, json=body).status_code == 201
    assert client.post("/api/v1/routines/goals/visitor/draft", headers=admin).json()["definition"] is None
