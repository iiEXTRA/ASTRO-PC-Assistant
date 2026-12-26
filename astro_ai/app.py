"""ASTRO AI entry point: wires the modules together and starts the Qt UI."""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys

from .config import APP_NAME, APP_VERSION, DEFAULTS, PACKAGE_DIR, data_dir

QML_DIR = PACKAGE_DIR / "ui" / "qml"
ASSETS = PACKAGE_DIR / "ui" / "assets"


def _setup_logging() -> None:
    log_dir = data_dir() / "logs"
    log_dir.mkdir(exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(log_dir / "astro.log", maxBytes=2_000_000,
                                                   backupCount=3, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler, logging.StreamHandler()],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # Never let HTTP libraries log request URLs/headers (could contain keys).
    for noisy in ("httpx", "httpx2", "httpcore", "httpcore2", "google_genai", "urllib3", "huggingface_hub"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    # The Xet transfer backend stalled at 0 bytes on this PC; plain HTTPS is reliable.
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    from .brain import llm
    llm.set_state_file(data_dir() / "model_state.json")


def _single_instance() -> object | None:
    import win32api
    import win32event
    import winerror

    mutex = win32event.CreateMutex(None, False, "Global\\ASTRO_AI_single_instance")
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        return None
    return mutex


def _load_fonts() -> dict[str, str]:
    """Load bundled fonts if present; otherwise fall back to Segoe UI (has Arabic)."""
    from PySide6.QtGui import QFontDatabase

    families: set[str] = set()
    font_dir = ASSETS / "fonts"
    if font_dir.is_dir():
        for f in list(font_dir.glob("*.ttf")) + list(font_dir.glob("*.otf")):
            fid = QFontDatabase.addApplicationFont(str(f))
            if fid >= 0:
                families.update(QFontDatabase.applicationFontFamilies(fid))
    logging.getLogger("astro").info("bundled fonts: %s", sorted(families) or "none")
    pick = lambda want, fallback: want if want in families else fallback  # noqa: E731
    return {
        "head": pick("Space Grotesk", "Segoe UI Variable Display"),
        "body": pick("Inter", "Segoe UI Variable Text"),
        "arabic": pick("IBM Plex Sans Arabic", "Segoe UI"),
    }


def attach_overlay(app, overlay) -> None:
    """Keep the voice capsule in sight each time it appears, whatever happened to the screens meanwhile."""
    from PySide6.QtCore import QTimer

    from .system.win import keep_on_top, make_no_activate

    # Overlay must never take focus away from the game/app in front.
    make_no_activate(int(overlay.winId()))  # winId() creates the native window

    def place_overlay() -> None:
        """Top centre of the main screen, wherever that is now (screens come, go and change size)."""
        screen = app.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        overlay.setScreen(screen)
        overlay.setPosition(area.x() + (area.width() - overlay.width()) // 2, area.y() + 8)

    def overlay_shown(visible: bool) -> None:
        if not visible:
            return
        place_overlay()
        QTimer.singleShot(30, lift)          # Windows shows it only after this signal

    def lift() -> None:
        if not overlay.isVisible():
            return
        hwnd = int(overlay.winId())
        make_no_activate(hwnd)
        logging.getLogger("astro").info("overlay shown: %s at %d,%d", "on screen" if keep_on_top(hwnd) else "NOT on screen",
                 overlay.x(), overlay.y())

    place_overlay()
    overlay.visibleChanged.connect(overlay_shown)
    overlay.widthChanged.connect(place_overlay)      # it grows and shrinks with its words: stay centred


def main() -> int:
    _setup_logging()
    log = logging.getLogger("astro")
    log.info("%s %s starting", APP_NAME, APP_VERSION)

    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QAction, QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

    from .apps.index import AppIndex
    from .apps.tools import register_app_tools
    from .brain.fastpath import understand
    from .brain.llm import GeminiProvider
    from .brain.orchestrator import Orchestrator
    from .core.executor import Executor
    from .core.permissions import PermissionManager
    from .core.secrets import SecretStore
    from .core.storage import Storage
    from .core.tools import ToolRegistry
    from .i18n import tr
    from .rgb.engine import LightingEngine
    from .rgb.tools import register_rgb_tools
    from .system.modes import register_mode_tools
    from .system.tools import register_system_tools
    from .ui.bridge import Backend

    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")  # fully restylable controls
    # Own taskbar identity: without it Windows groups ASTRO under pythonw.exe and
    # shows the Python icon instead of ours.
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ASTRO.AI.Desktop")
    except (AttributeError, OSError):
        pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)  # closing the dashboard keeps ASTRO in the tray
    icon = QIcon(str(ASSETS / "app-icon.ico"))
    app.setWindowIcon(icon)

    mutex = _single_instance()
    if mutex is None:
        log.warning("another ASTRO AI instance is already running")
        return 0

    storage = Storage()
    if storage.get("ai.model") in ("gemini-flash-latest", "gemini-3.6-flash", "gemini-3.1-flash-lite"):  # old defaults
        storage.set("ai.model", DEFAULTS["ai.model"])   # the fastest that understood every command
    if storage.has("rgb.state") and not storage.has("rgb.restricted"):
        storage.set("rgb.restricted", True)   # installs from before 1.0 only did the RAM and the fans: keep it so
    secrets = SecretStore(storage)
    index = AppIndex()
    registry = ToolRegistry()
    register_app_tools(registry, index)
    register_system_tools(registry, index)
    register_mode_tools(registry, index, storage)
    lights = LightingEngine(load=lambda: storage.get("rgb.state"),
                            save=lambda st: storage.set("rgb.state", st),
                            restricted=bool(storage.get("rgb.restricted")),
                            disabled=set(storage.get("rgb.disabled") or ()),
                            fans_per_port=int(storage.get("rgb.fans_per_port")),
                            fan_type=str(storage.get("rgb.fan_type") or ""),
                            fan_devices=storage.get("rgb.fan_devices") or {})
    lights.listen_pulse = bool(storage.get("rgb.listen_pulse"))
    register_rgb_tools(registry, lights, storage)
    permissions = PermissionManager()
    executor = Executor(registry, permissions, storage)

    def provider_factory():
        return GeminiProvider(secrets.get("gemini_api_key") or "", storage.get("ai.model"))

    def lights_context() -> str:
        what = sorted({d["what"] for d in lights.summary()["devices"] if d["enabled"]})
        fans = {"dual": "Their fans have an inner ring and an outer ring.",
                "inner": "Their fans light up only INSIDE (no outer ring): any fan colour means that light; never use "
                         "outer / outer_colors, and say so if the user asks for the outer ring.",
                "outer": "Their fans light up only on the OUTSIDE (no inner ring): any fan colour means that light; "
                         "for one named explicitly as inside, say they have no inner ring.",
                "none": "Their fans have no lights."}[lights.kind_of_fans]
        return "Lights ASTRO controls on this PC: " + (", ".join(what) or "none found yet") + ". " + fans

    def modes_context() -> str:
        names = [m["name"] for m in storage.get("modes") or []]
        return "\nThe user's saved modes for run_mode: " + ", ".join(names) + "." if names else ""

    orchestrator = Orchestrator(provider_factory, executor,
                                max_steps=int(storage.get("ai.max_steps")),
                                history_turns=int(storage.get("ai.history_turns")),
                                quick_replies=bool(storage.get("ai.quick_replies")),
                                local=lambda text: understand(text, index, storage.get("rgb.themes") or {},
                                                              [m["name"] for m in storage.get("modes") or []]),
                                context=lambda: lights_context() + modes_context())
    backend = Backend(storage, secrets, index, orchestrator, permissions)
    backend.lights = lights
    lights.on_change = backend.lights_changed

    engine = QQmlApplicationEngine()
    engine.warnings.connect(lambda ws: [logging.getLogger("qml").warning(w.toString()) for w in ws])
    ctx = engine.rootContext()
    ctx.setContextProperty("backend", backend)
    ctx.setContextProperty("fonts", _load_fonts())
    ctx.setContextProperty("assetsUrl", QUrl.fromLocalFile(str(ASSETS) + "/").toString())
    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Overlay.qml")))
    if len(engine.rootObjects()) < 2:
        log.error("QML failed to load")
        return 1
    dashboard, overlay = engine.rootObjects()[0], engine.rootObjects()[1]

    attach_overlay(app, overlay)

    def show_dashboard() -> None:
        dashboard.show()
        dashboard.raise_()
        dashboard.requestActivate()

    backend.showDashboardRequested.connect(show_dashboard)

    tray = QSystemTrayIcon(icon)
    menu = QMenu()
    act_open, act_talk, act_quit = QAction(menu), QAction(menu), QAction(menu)
    for a in (act_open, act_talk):
        menu.addAction(a)
    menu.addSeparator()
    menu.addAction(act_quit)

    def retitle() -> None:
        lang = backend.language
        act_open.setText(tr(lang, "tray.open"))
        act_talk.setText(tr(lang, "tray.talk"))
        act_quit.setText(tr(lang, "tray.quit"))
        tray.setToolTip(f"{APP_NAME} ({backend.hotkeyText})")

    retitle()
    backend.settingsChanged.connect(retitle)
    act_open.triggered.connect(show_dashboard)
    act_talk.triggered.connect(backend.talk)

    def quit_app() -> None:
        backend.shutdown()
        tray.hide()
        app.quit()

    act_quit.triggered.connect(quit_app)
    backend.quitRequested.connect(quit_app)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: show_dashboard() if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                                                      QSystemTrayIcon.ActivationReason.DoubleClick) else None)
    tray.show()

    backend.start()
    if storage.get("rgb.enabled"):
        lights.start()
        busy = ("listening", "transcribing", "thinking")
        backend.changed.connect(lambda: lights.set_overlay("listening" if backend._state in busy else None))
    if "--background" not in sys.argv:   # started with Windows: stay in the tray, take no focus
        show_dashboard()
    elif backend.hotkeyError:            # nobody would see it inside the closed window
        tray.showMessage(APP_NAME, backend.hotkeyError, icon)
    code = app.exec()
    backend.shutdown()
    lights.stop()
    storage.close()
    if backend.pending_installer:
        from .core.updater import run_installer
        mutex.Close()
        run_installer(*backend.pending_installer)
    return code


if __name__ == "__main__":
    sys.exit(main())
