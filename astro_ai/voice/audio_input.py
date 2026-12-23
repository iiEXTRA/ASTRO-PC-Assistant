"""Microphone capture with live levels (for the waveform) and end-of-speech detection."""
from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable

import numpy as np

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
BLOCK_MS = 30
BLOCK = SAMPLE_RATE * BLOCK_MS // 1000


@dataclass
class EndpointConfig:
    silence_ms: int = 900
    max_record_s: float = 20.0
    no_speech_timeout_s: float = 6.0
    calibrate_ms: int = 240
    min_threshold: float = 0.012
    noise_factor: float = 3.0
    start_frames: int = 3


class Endpointer:
    """Energy-based voice activity / end-of-utterance detector (pure, unit-tested)."""

    def __init__(self, cfg: EndpointConfig):
        self.cfg = cfg
        self.elapsed_ms = 0
        self.noise = 0.0
        self._calib: list[float] = []
        self.speech_started = False
        self._loud_run = 0
        self._silence_ms = 0

    @property
    def threshold(self) -> float:
        return max(self.cfg.min_threshold, self.noise * self.cfg.noise_factor)

    def feed(self, rms: float, ms: int = BLOCK_MS) -> str:
        """Returns 'continue' | 'end' (speech finished) | 'no_speech' | 'max_length'."""
        self.elapsed_ms += ms
        if self.elapsed_ms <= self.cfg.calibrate_ms:
            self._calib.append(rms)
            self.noise = float(np.median(self._calib))
            return "continue"
        loud = rms > self.threshold
        if not self.speech_started:
            self._loud_run = self._loud_run + 1 if loud else 0
            if self._loud_run >= self.cfg.start_frames:
                self.speech_started = True
            elif self.elapsed_ms >= self.cfg.no_speech_timeout_s * 1000:
                return "no_speech"
            else:
                # slowly track the room noise while waiting
                self.noise = 0.95 * self.noise + 0.05 * rms if not loud else self.noise
        else:
            self._silence_ms = 0 if loud else self._silence_ms + ms
            if self._silence_ms >= self.cfg.silence_ms:
                return "end"
        if self.elapsed_ms >= self.cfg.max_record_s * 1000:
            return "max_length"
        return "continue"


def list_input_devices() -> list[dict]:
    """Input devices of the default host API (avoids MME/WASAPI duplicates)."""
    import sounddevice as sd

    try:
        default_in = sd.default.device[0]
        host = sd.query_devices(default_in)["hostapi"] if default_in is not None and default_in >= 0 else 0
        out = []
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0 and d["hostapi"] == host:
                out.append({"index": i, "name": d["name"], "default": i == default_in})
        return out
    except Exception:
        log.exception("could not list audio input devices")
        return []


def resolve_device(name: str | None) -> int | None:
    if not name:
        return None
    for d in list_input_devices():
        if d["name"] == name:
            return d["index"]
    return None  # saved device missing -> Windows default


class MicRecorder:
    def __init__(self, device_name: str | None, cfg: EndpointConfig):
        self.device_name = device_name
        self.cfg = cfg

    def record(self, cancel: threading.Event, stop: threading.Event,
               on_level: Callable[[float], None] | None = None) -> tuple[np.ndarray, str]:
        """Record one utterance. Returns (audio float32 16 kHz mono, reason).

        reason: 'end' | 'stopped' (user released/pressed again) | 'no_speech' |
                'max_length' | 'cancelled'
        """
        import sounddevice as sd

        q: queue.Queue[np.ndarray] = queue.Queue()

        def callback(indata, frames, t, status):  # runs on PortAudio's thread
            q.put(indata[:, 0].copy())

        ep = Endpointer(self.cfg)
        chunks: list[np.ndarray] = []
        reason = "end"
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=BLOCK,
                            device=resolve_device(self.device_name), callback=callback):
            while True:
                if cancel.is_set():
                    reason = "cancelled"
                    break
                try:
                    block = q.get(timeout=0.5)
                except queue.Empty:
                    continue
                chunks.append(block)
                rms = float(np.sqrt(np.mean(block * block))) if block.size else 0.0
                if on_level:
                    on_level(min(1.0, rms * 12.0))
                if stop.is_set():
                    reason = "stopped"
                    break
                state = ep.feed(rms)
                if state != "continue":
                    reason = state
                    break
        if on_level:
            on_level(0.0)
        audio = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
        if reason == "stopped" and not ep.speech_started and audio.size < SAMPLE_RATE // 2:
            reason = "no_speech"
        return audio, reason
