import io
import json
import urllib.error

import pytest
from conftest import FakeRunner
from luma_hostd import update
from luma_hostd.errors import HostdError
from luma_hostd.runner import Result


@pytest.mark.parametrize(
    "ref,expected",
    [
        ("alpine", ("registry-1.docker.io", "library/alpine", "latest")),
        ("caddy:2-alpine", ("registry-1.docker.io", "library/caddy", "2-alpine")),
        ("cloudflare/cloudflared:2026.1.0", ("registry-1.docker.io", "cloudflare/cloudflared", "2026.1.0")),
        ("ghcr.io/org/luma-backend:1.2", ("ghcr.io", "org/luma-backend", "1.2")),
        ("localhost:5000/x", ("localhost:5000", "x", "latest")),
        ("docker.io/library/eclipse-mosquitto:2", ("registry-1.docker.io", "library/eclipse-mosquitto", "2")),
        ("ghcr.io/org/x@sha256:abc", ("ghcr.io", "org/x", "sha256:abc")),
    ],
)
def test_parse_ref(ref, expected):
    assert update.parse_ref(ref) == expected


class Resp:
    def __init__(self, headers=None, body=b""):
        self.headers = headers or {}
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def test_remote_digest_with_anonymous_token():
    seen = []

    def opener(req, timeout):
        seen.append((req.get_method(), req.full_url, dict(req.header_items())))
        if req.full_url.startswith("https://auth.example/token"):
            return Resp(body=json.dumps({"token": "T"}).encode())
        if "Authorization" not in req.headers:
            hdrs = {
                "WWW-Authenticate": 'Bearer realm="https://auth.example/token",service="reg",scope="repository:org/x:pull"'
            }
            raise urllib.error.HTTPError(req.full_url, 401, "unauth", hdrs, io.BytesIO())
        return Resp(headers={"Docker-Content-Digest": "sha256:new"})

    assert update.remote_digest("ghcr.io/org/x:1", opener) == "sha256:new"
    assert seen[0][0] == "HEAD" and seen[0][1] == "https://ghcr.io/v2/org/x/manifests/1"
    assert "scope=repository%3Aorg%2Fx%3Apull" in seen[1][1]
    assert seen[2][2]["Authorization"] == "Bearer T"


def test_remote_digest_rejects_http_realm():
    def opener(req, timeout):
        hdrs = {"WWW-Authenticate": 'Bearer realm="http://evil/token"'}
        raise urllib.error.HTTPError(req.full_url, 401, "unauth", hdrs, io.BytesIO())

    with pytest.raises(ValueError):
        update.remote_digest("ghcr.io/org/x:1", opener)


def test_parse_ps_both_formats():
    a = [{"Service": "web", "State": "running"}]
    assert update.parse_ps(json.dumps(a)) == a
    assert update.parse_ps('{"Service":"web"}\n{"Service":"backend"}\n') == [{"Service": "web"}, {"Service": "backend"}]
    assert update.parse_ps("") == []


class Docker:
    """Docker finto: immagini per riferimento, stato dei servizi programmabile."""

    def __init__(self, cfg, pull_changes=True, healthy_after_update=True, healthy_after_rollback=True):
        self.cfg = cfg
        self.images = {"ghcr.io/o/backend:1": "sha256:old-b", "caddy:2": "sha256:old-w"}
        self.pull_changes = pull_changes
        self.healthy_after_update = healthy_after_update
        self.healthy_after_rollback = healthy_after_rollback
        self.phase = "start"
        self.ps_calls = 0
        self.runner = FakeRunner()
        self.runner.on("docker", fn=self.handle)

    def handle(self, argv):
        if argv[:2] == ["docker", "image"]:
            ref = argv[-1]
            if "RepoDigests" in argv[4]:
                return Result(0, json.dumps([f"x@{self.images[ref].replace('sha256:old', 'sha256:dig')}"]), "")
            return Result(0, self.images[ref] + "\n", "")
        if argv[:2] == ["docker", "tag"]:
            self.images[argv[3]] = argv[2]
            self.phase = "rolled"
            return Result(0, "", "")
        sub = argv[argv.index("restart") if "restart" in argv else len(update.compose_base(self.cfg))]
        if sub == "config":
            return Result(
                0,
                json.dumps(
                    {
                        "services": {
                            "backend": {"image": "ghcr.io/o/backend:1"},
                            "web": {"image": "caddy:2"},
                            "built": {"build": "."},
                        }
                    }
                ),
                "",
            )
        if sub == "pull":
            if self.pull_changes:
                self.images["ghcr.io/o/backend:1"] = "sha256:new-b"
            return Result(0, "", "")
        if sub == "up":
            self.phase = "updated" if self.phase == "start" else self.phase
            return Result(0, "", "")
        if sub == "ps":
            self.ps_calls += 1
            if self.ps_calls == 1:
                return Result(
                    0,
                    json.dumps(
                        [
                            {"Service": "backend", "State": "running", "Health": "starting"},
                            {"Service": "web", "State": "running", "Health": ""},
                        ]
                    ),
                    "",
                )
            healthy = self.healthy_after_update if self.phase == "updated" else self.healthy_after_rollback
            h = "healthy" if healthy else "unhealthy"
            return Result(
                0,
                "\n".join(
                    json.dumps(x)
                    for x in [
                        {"Service": "backend", "State": "running", "Health": h},
                        {"Service": "web", "State": "running", "Health": ""},
                    ]
                ),
                "",
            )
        return Result(1, "", "unexpected")


