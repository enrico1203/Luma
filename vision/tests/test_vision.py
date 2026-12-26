"""Movimento, gesti, MJPEG e clip senza modelli né webcam. I modelli veri si provano sul Pi (vision/README.md)."""

import io
import shutil
import subprocess
import time

import cv2
import luma_vision as v
import numpy as np
import pytest


def jpeg(value: int, square: bool = False) -> bytes:
    image = np.full((720, 1280, 3), value, np.uint8)
    if square:
        image[200:500, 300:700] = 255 - value
    return cv2.imencode(".jpg", image)[1].tobytes()


class FakeModels:
    """Una persona e una mano col pollice in su, sempre."""

    def analyze(self, rgb, ms):
        assert rgb.shape == (360, 640, 3)
        items = [
            {"kind": "person", "label": "persona", "score": 0.9, "box": [0.1, 0.1, 0.3, 0.8]},
            {"kind": "hand", "label": "pollice_su", "score": 0.8, "box": [0.5, 0.2, 0.1, 0.1], "points": []},
        ]
        return items, "pollice_su"


@pytest.fixture(autouse=True)
def clean_control(tmp_path, monkeypatch):
    monkeypatch.setattr(v, "control", v.Control())
    monkeypatch.setattr(v, "CLIPS", tmp_path / "clips")


def test_motion_ignores_a_change_of_light() -> None:
    detector = v.MotionDetector()
    assert not detector.moved(v.small_gray(jpeg(100)))
    assert not detector.moved(v.small_gray(jpeg(140)))  # tutta l'immagine più chiara
    assert detector.moved(v.small_gray(jpeg(140, square=True)))


def test_gesture_needs_a_few_frames_and_does_not_repeat() -> None:
    f = v.GestureFilter()
    assert [f.feed("pugno", t) for t in (0, 0.2)] == [None, None]
    assert f.feed("pugno", 0.4) == "pugno"
    assert f.feed("pugno", 0.6) is None  # tenuto: non si ripete
    for t in (1.0, 1.2, 1.4):
        f.feed(None, t)
    assert [f.feed("pugno", t) for t in (1.6, 1.8, 2.0)] == [None, None, None]  # ancora nella pausa
    for t in (4.0, 4.2):
        f.feed(None, t)
    assert [f.feed("pugno", t) for t in (4.4, 4.6, 4.8)] == [None, None, "pugno"]


def test_mjpeg_frames(monkeypatch) -> None:
    body = b"".join(
        b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n%s\r\n" % (len(p), p)
        for p in (b"uno", b"due")
    )

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    monkeypatch.setattr(v.urllib.request, "urlopen", lambda *a, **k: Response(body))
    assert list(v.mjpeg_frames("http://media")) == [b"uno", b"due"]


def run(vision: v.Vision, frames: list[bytes], start: float = 1000.0) -> list[dict]:
    out = []
    for i, frame in enumerate(frames):
        out += vision.feed(frame, start + i / v.CAMERA_FPS)
    return out


def test_motion_starts_the_models_and_finds_people_and_gestures() -> None:
    vision = v.Vision(FakeModels)
    still = run(vision, [jpeg(100)] * 30)
    assert [e["type"] for e in still] == ["light"]  # niente movimento: i modelli non girano
    out = run(vision, [jpeg(100, square=i % 2 == 0) for i in range(30)], start=1002)
    out = [e for e in out if e["type"] != "light"]
    kinds = [e["type"] for e in out]
    assert kinds[0] == "motion" and out[0]["active"] is True
    assert "detections" in kinds
    assert kinds.count("presence") == 1
    assert [e["name"] for e in out if e["type"] == "gesture"] == ["pollice_su"]
    assert kinds.count("hand") == 1  # la mano si segnala una volta, poi aspetta come i gesti


def test_analyze_on_request_without_motion() -> None:
    vision = v.Vision(FakeModels)
    v.control.analyze_until = 2000
    out = run(vision, [jpeg(100)] * 6)
    assert [e["type"] for e in out].count("detections") == 2


def test_light_uses_brightness_and_frame_rate() -> None:
    bright, dark = v.LightMeter(), v.LightMeter()
    for i in range(150):  # 15 fotogrammi al secondo
        bright.frame(1000 + i / 15)
    for i in range(50):  # 5 al secondo: la webcam espone più a lungo
        dark.frame(1000 + i / 5)
    bright.gray(np.full((36, 64), 128, np.uint8))
    dark.gray(np.full((36, 64), 128, np.uint8))
    assert bright.level(1020) == 100
    assert dark.level(1020) == 42
    assert dark.level(1021) is None  # una stima ogni 10 secondi


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="serve ffmpeg")
def test_clip_on_request(tmp_path) -> None:
    vision = v.Vision(FakeModels)
    run(vision, [jpeg(100)] * 15)  # un secondo prima della richiesta
    v.control.record_request = 5
    out = run(vision, [jpeg(100)] * (6 * v.CAMERA_FPS), start=1001)
    for _ in range(100):
        if any(e["type"] == "clip" for e in out):
            break
        out += vision.feed(jpeg(100), 2000)
        time.sleep(0.05)
    [clip] = [e for e in out if e["type"] == "clip"]
    assert 5 <= clip["duration_s"] <= 7 and clip["started_at"] == pytest.approx(1001 - 1, abs=0.2)
    assert (v.CLIPS / f"{clip['id']}.mp4").stat().st_size > 1000
    assert (v.CLIPS / f"{clip['id']}.jpg").is_file()


