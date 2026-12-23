"""Permission Manager: decides whether a tool call may run.

SAFE runs immediately. CONFIRM and ADMIN block the worker thread and ask the
user through the UI (overlay Confirm / Cancel). No answer within the timeout
counts as "No".
"""
from __future__ import annotations

import threading
from typing import Callable

from .tools import Permission, Tool

# ask(prompt, level) -> None; the UI later calls PermissionManager.answer(True/False)
AskCallback = Callable[[str, Permission], None]


class PermissionManager:
    def __init__(self, ask: AskCallback | None = None, timeout_s: float = 30.0):
        self._ask = ask
        self._timeout = timeout_s
        self._answer_event = threading.Event()
        self._answer = False
        self._lock = threading.Lock()

    def set_ask_callback(self, ask: AskCallback) -> None:
        self._ask = ask

    def answer(self, approved: bool) -> None:
        """Called by the UI thread when the user presses Confirm or Cancel."""
        self._answer = approved
        self._answer_event.set()

    def authorize(self, tool: Tool, args: dict, cancel: threading.Event) -> tuple[bool, str]:
        level = tool.level(args)
        if level == Permission.SAFE:
            return True, "safe"
        if self._ask is None:
            return False, "no way to ask the user for confirmation"
        prompt = tool.confirm_text(args) if tool.confirm_text else f"{tool.name} {args}"
        with self._lock:  # one question at a time
            self._answer_event.clear()
            self._answer = False
            self._ask(prompt, level)
            waited = 0.0
            while waited < self._timeout:
                if self._answer_event.wait(0.2):
                    break
                if cancel.is_set():
                    return False, "cancelled"
                waited += 0.2
            else:
                return False, "no answer from the user (timed out)"
            return (True, "approved by user") if self._answer else (False, "declined by user")
