"""Visione della webcam dell'hub: movimento, persone, volti, mani, gesti e clip.

I fotogrammi arrivano da go2rtc come MJPEG, senza ricodifica. Il movimento si
cerca sempre, con poco calcolo; i modelli di MediaPipe girano solo mentre c'è
movimento o mentre qualcuno guarda il debug. Nessuna immagine esce da qui se
non le clip, che il backend scarica e poi cancella.

Il backend apre `GET /events?record=0|1&audio=0|1` e riceve una riga JSON per evento
(una riga vuota ogni pochi secondi serve a capire se ha chiuso):
- {"type": "ready"}
- {"type": "motion", "active": true|false}
- {"type": "detections", "items": [...]}      al massimo 5 al secondo, mentre analizza
- {"type": "presence", "people": n}           compare qualcuno dopo almeno 30 secondi
- {"type": "gesture", "name": "pollice_su"}   un gesto tenuto per circa mezzo secondo
- {"type": "hand"}                            una mano qualsiasi, tenuta per circa mezzo secondo
- {"type": "clip", "id": ..., "started_at": ..., "duration_s": ...}
- {"type": "light", "level": 0-100}           luce della stanza, ogni 10 secondi
- {"type": "audio", "error": null|"..."}      il microfono per l'audio delle clip funziona o no
- {"type": "error", "text": ...}

Ogni elemento di `items` ha `kind` (person, object, face, hand), `label`,
`score` e `box` [x, y, larghezza, altezza] in frazioni dell'immagine; le mani
hanno anche `points`, i 21 punti della mano.

Altre richieste: `POST /record?seconds=N`, `POST /record-motion?on=0|1`,
`POST /record-audio?on=0|1`, `POST /analyze?seconds=N` (debug),
`GET /clips/<id>.mp4`, `GET /clips/<id>.jpg`, `DELETE /clips/<id>`, `GET /health`.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
import uuid
import wave
from collections import deque
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np

PORT = 8094
STREAM_URL = os.environ.get("LUMA_VISION_STREAM", "http://media:1984/api/stream.mjpeg?src=camera_hub")
AUDIO_URL = os.environ.get("LUMA_VISION_AUDIO", "http://voice:8093/audio")
MODELS = Path(os.environ.get("LUMA_VISION_MODELS", "/models"))
CLIPS = Path(os.environ.get("LUMA_VISION_CLIPS", tempfile.gettempdir())) / "clips"

CAMERA_FPS = 15
ANALYZE_EVERY = 3  # un fotogramma su tre: 5 al secondo
MOTION_HOLD_S = 10  # senza movimento per questo tempo, il movimento finisce
PRE_ROLL_S = 3  # secondi di clip prima del movimento
CLIP_TAIL_S = 5
CLIP_MIN_S = 30  # una clip di movimento dura almeno così, anche se il movimento è breve
CLIP_MAX_S = 90
PRESENCE_GAP_S = 30
AUDIO_RATE = 16000  # come il servizio voice: mono, 16 bit
AUDIO_KEEP_S = CLIP_MAX_S + PRE_ROLL_S + 5
GESTURE_FRAMES = 3
GESTURE_COOLDOWN_S = 3
PING_S = 5
RETRY_S = 5
LIGHT_EVERY_S = 10

# Gesti di MediaPipe con i nomi usati dalle routine.
GESTURES = {
    "Closed_Fist": "pugno",
    "Open_Palm": "mano_aperta",
    "Pointing_Up": "indice_su",
    "Thumb_Up": "pollice_su",
    "Thumb_Down": "pollice_giu",
    "Victory": "vittoria",
    "ILoveYou": "ti_amo",
}
# Oggetti più comuni in casa, in italiano. Gli altri restano col nome inglese.
OBJECTS = {
    "person": "persona",
    "cat": "gatto",
    "dog": "cane",
    "chair": "sedia",
    "couch": "divano",
    "tv": "televisore",
    "laptop": "portatile",
    "cell phone": "telefono",
    "book": "libro",
    "bottle": "bottiglia",
    "cup": "tazza",
    "potted plant": "pianta",
    "dining table": "tavolo",
    "bed": "letto",
    "remote": "telecomando",
    "keyboard": "tastiera",
    "backpack": "zaino",
    "clock": "orologio",
}

Event = dict[str, Any]


# --- movimento --------------------------------------------------------------

MOTION_SIZE = (64, 36)
PIXEL_CHANGE = 12


class MotionDetector:
    """Come sul nodo (nodes/src/luma_node/motion.py): differenza tra fotogrammi da 64×36, senza i cambi di luce."""

    def __init__(self, sensitivity: int = 50) -> None:
        points = MOTION_SIZE[0] * MOTION_SIZE[1]
        self._min_changed = max(1, points * 0.1 * 10 ** (-sensitivity / 50))
        self._previous: np.ndarray | None = None

    def moved(self, gray: np.ndarray) -> bool:
        frame = gray.astype(np.int16)
        previous, self._previous = self._previous, frame
        if previous is None:
            return False
        diffs = frame - previous
        return int(np.count_nonzero(np.abs(diffs - diffs.mean()) > PIXEL_CHANGE)) >= self._min_changed


class LightMeter:
    """Luce della stanza, da 0 a 100.

    La webcam corregge da sola l'esposizione, quindi la luminosità media dell'immagine
    cambia poco. Con poca luce però allunga l'esposizione e manda meno fotogrammi
    (exposure_dynamic_framerate): la stima usa tutti e due gli indizi.
    """

    def __init__(self) -> None:
        self._frames: deque[float] = deque(maxlen=CAMERA_FPS * LIGHT_EVERY_S)
        self._mean = 0.0
        self._last = 0.0

    def frame(self, now: float) -> None:
        self._frames.append(now)

    def gray(self, image: np.ndarray) -> None:
        self._mean = float(image.mean())

    def level(self, now: float) -> int | None:
        if now - self._last < LIGHT_EVERY_S or len(self._frames) < 2:
            return None
        self._last = now
        fps = (len(self._frames) - 1) / max(self._frames[-1] - self._frames[0], 0.001)
        return round(100 * min(1.0, self._mean / 255 * 2) * min(1.0, fps / (CAMERA_FPS * 0.8)))


def small_gray(jpeg: bytes) -> np.ndarray | None:
    image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_REDUCED_GRAYSCALE_8)
    return None if image is None else cv2.resize(image, MOTION_SIZE, interpolation=cv2.INTER_AREA)


# --- gesti ------------------------------------------------------------------


class GestureFilter:
    """Un gesto vale solo se resta uguale per qualche fotogramma, e non si ripete subito."""

    def __init__(self) -> None:
        self._current: str | None = None
        self._count = 0
        self._last: dict[str, float] = {}

    def feed(self, name: str | None, now: float) -> str | None:
        if name != self._current:
            self._current, self._count = name, 0
        self._count += 1
        if name is None or self._count != GESTURE_FRAMES:
            return None
        if now - self._last.get(name, -GESTURE_COOLDOWN_S) < GESTURE_COOLDOWN_S:
            return None
        self._last[name] = now
        return name


# --- modelli ----------------------------------------------------------------


# EfficientDet-Lite0 vede spesso "persone" grandi dove non ce ne sono, per esempio intorno a un
# braccio teso. Una persona vale con un punteggio più alto degli altri oggetti, se il riquadro è
# più alto che largo (in piedi o seduta) oppure contiene un volto, e se ricompare nello stesso
# punto all'analisi dopo.
PERSON_SCORE = 0.55
PERSON_LARGE_SCORE = 0.75  # per un riquadro che prende più di metà immagine
PERSON_SAME_PLACE = 0.3  # sovrapposizione minima (IoU) tra due analisi


def overlap(a: list[float], b: list[float]) -> float:
    """Intersezione su unione di due riquadri [x, y, larghezza, altezza]."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    inter = max(0.0, w) * max(0.0, h)
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


