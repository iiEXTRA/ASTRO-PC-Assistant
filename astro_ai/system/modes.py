"""Modes: which app belongs on which screen, saved under a name and set up with one sentence.

The user lays a mode out on a drawing of their screens before any app is open. Running it opens what is
not open yet, waits for the real window (not the splash picture) and puts it in its place.
"""
from __future__ import annotations

import logging
import os
import re
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field

from ..apps.index import AppEntry, AppIndex, normalize
from ..apps.launcher import _process_paths, _start, entry_owns_path
from ..core.tools import Tool, ToolContext, ToolRegistry, ToolResult
from . import windows as winmod

log = logging.getLogger(__name__)

MAX_PER_SCREEN = 4
MAX_ITEMS = 16
ANSWER_AFTER_S = 12.0      # the answer does not wait longer; slow apps are placed afterwards
GIVE_UP_S = 180.0          # heavy programs (video editors, games) can take minutes
SETTLE_S = 4.0             # a new window may still jump to where it was last time
ODD_WINDOW_S = 8.0         # a window that cannot be resized is likely a splash picture: wait this long first
_SHELLS = {"cmd.exe", "powershell.exe", "pwsh.exe", "python.exe", "pythonw.exe", "wscript.exe", "rundll32.exe", "explorer.exe",
           "mmc.exe", "control.exe"}


