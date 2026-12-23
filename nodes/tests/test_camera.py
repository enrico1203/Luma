"""Telecamera: movimento, clip con i secondi prima, diretta, hub che non risponde."""

import asyncio
import shutil
import subprocess

import pytest
from conftest import NodeHarness, run, wait_for
from luma_node.hub_upload import ClipOutbox, LiveVideo
from luma_node.identity import Identity
from luma_node.motion import HEIGHT, WIDTH, MotionDetector

CFG = {
    "rev": 1,
    "name": "Ingresso",
    "uplink": {"type": "mqtt"},
    "modules": {"camera": {"enabled": True, "pre_roll_s": 2}},
}


def picture(light=100, square=None):
    """Immagine uniforme con un eventuale quadrato chiaro di 6 punti per lato."""
    frame = bytearray([light]) * (WIDTH * HEIGHT)
    if square:
        left, top = square
        for y in range(top, top + 6):
            frame[y * WIDTH + left : y * WIDTH + left + 6] = bytes([light + 60]) * 6
    return bytes(frame)


def test_motion_detector():
    d = MotionDetector(50)
    assert not d.moved(picture())  # il primo fotogramma non ha confronti
    assert not d.moved(picture())
    assert d.moved(picture(square=(5, 5)))
    assert d.moved(picture(square=(20, 5)))
    assert not d.moved(picture(square=(20, 5)))


def test_motion_ignores_light_changes_and_zones():
    d = MotionDetector(50)
    d.moved(picture(100))
    assert not d.moved(picture(150))
    left_half = MotionDetector(50, [(0, 0, 0.5, 1)])
    left_half.moved(picture())
    assert not left_half.moved(picture(square=(5, 5)))
    assert left_half.moved(picture(square=(50, 5)))


def test_motion_sensitivity():
    for sensitivity, expected in ((1, False), (50, True)):
        d = MotionDetector(sensitivity)
        d.moved(picture())
        assert d.moved(picture(square=(5, 5))) is expected


def test_outbox_keeps_clips_until_the_hub_answers(tmp_path, monkeypatch):
    monkeypatch.setattr("luma_node.hub_upload.RETRY_S", 0.01)
    answers = [OSError("rete assente"), 503, 201, 422]
    sent = []

    def send(url, token, fields, files):
        sent.append((url, fields))
        answer = answers.pop(0)
        if isinstance(answer, OSError):
            raise answer
        return answer

    async def main():
        outbox = ClipOutbox(Identity("n1", None, None, "http://hub", "t"), tmp_path, send)
        for name in ("n1-1.mp4", "n1-1.jpg", "n1-2.mp4", "n1-2.jpg"):
            (tmp_path / name).write_bytes(b"x")
        outbox.add("n1-1", {"started_at": 1.0, "duration_s": 5.0})
        task = asyncio.create_task(outbox.run())
        await wait_for(lambda: not list(tmp_path.glob("n1-1*")))
        assert len(sent) == 3 and sent[0] == sent[2]
        # una clip che l'hub rifiuta non blocca le altre
        outbox.add("n1-2", {"started_at": 2.0, "duration_s": 5.0})
        await wait_for(lambda: not list(tmp_path.iterdir()))
        task.cancel()

    run(main())


def test_camera_without_token_reports_the_reason(tmp_path, broker):
    async def main():
        h = NodeHarness(tmp_path, "n1", broker, config=CFG)
        rt = await h.start()
        assert rt.modules["camera"].status == "error" and "token" in rt.modules["camera"].error
        await h.stop()

    run(main())


class FakeHub:
    """Riceve la diretta e le clip come farebbe l'hub."""

    def __init__(self):
        self.live = bytearray()
        self.clips = []
        self.authorized = True

    async def start(self) -> str:
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        return f"http://127.0.0.1:{self.server.sockets[0].getsockname()[1]}"

    async def _serve(self, reader, writer):
        head = (await reader.readuntil(b"\r\n\r\n")).decode()
        self.authorized &= "Bearer token-di-prova" in head
        if head.startswith("POST /api/v1/nodes/n1/video"):
            while data := await reader.read(65536):
                self.live += data
        else:
            length = next(int(x.split(":")[1]) for x in head.split("\r\n") if x.lower().startswith("content-length"))
            self.clips.append(await reader.readexactly(length))
            writer.write(b"HTTP/1.1 201 Created\r\nContent-Length: 0\r\n\r\n")
            await writer.drain()
        writer.close()


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="serve ffmpeg")
def test_motion_becomes_a_clip(tmp_path, broker):
    video = tmp_path / "video.mp4"  # 4 secondi fermi, 3 con un quadrato che si sposta, 8 fermi
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=gray:s=640x360:r=15:d=15", "-f", "lavfi"]
        + ["-i", "color=c=orange:s=90x90:r=15:d=15", "-filter_complex"]
        + ["[0:v][1:v]overlay=x='if(between(t,4,7),(t-4)*150,-200)':y=140:eval=frame:shortest=1,format=yuv420p"]
        + ["-c:v", "libx264", "-preset", "ultrafast", "-g", "15", "-sc_threshold", "0", str(video)],
        check=True,
    )

    async def main():
        hub = FakeHub()
        h = NodeHarness(tmp_path, "n1", broker, config=CFG, hub_url=await hub.start(), sim_camera_video=str(video))
        rt = await h.start()
        await wait_for(lambda: hub.clips, timeout=30)
        assert rt.modules["camera"].status == "ok"
        assert [e["type"] for e in rt.events_log].count("motion") == 1
        assert hub.authorized and hub.live.count(b"\x47") > 300  # pacchetti MPEG-TS
        assert b"ftyp" in hub.clips[0] and b"\xff\xd8\xff" in hub.clips[0]
        seconds = float(hub.clips[0].split(b'name="duration_s"\r\n\r\n')[1].split(b"\r\n")[0])
        assert 8 <= seconds <= 13  # 2 prima, 3 di movimento, 5 dopo
        # registrazione su richiesta
        assert await rt.modules["camera"].command("camera_record", {"seconds": 5}) == ("done", None)
        await wait_for(lambda: len(hub.clips) == 2, timeout=20)
        segments = rt.modules["camera"]._segments
        await h.stop()
        assert not segments.exists()

    run(main())


def test_live_connects_only_when_there_is_video():
    """go2rtc cerca il video solo nei primi secondi: una connessione vuota resterebbe senza immagini."""

    async def scenario():
        requests: list[bytes] = []

        async def hub(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            requests.append(await reader.readexactly(9))
            writer.close()

        server = await asyncio.start_server(hub, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        live = LiveVideo(Identity("n1", None, None, f"http://127.0.0.1:{port}", "t"))
        task = asyncio.create_task(live.run())
        await asyncio.sleep(0.2)
        assert live._writer is None  # la telecamera non manda ancora niente
        for _ in range(40):
            live.feed(b"abcd")
            await asyncio.sleep(0.05)
            if requests:
                break
        assert requests == [b"4\r\nabcd\r\n"]
        task.cancel()
        server.close()

    asyncio.run(scenario())
