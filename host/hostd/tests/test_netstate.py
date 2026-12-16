from luma_hostd.netstate import InternetProbe, NetworkStateTracker


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make():
    c = Clock()
    return c, NetworkStateTracker(grace_s=30, clock=c, wall=lambda: 1_700_000_000 + c.t)


def test_first_boot_without_link_is_immediate():
    c, t = make()
    s = t.update(link=False, internet=False)
    assert s["state"] == "no_link"
    assert s["pending"] is None


def test_short_outage_keeps_previous_state():
    c, t = make()
    assert t.update(True, True)["state"] == "online"
    c.t += 100
    s = t.update(False, False)
    assert s["state"] == "online"
    assert s["raw_state"] == "no_link"
    assert s["pending"]["state"] == "no_link"
    c.t += 29
    s = t.update(False, False)
    assert s["state"] == "online"
    assert s["pending"]["for_s"] == 29
    c.t += 5
    t.update(True, True)
    s = t.update(True, True)
    assert s["state"] == "online"
    assert s["state_for_s"] == 134  # mai cambiato


def test_long_outage_switches_after_grace_and_counts_from_loss():
    c, t = make()
    t.update(True, True)
    c.t += 10
    t.update(False, False)
    c.t += 30
    s = t.update(False, False)
    assert s["state"] == "no_link"
    assert s["state_for_s"] == 30  # conta da quando il cavo è stato staccato
    assert s["pending"] is None


def test_no_internet_and_back():
    c, t = make()
    s = t.update(True, False)
    assert s["state"] == "no_internet"
    c.t += 7
    s = t.update(True, True)
    assert s["state"] == "online" and s["state_for_s"] == 0


def test_no_internet_then_unplug_waits_grace():
    c, t = make()
    t.update(True, False)
    c.t += 1
    assert t.update(False, False)["state"] == "no_internet"


def test_iso_timestamps():
    c, t = make()
    s = t.update(True, True)
    assert s["state_since"].endswith("Z")


def test_probe_first_success_and_cache():
    attempts = []

    def connect(addr, timeout):
        attempts.append(addr)
        if addr[0] == "a":
            raise OSError("down")

    c = Clock()
    p = InternetProbe([("a", 1), ("b", 2), ("c", 3)], interval_s=10, clock=c, connect=connect)
    assert p.check() is True
    assert attempts == [("a", 1), ("b", 2)]
    assert p.info()["target"] == "b:2"
    c.t += 5
    assert p.check() is True
    assert len(attempts) == 2  # dalla cache
    assert p.check(force=True) is True
    assert len(attempts) == 4


def test_probe_all_fail():
    def connect(addr, timeout):
        raise OSError

    p = InternetProbe([("a", 1)], connect=connect)
    assert p.check() is False
    assert p.info()["reachable"] is False
    p.mark_down()
    assert p.info()["reachable"] is False
