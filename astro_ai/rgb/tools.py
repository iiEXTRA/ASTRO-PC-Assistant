"""Phase 3 tools: PC lighting (colours, effects, brightness, themes) by voice."""
from __future__ import annotations

from ..core.tools import Tool, ToolContext, ToolRegistry, ToolResult
from .colors import THEMES, arabic_name, color_names, find_theme, hex_of, parse_color
from .engine import (EFFECTS, FAN_EFFECTS, PARTS, RAM_EFFECTS, TARGETS, LightingEngine, LightState, fan_effect,
                     other_effect, ram_effect, states_from_theme, theme_json)

_EFFECT_AR = {"static": "ثابت", "custom": "ألوان لكل مروحة", "breathing": "تنفّس", "rainbow_morph": "تدرّج قوس قزح",
              "rainbow": "موجة قوس قزح", "staggered": "متقطّع", "tide": "مد وجزر", "runway": "مدرج",
              "mixing": "تمتزج", "stack": "تعبئة", "stack_multi": "تعبئة ملوّنة", "neon": "نيون",
              "color_cycle": "دوران الألوان", "meteor": "شهاب", "groove": "نبض", "render": "رسم",
              "tunnel": "نفق", "flashing": "وميض", "spectrum": "تدرّج قوس قزح", "chase_fade": "مطاردة ناعمة",
              "chase": "مطاردة", "random_flicker": "وميض عشوائي", "flow": "تمتزج", "wave": "موجة قوس قزح",
              "off": "مطفية"}
_TARGET_AR = {"all": "", "ram": " الرامات", "fans": " المراوح", "other": " باقي الأجهزة"}

NO_RING = "the user's fans have no {} ring light, they light up only on the {}; nothing was changed"
NOT_READY = ("no controllable lights were found. If this is a new install, the user must press 'Set up lighting' "
             "on ASTRO's Lighting page once; otherwise the lighting engine is still starting")


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


