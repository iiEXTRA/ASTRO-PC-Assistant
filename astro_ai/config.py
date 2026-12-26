"""Paths and default settings for ASTRO AI.

Settings live in SQLite (see core.storage). DEFAULTS is the single source of
truth for every key and its default value; anything not stored yet falls back
here. Secrets (API keys) are NOT in here: see core.secrets.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

APP_NAME = "ASTRO AI"
APP_VERSION = "1.0.3"

PACKAGE_DIR = Path(__file__).resolve().parent
# The program's own folder (where it was installed). When it holds a "data" folder the install is
# self-contained: settings, logs and the speech model live next to the program.
ROOT_DIR = PACKAGE_DIR.parent


def data_dir() -> Path:
    """Settings/logs folder: ASTRO_DATA_DIR (tests), else <program>\\data if present,
    else %APPDATA%\\ASTRO AI."""
    override = os.environ.get("ASTRO_DATA_DIR")
    if override:
        base = Path(override)
    elif (ROOT_DIR / "data").is_dir():
        base = ROOT_DIR / "data"
    else:
        base = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def local_model_dir(name: str) -> Path | None:
    """The speech model's folder when it is on this PC (next to the program or in the data folder)."""
    for base in (ROOT_DIR / "models", data_dir() / "models"):
        path = base / f"faster-whisper-{name}"
        if (path / "model.bin").is_file():
            return path
    return None


def is_dev_copy() -> bool:
    """A source checkout (git), not an installed copy: it is never updated by the updater."""
    return (ROOT_DIR / ".git").exists()


def github_repo() -> str:
    """"owner/name" of the project, written by the release build (tools/build_release.py)."""
    try:
        return str(json.loads((PACKAGE_DIR / "_build.json").read_text(encoding="utf-8")).get("repo", ""))
    except (OSError, ValueError):
        return ""


DEFAULTS: dict[str, object] = {
    # --- UI ---
    "ui.language": "ar",              # "ar" | "en"
    "ui.animations": "auto",          # "full" | "auto" (reduce while a fullscreen app is in front) | "reduced"
    "ui.overlay_hide_ms": 2500,
    # --- Activation ---
    "hotkey.combo": "Ctrl+Shift+Backspace",
    "hotkey.mode": "toggle",          # "toggle" (press to start, stops on silence or 2nd press) | "push_to_talk"
    # --- Microphone / endpointing ---
    "audio.input_device": None,       # None = Windows default; else a sounddevice index name
    "audio.silence_ms": 700,          # stop after this much silence once speech started
    "audio.max_record_s": 20,
    "audio.no_speech_timeout_s": 6,   # give up if nothing is said
    # --- Speech to text (faster-whisper, local) ---
    "stt.model": "auto",              # auto = large-v3-turbo on an NVIDIA GPU, small on a CPU
    "stt.device": "auto",             # "auto" | "cuda" | "cpu"
    "stt.language": "auto",           # "auto" | "ar" | "en"
    # --- Text to speech (Edge TTS) ---
    "tts.enabled": True,
    "tts.speak_actions": True,   # False: successful actions are confirmed in text only
    "tts.voice_ar": "ar-SA-HamedNeural",
    "tts.voice_en": "en-US-AndrewNeural",
    "tts.rate": "+0%",
    # --- AI brain ---
    "ai.provider": "gemini",
    "ai.model": "gemini-3.5-flash-lite",   # 0.65-1.1 s per answer; 3.1: 0.8-3.6 s (measured 2026-12-26)
    "ai.max_steps": 6,                # tool-call rounds per command
    "ai.quick_replies": True,         # successful actions answer "تم" without a 2nd AI round
    "ai.history_turns": 6,            # previous exchanges kept for context
    # --- Lighting (OpenRGB devices + the Lian Li SL Infinity hub) ---
    "rgb.enabled": True,
    "rgb.listen_pulse": True,         # purple breathing while ASTRO listens/thinks
    "rgb.state": None,                # last lighting, restored at start
    "modes": [],                      # saved on the Modes page: which app goes on which screen
    "rgb.themes": {},                 # themes the user saved by voice
    "rgb.theme": None,
    "rgb.restricted": False,          # True: only the RAM and the Lian Li hub, never the motherboard
    "rgb.disabled": [],               # devices the user switched off in ASTRO
    "rgb.fans_per_port": 3,           # Lian Li SL Infinity hub
    "rgb.fan_type": "",               # dual | inner | outer | none; "" = ask (first run or after the update)
    "rgb.fan_devices": {},            # device -> True/False: the user said it is / is not the case fans
    # --- Updates ---
    "update.check": True,             # look for a new version on GitHub: at the start, then every 6 hours
}
