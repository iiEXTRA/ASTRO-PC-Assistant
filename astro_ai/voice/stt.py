"""Speech-to-text with faster-whisper, running locally (GPU when available)."""
from __future__ import annotations

import logging
import os
import re
import sys
import threading
import time
from dataclasses import dataclass

import numpy as np

log = logging.getLogger(__name__)

SPOKEN = ("ar", "en")   # the languages ASTRO understands
AUTO = "auto"
# Example commands: they pull the model towards Gulf dialect and the words people really say here.
# (Measured 2026-12: Arabic commands heard better and in half the time than with a word list.)
PROMPTS = {
    "ar": ("أوامر صوتية للكمبيوتر باللهجة السعودية: طف البي سي. اكتم المايك، شيل كتم المايك، فك الميوت، سو ديفن. "
           "ادخل روم الديوانية، اطلع من الروم. افتح سكرين شير، قفل الشير. قصّر الصوت، علّ الصوت. سكّر Chrome. "
           "افتح Discord، Steam، YouTube. غيّر الإضاءة بنفسجي، المراوح، الرامات، حط ثيم كوزي. شغل وضع القيمنق. "
           "انقل البرنامج للشاشة الثانية. وقف الأغنية."),
    "en": ("Voice commands for the PC: open Steam. Mute my mic. Turn off the lights. Move Discord to the second "
           "screen. Pause YouTube. Set the volume to 40."),
}
EN_SURE = 0.6   # English only when the model is fairly sure: a wrong guess ruins an Arabic command
# What the model writes when it hears nothing but noise (learnt from video subtitles)
_NOISE_TEXT = re.compile(
    r"(اشتركوا في القناه|اشترك في القناه|لا تنسوا الاشتراك.*|شكرا( لكم)?( علي| ل)? ?ال?مشاهده|شكرا للمشاهده|"
    r"ترجمه نانسي قنقر|نانسي قنقر|موسيقي|thanks? (you )?for watching|please subscribe|subscribe)")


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
    """Arabic, unless the model is fairly sure it heard English (a short Arabic command was once
    heard as Turkish, another as Spanish)."""
    d = dict(probs or [])
    en, ar = d.get("en", 0.0), d.get("ar", 0.0)
    return "en" if en >= EN_SURE or (en >= 0.25 and ar < 0.1) else "ar"


def is_noise(text: str) -> bool:
    """A known phantom sentence, not something the user said."""
    t = re.sub("[أإآ]", "ا", text.lower()).replace("ة", "ه").replace("ى", "ي")
    t = re.sub(r"[ً-ْـ]|[^\w\s]", "", t).strip()
    return bool(_NOISE_TEXT.fullmatch(t))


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
            language, sure = self.language, 1.0
            if language in SPOKEN:
                segments, _ = self._run(audio, language, language)
            else:   # segments are lazy: nothing is decoded until they are read
                segments, info = self._run(audio, None, "ar")
                probs = info.all_language_probs or [(info.language, info.language_probability)]
                language = best_spoken(probs)
                sure = dict(probs).get(language, 0.0)
                if language != "ar" or info.language != "ar":
                    segments, _ = self._run(audio, language, language)
            text = " ".join(s.text.strip() for s in segments).strip()
            self._last_used = time.monotonic()
        if is_noise(text):
            log.info("ignored a phantom sentence")
            text = ""
        return Transcript(text=text, language=language, probability=float(sure))

    def _run(self, audio: np.ndarray, language: str | None, prompt: str):
        return self._model.transcribe(
            audio,
            language=language,
            beam_size=2,   # same text as 5 in tests, faster
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=PROMPTS[prompt],
        )
