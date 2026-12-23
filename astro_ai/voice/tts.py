"""Text-to-speech with Edge TTS. Synthesis runs in a worker thread; playback
happens in the UI (QMediaPlayer) so it can be interrupted instantly."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import threading
from pathlib import Path

from ..config import data_dir

log = logging.getLogger(__name__)

_ARABIC = re.compile(r"[؀-ۿ]")
CACHE_FILES = 150   # short replies repeat a lot: play them again without the network


def is_arabic(text: str) -> bool:
    return bool(_ARABIC.search(text))


class TextToSpeech:
    def __init__(self, voice_ar: str, voice_en: str, rate: str = "+0%"):
        self.voice_ar = voice_ar
        self.voice_en = voice_en
        self.rate = rate
        self._dir = data_dir() / "tts"
        self._dir.mkdir(exist_ok=True)

    def voice_for(self, text: str) -> str:
        return self.voice_ar if is_arabic(text) else self.voice_en

    def synthesize(self, text: str) -> Path:
        """Return an mp3 file path. Raises on network/service failure."""
        voice = self.voice_for(text)
        key = hashlib.sha256(f"{voice}|{self.rate}|{text}".encode()).hexdigest()[:24]
        path = self._dir / f"{key}.mp3"
        if path.is_file() and path.stat().st_size > 0:
            os.utime(path)   # recently used: the last to be cleaned up
            return path
        import edge_tts

        tmp = self._dir / f"{key}.{threading.get_ident()}.part"

        async def run() -> None:
            await asyncio.wait_for(edge_tts.Communicate(text, voice, rate=self.rate).save(str(tmp)), 15)

        try:
            asyncio.run(run())
            os.replace(tmp, path)   # never leave a half-written file under the real name
        finally:
            tmp.unlink(missing_ok=True)
        self._trim()
        return path

    def _trim(self) -> None:
        files = sorted(self._dir.glob("*.mp3"), key=lambda f: f.stat().st_mtime, reverse=True)
        for f in files[CACHE_FILES:]:
            try:
                f.unlink()
            except OSError:   # still playing
                pass