def test_one_clip_per_motion(tmp_path) -> None:
    vision = v.Vision(FakeModels)
    v.control.record_motion = True
    try:
        moving = [jpeg(100, square=i % 2 == 0) for i in range(2 * v.CAMERA_FPS)]
        still = [jpeg(100)] * (32 * v.CAMERA_FPS)  # il movimento finisce, la clip arriva a 30 secondi
        out = run(vision, moving + still, start=1000)
    finally:
        v.control.record_motion = False
    for _ in range(100):
        if any(e["type"] == "clip" for e in out):
            break
        out += vision.feed(jpeg(100), 2000)
        time.sleep(0.05)
    time.sleep(0.5)  # una seconda clip vuota arriverebbe qui
    out += vision.feed(jpeg(100), 2001)
    clips = [e for e in out if e["type"] == "clip"]
    assert len(clips) == 1 and clips[0]["duration_s"] >= v.CLIP_MIN_S


def test_person_needs_a_good_score_the_same_place_twice_and_a_person_shape() -> None:
    people = v.PersonFilter()
    aspect = 9 / 16
    person = {"kind": "person", "score": 0.7, "box": [0.4, 0.2, 0.2, 0.7]}  # in piedi
    assert people.keep([person], [], aspect) == []  # la prima volta non basta
    assert people.keep([{**person, "box": [0.41, 0.2, 0.2, 0.7]}], [], aspect) != []
    assert people.keep([{**person, "box": [0.1, 0.1, 0.1, 0.3]}], [], aspect) == []  # da un'altra parte
    weak = {**person, "score": 0.5}
    assert people.keep([weak], [], aspect) == [] and people.keep([weak], [], aspect) == []
    # braccio teso (lo screenshot del 18/12): largo, basso, senza volto
    arm = {"kind": "person", "score": 0.8, "box": [0.22, 0.25, 0.75, 0.73]}
    assert people.keep([arm], [], aspect) == [] and people.keep([arm], [], aspect) == []
    # sdraiata sul divano: larga, ma con il volto
    face = {"kind": "face", "score": 0.9, "box": [0.3, 0.4, 0.05, 0.08]}
    lying = {"kind": "person", "score": 0.7, "box": [0.2, 0.35, 0.6, 0.3]}
    assert people.keep([lying], [face], aspect) == [] and people.keep([lying], [face], aspect) != []


def test_sound_is_cut_on_the_clip() -> None:
    sound = v.Sound()
    assert sound.cut(0, 1) is None
    second = v.AUDIO_RATE * 2
    for value in range(1, 5):  # quattro secondi, dal 100 al 104
        sound.add(bytes([value]) * second, 100 + value)
    assert sound.cut(101, 103) == bytes([2]) * second + bytes([3]) * second
    assert sound.cut(99, 101) == bytes(second) + bytes([1]) * second  # prima c'era silenzio
    assert sound.cut(90, 95) is None


@pytest.mark.skipif(shutil.which("ffprobe") is None, reason="serve ffmpeg")
def test_clip_with_audio_lasts_like_the_real_time() -> None:
    vision, fps = v.Vision(FakeModels), 7.5  # al buio la webcam va a metà velocità
    v.control.record_request = 5
    out = []
    for i in range(int(6 * fps)):
        vision.sound.add(b"\x10\x00" * int(v.AUDIO_RATE / fps), 1000 + i / fps)
        out += vision.feed(jpeg(100), 1000 + i / fps)
    for _ in range(100):
        if any(e["type"] == "clip" for e in out):
            break
        out += vision.feed(jpeg(100), 2000)
        time.sleep(0.05)
    [clip] = [e for e in out if e["type"] == "clip"]
    command = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "csv=p=0"]
    lines = subprocess.check_output([*command, str(v.CLIPS / f"{clip['id']}.mp4")], text=True).split()
    streams = dict(line.split(",") for line in lines)
    assert float(streams["video"]) == pytest.approx(5, abs=0.4)
    assert float(streams["audio"]) == pytest.approx(5, abs=0.4)
