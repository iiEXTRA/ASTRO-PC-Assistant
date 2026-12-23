"""Colour names (Arabic + English) -> RGB, and the built-in colour themes."""
from __future__ import annotations

import re

RGB = tuple[int, int, int]

# canonical name -> colour. LEDs show "white" a bit bluish; these values are tuned for LEDs.
COLORS: dict[str, RGB] = {
    "white": (255, 255, 255),
    "warm white": (255, 170, 90),
    "red": (255, 0, 0),
    "green": (0, 255, 0),
    "lime": (150, 255, 0),
    "blue": (0, 40, 255),
    "light blue": (0, 170, 255),
    "cyan": (0, 255, 255),
    "turquoise": (0, 255, 170),
    "purple": (150, 0, 255),
    "violet": (200, 0, 255),
    "magenta": (255, 0, 200),
    "pink": (255, 40, 140),
    "orange": (255, 80, 0),
    "yellow": (255, 210, 0),
    "gold": (255, 150, 0),
    "amber": (255, 110, 10),
}

_ALIASES: dict[str, str] = {
    # Arabic (normalised: no "ال", hamza folded, ة->ه, ى->ي)
    "ابيض": "white", "بيضا": "white", "بيضاء": "white", "بيض": "white",
    "ابيض دافي": "warm white", "ابيض دافئ": "warm white", "دافي": "warm white", "دافئ": "warm white",
    "احمر": "red", "حمرا": "red", "حمراء": "red",
    "اخضر": "green", "خضرا": "green", "خضراء": "green",
    "ليموني": "lime", "فسفوري": "lime",
    "ازرق": "blue", "زرقا": "blue", "زرقاء": "blue", "كحلي": "blue",
    "سماوي": "light blue", "لبني": "light blue", "ازرق فاتح": "light blue", "سما": "light blue",
    "سيان": "cyan", "تركوازي": "turquoise", "تركواز": "turquoise", "فيروزي": "turquoise",
    "بنفسجي": "purple", "موف": "purple", "ليلكي": "violet", "فوشي": "magenta", "فوشيا": "magenta",
    "وردي": "pink", "زهري": "pink", "بينك": "pink",
    "برتقالي": "orange", "برتقاني": "orange",
    "اصفر": "yellow", "صفرا": "yellow", "صفراء": "yellow",
    "ذهبي": "gold", "ذهبيه": "gold", "عنبري": "amber",
    # English spellings
    "lightblue": "light blue", "sky blue": "light blue", "skyblue": "light blue", "aqua": "cyan",
    "teal": "turquoise", "lilac": "violet", "fuchsia": "magenta", "golden": "gold",
    "warmwhite": "warm white", "warm": "warm white",
}


def normalize(text: str) -> str:
    t = text.strip().lower()
    t = re.sub("[أإآ]", "ا", t).replace("ة", "ه").replace("ى", "ي")
    t = re.sub(r"[ً-ْـ]", "", t)  # harakat, tatweel
    words = [w[2:] if w.startswith("ال") and len(w) > 3 else w for w in t.split()]
    return " ".join(words)


def parse_color(text: str) -> RGB | None:
    """'white', 'الأبيض', '#00ff88' -> (r, g, b); None if unknown."""
    t = normalize(text)
    m = re.fullmatch(r"#?([0-9a-f]{6})", t)
    if m:
        h = m.group(1)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    name = _ALIASES.get(t, t)
    return COLORS.get(name)


_NAME_AR = {"white": "أبيض", "warm white": "أبيض دافي", "red": "أحمر", "green": "أخضر", "lime": "ليموني", "blue": "أزرق",
            "light blue": "سماوي", "cyan": "سيان", "turquoise": "تركوازي", "purple": "بنفسجي", "violet": "ليلكي",
            "magenta": "فوشي", "pink": "وردي", "orange": "برتقالي", "yellow": "أصفر", "gold": "ذهبي", "amber": "عنبري"}


def arabic_name(color: str) -> str:
    """For spoken replies: 'blue' -> 'أزرق'."""
    t = normalize(color)
    return _NAME_AR.get(_ALIASES.get(t, t), color)


def color_names() -> list[str]:
    return list(COLORS)


def hex_of(c: RGB) -> str:
    return "#%02x%02x%02x" % tuple(c)


# name -> theme. "colors": canonical names (fans: 1st inner ring, 2nd outer); "effect" as in
# engine.EFFECTS; an optional "ram" part gives the RAM its own look (else it follows the fans).
THEMES: dict[str, dict] = {
    "blue white": {"ar": "أزرق وأبيض", "colors": ["blue", "white"], "effect": "static"},
    "white with blue": {"ar": "أبيض مع لمسة زرقا", "colors": ["white"], "outer": ["white", "light blue"],
                        "effect": "static"},
    "fox orange white": {"ar": "فوكس برتقالي وأبيض", "colors": ["orange", "white"], "effect": "static"},
    "full purple": {"ar": "بنفسجي كامل", "colors": ["purple"], "effect": "static"},
    "gold purple": {"ar": "ذهبي وبنفسجي", "colors": ["gold", "purple"], "effect": "static"},
    "green white": {"ar": "أخضر وأبيض", "colors": ["green", "white"], "effect": "static"},
    "light blue purple": {"ar": "سماوي وبنفسجي", "colors": ["light blue", "purple"], "effect": "static"},
    "orange light blue": {"ar": "برتقالي وسماوي", "colors": ["orange", "light blue"], "effect": "static"},
    "purple blue": {"ar": "بنفسجي وأزرق", "colors": ["purple", "blue"], "effect": "static"},
    "red cyan": {"ar": "أحمر وسيان", "colors": ["red", "cyan"], "effect": "static"},
    "red white": {"ar": "أحمر وأبيض", "colors": ["red", "white"], "effect": "static"},
    "red": {"ar": "أحمر", "colors": ["red"], "effect": "static"},
    "white purple": {"ar": "أبيض وبنفسجي", "colors": ["white", "purple"], "effect": "static"},
    "white": {"ar": "أبيض", "colors": ["white"], "effect": "static"},
    "cozy": {"ar": "كوزي (دافي وهادي)", "colors": ["amber", "warm white"], "effect": "breathing",
             "brightness": 45, "speed": 15},
    "nebula": {"ar": "نيبولا (ثيم أستريو)", "colors": ["purple", "light blue"], "effect": "mixing", "speed": 25},
    "rainbow": {"ar": "قوس قزح", "colors": [], "effect": "rainbow", "speed": 40},
}

_THEME_ALIASES = {
    "كوزي": "cozy", "دافي": "cozy", "هادي": "cozy", "نيبولا": "nebula", "استريو": "nebula",
    "قوس قزح": "rainbow", "الوان": "rainbow", "فوكس": "fox orange white",
}


def find_theme(name: str, custom: dict[str, dict] | None = None) -> tuple[str, dict] | None:
    """Exact / alias / Arabic-label / loose match over custom themes first, then built-ins."""
    pool = {**THEMES, **(custom or {})}
    t = normalize(name).replace("-", " ").replace("_", " ")
    t = _THEME_ALIASES.get(t, t)
    if t in pool:
        return t, pool[t]
    for key, th in pool.items():
        if normalize(th.get("ar", "")) == t:
            return key, th
    words = set(t.split())
    best = None
    for key, th in pool.items():
        cand = set(normalize(key).split()) | set(normalize(th.get("ar", "")).split())
        score = len(words & cand)
        if score and (best is None or score > best[0]):
            best = (score, key)
    return (best[1], pool[best[1]]) if best else None