class PersonFilter:
    """Tiene le persone credibili: punteggio sufficiente e presenti anche nell'analisi precedente."""

    def __init__(self) -> None:
        self._previous: list[list[float]] = []

    def keep(self, people: list[dict[str, Any]], faces: list[dict[str, Any]], aspect: float) -> list[dict[str, Any]]:
        """`aspect` è altezza su larghezza dell'immagine: i riquadri sono in frazioni."""

        def credible(p: dict[str, Any]) -> bool:
            x, y, w, h = p["box"]
            if p["score"] < (PERSON_LARGE_SCORE if w * h > 0.5 else PERSON_SCORE):
                return False
            upright = h * aspect >= w
            with_face = any(x <= f["box"][0] + f["box"][2] / 2 <= x + w and y <= f["box"][1] <= y + h for f in faces)
            return upright or with_face

        candidates = [p for p in people if credible(p)]
        kept = [p for p in candidates if any(overlap(p["box"], old) >= PERSON_SAME_PLACE for old in self._previous)]
        self._previous = [p["box"] for p in candidates]
        return kept


def _box(x0: float, y0: float, x1: float, y1: float) -> list[float]:
    x0, y0 = max(0.0, x0), max(0.0, y0)
    return [round(x0, 3), round(y0, 3), round(min(1.0, x1) - x0, 3), round(min(1.0, y1) - y0, 3)]


