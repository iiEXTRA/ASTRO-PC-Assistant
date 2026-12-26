"""Tool registry: the ONLY things the AI brain is able to make ASTRO do.

The LLM never produces shell commands. It picks a registered tool by name and
fills its parameters; we validate those parameters against the tool's schema,
check permissions, run the handler and verify the result.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class Permission(str, Enum):
    SAFE = "safe"          # runs immediately (open an app, set volume…)
    CONFIRM = "confirm"    # user must press Confirm (delete a file, close many apps…)
    ADMIN = "admin"        # explicit approval + elevated rights


@dataclass
class ToolResult:
    ok: bool
    message: str                      # short, factual, English (the LLM phrases the reply)
    verified: bool | None = None      # True = checked it happened; None = could not check
    data: dict[str, Any] = field(default_factory=dict)
    said: dict[str, str] | None = None   # {"ar", "en"}: the exact answer for the user, never sent to the AI;
    #                                      {"speak_ar", "speak_en"}: what to say aloud instead, if it is private

    def as_payload(self) -> dict[str, Any]:
        return {"ok": self.ok, "verified": self.verified, "message": self.message, **self.data}


@dataclass
class ToolContext:
    command_id: int | None
    cancel: threading.Event

    def cancelled(self) -> bool:
        return self.cancel.is_set()


Handler = Callable[[dict[str, Any], ToolContext], ToolResult]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]        # JSON-schema subset: object / properties / required
    handler: Handler
    permission: Permission = Permission.SAFE
    # Text shown on the Confirm prompt: a string, or {"ar": ..., "en": ...}.
    confirm_text: Callable[[dict[str, Any]], str | dict[str, str]] | None = None
    # Human step label for the UI: a string, or {"ar": ..., "en": ...} (the UI picks its language).
    label: Callable[[dict[str, Any]], str | dict[str, str]] | None = None
    # Optional: permission that depends on the arguments (e.g. Wi-Fi off needs Confirm,
    # Wi-Fi on does not). It can only raise the level, never lower it below `permission`.
    permission_for: Callable[[dict[str, Any]], Permission] | None = None

    def level(self, args: dict[str, Any]) -> Permission:
        if self.permission_for is None:
            return self.permission
        order = [Permission.SAFE, Permission.CONFIRM, Permission.ADMIN]
        dyn = self.permission_for(args)
        return max(self.permission, dyn, key=order.index)

    def step_label(self, args: dict[str, Any]) -> str:
        if self.label:
            try:
                return self.label(args)
            except Exception:
                pass
        return self.name


class ValidationError(ValueError):
    pass


_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list,),
    "object": (dict,),
}


def validate_args(schema: dict[str, Any], args: Any) -> dict[str, Any]:
    """Validate and lightly coerce LLM-provided arguments. Raises ValidationError."""
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ValidationError("arguments must be an object")
    props: dict[str, Any] = schema.get("properties", {})
    clean: dict[str, Any] = {}
    for name in schema.get("required", []):
        if name not in args or args[name] in (None, ""):
            raise ValidationError(f"missing required parameter '{name}'")
    for name, value in args.items():
        if name not in props:
            raise ValidationError(f"unknown parameter '{name}'")
        spec = props[name]
        typ = spec.get("type", "string")
        # LLMs sometimes send 40.0 for an integer or "40" for a number: coerce safely.
        if typ == "integer" and isinstance(value, float) and value.is_integer():
            value = int(value)
        if typ in ("integer", "number") and isinstance(value, str):
            try:
                value = int(value) if typ == "integer" else float(value)
            except ValueError as exc:
                raise ValidationError(f"'{name}' must be a {typ}") from exc
        allowed = _TYPES.get(typ, (object,))
        if typ in ("integer", "number") and isinstance(value, bool):
            raise ValidationError(f"'{name}' must be a {typ}")
        if not isinstance(value, allowed):
            raise ValidationError(f"'{name}' must be a {typ}")
        if "enum" in spec and value not in spec["enum"]:
            raise ValidationError(f"'{name}' must be one of {spec['enum']}")
        if "minimum" in spec and value < spec["minimum"]:
            raise ValidationError(f"'{name}' must be >= {spec['minimum']}")
        if "maximum" in spec and value > spec["maximum"]:
            raise ValidationError(f"'{name}' must be <= {spec['maximum']}")
        if typ == "string":
            value = value.strip()
            if len(value) > spec.get("maxLength", 500):
                raise ValidationError(f"'{name}' is too long")
        clean[name] = value
    return clean


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool '{tool.name}' already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def declarations(self) -> list[dict[str, Any]]:
        """Provider-neutral function declarations for the LLM."""
        return [
            {"name": t.name, "description": t.description, "parameters": t.parameters}
            for t in self._tools.values()
        ]
