import time

from conftest import ctx_of, run, setup_admin
from fastapi.testclient import TestClient
from test_nodes import GATEWAY_CFG, approve, enroll


def test_aggregation_levels(client: TestClient) -> None:
    admin = setup_admin(client)
    ctx = ctx_of(client)
    day = 86400
    base = (int(time.time()) // day - 3) * day  # mezzanotte UTC di tre giorni fa
    for i in range(8):  # due ore di letture, una ogni 15 minuti, valori 0..7
        ctx.history.record("n2", "temperature", base + i * 900 + 10, float(i))
    ctx.history.record("n2", "temperature", base + 11, 2.0)  # seconda lettura nel primo quarto d'ora
    run(client, ctx.history.flush)
    params = {"device_id": "n2", "metric": "temperature", "from": base, "to": base + day}

    def q(res: str) -> dict:
        r = client.get("/api/v1/history", headers=admin, params={**params, "resolution": res})
        assert r.status_code == 200, r.text
        return r.json()

    raw = q("raw")
    assert len(raw["points"]) == 9 and raw["resolution"] == "raw" and "from" in raw
    m15 = q("15m")["points"]
    assert len(m15) == 8
    assert m15[0]["value"] == 1.0 and m15[0]["count"] == 2 and m15[0]["min"] == 0.0 and m15[0]["max"] == 2.0
    h1 = q("1h")["points"]
    assert [p["count"] for p in h1] == [5, 4]
    assert h1[0]["value"] == (0 + 2 + 1 + 2 + 3) / 5
    d1 = q("1d")["points"]
    assert len(d1) == 1 and d1[0]["count"] == 9 and d1[0]["max"] == 7.0
    # scritture successive aggiornano le medie già salvate
    ctx.history.record("n2", "temperature", base + 20, 4.0)
    run(client, ctx.history.flush)
    assert q("15m")["points"][0]["count"] == 3
    assert q("15m")["points"][0]["value"] == (0 + 2 + 4) / 3
    series = client.get("/api/v1/history/series", headers=admin).json()
    assert series[0]["device_id"] == "n2" and series[0]["count"] == 10


def test_auto_resolution_and_prune(client: TestClient) -> None:
    admin = setup_admin(client)
    ctx = ctx_of(client)
    now = time.time()
    assert ctx.history.choose("auto", now - 3600, now, now) == "raw"
    assert ctx.history.choose("auto", now - 7 * 86400, now, now) == "15m"
    assert ctx.history.choose("auto", now - 60 * 86400, now, now) == "1h"
    assert ctx.history.choose("auto", now - 400 * 86400, now, now) == "1d"
    ctx.history.record("x", "humidity", now - 200 * 86400, 50.0)
    ctx.history.record("x", "humidity", now - 10, 60.0)
    run(client, ctx.history.flush)
    removed = run(client, ctx.history.prune)
    assert removed["raw_weeks"] == 1
    r = client.get(
        "/api/v1/history",
        headers=admin,
        params={"device_id": "x", "metric": "humidity", "from": now - 210 * 86400, "to": now, "resolution": "1d"},
    )
    assert sum(p["count"] for p in r.json()["points"]) == 2, "le medie giornaliere restano"
    r = client.get(
        "/api/v1/history", headers=admin, params={"device_id": "x", "metric": "humidity", "from": now, "to": now - 10}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "history_range_invalid"


def test_batched_writes(client: TestClient) -> None:
    ctx = ctx_of(client)
    ctx.history.record("n2", "pressure", time.time(), 1013.2)
    assert ctx.history.pending == 1
    deadline = time.time() + 3
    while ctx.history.written == 0 and time.time() < deadline:
        time.sleep(0.05)
    assert ctx.history.pending == 0 and ctx.history.written >= 1


def test_retention_is_configurable(client: TestClient) -> None:
    admin = setup_admin(client)
    ctx = ctx_of(client)
    assert client.get("/api/v1/settings", headers=admin).json()["history_keep_days"] == 180
    now = time.time()
    for days in (100, 20, 0):
        ctx.history.record("n2", "humidity", now - days * 86400, 50.0)
    run(client, ctx.history.flush)
    r = client.patch("/api/v1/settings", headers=admin, json={"history_keep_days": 30})
    assert r.json()["history_keep_days"] == 30
    params = {"device_id": "n2", "metric": "humidity", "from": now - 150 * 86400, "resolution": "raw"}
    assert len(client.get("/api/v1/history", headers=admin, params=params).json()["points"]) == 2
    ctx.history.record("n2", "humidity", now - 100 * 86400, 50.0)  # una settimana tolta si può ricreare
    assert run(client, ctx.history.flush) == 1


def test_old_readings_move_to_partitions() -> None:
    import asyncio

    from conftest import new_database
    from luma.storage.db import _upgrade, create_engine
    from sqlalchemy import text

    async def go(url: str) -> list[tuple[float, float]]:
        engine = create_engine(url)
        async with engine.begin() as conn:
            await conn.run_sync(_upgrade, "0004")
            for ts, value in ((1_760_000_000.5, 1.0), (1_760_000_000.5, 1.0), (1_790_000_000.25, 2.0)):
                await conn.execute(
                    text("INSERT INTO history_raw (device_id, metric, ts, value) VALUES ('n2', 'humidity', :t, :v)"),
                    {"t": ts, "v": value},
                )
        async with engine.begin() as conn:
            await conn.run_sync(_upgrade)
            rows = await conn.execute(text("SELECT extract(epoch FROM ts)::float, value FROM history_raw ORDER BY ts"))
            out = [tuple(r) for r in rows]
        await engine.dispose()
        return out

    assert asyncio.run(go(new_database())) == [(1_760_000_000.5, 1.0), (1_790_000_000.25, 2.0)]


def test_new_node_does_not_show_readings_of_the_old_one(client: TestClient) -> None:
    admin = setup_admin(client)
    ctx = ctx_of(client)
    now = time.time()
    ctx.history.record("n1", "temperature", now - 7200, 5.0)
    approve(client, admin, enroll(client), GATEWAY_CFG)
    ctx.history.record("n1", "temperature", now + 1, 20.0)
    run(client, ctx.history.flush)
    params = {"device_id": "n1", "metric": "temperature", "from": now - 86400, "to": now + 60, "resolution": "raw"}
    points = client.get("/api/v1/history", headers=admin, params=params).json()["points"]
    assert [p["value"] for p in points] == [20.0]
