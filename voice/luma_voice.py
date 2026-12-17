"""Ascolto di "Hey Luma" sull'hub (piano, R-52, D-21 e D-22).

Il backend apre `GET /listen` e riceve una riga JSON per ogni evento:
- {"phase": "ready"}                 il microfono è aperto
- {"phase": "listening"}             ha sentito "Hey Luma"
- {"phase": "phrase", "text": ...}   la frase da mandare all'agente
- {"phase": "idle"}                  dopo "Hey Luma" non è arrivata nessuna frase
- {"phase": "error", "text": ...}    microfono assente o scollegato

Il microfono è aperto solo finché il backend ascolta. L'audio resta in memoria e
non esce da questo processo: di ogni frase si guardano i primi due secondi e, se
non comincia con "Hey Luma", si scarta.
"""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
import wave
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import sherpa_onnx

PORT = 8093
RATE = 16000
CHUNK = RATE // 10
MODELS = Path(os.environ.get("LUMA_VOICE_MODELS", "/models"))
# un file WAV al posto del microfono, per le prove
SIM_MICROPHONE = os.environ.get("LUMA_SIM_MICROPHONE")

PAUSE_S = 0.8  # silenzio che chiude una frase
MAX_PHRASE_S = 20
WAKE_S = 2  # quanto basta per sentire "Hey Luma"
WAIT_S = 8  # attesa della frase dopo un "Hey Luma" detto da solo
PING_S = 5

# Il modello italiano scrive "Hey Luma" in più modi: "Ehi Luma", "È il Luma", "En uma".
WAKE = re.compile(r"^\W*(?:h?e[hiy]?i?|en|è|é|ei)\W+(?:il\s+)?l?uma\b\W*", re.IGNORECASE)

Samples = np.ndarray
Event = dict[str, str]


class MicrophoneError(Exception):
    pass


