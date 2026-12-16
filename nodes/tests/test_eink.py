import time

import pytest
from luma_node.drivers.eink import EinkError, NullEink, PngEink, make_display
from luma_node.eink_render import format_uptime, render_page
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


@pytest.mark.parametrize("page", ["normal", "debug", "pairing", "error"])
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


def test_uptime_format():
    assert format_uptime(59) == "0 min"
    assert format_uptime(3 * 3600 + 120) == "3 h 2 min"
    assert format_uptime(2 * 86400 + 3600) == "2 g 1 h"
