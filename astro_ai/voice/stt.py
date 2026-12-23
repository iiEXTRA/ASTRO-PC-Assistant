"""Speech-to-text with faster-whisper, running locally (GPU when available)."""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from dataclasses import dataclass

import numpy as np

log = logging.getLogger(__name__)

SPOKEN = ("ar", "en")   # the languages ASTRO understands
AUTO = "auto"


def pick_model(name: str, has_gpu: bool) -> str:
    """'auto': the accurate model on an NVIDIA GPU, a small one that keeps up on a plain CPU."""
    if name != AUTO:
        return name
    return "large-v3-turbo" if has_gpu else "small"


def has_cuda() -> bool:
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def best_spoken(probs: list[tuple[str, float]] | None) -> str:
    """The likelier of ASTRO's languages (a short Arabic command was once heard as Turkish)."""
    d = dict(probs or [])
    return max(SPOKEN, key=lambda lang: d.get(lang, 0.0))


def _add_cuda_dll_dirs() -> None:
    """Let ctranslate2 find cuBLAS/cuDNN installed as pip wheels (nvidia-*-cu12)."""
    if sys.platform != "win32":
        return
    from .speech_pack import cuda_dirs

    for bin_dir in cuda_dirs():
        try:
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
        except OSError:
            pass


@dataclass
class Transcript:
    text: str
    language: str          # 'ar' | 'en' | ...
    probability: float


class SpeechToText:
    def __init__(self, model: str = "large-v3-turbo", device: str = "auto", language: str = "auto"):
        self.model_name = model
        self.device_pref = device
        self.language = language
        self.device = "?"
        self.compute_type = "?"
        self._model = None
        self._lock = threading.Lock()
        self._infer = threading.Lock()      # one inference at a time
        self._last_used = 0.0
        self.load_error: str | None = None

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        """Load the model (downloads it on first run, ~1.6 GB for large-v3-turbo)."""
        with self._lock:
            if self._model is not None:
                return
            _add_cuda_dll_dirs()
            from faster_whisper import WhisperModel

            gpu = self.device_pref != "cpu" and has_cuda()
            attempts = []
            if gpu and self.device_pref in ("auto", "cuda"):
                attempts.append(("cuda", "int8_float16"))   # ~0.9 GB VRAM instead of ~2.2 GB
                attempts.append(("cuda", "float16"))
            if self.device_pref in ("auto", "cpu") or not attempts:
                attempts.append(("cpu", "int8"))
            last_exc: Exception | None = None
            for device, ctype in attempts:
                try:
                    from ..config import local_model_dir

                    name = pick_model(self.model_name, device == "cuda")
                    source = local_model_dir(name) or name
                    model = WhisperModel(str(source), device=device, compute_type=ctype)
                    # Run a tiny inference: CUDA DLL problems only show up here.
                    list(model.transcribe(np.zeros(16000, dtype=np.float32), language="en")[0])
                    self._model, self.device, self.compute_type = model, device, ctype
                    self.load_error = None
                    self._last_used = time.monotonic()
                    log.info("STT ready: %s on %s (%s)", name, device, ctype)
                    return
                except Exception as exc:  # fall back to the next option, but remember why
                    log.warning("STT load on %s failed: %s", device, exc)
                    last_exc = exc
            self.load_error = str(last_exc) if last_exc else "unknown error"
            raise RuntimeError(self.load_error)

    def warm(self) -> None:
        """Wake the GPU while the user is still speaking (the first run after a long idle is slow)."""
        if self._model is None or time.monotonic() - self._last_used < 45:
            return
        with self._infer:
            list(self._model.transcribe(np.zeros(8000, dtype=np.float32), language="en", beam_size=1)[0])
            self._last_used = time.monotonic()

    def transcribe(self, audio: np.ndarray) -> Transcript:
        self.load()
        with self._infer:
            segments, info = self._run(audio, None if self.language == "auto" else self.language)
            if info.language not in SPOKEN:   # segments are lazy: nothing was decoded yet
                segments, info = self._run(audio, best_spoken(info.all_language_probs))
            text = " ".join(s.text.strip() for s in segments).strip()
            self._last_used = time.monotonic()
        return Transcript(text=text, language=info.language, probability=float(info.language_probability))

    def _run(self, audio: np.ndarray, language: str | None):
        return self._model.transcribe(
            audio,
            language=language,
            beam_size=2,   # same text as 5 in tests, faster
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt="ASTRO, Discord, Steam, YouTube, Chrome. افتح، شغّل، سكّر، الصوت، الإضاءة.",
        )
