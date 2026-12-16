import time

from fastapi.testclient import TestClient

from conftest import ctx_of, run, setup_admin


def test_aggregation_levels(client: TestClient) -> None:
    admin = setup_admin(client)
    ctx = ctx_of(client)
    day = 86400
    base = (int(time.time()) // day - 3) * day  # mezzanotte UTC di tre giorni fa
    for i in range(8):  # due ore di letture, una ogni 15 minuti, valori 0..7
        ctx.history.record("n2", "temperature", base + i * 900 + 10, float(i))
    ctx.history.record("n2", "temperature", base + 10, 2.0)  # seconda lettura nel primo quarto d'ora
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
    ctx.history.record("x", "humidity", now - 40 * 86400, 50.0)
    ctx.history.record("x", "humidity", now - 10, 60.0)
    run(client, ctx.history.flush)
    removed = run(client, ctx.history.prune)
    assert removed["raw"] == 1
    r = client.get("/api/v1/history", headers=admin,
                   params={"device_id": "x", "metric": "humidity", "from": now - 50 * 86400, "to": now,
                           "resolution": "1d"})
    assert sum(p["count"] for p in r.json()["points"]) == 2, "le medie giornaliere restano"
    r = client.get("/api/v1/history", headers=admin,
                   params={"device_id": "x", "metric": "humidity", "from": now, "to": now - 10})
    assert r.status_code == 422 and r.json()["error"]["code"] == "history_range_invalid"


def test_batched_writes(client: TestClient) -> None:
    ctx = ctx_of(client)
    ctx.history.record("n2", "pressure", time.time(), 1013.2)
    assert ctx.history.pending == 1
    deadline = time.time() + 3
    while ctx.history.written == 0 and time.time() < deadline:
        time.sleep(0.05)
    assert ctx.history.pending == 0 and ctx.history.written >= 1