def manager(cfg, docker, **kw):
    return update.UpdateManager(cfg, docker.runner, sleep=lambda s: None, background=False, **kw)


def test_apply_success(cfg):
    d = Docker(cfg)
    m = manager(cfg, d)
    m.apply()
    assert m.job["state"] == "succeeded"
    assert m.job["changed"] == ["backend"]
    assert m.job["health"] == {"backend": "healthy", "web": "running"}


def test_apply_up_to_date(cfg):
    d = Docker(cfg, pull_changes=False)
    m = manager(cfg, d)
    m.apply()
    assert m.job["state"] == "up_to_date"
    assert not d.runner.find(
        "docker",
        "compose",
        "--project-name",
        "luma",
        "--project-directory",
        cfg.compose_dir,
        "--file",
        f"{cfg.compose_dir}/compose.yaml",
        "up",
    )


def test_apply_rollback_on_unhealthy(cfg):
    d = Docker(cfg, healthy_after_update=False)
    m = manager(cfg, d)
    m.apply()
    assert m.job["state"] == "rolled_back"
    assert ["docker", "tag", "sha256:old-b", "ghcr.io/o/backend:1"] in d.runner.calls
    assert d.images["ghcr.io/o/backend:1"] == "sha256:old-b"


def test_apply_rollback_failed(cfg):
    d = Docker(cfg, healthy_after_update=False, healthy_after_rollback=False)
    m = manager(cfg, d)
    m.apply()
    assert m.job["state"] == "rollback_failed"


def test_health_timeout(cfg):
    cfg.health_timeout_s = 10
    t = {"now": 0}

    def clock():
        t["now"] += 4
        return t["now"]

    r = FakeRunner()
    r.on("docker", out=json.dumps([{"Service": "backend", "State": "restarting", "Health": ""}]))
    m = update.UpdateManager(cfg, r, sleep=lambda s: None, clock=clock, background=False)
    ok, st = m.wait_healthy()
    assert not ok and st == {"backend": "restarting"}


def test_apply_busy_and_persisted(cfg):
    d = Docker(cfg)
    m = manager(cfg, d)
    m.job = {"state": "running"}
    with pytest.raises(HostdError) as e:
        m.apply()
    assert e.value.code == "busy"
    m.job = {"state": "idle"}
    m.apply()
    m2 = manager(cfg, d)
    assert m2.job["state"] == "succeeded"


def test_interrupted_job_is_reported(cfg, tmp_path):
    import os

    os.makedirs(cfg.state_dir, exist_ok=True)
    open(os.path.join(cfg.state_dir, "update.json"), "w").write('{"state":"running"}')
    assert manager(cfg, Docker(cfg)).job["state"] == "interrupted"


def test_pull_failure_marks_failed(cfg):
    d = Docker(cfg)
    orig = d.handle

    def handle(argv):
        if "pull" in argv:
            return Result(1, "", "network unreachable")
        return orig(argv)

    d.runner.rules.clear()
    d.runner.on("docker", fn=handle)
    m = manager(cfg, d)
    m.apply()
    assert m.job["state"] == "failed"
    assert m.job["error"]["code"] == "command_failed"


def test_check(cfg):
    d = Docker(cfg)

    def opener(req, timeout):
        if "backend" in req.full_url:
            return Resp(headers={"Docker-Content-Digest": "sha256:remote-new"})
        raise urllib.error.URLError("offline")

    m = manager(cfg, d, opener=opener)
    res = m.check()
    by = {s["service"]: s for s in res["services"]}
    assert set(by) == {"backend", "web"}  # i servizi costruiti in locale non si controllano
    assert by["backend"]["update_available"] is True
    assert by["web"]["update_available"] is None and "error" in by["web"]
    assert res["update_available"] is True
    assert res["last_update"]["state"] == "idle"
