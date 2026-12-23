import asyncio
import copy
import sys
import time
from types import SimpleNamespace

import pytest
from conftest import run
from luma_node.drivers.eink import EinkError, NullEink, PngEink, make_display
from luma_node.drivers.eink_2in13b import Waveshare2in13B
from luma_node.eink_render import _radio_text, format_uptime, render_page
from luma_node.modules.eink import EinkModule
from luma_proto.config import EinkConfig
from PIL import Image

INFO = {
    "name": "Giardino",
    "node_id": "n2",
    "now": time.time(),
    "uplink": "lora",
    "version": "0.1.0",
    "rev": 12,
    "uptime_s": 7380,
    "rssi": -97,
    "snr": 6.5,
    "code": "482913",
    "last_error": "sensore umidità non risponde da un'ora",
    "values": {"temperature": 7.4, "humidity": 81.2, "pressure": 1016.3, "illuminance": 5400, "voc_index": 104},
    "last_sent_ts": time.time(),
    "pending": 3,
}


@pytest.mark.parametrize("page", ["normal", "status", "debug", "pairing", "error"])
@pytest.mark.parametrize("size", [(250, 122), (296, 128), (400, 300)])
def test_pages_render(page, size):
    img = render_page(page, INFO, *size)
    assert img.mode == "1" and img.size == size
    assert img.histogram()[0] > 50  # pixel neri: qualcosa è stato disegnato


def test_pages_differ_and_empty_values():
    a = render_page("normal", INFO).tobytes()
    b = render_page("debug", INFO).tobytes()
    assert a != b
    render_page("normal", {"name": "x"})  # nessuna lettura: non solleva
    render_page("debug", {})


def test_png_driver(tmp_path):
    d = PngEink(tmp_path / "eink", 250, 122, keep=2)
    d.open()
    for page in ("normal", "debug", "pairing"):
        d.show(render_page(page, INFO))
    assert (tmp_path / "eink" / "current.png").exists()
    assert sorted(p.name for p in (tmp_path / "eink").glob("page-*.png")) == ["page-00002.png", "page-00003.png"]
    with Image.open(tmp_path / "eink" / "current.png") as im:
        assert im.size == (250, 122)
    with pytest.raises(EinkError):
        d.show(Image.new("1", (10, 10)))


def test_make_display():
    assert isinstance(make_display("none", 250, 122), NullEink)
    with pytest.raises(EinkError):
        make_display("waveshare-2in13", 250, 122)


class FakePin:
    def __init__(self, pin, initial_value=False, pull_up=None):
        self.value = initial_value

    def on(self):
        self.value = True

    def off(self):
        self.value = False

    def close(self):
        pass


class FakeSpi:
    def __init__(self):
        self.writes = []

    def open(self, bus, device):
        pass

    def writebytes2(self, data):
        self.writes.append(bytes(data))

    def close(self):
        pass


@pytest.fixture
def waveshare(monkeypatch):
    monkeypatch.setitem(sys.modules, "spidev", SimpleNamespace(SpiDev=FakeSpi))
    monkeypatch.setitem(
        sys.modules, "gpiozero", SimpleNamespace(DigitalInputDevice=FakePin, DigitalOutputDevice=FakePin)
    )
    display = make_display("waveshare-2in13b-v4", 250, 122)
    assert isinstance(display, Waveshare2in13B)
    display.open()
    yield display
    display.close()


def test_waveshare_sends_black_and_empty_red(waveshare):
    waveshare.show(Image.new("1", (250, 122), 0))
    writes = waveshare._spi.writes
    black = writes[writes.index(b"\x24") + 1]
    red = writes[writes.index(b"\x26") + 1]
    assert len(black) == len(red) == 4000
    assert black[:15] == b"\x00" * 15 and red == b"\xff" * 4000
    assert writes[-2:] == [b"\x10", b"\x01"]  # a riposo dopo il disegno


def test_waveshare_skips_same_page_and_wrong_size(waveshare):
    page = Image.new("1", (250, 122), 1)
    waveshare.show(page)
    count = len(waveshare._spi.writes)
    waveshare.show(page)
    assert len(waveshare._spi.writes) == count
    with pytest.raises(EinkError):
        waveshare.show(Image.new("1", (10, 10)))


def test_waveshare_reports_stuck_display(waveshare, monkeypatch):
    monkeypatch.setattr("luma_node.drivers.eink_2in13b.BUSY_TIMEOUT_S", 0.02)
    waveshare._busy.value = True
    with pytest.raises(EinkError):
        waveshare.show(Image.new("1", (250, 122), 1))


class FakeRuntime:
    def __init__(self, scale=0.01):
        self.settings = SimpleNamespace(interval_scale=scale)
        self.state = {
            "wifi_ip": "192.0.2.10",
            "hub": True,
            "radio": "ok",
            "peers": [{"name": "Esterno", "online": True, "rssi": -80, "values": {"temperature": 7.4}}],
        }

    def connections(self):
        return copy.deepcopy(self.state)

    def snapshot(self):
        return {**self.connections(), "now": time.time()}


def eink_module(rt, page, refresh_s, pause=0.0):
    module = EinkModule(rt)
    module.cfg = EinkConfig(enabled=True, page=page, refresh_s=refresh_s)
    draws = []
    module.display = SimpleNamespace(
        width=250, height=122, min_refresh_s=pause, show=lambda img: draws.append(time.monotonic())
    )
    return module, draws


def test_module_waits_between_automatic_refreshes():
    async def main():
        module, draws = eink_module(FakeRuntime(), "normal", 300, pause=0.3)
        task = asyncio.create_task(module._loop())
        await asyncio.sleep(0.1)
        module.refresh_soon()
        await asyncio.sleep(0.1)
        assert len(draws) == 1
        await asyncio.sleep(0.3)
        task.cancel()
        assert len(draws) == 2

    run(main())


def test_status_page_redraws_only_when_a_connection_changes():
    async def main():
        rt = FakeRuntime()
        module, draws = eink_module(rt, "status", 1800)
        task = asyncio.create_task(module._loop())
        await asyncio.sleep(0.2)
        rt.state["peers"][0]["values"]["temperature"] = 7.9
        rt.state["peers"][0]["rssi"] = -92
        module.refresh_soon()
        await asyncio.sleep(0.3)
        assert len(draws) == 1  # temperatura e segnale non contano
        for change in (
            lambda: rt.state.update(hub=False),
            lambda: rt.state.update(wifi_ip=None),
            lambda: rt.state["peers"][0].update(online=False),
        ):
            before = len(draws)
            change()
            await asyncio.sleep(0.3)
            assert len(draws) == before + 1
        task.cancel()

    run(main())


def test_status_page_redraws_after_refresh_s():
    async def main():
        module, draws = eink_module(FakeRuntime(), "status", 30)
        task = asyncio.create_task(module._loop())
        await asyncio.sleep(0.5)
        task.cancel()
        assert len(draws) == 2

    run(main())


@pytest.mark.parametrize(
    "peers, expected",
    [
        ([], (None, "nessun nodo")),
        ([{"name": "Esterno", "online": None}], (None, "in attesa di Esterno")),
        ([{"name": "Esterno", "online": False}], (False, "persa: Esterno")),
        ([{"name": "Esterno", "online": True, "rssi": -80}], (True, "Esterno (-80 dBm)")),
    ],
)
def test_radio_text(peers, expected):
    assert _radio_text("ok", peers) == expected


def test_uptime_format():
    assert format_uptime(59) == "0 min"
    assert format_uptime(3 * 3600 + 120) == "3 h 2 min"
    assert format_uptime(2 * 86400 + 3600) == "2 g 1 h"
