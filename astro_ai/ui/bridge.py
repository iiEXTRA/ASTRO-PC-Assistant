"""Backend object exposed to QML as `backend`. Owns the voice -> brain -> speech pipeline.

Threading rule: heavy work (recording, STT, Gemini, launching apps, TTS synthesis)
runs in worker threads. Workers never touch Qt objects directly; they hand a
callable to `self._ui(...)`, which runs it on the UI thread via a queued signal.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from ..apps.index import AppIndex
from ..brain.llm import GeminiProvider, LLMError
from ..brain.orchestrator import Orchestrator
from ..config import APP_VERSION, local_model_dir
from ..core import updater
from ..core.executor import Step
from ..core.permissions import PermissionManager
from ..core.secrets import SecretStore
from ..core.storage import Storage
from ..core.tools import Permission
from ..i18n import strings_for, tr
from ..system.win import foreground_is_fullscreen
from ..voice import speech_pack
from ..voice.audio_input import EndpointConfig, MicRecorder, list_input_devices
from ..voice.hotkey import GlobalHotkey, HotkeyError
from ..voice.stt import SpeechToText, has_cuda, pick_model
from ..voice.tts import TextToSpeech

log = logging.getLogger(__name__)

BUSY_STATES = ("listening", "transcribing", "thinking", "executing", "confirm", "loading")


def should_speak(result, speak_actions: bool) -> bool:
    """Whether a command's reply is spoken. With speak_actions off, a command whose
    every action succeeded stays silent (text only); answers to questions, errors and
    unverified/failed actions are still spoken so nothing goes unnoticed."""
    if result.status == "cancelled":
        return False
    if speak_actions:
        return True
    all_ok = bool(result.steps) and all(s.status == "ok" for s in result.steps)
    return not (result.status == "ok" and all_ok)


STT_MODELS = ["auto", "large-v3-turbo", "large-v3", "medium", "small", "base"]
VOICES_AR = ["ar-SA-HamedNeural", "ar-SA-ZariyahNeural", "ar-AE-HamdanNeural", "ar-AE-FatimaNeural",
             "ar-KW-FahedNeural", "ar-KW-NouraNeural"]
VOICES_EN = ["en-US-AndrewNeural", "en-US-AvaNeural", "en-US-GuyNeural", "en-US-JennyNeural",
             "en-GB-RyanNeural", "en-GB-SoniaNeural"]


def _ago(ts: float, lang: str) -> str:
    d = max(0, int(time.time() - ts))
    if d < 60:
        return "الآن" if lang == "ar" else "now"
    if d < 3600:
        return f"{d // 60}د" if lang == "ar" else f"{d // 60}m"
    if d < 86400:
        return f"{d // 3600}س" if lang == "ar" else f"{d // 3600}h"
    return f"{d // 86400}ي" if lang == "ar" else f"{d // 86400}d"


class Backend(QObject):
    # One signal per topic: a change repaints only what shows it (a single signal made every
    # list and the whole lighting page rebuild on each step of a command).
    changed = Signal()            # state of the running command
    convChanged = Signal()        # conversation and recent commands
    listsChanged = Signal()       # apps, microphones
    settingsChanged = Signal()    # settings, language, chips
    rgbChanged = Signal()         # what the lights show
    catalogChanged = Signal()     # themes, palette, effect lists
    noticeChanged = Signal()      # updates, lighting setup, downloads
    levelChanged = Signal()
    toastRequested = Signal(str)
    showDashboardRequested = Signal()
    quitRequested = Signal()
    _post = Signal(object)

    def __init__(self, storage: Storage, secrets: SecretStore, app_index: AppIndex,
                 orchestrator: Orchestrator, permissions: PermissionManager, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.secrets = secrets
        self.app_index = app_index
        self.orch = orchestrator
        self.permissions = permissions
        permissions.set_ask_callback(self._ask_confirmation)
        self._post.connect(lambda fn: fn())

        self._lang = storage.get("ui.language")
        self._t = strings_for(self._lang)
        self._state = "idle"
        self._level = 0.0
        self._transcript = ""
        self._reply = ""
        self._steps: list[dict] = []
        self._recent: list[dict] = []
        self._conversation: list[dict] = []
        self._confirm_text = ""
        self._hotkey_error = ""
        self._stt_chip = "chip.stt_loading"
        self._reduced = storage.get("ui.animations") == "reduced"
        self._apps: list[dict] = []
        self._mics: list[dict] = []
        self._dashboard_active = False
        self._rgb_cache: dict | None = None
        self._lighting_setup = ""        # "" | running | ok | denied | failed
        self._update_state = ""          # "" | checking | none | available | downloading | ready | error | dev
        self._update = None
        self._update_pct = 0
        self.pending_installer = None    # (path, sha256): started by app.py after everything closed
        self._autostart = {"on": False, "managed": False}
        self._quit = threading.Event()

        self._cancel = threading.Event()
        self._stop_rec = threading.Event()
        self._worker: threading.Thread | None = None

        self.stt = self._make_stt()
        self.tts = self._make_tts()

        self._audio_out = QAudioOutput(self)
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._audio_out)
        self._player.playbackStateChanged.connect(self._on_playback)

        self._hide_timer = QTimer(self, singleShot=True)
        self._hide_timer.timeout.connect(self._auto_hide)
        self._motion_timer = QTimer(self, interval=2000)
        self._motion_timer.timeout.connect(self._check_motion)
        self._motion_timer.start()
        self._clock = QTimer(self, interval=30000)
        self._clock.timeout.connect(self._refresh_recent)
        self._clock.start()

        self.hotkey = GlobalHotkey(on_press=lambda: self._ui(self._on_hotkey),
                                   on_release=lambda: self._ui(self._on_hotkey_release))
        self._load_history()

    # ------------------------------------------------------------ helpers --
    def _ui(self, fn: Callable[[], None]) -> None:
        self._post.emit(fn)

    def _set(self, **kw: Any) -> None:
        for k, v in kw.items():
            setattr(self, "_" + k, v)
        self.changed.emit()

    def _emit_settings(self) -> None:
        self.settingsChanged.emit()

    def _emit_rgb(self) -> None:
        self._rgb_cache = None
        self.rgbChanged.emit()

    def lights_changed(self) -> None:
        """From the lighting thread."""
        self._ui(self._emit_rgb)

    def _make_stt(self) -> SpeechToText:
        return SpeechToText(self.storage.get("stt.model"), self.storage.get("stt.device"),
                            self.storage.get("stt.language"))

    def _make_tts(self) -> TextToSpeech:
        return TextToSpeech(self.storage.get("tts.voice_ar"), self.storage.get("tts.voice_en"),
                            self.storage.get("tts.rate"))

    def toast(self, text: str) -> None:
        self.toastRequested.emit(text)

    # ----------------------------------------------------------- startup ---
    def start(self) -> None:
        self.apply_hotkey(self.storage.get("hotkey.combo"), save=False)
        self.hotkey.push_to_talk = self.storage.get("hotkey.mode") == "push_to_talk"
        threading.Thread(target=self._load_stt, name="stt-load", daemon=True).start()
        threading.Thread(target=self._scan_apps, name="app-scan", daemon=True).start()
        threading.Thread(target=self._warm_ai, name="warm", daemon=True).start()
        threading.Thread(target=self._startup_checks, name="checks", daemon=True).start()
        self._mics = list_input_devices()
        self.listsChanged.emit()

    def _startup_checks(self) -> None:
        from ..system import autostart
        state = {"managed": autostart.has_task(), "on": autostart.is_on()}
        self._ui(lambda: (setattr(self, "_autostart", state), self._emit_settings()))
        if self.storage.get("update.check") and not self._quit.wait(20):
            self._check_update(quiet=True)

    def _warm_ai(self) -> None:
        """Connection open and model list known before the first command needs them."""
        key = self.secrets.get("gemini_api_key")
        if not key:
            return
        try:
            GeminiProvider(key, self.storage.get("ai.model")).warm()
        except Exception as exc:
            log.info("AI warm-up skipped: %s", type(exc).__name__)

    def shutdown(self) -> None:
        self._quit.set()
        self._cancel.set()
        self._stop_rec.set()
        self.hotkey.stop()
        self._player.stop()

    def _chip(self, chip: str) -> None:
        self._ui(lambda: (setattr(self, "_stt_chip", chip), self._emit_settings()))

    def _load_stt(self) -> None:
        stt = self.stt
        try:
            stt = self._fetch_speech(stt)
            stt.load()
            chip = "chip.stt_gpu" if stt.device == "cuda" else "chip.stt_cpu"
        except Exception as exc:
            log.error("STT failed to load: %s", exc)
            # the bigger GPU files did not arrive (retried at the next start): the small model works meanwhile
            chip = "chip.stt_cpu" if self.stt.loaded else "chip.stt_error"
        if not self._quit.is_set():
            self._chip(chip)

    def _fetch_speech(self, stt: SpeechToText) -> SpeechToText:
        """First run: download what this PC needs. A PC with an NVIDIA GPU starts with the small
        model at once and moves to the accurate one when its bigger files have arrived."""
        def pct(n: int) -> None:
            text = f"{self._t['chip.stt_download']} {n}%"
            if text != self._stt_chip:
                self._chip(text)

        gpu = stt.device_pref != "cpu" and has_cuda()
        want = pick_model(stt.model_name, gpu)
        if gpu and not (speech_pack.has_cuda_libs() and (local_model_dir(want) or want not in speech_pack.MODELS)):
            speech_pack.ensure_model("small", pct, self._quit)
            first = SpeechToText("small", "cpu", stt.language)
            first.load()
            if self.stt is stt:
                self.stt = first
            speech_pack.ensure_cuda(pct, self._quit)
            speech_pack.ensure_model(want, pct, self._quit)
            stt.load()
            stt.language = first.language
            if self.stt is first:
                self.stt = stt
        else:
            speech_pack.ensure_model(want, pct, self._quit)
        return stt

    def _scan_apps(self) -> None:
        self.app_index.set_aliases(self.storage.aliases())
        self.app_index.scan()
        apps = [e.to_dict() for e in self.app_index.entries]
        self._ui(lambda: (setattr(self, "_apps", apps), self.listsChanged.emit()))

    # ------------------------------------------------------------ hotkey ---
    def apply_hotkey(self, combo: str, save: bool = True) -> bool:
        try:
            self.hotkey.start(combo)
        except HotkeyError as exc:
            self._set(hotkey_error=tr(self._lang, "err.hotkey", detail=str(exc)))
            self._emit_settings()
            old = self.storage.get("hotkey.combo")
            if save and old != combo:
                try:
                    self.hotkey.start(old)
                except HotkeyError:
                    pass
            return False
        if save:
            self.storage.set("hotkey.combo", combo)
        self._set(hotkey_error="")
        self._emit_settings()
        return True

    def _on_hotkey(self) -> None:
        s = self._state
        if s == "speaking":
            self._player.stop()
            self._start_voice()
        elif s == "listening":
            self._stop_rec.set()
        elif s in ("transcribing", "thinking", "executing", "confirm", "loading"):
            self.cancel()
        else:
            self._start_voice()

    def _on_hotkey_release(self) -> None:
        if self._state == "listening":
            self._stop_rec.set()

    # ---------------------------------------------------------- pipeline ---
    def _begin(self, state: str) -> None:
        self._hide_timer.stop()
        self._cancel = threading.Event()
        self._stop_rec = threading.Event()
        self._set(state=state, transcript="", reply="", steps=[], confirm_text="")

    def _start_voice(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        self._player.stop()
        self._begin("listening")
        # while the user speaks: wake the speech model and the connection to the AI
        for fn in (self._warm_ai, self._warm_stt):
            threading.Thread(target=fn, name="warm", daemon=True).start()
        self._worker = threading.Thread(target=self._voice_session, name="voice", daemon=True)
        self._worker.start()

    def _warm_stt(self) -> None:
        try:
            self.stt.warm()
        except Exception as exc:
            log.warning("speech warm-up failed: %s", exc)

    def _voice_session(self) -> None:
        cfg = EndpointConfig(
            silence_ms=int(self.storage.get("audio.silence_ms")),
            max_record_s=float(self.storage.get("audio.max_record_s")),
            no_speech_timeout_s=float(self.storage.get("audio.no_speech_timeout_s")),
        )
        rec = MicRecorder(self.storage.get("audio.input_device"), cfg)
        cancel, stop = self._cancel, self._stop_rec

        def on_level(v: float) -> None:
            self._ui(lambda: self._set_level(v))

        try:
            audio, reason = rec.record(cancel, stop, on_level)
        except Exception as exc:
            log.exception("microphone failed")
            self._finish_message(tr(self._lang, "err.mic_failed", detail=str(exc)[:120]), "error", speak=False)
            return
        if reason == "cancelled" or cancel.is_set():
            self._finish_message(tr(self._lang, "msg.cancelled"), "done", speak=False)
            return
        if reason == "no_speech":
            self._finish_message(tr(self._lang, "err.no_speech"), "done", speak=False)
            return

        if not self.stt.loaded:
            self._ui(lambda: self._set(state="loading"))
        else:
            self._ui(lambda: self._set(state="transcribing"))
        try:
            self.stt.load()
            self._ui(lambda: self._set(state="transcribing"))
            result = self.stt.transcribe(audio)
        except Exception as exc:
            log.exception("transcription failed")
            self._finish_message(tr(self._lang, "err.stt_failed", detail=str(exc)[:120]), "error", speak=False)
            return
        if cancel.is_set():
            self._finish_message(tr(self._lang, "msg.cancelled"), "done", speak=False)
            return
        text = result.text.strip()
        if not text:
            self._finish_message(tr(self._lang, "err.empty_transcript"), "done")
            return
        self._ui(lambda: self._set(transcript=text))
        self._run_command(text, "voice")

    def _run_command(self, text: str, source: str) -> None:
        try:
            self._command(text, source)
        except Exception:      # never leave the window stuck on "thinking"
            log.exception("command failed")
            self._finish_message(tr(self._lang, "err.internal"), "error", speak=False)

    def _command(self, text: str, source: str) -> None:
        cancel = self._cancel
        self._ui(lambda: self._set(state="thinking"))
        self._ui(lambda: self._append_conv({"role": "user", "text": text}))
        cmd_id = self.storage.add_command(source, text)

        def on_step(step: Step) -> None:
            d = {"label": self._pick(step.label), "status": step.status, "message": step.message,
                 "index": step.index}
            self._ui(lambda: self._update_step(d))

        result = self.orch.handle(text, cmd_id, cancel, on_step)
        if result.status == "cancelled":
            reply = tr(self._lang, "msg.cancelled")
        elif result.status == "error":
            code = (result.error_code or "ai_error").split(":")[0]
            reply = tr(self._lang, f"err.{code}")
            if code == "ai_error" and result.error_code:
                log.error("AI error: %s", result.error_code)
        else:
            reply = result.reply or tr(self._lang, "state.done")
        self.storage.finish_command(cmd_id, reply, result.status)
        steps = [{"label": self._pick(s.label), "status": s.status, "message": s.message} for s in result.steps]
        self._ui(lambda: self._append_conv({"role": "astro", "text": reply, "steps": steps, "status": result.status}))
        self._ui(self._refresh_recent)
        self._ui(self._emit_rgb)
        state = "error" if result.status == "error" else "done"
        self._finish_message(reply, state, speak=should_speak(result, self.storage.get("tts.speak_actions")))

    def _finish_message(self, text: str, state: str, speak: bool = True) -> None:
        """Show the reply; speak it if enabled; the overlay hides afterwards."""
        if speak and self.storage.get("tts.enabled"):
            self._ui(lambda: self._set(reply=text))
            try:
                path = self.tts.synthesize(text)
            except Exception:
                log.exception("TTS failed")
                self._ui(lambda: self._done(state, text + " " + tr(self._lang, "err.tts_failed")))
                return
            if self._cancel.is_set():
                self._ui(lambda: self._done(state, text))
                return
            self._ui(lambda: self._play(path, state))
        else:
            self._ui(lambda: self._done(state, text))

    def _play(self, path, final_state: str) -> None:
        self._after_speech_state = final_state
        self._set(state="speaking")
        self._player.setSource(QUrl())  # release the previous file
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        self._player.play()

    def _on_playback(self, st) -> None:
        if st == QMediaPlayer.PlaybackState.StoppedState and self._state == "speaking":
            self._done(getattr(self, "_after_speech_state", "done"), self._reply)

    def _done(self, state: str, text: str) -> None:
        self._set(state=state, reply=text, level=0.0)
        self.levelChanged.emit()
        self._hide_timer.start(int(self.storage.get("ui.overlay_hide_ms")) + (1500 if state == "error" else 0))

    def _auto_hide(self) -> None:
        if self._state in ("done", "error"):
            self._set(state="idle")

    def _set_level(self, v: float) -> None:
        self._level = v
        self.levelChanged.emit()

    def _update_step(self, d: dict) -> None:
        steps = [s for s in self._steps if s["index"] != d["index"]] + [d]
        steps.sort(key=lambda s: s["index"])
        state = "executing" if self._state in ("thinking", "executing") else self._state
        self._set(steps=steps, state=state)

    def _append_conv(self, item: dict) -> None:
        item["time"] = time.time()
        self._conversation = (self._conversation + [item])[-100:]
        self.convChanged.emit()

    def _pick(self, text) -> str:
        """Bilingual {"ar","en"} texts from tools -> the UI language."""
        if isinstance(text, dict):
            return text.get(self._lang) or text.get("en") or ""
        return text or ""

    def _ask_confirmation(self, prompt, level: Permission) -> None:
        prompt = self._pick(prompt)
        self._ui(lambda: self._set(state="confirm", confirm_text=prompt))

    def _load_history(self) -> None:
        conv = []
        for h in reversed(self.storage.recent_commands(15)):
            conv.append({"role": "user", "text": h.text, "time": h.ts})
            if h.reply:
                conv.append({"role": "astro", "text": h.reply, "status": h.status, "steps": [], "time": h.ts})
        self._conversation = conv
        self._refresh_recent()

    def _refresh_recent(self) -> None:
        recent = [{"text": h.text, "time": _ago(h.ts, self._lang), "status": h.status}
                  for h in self.storage.recent_commands(6)]
        if recent != self._recent:
            self._recent = recent
            self.convChanged.emit()

    def _check_motion(self) -> None:
        mode = self.storage.get("ui.animations")
        reduced = mode == "reduced" or (mode == "auto" and foreground_is_fullscreen())
        if reduced != self._reduced:
            self._set(reduced=reduced)

    # ------------------------------------------------------------- slots ---
    @Slot()
    def talk(self) -> None:
        self._on_hotkey()

    @Slot()
    def cancel(self) -> None:
        self._cancel.set()
        self._stop_rec.set()
        self.permissions.answer(False)
        if self._state == "speaking":
            self._player.stop()

    @Slot(bool)
    def answerConfirm(self, approved: bool) -> None:
        self.permissions.answer(approved)
        if self._state == "confirm":
            self._set(state="executing", confirm_text="")

    @Slot(str)
    def submitText(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        if self._worker and self._worker.is_alive():
            self.toast(tr(self._lang, "msg.busy"))
            return
        self._player.stop()
        self._begin("thinking")
        self._set(transcript=text)
        self._worker = threading.Thread(target=self._run_command, args=(text, "text"), name="cmd", daemon=True)
        self._worker.start()

    @Slot()
    def newConversation(self) -> None:
        self.orch.reset_conversation()
        self._conversation = []
        self.convChanged.emit()

    @Slot(str)
    def setLanguage(self, lang: str) -> None:
        if lang not in ("ar", "en"):
            return
        self.storage.set("ui.language", lang)
        self._lang = lang
        self._t = strings_for(lang)
        self._refresh_recent()
        self._emit_settings()
        self.changed.emit()
        self._emit_rgb()
        self.catalogChanged.emit()
        self.noticeChanged.emit()

    @Slot(str, "QVariant")
    def setSetting(self, key: str, value: Any) -> None:
        allowed = {"tts.enabled", "tts.speak_actions", "tts.voice_ar", "tts.voice_en", "stt.language", "stt.model",
                   "ui.animations", "hotkey.mode", "ai.model", "audio.input_device", "update.check"}
        if key not in allowed:
            return
        if key == "audio.input_device" and value == "":
            value = None
        self.storage.set(key, value)
        if key.startswith("tts."):
            self.tts = self._make_tts()
        elif key == "stt.language":
            self.stt.language = value
        elif key == "stt.model":
            self.stt = self._make_stt()
            self._stt_chip = "chip.stt_loading"
            threading.Thread(target=self._load_stt, name="stt-load", daemon=True).start()
        elif key == "hotkey.mode":
            self.hotkey.push_to_talk = value == "push_to_talk"
        elif key == "ui.animations":
            self._check_motion()
        self._emit_settings()
        self.toast(tr(self._lang, "set.saved"))

    @Slot(str)
    def setHotkey(self, combo: str) -> None:
        if self.apply_hotkey(combo.strip()):
            self.toast(tr(self._lang, "set.saved"))

    @Slot(str)
    def saveApiKey(self, key: str) -> None:
        self.secrets.set("gemini_api_key", key.strip())
        self._emit_settings()
        threading.Thread(target=self._warm_ai, name="warm", daemon=True).start()
        self.toast(tr(self._lang, "set.saved"))

    @Slot()
    def removeApiKey(self) -> None:
        self.secrets.set("gemini_api_key", "")
        self._emit_settings()

    @Slot()
    def testAi(self) -> None:
        def run() -> None:
            try:
                GeminiProvider(self.secrets.get("gemini_api_key") or "", self.storage.get("ai.model")).test_connection()
                msg = tr(self._lang, "msg.ai_ok")
            except LLMError as exc:
                code = str(exc).split(":")[0]
                msg = tr(self._lang, f"err.{code}")
            self._ui(lambda: self.toast(msg))
        threading.Thread(target=run, daemon=True).start()

    @Slot()
    def rescanApps(self) -> None:
        threading.Thread(target=self._scan_apps, name="app-scan", daemon=True).start()

    @Slot()
    def refreshMics(self) -> None:
        self._mics = list_input_devices()
        self.listsChanged.emit()

    # ------------------------------------------------- startup and updates ---
    @Slot(bool)
    def setAutostart(self, on: bool) -> None:
        from ..system import autostart
        try:
            autostart.set_on(on)
        except OSError as exc:
            log.warning("autostart: %s", exc)
        self._autostart = {**self._autostart, "on": autostart.is_on()}
        self._emit_settings()

    def _notice(self, **kw: Any) -> None:
        def apply() -> None:
            for k, v in kw.items():
                setattr(self, "_" + k, v)
            self.noticeChanged.emit()
        self._ui(apply)

    def _check_update(self, quiet: bool = False) -> None:
        if not updater.available():
            self._notice(update_state="dev")
            return
        if not quiet:
            self._notice(update_state="checking")
        try:
            up = updater.check()
        except Exception as exc:
            log.info("update check failed: %s", type(exc).__name__)
            self._notice(update_state="" if quiet else "error")
            return
        self._notice(update=up, update_state="available" if up else "none")

    @Slot()
    def checkUpdate(self) -> None:
        threading.Thread(target=self._check_update, name="update", daemon=True).start()

    @Slot()
    def installUpdate(self) -> None:
        up = self._update
        if up is None or self._update_state == "downloading":
            return

        def run() -> None:
            self._notice(update_state="downloading", update_pct=0)
            last = [-1]

            def pct(n: int) -> None:
                if n != last[0]:
                    last[0] = n
                    self._notice(update_pct=n)
            try:
                path = updater.download(up, pct)
            except Exception as exc:
                log.warning("update download failed: %s", exc)
                self._notice(update_state="error")
                return
            self.pending_installer = (path, up.sha256)
            self._ui(self.quitRequested.emit)
        threading.Thread(target=run, name="update", daemon=True).start()

    @Slot()
    def openDashboard(self) -> None:
        self.showDashboardRequested.emit()

    @Slot(bool)
    def setDashboardActive(self, active: bool) -> None:
        self._set(dashboard_active=active)

    # ------------------------------------------------------------ lighting ---
    lights = None  # rgb.engine.LightingEngine, set by app.py

    def _catalog(self) -> dict:
        """What rarely changes: themes, palette, effect lists."""
        from ..rgb.colors import COLORS, THEMES, hex_of, parse_color
        from ..rgb.engine import OTHER_EFFECTS, RAM_EFFECTS
        from ..rgb.slinf import FAN_FX, LCONNECT_NAMES
        custom = self.storage.get("rgb.themes") or {}
        themes = []
        for key, th in {**THEMES, **custom}.items():
            cols = [parse_color(c) for c in th.get("colors", []) + th.get("outer", [])]
            swatch = list(dict.fromkeys(hex_of(c) for c in cols if c)) or [
                "#ff0000", "#ffcc00", "#00ff66", "#00aaff", "#aa00ff"]
            themes.append({"key": key, "name": th.get("ar", key) if self._lang == "ar" else key,
                           "colors": swatch, "custom": key in custom})
        own = ("spectrum", "rainbow", "random_flicker")   # effects that bring their own colours
        return {"themes": themes,
                "fanFx": [{"key": k, "n": (-1 if v[1] == "leds" else v[1]), "dir": v[2], "lc": LCONNECT_NAMES.get(k, k)}
                          for k, v in FAN_FX.items()],
                "ramFx": [{"key": k, "n": 0 if k in own else -1} for k in RAM_EFFECTS if k != "off"],
                "otherFx": [{"key": k, "n": 0 if k in own else -1} for k in OTHER_EFFECTS if k != "off"],
                "palette": [{"name": k, "hex": hex_of(v)} for k, v in COLORS.items()]}

    def _rgb(self) -> dict:
        if self._rgb_cache is None:
            self._rgb_cache = self._rgb_now()
        return self._rgb_cache

    def _rgb_now(self) -> dict:
        from ..rgb.colors import hex_of
        from ..rgb.engine import openrgb_exe
        lights = self.lights
        s = lights.summary() if lights else {"status": "off", "state": {}, "ram": {}, "other": {}, "devices": []}
        fans, rings, sticks = [], {"inner": [], "outer": []}, []
        if lights:
            if lights.fan_count():
                fans = [{"inner": hex_of(f["inner"]), "outer": hex_of(f["outer"])} for f in lights.current_fan_colors()]
            rings = {k: [hex_of(c) for c in v] for k, v in lights.ring_colors().items()}
            sticks = [[hex_of(c) for c in leds] for leds in lights.ram_colors()]
        return {"status": s["status"], "state": s["state"], "ram": s["ram"], "other": s["other"],
                "devices": s["devices"], "current": self.storage.get("rgb.theme") or "",
                "pulse": bool(self.storage.get("rgb.listen_pulse")),
                "fans": fans, "fansPerPort": lights.fans_per_port if lights else 3,
                "restricted": bool(lights and lights.restricted),
                "engine": openrgb_exe().is_file() or any(d["kind"] != "fans" for d in s["devices"]),
                "rings": rings, "sticks": sticks}

    def _zone(self, target: str):
        """A copy of one part's look (fans | ram | other) to change, or None."""
        if self.lights is None:
            return None
        return self.lights.get(target).copy()

    def _put(self, target: str, st) -> None:
        self.lights.apply(st, target if target in ("ram", "other") else "fans")
        self.storage.set("rgb.theme", None)
        self._emit_rgb()

    @Slot(str)
    def applyTheme(self, key: str) -> None:
        if self.lights is None:
            return
        from ..rgb.colors import find_theme
        from ..rgb.engine import states_from_theme
        found = find_theme(key, self.storage.get("rgb.themes") or {})
        if not found:
            return
        k, th = found
        self.lights.set(**states_from_theme(th, self.lights.fans))
        self.storage.set("rgb.theme", k)
        self._emit_rgb()

    @Slot(str, bool)
    def setZoneOn(self, target: str, on: bool) -> None:
        st = self._zone(target)
        if st is None:
            return
        st.on = on
        if on and st.effect == "off":
            st.effect = "static"
        self._put(target, st)

    @Slot(str, int)
    def setZoneBrightness(self, target: str, value: int) -> None:
        st = self._zone(target)
        if st is not None:
            st.brightness = max(0, min(100, value))
            self._put(target, st)

    @Slot(str, int)
    def setZoneSpeed(self, target: str, value: int) -> None:
        st = self._zone(target)
        if st is not None:
            st.speed = max(0, min(100, value))
            self._put(target, st)

    @Slot(str, int)
    def setZoneDirection(self, target: str, value: int) -> None:
        st = self._zone(target)
        if st is not None:
            st.direction = 1 if value else 0
            self._put(target, st)

    @Slot(str, str)
    def setZoneEffect(self, target: str, effect: str) -> None:
        from ..rgb.engine import FAN_EFFECTS, OTHER_EFFECTS, RAM_EFFECTS
        st = self._zone(target)
        if st is None or effect not in {"ram": RAM_EFFECTS, "other": OTHER_EFFECTS}.get(target, FAN_EFFECTS):
            return
        if target == "fans" and effect != "custom" and st.effect == "custom" and st.fans:
            # keep the look: the first fan's two colours become the ring colours
            st.colors, st.outer = [st.fans[0]["inner"]], [st.fans[0]["outer"]]
        if target == "fans" and effect == "custom":
            st.fans = self.lights.current_fan_colors()
        st.effect, st.on = effect, True
        self._put(target, st)

    @Slot(str, str, int, str)
    def setZoneColor(self, target: str, ring: str, idx: int, hexcolor: str) -> None:
        """target fans: ring inner | outer, colour slot idx; otherwise: slot idx of that part's colours."""
        from ..rgb.colors import parse_color
        col = parse_color(hexcolor)
        st = self._zone(target)
        if st is None or col is None or idx < 0:
            return
        if target != "fans":
            cols = list(st.colors)
        else:
            rings = {"inner": self.lights.ring_colors()["inner"], "outer": self.lights.ring_colors()["outer"]}
            cols = rings[ring]
        while len(cols) <= idx:
            cols.append(cols[-1] if cols else col)
        cols[idx] = col
        if target != "fans":
            st.colors = cols
        else:
            st.colors = cols if ring == "inner" else rings["inner"]
            st.outer = cols if ring == "outer" else rings["outer"]
            st.fans = None
            if st.effect == "custom":
                st.effect = "static"
        st.on = True
        if st.effect == "off":
            st.effect = "static"
        self._put(target, st)

    @Slot(str, str, int)
    def setZoneColorCount(self, target: str, ring: str, count: int) -> None:
        st = self._zone(target)
        if st is None:
            return
        count = max(1, min(4, count))
        if target != "fans":
            cols = list(st.colors)
            st.colors = (cols + [cols[-1]] * 4)[:count]
        else:
            rings = self.lights.ring_colors()
            cols = rings[ring]
            cols = (cols + [cols[-1]] * 4)[:count]
            st.colors = cols if ring == "inner" else rings["inner"]
            st.outer = cols if ring == "outer" else rings["outer"]
            st.fans = None
            if st.effect == "custom":
                st.effect = "static"
        self._put(target, st)

    @Slot("QVariantList", str, str)
    def setFanColor(self, fans: list, ring: str, hexcolor: str) -> None:
        """fans: 0-based indexes (empty = all); ring: inner | outer | both."""
        if self.lights is None or not self.lights.fan_count():
            return
        from ..rgb.colors import parse_color
        col = parse_color(hexcolor)
        if col is None:
            return
        st = self.lights.fans.copy()
        st.fans = self.lights.current_fan_colors()
        st.effect, st.on, st.outer = "custom", True, None
        for i in (fans or range(len(st.fans))):
            i = int(i)
            if 0 <= i < len(st.fans):
                if ring in ("inner", "both"):
                    st.fans[i]["inner"] = col
                if ring in ("outer", "both"):
                    st.fans[i]["outer"] = col
        self._put("fans", st)

    @Slot(str)
    def saveLightTheme(self, name: str) -> None:
        from ..rgb.engine import theme_json
        name = name.strip()[:40]
        if not name or self.lights is None:
            return
        themes = self.storage.get("rgb.themes") or {}
        themes[name.lower()] = {"ar": name, **theme_json(self.lights)}
        self.storage.set("rgb.themes", themes)
        self.storage.set("rgb.theme", name.lower())
        self.catalogChanged.emit()
        self._emit_rgb()

    @Slot(str)
    def deleteLightTheme(self, key: str) -> None:
        themes = self.storage.get("rgb.themes") or {}
        if themes.pop(key, None) is not None:
            self.storage.set("rgb.themes", themes)
            self.catalogChanged.emit()

    @Slot(bool)
    def setListenPulse(self, on: bool) -> None:
        self.storage.set("rgb.listen_pulse", on)
        if self.lights is not None:
            self.lights.listen_pulse = on
        self._emit_rgb()

    @Slot(str, bool)
    def setDeviceEnabled(self, key: str, on: bool) -> None:
        if self.lights is None:
            return
        self.lights.set_enabled(key, on)
        self.storage.set("rgb.disabled", sorted(self.lights.disabled))
        self._emit_rgb()

    @Slot(int)
    def setFansPerPort(self, n: int) -> None:
        if self.lights is None or not 1 <= n <= 4:
            return
        self.storage.set("rgb.fans_per_port", n)
        self.lights.set_fans_per_port(n)
        self._emit_rgb()

    @Slot()
    def setupLighting(self) -> None:
        """Downloads and installs the lighting engine (the user clicked; Windows asks for admin)."""
        if self.lights is None or self._lighting_setup == "running":
            return
        self._notice(lighting_setup="running")

        def run() -> None:
            from ..rgb.setup import run_setup
            try:
                result = run_setup()
            except Exception:
                log.exception("lighting setup")
                result = "failed"
            self._notice(lighting_setup=result)
            if result == "ok":
                self.lights.rescan()
            self.lights_changed()
        threading.Thread(target=run, name="lighting-setup", daemon=True).start()

    @Slot()
    def rescanLights(self) -> None:
        if self.lights is not None:
            self.lights.rescan()

    @Slot()
    def refreshRgb(self) -> None:
        self._emit_rgb()

    # -------------------------------------------------------- properties ---
    def _g(name):  # noqa: N805 - tiny property factory
        return lambda self: getattr(self, "_" + name)

    state = Property(str, _g("state"), notify=changed)
    level = Property(float, _g("level"), notify=levelChanged)
    transcript = Property(str, _g("transcript"), notify=changed)
    reply = Property(str, _g("reply"), notify=changed)
    steps = Property("QVariantList", _g("steps"), notify=changed)
    recent = Property("QVariantList", _g("recent"), notify=convChanged)
    conversation = Property("QVariantList", _g("conversation"), notify=convChanged)
    confirmText = Property(str, _g("confirm_text"), notify=changed)
    hotkeyError = Property(str, _g("hotkey_error"), notify=changed)
    reducedMotion = Property(bool, _g("reduced"), notify=changed)
    apps = Property("QVariantList", _g("apps"), notify=listsChanged)
    mics = Property("QVariantList", _g("mics"), notify=listsChanged)
    language = Property(str, _g("lang"), notify=settingsChanged)
    t = Property("QVariantMap", _g("t"), notify=settingsChanged)

    def _busy(self) -> bool:
        return self._state in BUSY_STATES or self._state == "speaking"

    def _overlay_visible(self) -> bool:
        # The dashboard already shows everything when it is the active window.
        return self._state != "idle" and not self._dashboard_active

    def _stt_chip_text(self) -> str:
        return self._t.get(self._stt_chip, self._stt_chip)   # or a ready text: "downloading 40%"

    def _ai_chip_text(self) -> str:
        return self._t["chip.ai_ok"] if self.secrets.has("gemini_api_key") else self._t["chip.ai_missing"]

    def _hotkey_text(self) -> str:
        return self.hotkey.combo or self.storage.get("hotkey.combo")

    def _settings(self) -> dict:
        s = self.storage
        return {
            "hasApiKey": self.secrets.has("gemini_api_key"),
            "apiKeyHint": self.secrets.hint("gemini_api_key"),
            "model": s.get("ai.model"),
            "hotkey": self._hotkey_text(),
            "hotkeyMode": s.get("hotkey.mode"),
            "mic": s.get("audio.input_device") or "",
            "sttModel": s.get("stt.model"),
            "sttModels": STT_MODELS,
            "sttLanguage": s.get("stt.language"),
            "sttDevice": self.stt.device,
            "ttsEnabled": bool(s.get("tts.enabled")),
            "speakActions": bool(s.get("tts.speak_actions")),
            "voiceAr": s.get("tts.voice_ar"),
            "voiceEn": s.get("tts.voice_en"),
            "voicesAr": VOICES_AR,
            "voicesEn": VOICES_EN,
            "animations": s.get("ui.animations"),
            "autostart": self._autostart["on"] or self._autostart["managed"],
            "autostartManaged": self._autostart["managed"],
            "updateCheck": bool(s.get("update.check")),
            "version": APP_VERSION,
        }

    busy = Property(bool, _busy, notify=changed)
    overlayVisible = Property(bool, _overlay_visible, notify=changed)
    sttChip = Property(str, _stt_chip_text, notify=settingsChanged)
    aiChip = Property(str, _ai_chip_text, notify=settingsChanged)
    hotkeyText = Property(str, _hotkey_text, notify=settingsChanged)
    settings = Property("QVariantMap", _settings, notify=settingsChanged)
    rgb = Property("QVariantMap", _rgb, notify=rgbChanged)
    lightCatalog = Property("QVariantMap", _catalog, notify=catalogChanged)
    lightingSetup = Property(str, _g("lighting_setup"), notify=noticeChanged)
    updateState = Property(str, _g("update_state"), notify=noticeChanged)
    updatePct = Property(int, _g("update_pct"), notify=noticeChanged)
    updateVersion = Property(str, lambda self: self._update.version if self._update else "", notify=noticeChanged)