class Transcriber:
    """Parakeet TDT v3, spinto a riconoscere il nome "Luma"."""

    def __init__(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".txt") as names:
            names.write("Ehi Luma\nHey Luma\nLuma\n")
            names.flush()
            self._model = sherpa_onnx.OfflineRecognizer.from_transducer(
                encoder=str(MODELS / "encoder.int8.onnx"),
                decoder=str(MODELS / "decoder.int8.onnx"),
                joiner=str(MODELS / "joiner.int8.onnx"),
                tokens=str(MODELS / "tokens.txt"),
                bpe_vocab=str(MODELS / "bpe.vocab"),
                modeling_unit="bpe",
                model_type="nemo_transducer",
                decoding_method="modified_beam_search",
                hotwords_file=names.name,
                hotwords_score=2.5,
                num_threads=4,
            )

    def __call__(self, samples: Samples) -> str:
        stream = self._model.create_stream()
        # un po' di silenzio intorno: senza, il modello perde la prima e l'ultima sillaba
        stream.accept_waveform(RATE, np.pad(samples, (RATE // 3, RATE // 2)))
        self._model.decode_stream(stream)
        return stream.result.text.strip()


def speech_detector() -> sherpa_onnx.VoiceActivityDetector:
    config = sherpa_onnx.VadModelConfig()
    config.sample_rate = RATE
    config.silero_vad.model = str(MODELS / "silero_vad.onnx")
    config.silero_vad.min_silence_duration = PAUSE_S
    config.silero_vad.max_speech_duration = MAX_PHRASE_S
    return sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=2 * MAX_PHRASE_S)


class Listener:
    """Dai campioni agli eventi. I tempi si contano sull'audio, non sull'orologio."""

    def __init__(self, transcribe: Callable[[Samples], str], vad: sherpa_onnx.VoiceActivityDetector) -> None:
        self._transcribe = transcribe
        self._vad = vad
        self._time = 0.0
        self._waiting_until: float | None = None
        # esito del controllo sui primi due secondi; None = non ancora fatto
        self._awake: bool | None = None

    def feed(self, samples: Samples) -> Iterator[Event]:
        self._time += len(samples) / RATE
        self._vad.accept_waveform(samples)
        speaking = self._vad.is_speech_detected()
        if speaking and self._waiting_until is None and self._awake is None:
            start = self._vad.current_segment.samples
            if len(start) >= WAKE_S * RATE:
                self._awake = bool(WAKE.match(self._transcribe(np.array(start[: WAKE_S * RATE], np.float32))))
                if self._awake:
                    yield {"phase": "listening"}
        while not self._vad.empty():
            segment = np.array(self._vad.front.samples, np.float32)
            self._vad.pop()
            yield from self._phrase(segment)
            self._awake = None
        if self._waiting_until is not None and not speaking and self._time > self._waiting_until:
            self._waiting_until = None
            yield {"phase": "idle"}

    def _phrase(self, segment: Samples) -> Iterator[Event]:
        if self._awake is False:
            return
        text = self._transcribe(segment)
        wake = WAKE.match(text)
        if not (wake or self._awake or self._waiting_until):
            return
        phrase = text[wake.end() :] if wake else text
        if phrase:
            self._waiting_until = None
            yield {"phase": "phrase", "text": phrase[0].upper() + phrase[1:]}
        else:
            self._waiting_until = self._time + WAIT_S
            yield {"phase": "listening"}


# --- microfono -------------------------------------------------------------


def microphone_device() -> str:
    """Il primo dispositivo di cattura: la webcam è l'unico microfono dell'hub."""
    for device in sorted(Path("/dev/snd").glob("pcmC*D*c")):
        card, number = device.name.removeprefix("pcmC").removesuffix("c").split("D")
        return f"plughw:{card},{number}"
    raise MicrophoneError("Nessun microfono collegato all’hub")


def microphone(stop: threading.Event) -> Iterator[Samples]:
    command = ["arecord", "-q", "-D", microphone_device(), "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        assert process.stdout is not None
        try:
            while not stop.is_set() and (data := process.stdout.read(CHUNK * 2)):
                yield to_samples(data)
        finally:
            process.terminate()
    if not stop.is_set():
        raise MicrophoneError("Il microfono non risponde")


def recording(path: str, stop: threading.Event) -> Iterator[Samples]:
    """Il file alla velocità del parlato, poi silenzio."""
    with wave.open(path) as file:
        while not stop.is_set():
            time.sleep(CHUNK / RATE)
            data = file.readframes(CHUNK)
            yield to_samples(data) if data else np.zeros(CHUNK, np.float32)


def to_samples(data: bytes) -> Samples:
    return np.frombuffer(data, np.int16).astype(np.float32) / 32768


def listen() -> Iterator[Event | None]:
    """Eventi del microfono, con None ogni pochi secondi per accorgersi se il backend ha chiuso."""
    listener = Listener(Transcriber(), speech_detector())
    # un thread legge il microfono: durante una trascrizione l'audio non si perde
    audio: queue.Queue[Samples | MicrophoneError] = queue.Queue()
    stop = threading.Event()

    def read() -> None:
        try:
            for samples in recording(SIM_MICROPHONE, stop) if SIM_MICROPHONE else microphone(stop):
                audio.put(samples)
        except MicrophoneError as exc:
            audio.put(exc)

    threading.Thread(target=read, daemon=True).start()
    yield {"phase": "ready"}
    ping = time.monotonic()
    try:
        while True:
            item = audio.get()
            if isinstance(item, MicrophoneError):
                yield {"phase": "error", "text": str(item)}
                return
            yield from listener.feed(item)
            if time.monotonic() - ping > PING_S:
                ping = time.monotonic()
                yield None
    finally:
        stop.set()


# --- server ----------------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    busy = threading.Lock()

    def do_GET(self) -> None:
        if self.path == "/health":
            self.send_response(204)
            self.end_headers()
        elif self.path != "/listen":
            self.send_error(404)
        elif not self.busy.acquire(blocking=False):
            self.send_error(409)
        else:
            try:
                self._listen()
            except (BrokenPipeError, ConnectionResetError):
                pass  # il backend ha chiuso
            finally:
                self.busy.release()

    def _listen(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        for event in listen():
            self.wfile.write((json.dumps(event) if event else "").encode() + b"\n")

    def log_message(self, *_: object) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
