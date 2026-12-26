"""Tools the AI brain can call for applications (Phase 1)."""
from __future__ import annotations

from typing import Callable

from ..core.tools import Permission, Tool, ToolContext, ToolRegistry, ToolResult
from .index import AppEntry, AppIndex
from .launcher import launch

Launcher = Callable[[AppEntry, ToolContext], ToolResult]


def register_app_tools(registry: ToolRegistry, index: AppIndex, launcher: Launcher = launch) -> None:
    def launch_app(args: dict, ctx: ToolContext) -> ToolResult:
        if not index.ready.wait(timeout=15):
            return ToolResult(False, "the installed-apps list is still loading, try again in a moment")
        entry, candidates = index.resolve(args["name"])
        if entry is None:                  # perhaps a game installed since ASTRO started
            index.refresh_games()
            entry, candidates = index.resolve(args["name"])
        if entry is None:
            if not candidates:
                return ToolResult(False, f"no installed app matches '{args['name']}'",
                                  data={"candidates": []})
            return ToolResult(False, f"'{args['name']}' is ambiguous or not an exact match",
                              data={"candidates": [m.entry.name for m in candidates]})
        return launcher(entry, ctx)

    def search_apps(args: dict, ctx: ToolContext) -> ToolResult:
        if not index.ready.wait(timeout=15):
            return ToolResult(False, "the installed-apps list is still loading")
        matches = index.search(args["query"], limit=8)
        return ToolResult(True, f"{len(matches)} result(s)", verified=True,
                          data={"results": [{"name": m.entry.name, "type": m.entry.kind,
                                             "score": round(m.score)} for m in matches]})

    registry.register(Tool(
        name="launch_app",
        description=("Open an installed application or game on this PC by name (desktop apps, "
                     "Microsoft Store apps, Steam and Epic games). Use the official English name. "
                     "Returns whether the app was verified as running; if the name is ambiguous, "
                     "returns candidate names."),
        parameters={"type": "object",
                    "properties": {"name": {"type": "string", "description": "App or game name, e.g. 'Discord'"}},
                    "required": ["name"]},
        handler=launch_app,
        permission=Permission.SAFE,
        label=lambda a: {"en": f"Open {a.get('name', '')}", "ar": f"فتح {a.get('name', '')}"},
    ))
    registry.register(Tool(
        name="search_apps",
        description="Search the list of installed applications and games. Use when unsure of the exact name.",
        parameters={"type": "object",
                    "properties": {"query": {"type": "string", "description": "Part of the app name"}},
                    "required": ["query"]},
        handler=search_apps,
        permission=Permission.SAFE,
        label=lambda a: {"en": f"Search apps: {a.get('query', '')}", "ar": f"بحث في البرامج: {a.get('query', '')}"},
    ))