class Models:
    """Volti, mani con i gesti, oggetti. Si caricano la prima volta che servono."""

    def __init__(self) -> None:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        self._mp = mp
        video = vision.RunningMode.VIDEO
        self._faces = vision.FaceDetector.create_from_options(
            vision.FaceDetectorOptions(
                base_options=BaseOptions(model_asset_path=str(MODELS / "blaze_face_short_range.tflite")),
                running_mode=video,
                min_detection_confidence=0.6,
            )
        )
        # In modalità video la mano si segue da un fotogramma all'altro: la ricerca completa si fa solo se si perde.
        self._hands = vision.GestureRecognizer.create_from_options(
            vision.GestureRecognizerOptions(
                base_options=BaseOptions(model_asset_path=str(MODELS / "gesture_recognizer.task")),
                running_mode=video,
                num_hands=2,
            )
        )
        self._objects = vision.ObjectDetector.create_from_options(
            vision.ObjectDetectorOptions(
                base_options=BaseOptions(model_asset_path=str(MODELS / "efficientdet_lite0.tflite")),
                running_mode=video,
                score_threshold=0.45,
                max_results=10,
            )
        )
        self._last_objects: list[dict[str, Any]] = []
        self._people = PersonFilter()
        self._frame = 0

    def analyze(self, rgb: np.ndarray, ms: int) -> tuple[list[dict[str, Any]], str | None]:
        """Elementi trovati e gesto più sicuro, se c'è."""
        height, width = rgb.shape[:2]
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        items: list[dict[str, Any]] = []

        faces: list[dict[str, Any]] = []
        for d in self._faces.detect_for_video(image, ms).detections:
            b = d.bounding_box
            faces.append(
                {
                    "kind": "face",
                    "label": "volto",
                    "score": round(d.categories[0].score, 2),
                    "box": _box(
                        b.origin_x / width,
                        b.origin_y / height,
                        (b.origin_x + b.width) / width,
                        (b.origin_y + b.height) / height,
                    ),
                }
            )

        items += faces

        # Gli oggetti cambiano lentamente: un fotogramma su due.
        if self._frame % 2 == 0:
            self._last_objects = []
            for d in self._objects.detect_for_video(image, ms).detections:
                b, c = d.bounding_box, d.categories[0]
                self._last_objects.append(
                    {
                        "kind": "person" if c.category_name == "person" else "object",
                        "label": OBJECTS.get(c.category_name, c.category_name),
                        "score": round(c.score, 2),
                        "box": _box(
                            b.origin_x / width,
                            b.origin_y / height,
                            (b.origin_x + b.width) / width,
                            (b.origin_y + b.height) / height,
                        ),
                    }
                )
            people = [o for o in self._last_objects if o["kind"] == "person"]
            people = self._people.keep(people, faces, aspect=height / width)
            self._last_objects = [o for o in self._last_objects if o["kind"] != "person"] + people
        self._frame += 1
        items += self._last_objects

        hands = self._hands.recognize_for_video(image, ms)
        best: tuple[float, str] | None = None
        for landmarks, gestures in zip(hands.hand_landmarks, hands.gestures, strict=False):
            xs, ys = [p.x for p in landmarks], [p.y for p in landmarks]
            top = gestures[0] if gestures else None
            name = GESTURES.get(top.category_name) if top and top.score >= 0.6 else None
            if name and (best is None or top.score > best[0]):
                best = (top.score, name)
            items.append(
                {
                    "kind": "hand",
                    "label": name or "mano",
                    "score": round(top.score, 2) if top else 0,
                    "box": _box(min(xs), min(ys), max(xs), max(ys)),
                    "points": [[round(p.x, 3), round(p.y, 3)] for p in landmarks],
                }
            )
        return items, best[1] if best else None