def register_rgb_tools(registry: ToolRegistry, engine: LightingEngine, storage) -> None:
    def add(name, description, params, handler, en, ar):
        registry.register(Tool(name=name, description=description, parameters=params, handler=handler,
                               label=lambda a: {"en": en(a), "ar": ar(a)}))

    def custom_themes() -> dict:
        return storage.get("rgb.themes") or {}

    def theme_ar(name: str) -> str:
        found = find_theme(name, custom_themes())
        return found[1].get("ar", found[0]) if found else name

    def ready() -> ToolResult | None:
        if engine.status != "ready":
            if not engine.can_start():
                return ToolResult(False, NOT_READY)
            engine.ensure_openrgb()
        if not engine.wait_ready(8.0):
            return ToolResult(False, NOT_READY)
        return None

    def sent(message: str) -> ToolResult:
        """Verified only when the change really went out to the devices."""
        done = engine.flush()
        return ToolResult(True, message if done else message + " (still being sent)", verified=True if done else None)

    def one(st: LightState, what: str) -> str:
        if not st.on or st.effect == "off":
            return f"{what}: off"
        if st.effect in ("rainbow", "rainbow_morph", "stack_multi", "neon", "spectrum", "random_flicker"):
            cols = "rainbow colours"
        elif what == "fans" and st.effect != "custom":
            ring = engine.ring_colors()
            cols = " + ".join(hex_of(c) for c in ring["inner"]) if engine.kind_of_fans != "dual" else ("inner " + "+".join(hex_of(c) for c in ring["inner"]) + ", outer "
                    + "+".join(hex_of(c) for c in ring["outer"]))
        else:
            cols = " + ".join(hex_of(c) for c in st.colors)
        return f"{what}: {st.effect}, {cols}, brightness {st.brightness}%, speed {st.speed}"

    def described(target: str = "all") -> str:
        parts = []
        for part in PARTS:
            if target == part or (target == "all" and engine.has(part)):
                parts.append(one(engine.get(part), part))
        return "; ".join(parts)

    def devices_note() -> str:
        names = [d["what"] for d in engine.summary()["devices"] if d["enabled"]]
        return f" (devices ASTRO controls: {', '.join(sorted(set(names))) or 'none'}; other lights are not controllable)"

    # ---------------------------------------------------------------- set --
    def changed(base: LightState, a: dict, kind: str, target: str = "all") -> LightState | str:
        st = base.copy()
        st.on = True
        if "colors" in a or "outer_colors" in a:
            parsed = [(c, parse_color(c)) for c in a.get("colors", []) + a.get("outer_colors", [])]
            unknown = [c for c, v in parsed if v is None]
            if unknown:
                return f"unknown colour(s): {', '.join(unknown)}"
            cols = [parse_color(c) for c in a.get("colors", [])]
            outer = [parse_color(c) for c in a.get("outer_colors", [])]
            fan_type = engine.kind_of_fans
            if kind != "fans":
                st.colors = (cols + outer) or st.colors
            elif fan_type != "dual":            # one ring: only what was said about that ring counts
                if fan_type == "inner" and outer and not cols and target != "all":
                    return NO_RING.format("outer", "inside")
                st.colors = (outer or cols) if fan_type == "outer" else (cols or outer)
                st.outer = st.fans = None
            else:
                if cols:
                    st.colors = cols
                st.outer = outer or None
                st.fans = None
            if "effect" not in a and ("colors" in a or st.effect in ("custom", "off")):
                st.effect = "static"   # new colours alone = solid, like the user's themes
        if "effect" in a:
            st.effect = {"ram": ram_effect, "other": other_effect}.get(kind, fan_effect)(a["effect"])
            if st.effect == "custom" and not st.fans:
                st.effect = "static"
        if "brightness" in a:
            st.brightness = max(0, min(100, int(a["brightness"])))
        if "brightness_change" in a:
            st.brightness = max(0, min(100, st.brightness + int(a["brightness_change"])))
        if "speed" in a:
            st.speed = max(0, min(100, int(a["speed"])))
        if "direction" in a:
            st.direction = 1 if a["direction"] in ("reverse", "left", 1, True) else 0
        return st

    def set_lighting(a: dict, ctx: ToolContext) -> ToolResult:
        if (bad := ready()):
            return bad
        target = a.get("target", "all")
        if target == "other" and not engine.has("other") and engine.has("fans") and not engine.has_hub:
            target = "fans"        # e.g. "the motherboard" when the fans are plugged into it
        if target != "all" and not engine.has(target):
            return ToolResult(False, f"ASTRO controls no '{target}' lights on this PC" + devices_note())
        new = {p: changed(engine.get(p), a, p, target) for p in PARTS if target in ("all", p)}
        for x in new.values():
            if isinstance(x, str):
                return ToolResult(False, x, data={"known_colors": color_names()})
        engine.set(**new)
        storage.set("rgb.theme", None)
        return sent(described(target) + devices_note())

    add("rgb_set_lighting",
        "Change the PC's RGB lighting: fans, RAM, and every other light ASTRO controls. Give only "
        "what the user asked to change, the rest stays. colors: English colour names or #hex, in order "
        "('white with green' -> ['white','green']); on fans with two rings the 1st colour is the inner ring and the "
        "2nd the outer ring (outer_colors sets the outer ring explicitly, then colors is the inner ring only). On the RAM "
        "the colours blend along each stick. Fan effects (the Lian Li hub's own, as in L-Connect): static, "
        "breathing, meteor, runway, tide, mixing, staggered (2 colours each ring), stack (1), color_cycle (3), "
        "groove, render, tunnel (up to 4), rainbow (rainbow wave), rainbow_morph (all colours fade), stack_multi, "
        "neon (own colours). RAM effects: static, breathing, flashing, spectrum, rainbow, chase_fade, chase, "
        "random_flicker. With target all, each device gets the closest effect it has. target: all (default), "
        "fans, ram, or other (motherboard, graphics card, strips, keyboard, mouse...).",
        _obj({"colors": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
              "outer_colors": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
              "effect": {"type": "string", "enum": list(EFFECTS)},
              "brightness": {"type": "integer", "minimum": 0, "maximum": 100},
              "brightness_change": {"type": "integer", "minimum": -100, "maximum": 100},
              "speed": {"type": "integer", "minimum": 0, "maximum": 100},
              "direction": {"type": "string", "enum": ["normal", "reverse"]},
              "target": {"type": "string", "enum": list(TARGETS)}}),
        set_lighting,
        lambda a: "Lighting " + " + ".join(a.get("colors", [])) + (f" {a['effect']}" if "effect" in a else ""),
        lambda a: ("إضاءة" + _TARGET_AR.get(a.get("target", "all"), "") + " " + " مع ".join(map(arabic_name, a.get("colors", [])))
                   + (f" ({_EFFECT_AR.get(a['effect'], '')})" if "effect" in a else "")
                   + (f" {a['brightness']}%" if "brightness" in a else "")).strip())

    # --------------------------------------------------------- single fans --
    def set_fans(a: dict, ctx: ToolContext) -> ToolResult:
        if (bad := ready()):
            return bad
        n = engine.fan_count()
        if not n:
            return ToolResult(False, "single fans can only be coloured on a Lian Li hub"
                              + ("; use rgb_set_lighting with target fans" if engine.has("fans") else ""))
        nums = a.get("fans") or list(range(1, n + 1))
        bad_nums = [x for x in nums if not 1 <= x <= n]
        if bad_nums:
            return ToolResult(False, f"there are only {n} fans (1-{n})")
        whole = parse_color(a["color"]) if a.get("color") else None
        inner = parse_color(a["inner"]) if a.get("inner") else whole
        outer = parse_color(a["outer"]) if a.get("outer") else whole
        fan_type = engine.kind_of_fans
        if (fan_type == "inner" and outer and not inner) or (fan_type == "outer" and inner and not outer):
            return ToolResult(False, NO_RING.format(*(("outer", "inside") if fan_type == "inner" else ("inner", "outside"))))
        if (a.get("inner") and not inner) or (a.get("outer") and not outer) or (a.get("color") and not whole):
            return ToolResult(False, "unknown colour", data={"known_colors": color_names()})
        st = engine.fans.copy()
        st.fans = engine.current_fan_colors()
        st.effect, st.on, st.outer = "custom", True, None
        for x in nums:
            f = st.fans[x - 1]
            if inner:
                f["inner"] = inner
            if outer:
                f["outer"] = outer
        engine.set(fans=st)
        storage.set("rgb.theme", None)
        if fan_type != "dual":
            return sent(f"fans {nums}: {a.get(fan_type) or a.get('color')}")
        return sent(f"fans {nums}: inner {a.get('inner') or a.get('color', 'unchanged')}, "
                    f"outer {a.get('outer') or a.get('color', 'unchanged')}")

    add("rgb_set_fans",
        "Colour single Lian Li fans (numbered 1..12: 3 per port, port 1 first). color = the whole fan; inner = the "
        "fan's middle ring only, outer = the side ring only. Leave fans empty for all fans. The fans then stay solid.",
        _obj({"fans": {"type": "array", "items": {"type": "integer"}},
              "color": {"type": "string"}, "inner": {"type": "string"}, "outer": {"type": "string"}}),
        set_fans,
        lambda a: f"Fans {a.get('fans') or 'all'}",
        lambda a: "المراوح " + (" ".join(map(str, a["fans"])) if a.get("fans") else "كلها")
        + (f" {arabic_name(a['color'])}" if a.get("color") else "") + (f" داخلي {a['inner']}" if a.get("inner") else "") + (f" خارجي {a['outer']}" if a.get("outer") else ""))

    # -------------------------------------------------------------- power --
    def power(a: dict, ctx: ToolContext) -> ToolResult:
        if (bad := ready()):
            return bad
        target = a.get("target", "all")
        out = {}
        for kind in PARTS:
            if target in ("all", kind):
                new = engine.get(kind).copy()
                new.on = bool(a["on"])
                if new.on and new.effect == "off":
                    new.effect = "static"
                out[kind] = new
        engine.set(**out)
        return sent(described(target))

    add("rgb_power", "Turn the PC lighting off or back on (keeps the last colours). target: all, fans, ram or other.",
        _obj({"on": {"type": "boolean"}, "target": {"type": "string", "enum": list(TARGETS)}}, ["on"]), power,
        lambda a: "Lights " + ("on" if a.get("on") else "off"),
        lambda a: ("تشغيل" if a.get("on") else "إطفاء") + " الإضاءة" + _TARGET_AR.get(a.get("target", "all"), ""))

    # ------------------------------------------------------------- themes --
    def apply_theme(a: dict, ctx: ToolContext) -> ToolResult:
        found = find_theme(a["name"], custom_themes())
        if not found:
            names = list(THEMES) + list(custom_themes())
            return ToolResult(False, f"no theme called '{a['name']}'", data={"themes": names})
        if (bad := ready()):
            return bad
        key, th = found
        engine.set(**states_from_theme(th, engine.fans))
        storage.set("rgb.theme", key)
        return sent(f"theme '{key}' applied: " + described())

    add("rgb_apply_theme",
        "Apply a saved lighting theme by name (Arabic or English), e.g. 'cozy', 'gold purple', "
        "'blue white', 'full purple', 'red white', 'nebula', 'rainbow', or one the user saved.",
        _obj({"name": {"type": "string"}}, ["name"]), apply_theme,
        lambda a: f"Theme {a.get('name', '')}", lambda a: f"ثيم {theme_ar(a.get('name', ''))}")

    def save_theme(a: dict, ctx: ToolContext) -> ToolResult:
        name = a["name"].strip()[:40]
        if not name:
            return ToolResult(False, "theme name is empty")
        themes = custom_themes()
        themes[name.lower()] = {"ar": name, **theme_json(engine)}
        storage.set("rgb.themes", themes)
        storage.set("rgb.theme", name.lower())
        return ToolResult(True, f"saved the current fans + RAM lighting as theme '{name}'", verified=True)

    add("rgb_save_theme", "Save the current lighting (fans and RAM) as a named theme the user can call later.",
        _obj({"name": {"type": "string"}}, ["name"]), save_theme,
        lambda a: f"Save theme {a.get('name', '')}", lambda a: f"حفظ ثيم {a.get('name', '')}")

    def list_themes(a: dict, ctx: ToolContext) -> ToolResult:
        items = [{"name": k, "ar": v.get("ar", k)} for k, v in {**THEMES, **custom_themes()}.items()]
        return ToolResult(True, f"{len(items)} themes", verified=True, data={"themes": items})

    add("rgb_list_themes", "List the lighting themes (built-in and saved).", _obj({}), list_themes,
        lambda a: "Themes", lambda a: "الثيمات")

    def status(a: dict, ctx: ToolContext) -> ToolResult:
        s = engine.summary()
        return ToolResult(s["status"] == "ready", described() + devices_note(), verified=True, data=s)

    add("rgb_status", "Tell the current PC lighting (fans and RAM: colours, effect, brightness).",
        _obj({}), status, lambda a: "Lighting status", lambda a: "حالة الإضاءة")


__all__ = ["register_rgb_tools", "FAN_EFFECTS", "RAM_EFFECTS"]
