"""Executor: validate -> authorize -> run -> verify -> log, for one tool call."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable

from .permissions import PermissionManager
from .storage import Storage
from .tools import ToolContext, ToolRegistry, ToolResult, ValidationError, validate_args

log = logging.getLogger(__name__)


@dataclass
class Step:
    index: int
    tool: str
    label: str
    status: str          # 'running' | 'ok' | 'failed' | 'denied' | 'cancelled' | 'unverified'
    message: str = ""


StepCallback = Callable[[Step], None]


class Executor:
    def __init__(self, registry: ToolRegistry, permissions: PermissionManager, storage: Storage | None):
        self.registry = registry
        self.permissions = permissions
        self.storage = storage

    def run(self, name: str, raw_args: Any, ctx: ToolContext, index: int,
            on_step: StepCallback | None = None) -> ToolResult:
        def emit(step: Step) -> None:
            if on_step:
                try:
                    on_step(step)
                except Exception:  # UI problems must never break execution
                    log.exception("step callback failed")

        tool = self.registry.get(name)
        if tool is None:
            result = ToolResult(False, f"unknown tool '{name}'")
            self._log(ctx, name, raw_args if isinstance(raw_args, dict) else {}, "failed", result.message)
            emit(Step(index, name, name, "failed", result.message))
            return result

        try:
            args = validate_args(tool.parameters, raw_args)
        except ValidationError as exc:
            result = ToolResult(False, f"invalid arguments: {exc}")
            self._log(ctx, name, raw_args if isinstance(raw_args, dict) else {}, "failed", result.message)
            emit(Step(index, name, tool.step_label(raw_args or {}), "failed", result.message))
            return result

        label = tool.step_label(args)
        if ctx.cancelled():
            emit(Step(index, name, label, "cancelled"))
            self._log(ctx, name, args, "cancelled", "cancelled before start")
            return ToolResult(False, "cancelled by user")

        allowed, why = self.permissions.authorize(tool, args, ctx.cancel)
        if not allowed:
            status = "cancelled" if why == "cancelled" else "denied"
            emit(Step(index, name, label, status, why))
            self._log(ctx, name, args, status, why)
            return ToolResult(False, f"not executed: {why}")

        emit(Step(index, name, label, "running"))
        try:
            result = tool.handler(args, ctx)
        except Exception as exc:  # a broken handler must not crash the app
            log.exception("tool %s crashed", name)
            result = ToolResult(False, f"error: {exc}")

        if ctx.cancelled() and not result.ok:
            status = "cancelled"
        elif not result.ok:
            status = "failed"
        elif result.verified is False:
            status = "failed"
        elif result.verified is None:
            status = "unverified"
        else:
            status = "ok"
        emit(Step(index, name, label, status, result.message))
        self._log(ctx, name, args, status, result.message)
        return result

    def _log(self, ctx: ToolContext, tool: str, args: dict, status: str, message: str) -> None:
        log.info("[cmd %s] %s %s -> %s: %s", ctx.command_id, tool, args, status, message)
        if self.storage is not None:
            self.storage.log_action(ctx.command_id, tool, args, status, message)