# --------------------------------------------------------------- the layout ---
def tiles(n: int, w: float, h: float) -> list[list[float]]:
    """How n apps share a screen, as [x, y, w, h] parts of 1: side by side, on a tall screen one above the other."""
    if n <= 0:
        return []
    lines = 1 if n <= 3 else 2
    per = -(-n // lines)
    out = []
    for i in range(n):
        line, pos = divmod(i, per)
        count = min(per, n - line * per)
        a, b = pos / count, line / lines
        out.append([a, b, 1 / count, 1 / lines] if w >= h else [b, a, 1 / lines, 1 / count])
    return out


def area_of(part: list[float], work: winmod.Rect) -> winmod.Rect:
    l, t, r, b = work
    w, h = r - l, b - t
    x, y, pw, ph = part
    return round(l + x * w), round(t + y * h), round(l + (x + pw) * w), round(t + (y + ph) * h)


def clean(raw: dict) -> dict:
    """A mode as it is stored, from what the page sent. Raises ValueError('name' | 'empty')."""
    name = re.sub(r"[\s?؟.,،!:;؛]+", " ", str(raw.get("name") or "")).strip()[:30].strip()
    if not name:
        raise ValueError("name")
    items, seen, count = [], set(), {}
    for it in raw.get("items") or []:
        key = (str(it.get("kind") or ""), str(it.get("target") or ""))
        rect = [int(v) for v in it.get("rect") or []]
        number = int(it.get("screen") or 0)
        if not key[1] or key in seen or len(rect) != 4 or number < 1 or count.get(number, 0) >= MAX_PER_SCREEN:
            continue
        seen.add(key)
        count[number] = count.get(number, 0) + 1
        items.append({"app": str(it.get("app") or "")[:100], "kind": key[0], "target": key[1], "screen": number, "rect": rect})
    if not items:
        raise ValueError("empty")
    return {"id": str(raw.get("id") or "") or uuid.uuid4().hex[:12], "name": name, "items": items[:MAX_ITEMS]}


def screen_for(item: dict, screens: list[winmod.Screen]) -> tuple[winmod.Screen, bool]:
    """The screen an app was put on. (main, False) when that screen is not connected now."""
    for s in screens:
        if list(s.rect) == list(item["rect"]):
            return s, True
    if 1 <= item["screen"] <= len(screens):       # same place in the row, another size
        return screens[item["screen"] - 1], True
    return screens[0], False


def find_entry(item: dict, entries: list[AppEntry]) -> AppEntry | None:
    same = next((e for e in entries if e.kind == item["kind"] and e.target == item["target"]), None)
    if same:
        return same
    if item["kind"] == "exe":
        path = item["target"]
        return AppEntry(item["app"], "exe", path, exe=path) if path.lower().endswith(".exe") and os.path.isfile(path) else None
    # reinstalled, or its shortcut moved: the same name still counts
    return next((e for e in entries if e.key == normalize(item["app"])), None)


# ------------------------------------------------------------ apps to choose ---
def app_id(win: winmod.Win) -> str:
    """The Store identity of a window ('' for an ordinary program)."""
    import ctypes

    try:
        from win32com.propsys import propsys, pscon

        store = propsys.SHGetPropertyStoreForWindow(win.hwnd, propsys.IID_IPropertyStore)
        if val := store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue():
            return str(val)
    except Exception:
        pass
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    handle = k.OpenProcess(0x1000, False, win.pid)
    if not handle:
        return ""
    try:
        size = ctypes.c_uint32(512)
        buf = ctypes.create_unicode_buffer(512)
        ok = k.GetApplicationUserModelId(ctypes.c_void_p(handle), ctypes.byref(size), buf) == 0
        return buf.value if ok else ""
    finally:
        k.CloseHandle(ctypes.c_void_p(handle))


def owns(entry: AppEntry, win: winmod.Win) -> bool:
    if entry.kind == "uwp":
        return app_id(win) == entry.target
    return bool(win.exe) and entry_owns_path(entry, win.exe)


def list_apps(entries: list[AppEntry]) -> list[dict]:
    """Everything that can go into a mode, and whether it runs now. An open program that is in no
    menu (a portable one) is offered too."""
    wins = winmod.list_windows()
    ids = {app_id(w) for w in wins} if any(e.kind == "uwp" for e in entries) else set()
    paths = set(_process_paths().values())
    in_windows = {w.exe for w in wins if w.exe}
    me = os.path.normcase(sys.executable)
    out, known = [], set()
    for e in entries:
        exe = os.path.normcase(e.exe or "")
        if exe and os.path.dirname(exe) == os.path.dirname(me):
            continue                       # ASTRO itself
        if e.kind == "uwp":
            running = e.target in ids
        else:
            pool = in_windows if os.path.basename(exe) in _SHELLS else paths
            mine = {p for p in pool if entry_owns_path(e, p)}
            known |= mine
            running = bool(mine)
        out.append({"app": e.name, "kind": e.kind, "target": e.target, "running": running})
    windir = os.path.normcase(os.environ.get("WINDIR", r"C:\Windows")) + os.sep
    taken = {e.target for e in entries if e.kind == "uwp"}
    for w in wins:
        if not w.exe or w.exe in known or w.exe == me or w.exe.startswith(windir) or app_id(w) in taken:
            continue
        known.add(w.exe)
        name = w.process.removesuffix(".exe").removesuffix(".EXE")
        out.append({"app": name[:1].upper() + name[1:], "kind": "exe", "target": w.exe, "running": True})
    return sorted(out, key=lambda a: (not a["running"], a["app"].lower()))


# ------------------------------------------------------------------ running ---
@dataclass
class Job:
    entry: AppEntry
    screen: winmod.Screen
    area: winmod.Rect | None       # None = the whole screen
    was_open: bool = False
    hwnd: int = 0
    state: str = "waiting"         # waiting | settling | done | failed
    seen: dict = field(default_factory=dict)
    until: float = 0.0


def plan(mode: dict, entries: list[AppEntry], screens: list[winmod.Screen]) -> tuple[list[Job], list[str], int]:
    """(what to do, apps that are not installed any more, how many screens are not connected)."""
    missing, absent, groups = [], set(), {}
    for it in mode["items"]:
        entry = find_entry(it, entries)
        if entry is None:
            missing.append(it["app"])
            continue
        screen, there = screen_for(it, screens)
        if not there:
            absent.add(it["screen"])
        groups.setdefault(screens.index(screen), []).append(entry)
    jobs = []
    for i, group in groups.items():
        s = screens[i]
        w, h = s.work[2] - s.work[0], s.work[3] - s.work[1]
        for entry, part in zip(group, tiles(len(group), w, h)):
            jobs.append(Job(entry, s, None if len(group) == 1 else area_of(part, s.work)))
    return jobs, missing, len(absent)


class Runner:
    """One mode at a time: starting another one lets go of the apps still being waited for."""

    def __init__(self, index: AppIndex):
        self.index = index
        self._turn = 0
        self._lock = threading.Lock()

    def _tick(self, jobs: list[Job], screens: list[winmod.Screen], before: set[int], now: float) -> None:
        wins = winmod.list_windows()
        there = {w.hwnd for w in wins}
        for job in jobs:
            if job.state in ("done", "failed"):
                continue
            if job.hwnd and job.hwnd not in there:      # it was a splash or a login window: wait for the next
                job.hwnd, job.state = 0, "waiting"
            if not job.hwnd:
                try:
                    win = self._window(job, wins, jobs, before, now)
                except Exception:                       # that window closed while it was looked at
                    continue
                if win is None:
                    continue
                job.hwnd, job.until = win.hwnd, now + (0 if job.was_open else SETTLE_S)
            try:
                ok = winmod.place(job.hwnd, job.screen, screens, job.area, raise_=job.state == "waiting")
            except Exception as exc:                    # a program running as administrator refuses
                if job.hwnd not in {w.hwnd for w in winmod.list_windows()}:
                    job.hwnd, job.state = 0, "waiting"  # or its window just closed: wait for the next
                    continue
                log.info("mode: Windows refused to move %s (%s)", job.entry.name, exc)
                job.state = "failed"
                continue
            job.state = "settling" if now < job.until else "done" if ok else "failed"

    def _window(self, job: Job, wins: list[winmod.Win], jobs: list[Job], before: set[int], now: float) -> winmod.Win | None:
        taken = {j.hwnd for j in jobs if j is not job}
        wins = [w for w in wins if w.hwnd not in taken]
        mine = [w for w in wins if owns(job.entry, w)]
        if not mine and not job.was_open:               # nothing known about its program: a new window with its name
            want = normalize(job.entry.name).split(" ")[0]
            mine = [w for w in wins if w.hwnd not in before and len(want) > 2 and want in normalize(w.title)]
        for w in mine:
            job.seen.setdefault(w.hwnd, now)
        real = [w for w in mine if winmod.is_main_window(w.hwnd)]
        if real:
            return real[0]
        return next((w for w in mine if job.was_open or now - job.seen[w.hwnd] >= ODD_WINDOW_S), None)

    def run(self, mode: dict, ctx: ToolContext) -> ToolResult:
        if not self.index.ready.wait(timeout=15):
            return ToolResult(False, "the installed-apps list is still loading, try again in a moment")
        with self._lock:
            self._turn += 1
            turn = self._turn
        screens = winmod.list_screens()
        jobs, missing, absent = plan(mode, self.index.entries, screens)
        wins = winmod.list_windows()
        before = {w.hwnd for w in wins}
        start = time.monotonic()
        for job in jobs:
            if ctx.cancelled():
                return ToolResult(False, "cancelled", verified=False)
            job.was_open = any(owns(job.entry, w) for w in wins)
            if not job.was_open:
                try:
                    _start(job.entry)
                except OSError as exc:
                    log.info("mode: could not start %s (%s)", job.entry.name, exc.strerror)
                    job.state = "failed"

        def stopped() -> bool:
            return ctx.cancelled() or turn != self._turn

        def work(limit: float) -> None:
            while not stopped() and any(j.state in ("waiting", "settling") for j in jobs):
                now = time.monotonic()
                if now - start >= limit:
                    return
                self._tick(jobs, screens, before, now)
                time.sleep(0.3)

        work(ANSWER_AFTER_S)
        if stopped():
            return ToolResult(False, "cancelled", verified=False)
        late = [j.entry.name for j in jobs if j.state == "waiting"]
        if any(j.state in ("waiting", "settling") for j in jobs):
            def rest() -> None:
                work(GIVE_UP_S)
                log.info("mode finished: %s", ", ".join(f"{j.entry.name}={j.state}" for j in jobs))
            threading.Thread(target=rest, name="mode", daemon=True).start()
        failed = [j.entry.name for j in jobs if j.state == "failed"]
        good = len(jobs) - len(failed)
        log.info("mode answered after %.1f s: %d placed, %d late, %d failed, %d missing",
                 time.monotonic() - start, good - len(late), len(late), len(failed), len(missing))
        return ToolResult(good > 0, f"mode '{mode['name']}': {good - len(late)} placed, still opening {late}, failed {failed}, "
                                    f"not installed {missing}", verified=None if late or failed or missing else True,
                          said=answer(mode["name"], good, late, failed, missing, absent))


def answer(name: str, good: int, late: list[str], failed: list[str], missing: list[str], absent: int) -> dict[str, str]:
    ar, en = [], []
    if good:
        ar.append(f"شغلت وضع {name}." if late else f"تم، وضع {name} جاهز.")
        en.append(f"Started {name} mode." if late else f"Done, {name} mode is ready.")
    if late:
        ar.append(f"باقي {' و'.join(late)}، أول ما يفتح أحطه في مكانه.")
        en.append(f"Still opening: {', '.join(late)}. I will put it in place once it is up.")
    if failed:
        ar.append(f"ما قدرت أفتح أو أنقل {' و'.join(failed)}.")
        en.append(f"I could not open or move {', '.join(failed)}.")
    if missing:
        ar.append(f"ما لقيت {' و'.join(missing)} في الجهاز.")
        en.append(f"Not on this PC: {', '.join(missing)}.")
    if absent and good:
        ar.append("فيه شاشة مو موصولة، فحطيت برامجها في الرئيسية.")
        en.append("A screen is not connected, so its apps went to the main one.")
    return {"ar": " ".join(ar), "en": " ".join(en)}


# -------------------------------------------------------------------- tools ---
def register_mode_tools(registry: ToolRegistry, index: AppIndex, storage) -> Runner:
    runner = Runner(index)

    def run_mode(a: dict, ctx: ToolContext) -> ToolResult:
        modes = storage.get("modes") or []
        want = a["name"].strip().lower()
        mode = next((m for m in modes if m["name"].lower() == want), None)
        if mode is None:
            return ToolResult(False, f"no mode called '{a['name']}'", data={"modes": [m["name"] for m in modes]})
        return runner.run(mode, ctx)

    registry.register(Tool(
        name="run_mode",
        description="Set up one of the user's saved modes (الأوضاع / وضع المونتاج): opens its apps and puts each on its "
                    "screen. Use the exact saved name. New modes are made on the Modes page of ASTRO's window.",
        parameters={"type": "object", "properties": {"name": {"type": "string", "description": "Exact name of the saved mode"}},
                    "required": ["name"]},
        handler=run_mode,
        label=lambda a: {"en": f"{a.get('name', '')} mode", "ar": f"وضع {a.get('name', '')}"},
    ))
    return runner