# --- clip -------------------------------------------------------------------


class Sound:
    """L'audio degli ultimi secondi, in memoria: alla fine di una clip se ne ritaglia il suo pezzo."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data = bytearray()
        self._end = 0.0  # ora dell'ultimo campione

    def add(self, data: bytes, now: float) -> None:
        with self._lock:
            self._data += data
            self._end = now
            del self._data[: max(0, len(self._data) - AUDIO_KEEP_S * AUDIO_RATE * 2)]

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def cut(self, start: float, end: float) -> bytes | None:
        """L'audio tra due istanti, con silenzio all'inizio se il microfono si è aperto dopo."""
        with self._lock:
            last = len(self._data) - round((self._end - end) * AUDIO_RATE) * 2
            first = last - round((end - start) * AUDIO_RATE) * 2
            if not self._data or last <= 0:
                return None
            return bytes(max(0, -first)) + bytes(self._data[max(0, first) : last])


def record_sound(sound: Sound, out: queue.Queue[Event], stop: threading.Event) -> None:
    """Finché l'opzione è accesa legge il microfono dal servizio voice; quando si spegne lo lascia."""
    failed = False
    while not stop.is_set():
        if not control.record_audio:
            sound.clear()
            failed = False
            stop.wait(0.5)
            continue
        try:
            with urllib.request.urlopen(AUDIO_URL, timeout=10) as response:
                out.put({"type": "audio", "error": None})
                failed = False
                while control.record_audio and not stop.is_set() and (data := response.read(AUDIO_RATE // 5)):
                    sound.add(data, time.time())
        except OSError:
            if not failed:
                failed = True
                out.put({"type": "audio", "error": "Il microfono non risponde: le clip sono senza audio"})
        sound.clear()
        if control.record_audio:
            stop.wait(RETRY_S)


class Clip:
    """Una clip in scrittura: ffmpeg riceve i JPEG e scrive un MP4 H.264 a 640 punti."""

    def __init__(self, started_at: float, until: float | None) -> None:
        self.id = f"hub-{int(started_at)}-{uuid.uuid4().hex[:6]}"
        self.started_at = started_at
        self.until = until  # None: finisce quando finisce il movimento
        self.thumbnail: bytes | None = None
        self._frames = 0
        CLIPS.mkdir(parents=True, exist_ok=True)
        self._process = subprocess.Popen(
            [
                "ffmpeg", "-loglevel", "error", "-f", "mjpeg", "-framerate", str(CAMERA_FPS), "-i", "-",
                "-vf", "scale=640:-2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-y", str(CLIPS / f"{self.id}.mp4"),
            ],
            stdin=subprocess.PIPE,
        )  # fmt: skip

    def write(self, jpeg: bytes) -> None:
        assert self._process.stdin is not None
        self._process.stdin.write(jpeg)
        self._frames += 1

    def finish(self, ended_at: float, done: queue.Queue[Event], audio: bytes | None) -> None:
        """Chiude ffmpeg in un altro thread e poi annuncia la clip."""

        def close() -> None:
            assert self._process.stdin is not None
            self._process.stdin.close()
            if self._process.wait() != 0:
                done.put({"type": "error", "text": "Clip non scritta"})
                return
            if audio:
                self._add_audio(audio, ended_at - self.started_at)
            if self.thumbnail:
                image = cv2.imdecode(np.frombuffer(self.thumbnail, np.uint8), cv2.IMREAD_REDUCED_COLOR_4)
                cv2.imwrite(str(CLIPS / f"{self.id}.jpg"), image, [cv2.IMWRITE_JPEG_QUALITY, 80])
            duration = round(ended_at - self.started_at, 1)
            done.put({"type": "clip", "id": self.id, "started_at": self.started_at, "duration_s": duration})

        threading.Thread(target=close, daemon=True).start()

    def _add_audio(self, audio: bytes, duration_s: float) -> None:
        """Unisce l'audio senza ricodificare il video. Se non riesce, la clip resta muta."""
        video, wav, joined = (CLIPS / f"{self.id}{suffix}" for suffix in (".mp4", ".wav", ".audio.mp4"))
        with wave.open(str(wav), "wb") as file:
            file.setparams((1, 2, AUDIO_RATE, 0, "NONE", ""))
            file.writeframes(audio)
        # Al buio la webcam rallenta: il video si riporta alla durata vera, altrimenti l'audio non è in passo.
        scale = duration_s / (self._frames / CAMERA_FPS)
        result = subprocess.run(
            [
                "ffmpeg", "-loglevel", "error", "-itsscale", f"{scale:.4f}", "-i", str(video), "-i", str(wav),
                "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "64k",
                "-movflags", "+faststart", "-y", str(joined),
            ],
            check=False,
        )  # fmt: skip
        if result.returncode == 0:
            joined.replace(video)
        joined.unlink(missing_ok=True)
        wav.unlink()


# --- ciclo principale ---------------------------------------------------------


class Control:
    """Richieste che arrivano mentre il ciclo gira: registrare adesso, analizzare per il debug."""

    def __init__(self) -> None:
        self.record_motion = False
        self.record_audio = False
        self.record_request: float | None = None  # secondi richiesti
        self.analyze_until = 0.0


control = Control()


def mjpeg_frames(url: str) -> Iterator[bytes]:
    """I JPEG di uno stream multipart di go2rtc."""
    with urllib.request.urlopen(url, timeout=10) as response:
        while line := response.readline():
            if not line.startswith(b"--"):
                continue
            length = 0
            while (header := response.readline().strip()) != b"":
                name, _, value = header.partition(b":")
                if name.strip().lower() == b"content-length":
                    length = int(value)
            if length:
                yield response.read(length)


class Vision:
    def __init__(self, models_factory: Any = Models) -> None:
        self._models_factory = models_factory
        self._models: Any = None
        self.motion = MotionDetector()
        self.gestures = GestureFilter()
        self.hands = GestureFilter()  # la stessa regola per "una mano qualsiasi"
        self.light = LightMeter()
        self.events: queue.Queue[Event] = queue.Queue()
        self.sound = Sound()
        self._pre_roll: deque[tuple[float, bytes]] = deque(maxlen=PRE_ROLL_S * CAMERA_FPS)
        self._clip: Clip | None = None
        self._frame = 0
        self._last_motion = 0.0
        self._moving = False
        self._last_people = 0.0
        self._announced_people = False

    def feed(self, jpeg: bytes, now: float) -> list[Event]:
        """Un fotogramma della webcam. Restituisce gli eventi da mandare al backend."""
        out: list[Event] = []
        self._frame += 1
        self.light.frame(now)
        if self._frame % ANALYZE_EVERY == 0:
            out += self._analyze(jpeg, now)
        self._record(jpeg, now)
        while not self.events.empty():
            out.append(self.events.get())
        return out

    def _analyze(self, jpeg: bytes, now: float) -> list[Event]:
        out: list[Event] = []
        gray = small_gray(jpeg)
        if gray is None:
            return out
        self.light.gray(gray)
        if (level := self.light.level(now)) is not None:
            out.append({"type": "light", "level": level})
        if self.motion.moved(gray):
            self._last_motion = now
            if not self._moving:
                self._moving = True
                out.append({"type": "motion", "active": True})
        elif self._moving and now - self._last_motion > MOTION_HOLD_S:
            self._moving = False
            out.append({"type": "motion", "active": False})

        if not (self._moving or now < control.analyze_until):
            return out
        if self._models is None:
            self._models = self._models_factory()
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_REDUCED_COLOR_2)
        items, gesture = self._models.analyze(cv2.cvtColor(image, cv2.COLOR_BGR2RGB), int(now * 1000))
        out.append({"type": "detections", "items": items})

        people = sum(1 for i in items if i["kind"] in ("person", "face"))
        if people:
            if not self._announced_people:
                self._announced_people = True
                out.append({"type": "presence", "people": people})
            self._last_people = now
            if self._clip and self._clip.thumbnail is None:
                self._clip.thumbnail = jpeg
        elif now - self._last_people > PRESENCE_GAP_S:
            self._announced_people = False

        if name := self.gestures.feed(gesture, now):
            out.append({"type": "gesture", "name": name})
        if self.hands.feed("mano" if any(i["kind"] == "hand" for i in items) else None, now):
            out.append({"type": "hand"})
        return out

    def _record(self, jpeg: bytes, now: float) -> None:
        clip = self._clip
        # Stessa misura per aprire e chiudere: con self._moving, che dura MOTION_HOLD_S, una clip
        # chiusa dopo CLIP_TAIL_S ne riapriva subito un'altra vuota.
        recent_motion = now - self._last_motion <= CLIP_TAIL_S
        if clip is None:
            requested, control.record_request = control.record_request, None
            if requested or (control.record_motion and self._moving and recent_motion):
                started_at = self._pre_roll[0][0] if self._pre_roll else now
                clip = self._clip = Clip(started_at, now + requested if requested else None)
                for _, old in self._pre_roll:
                    clip.write(old)
            else:
                self._pre_roll.append((now, jpeg))
                return
        clip.write(jpeg)
        if clip.thumbnail is None and self._moving:
            clip.thumbnail = jpeg
        ended = (now >= clip.until) if clip.until else (not recent_motion and now - clip.started_at >= CLIP_MIN_S)
        if ended or now - clip.started_at > CLIP_MAX_S:
            clip.thumbnail = clip.thumbnail or jpeg
            clip.finish(now, self.events, self.sound.cut(clip.started_at, now))
            self._clip = None
            self._pre_roll.clear()


def events() -> Iterator[Event | None]:
    """Eventi della webcam, con None ogni pochi secondi per accorgersi se il backend ha chiuso."""
    vision = Vision()
    stop = threading.Event()
    threading.Thread(target=record_sound, args=(vision.sound, vision.events, stop), daemon=True).start()
    try:
        yield {"type": "ready"}
        ping = time.monotonic()
        while True:
            try:
                for jpeg in mjpeg_frames(STREAM_URL):
                    yield from vision.feed(jpeg, time.time())
                    if time.monotonic() - ping > PING_S:
                        ping = time.monotonic()
                        yield None
                raise OSError("lo stream si è chiuso")
            except OSError as exc:
                yield {"type": "error", "text": f"La webcam non risponde ({exc})"}
                time.sleep(RETRY_S)
                yield None
    finally:
        stop.set()


# --- server -----------------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    busy = threading.Lock()

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path == "/health":
            self._empty(204)
        elif url.path == "/events":
            self._events(parse_qs(url.query))
        elif url.path.startswith("/clips/") and url.path.endswith((".mp4", ".jpg")):
            self._file(CLIPS / Path(url.path).name)
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        url = urlparse(self.path)
        query = parse_qs(url.query)
        seconds = float(query.get("seconds", ["15"])[0])
        if url.path == "/record-motion":
            control.record_motion = query.get("on", ["0"])[0] == "1"
        elif url.path == "/record-audio":
            control.record_audio = query.get("on", ["0"])[0] == "1"
        elif url.path == "/record":
            control.record_request = min(max(seconds, 5), CLIP_MAX_S)
        elif url.path == "/analyze":
            control.analyze_until = time.time() + min(max(seconds, 0), 120)
        else:
            self.send_error(404)
            return
        self._empty(204)

    def do_DELETE(self) -> None:
        name = Path(urlparse(self.path).path).name
        for suffix in (".mp4", ".jpg"):
            (CLIPS / f"{name}{suffix}").unlink(missing_ok=True)
        self._empty(204)

    def _events(self, query: dict[str, list[str]]) -> None:
        if not self.busy.acquire(blocking=False):
            self.send_error(409)
            return
        control.record_motion = query.get("record", ["0"])[0] == "1"
        control.record_audio = query.get("audio", ["0"])[0] == "1"
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            for event in events():
                self.wfile.write((json.dumps(event) if event else "").encode() + b"\n")
        except (BrokenPipeError, ConnectionResetError):
            pass  # il backend ha chiuso: la webcam si libera
        finally:
            self.busy.release()

    def _file(self, path: Path) -> None:
        if not path.is_file():
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4" if path.suffix == ".mp4" else "image/jpeg")
        self.send_header("Content-Length", str(path.stat().st_size))
        self.end_headers()
        with path.open("rb") as file:
            shutil.copyfileobj(file, self.wfile)

    def _empty(self, status: int) -> None:
        self.send_response(status)
        self.end_headers()

    def log_message(self, *_: object) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
