"""Dalle frasi trascritte agli eventi. Il modello vero si prova sul Pi (voice/README.md)."""

from types import SimpleNamespace

import luma_voice as voice
import numpy as np
import pytest

S = voice.RATE


class FakeVad:
    """Parla quando i campioni sono diversi da zero; chiude la frase al primo silenzio."""

    def __init__(self) -> None:
        self.segments: list[np.ndarray] = []
        self.current = np.zeros(0, np.float32)

    def accept_waveform(self, samples: np.ndarray) -> None:
        if samples.any():
            self.current = np.concatenate([self.current, samples])
        elif len(self.current):
            self.segments.append(self.current)
            self.current = np.zeros(0, np.float32)

    def is_speech_detected(self) -> bool:
        return len(self.current) > 0

    @property
    def current_segment(self) -> SimpleNamespace:
        return SimpleNamespace(samples=self.current)

    @property
    def front(self) -> SimpleNamespace:
        return SimpleNamespace(samples=self.segments[0])

    def pop(self) -> None:
        self.segments.pop(0)

    def empty(self) -> bool:
        return not self.segments


def hear(*phrases: tuple[float, str], silence_s: float = 1) -> tuple[list[voice.Event], int]:
    """Ogni frase dura i secondi indicati e vale il suo numero d'ordine, così il finto modello la riconosce."""
    calls = 0

    def transcribe(samples: np.ndarray) -> str:
        nonlocal calls
        calls += 1
        seconds, text = phrases[int(samples[0]) - 1]
        whole = len(samples) >= seconds * S
        return text if whole else text[: int(len(text) * len(samples) / S / seconds) + 1]

    listener = voice.Listener(transcribe, FakeVad())
    events = []
    for number, (seconds, _) in enumerate(phrases, 1):
        audio = np.concatenate(
            [np.full(int(seconds * S), number, np.float32), np.zeros(int(silence_s * S), np.float32)]
        )
        for i in range(0, len(audio), voice.CHUNK):
            events += listener.feed(audio[i : i + voice.CHUNK])
    return events, calls


@pytest.mark.parametrize("wake", ["Hey Luma,", "Ehi Luma.", "È il Luma,", "E Luma", "En uma.", "Ei Uma!"])
def test_wake_is_recognised_however_it_is_written(wake: str) -> None:
    assert voice.WAKE.sub("", f"{wake} accendi la luce") == "accendi la luce"


@pytest.mark.parametrize("text", ["Ehi Luca, vieni qui", "La luna piena", "E una volta", "Il lume è acceso", "Ehi"])
def test_other_words_do_not_wake(text: str) -> None:
    assert voice.WAKE.match(text) is None


def test_phrase_in_one_breath() -> None:
    events, _ = hear((4, "Ehi Luma, accendi la luce"))
    assert events == [{"phase": "listening"}, {"phase": "phrase", "text": "Accendi la luce"}]


def test_wake_alone_then_phrase() -> None:
    events, _ = hear((0.8, "Hey Luma."), (1.5, "che ore sono?"), (1.5, "che ore sono?"))
    assert events == [{"phase": "listening"}, {"phase": "phrase", "text": "Che ore sono?"}]


def test_wake_alone_expires() -> None:
    events, _ = hear((0.8, "Hey Luma."), silence_s=voice.WAIT_S + 1)
    assert events == [{"phase": "listening"}, {"phase": "idle"}]


def test_long_talk_is_checked_once_and_discarded() -> None:
    events, calls = hear((15, "Ieri sera abbiamo parlato a lungo, poi ho detto ehi Luma"))
    assert events == [] and calls == 1


def test_the_microphone_opens_once_for_everyone(monkeypatch) -> None:
    opened, closed = [], []

    def fake(stop):
        opened.append(1)
        while not stop.wait(0.01):
            yield b"\x01\x00" * voice.CHUNK
        closed.append(1)

    monkeypatch.setattr(voice, "microphone", fake)
    shared = voice.SharedMicrophone()
    with shared.open() as first:
        with shared.open() as second:
            assert first.get(timeout=2) == second.get(timeout=2)
        first.get(timeout=2)
        assert opened == [1] and closed == []
    assert closed == [1]
    with shared.open() as again:
        assert again.get(timeout=2)
    assert opened == [1, 1] and closed == [1, 1]
