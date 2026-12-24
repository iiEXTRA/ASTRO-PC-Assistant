"""Everyday commands understood on the PC itself, without asking the AI (no network, instant).

Deliberately strict: every word of the sentence must be known and fit one simple command.
Anything else (a second request, a name, "not", a question, an unusual word) returns None and
goes to the AI as before, so a sentence is never half understood.
"""
from __future__ import annotations

import re

from ..rgb.colors import COLORS, THEMES, _ALIASES, _THEME_ALIASES
from .llm import ToolCall

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
# words that carry no meaning of their own
_FILLER = {"استرو", "astro", "يا", "لو", "سمحت", "تكفى", "ممكن", "لي", "ابي", "ابغى", "ابغاك", "ابيك", "الحين",
           "please", "the", "my", "طيب"}
_SET = {"حول", "حولي", "غير", "غيري", "غيرلي", "خل", "خلي", "حط", "حطي", "سو", "سوي", "بدل", "اقلب", "شغل", "لون",
        "تصير", "يصير", "يكون", "تكون", "set", "change", "make", "turn", "switch", "color", "colour"}
_JOIN = {"مع", "و", "الى", "على", "ل", "and", "with", "to"}
_LIGHT = {"اضاءه", "اضائه", "اضاءة", "لايتنق", "انوار", "ليتات", "لمبات", "lights", "light", "lighting", "rgb"}
_TARGET = {"رامات": "ram", "رام": "ram", "ram": "ram", "مراوح": "fans", "fans": "fans"}
_EFFECT = {"ثابت": "static", "ثابته": "static", "static": "static", "تتنفس": "breathing", "يتنفس": "breathing",
           "تنفس": "breathing", "breathing": "breathing", "شهاب": "meteor", "ميتيور": "meteor", "meteor": "meteor",
           "نيون": "neon", "neon": "neon", "رينبو": "rainbow", "rainbow": "rainbow", "تمتزج": "mixing"}
_OFF = {"طف", "طفي", "اطفي", "اطف", "طفيلي"}
_ON = {"شغل", "شغلي", "ولع", "شب"}
_UP = {"علي", "عل", "ارفع", "زيد", "زود", "ازيد"}
_DOWN = {"وطي", "وط", "نزل", "خفض", "خفف", "قلل", "قصر"}
_APPS = {"ديسكورد": "Discord", "دسكورد": "Discord", "ستيم": "Steam", "كروم": "Google Chrome",
         "سبوتيفاي": "Spotify", "اوبرا": "Opera GX Browser", "اوبيرا": "Opera GX Browser"}

_MOVE = r"(?:انقل|انقلي|اضع|ضع|ودي|ود|حط|حطي|خل|خلي|حول|حرك|ارسل|move|put|send)"
_THIS = {"هذا", "هذي", "هذا برنامج", "هذي برنامج", "برنامج", "هذي نافذه", "هذا نافذه", "نافذه", "ه", "this", "it",
         "this app", "this window", "window"}
_SCREEN = {"main": "رئيسيه|اساسيه|main|primary", "1": "اولي|وحده|1|first", "2": "ثانيه|2|second", "3": "ثالثه|3|third",
           "4": "رابعه|4|fourth", "right": "يمين|يمني|اللي يمين|اللي علي يمين|right",
           "left": "يسار|يسري|اللي يسار|اللي علي يسار|left", "above": "فوق|اللي فوق|علويه|top|upper",
           "below": "تحت|اللي تحت|سفليه|bottom|lower"}

_WHOLE: list[tuple[str, str, dict]] = [
    (r"(اكتم|سكت) (ال)?صوت|mute( volume| sound)?", "set_volume", {"muted": True}),
    (r"(فك|الغ|الغي|شيل) (ال)?كتم( الصوت)?|رجع الصوت|unmute( volume| sound)?", "set_volume", {"muted": False}),
    (r"وقف (ال)?(اغنيه|فيديو|مقطع|موسيقى)|pause( music| video)?", "media_control", {"action": "pause"}),
    (r"كمل (ال)?(اغنيه|فيديو|مقطع|موسيقى)|resume( music| video)?", "media_control", {"action": "play"}),
    (r"((ال)?(اغنيه|مقطع|فيديو) )?(التالي|التاليه|اللي بعده|اللي بعدها)|next( song| video| track)?",
     "media_control", {"action": "next"}),
    (r"(ال)?(اغنيه|مقطع) (السابق|السابقه|اللي قبلها|اللي قبله)|previous( song| track)?",
     "media_control", {"action": "previous"}),
    (r"(وقف|قفل|سكر) (ال)?(شير|بث|سكرين شير|مشاركه)", "discord_stop_share", {}),
    (r"(شارك|شير) شاشتي|(افتح|شغل|سو) (ال)?(شير|سكرين شير)", "discord_share_screen", {"target": "screen"}),
    (r"(اطلع|اخرج|اطلعني|اقطع) من (ال)?روم", "discord_leave_voice", {}),
    (r"(سو )?ميوت", "discord_voice", {"action": "mute"}),
    (r"(شيل|فك|الغ|الغي) (ال)?ميوت", "discord_voice", {"action": "unmute"}),
    (r"(سو )?ديفن", "discord_voice", {"action": "deafen"}),
    (r"(شيل|فك|الغ|الغي) (ال)?ديفن", "discord_voice", {"action": "undeafen"}),
]


def _fold(text: str) -> str:
    t = text.strip().lower().translate(_DIGITS)
    t = re.sub("[أإآ]", "ا", t).replace("ة", "ه").replace("ى", "ي").replace("ؤ", "و")
    t = re.sub(r"[ً-ْـ]", "", t)
    return re.sub(r"[\s.,،!؛;:]+", " ", t).strip()


# folded the same way as the sentence
_FILLER = {_fold(w) for w in _FILLER}
_JOIN = {_fold(w) for w in _JOIN}
_LIGHT = {_fold(w) for w in _LIGHT}
_COLOR = {_fold(k): v for k, v in _ALIASES.items()} | {k: k for k in COLORS}
_WHOLE_RE = [(re.compile(re.sub("ى", "ي", p)), name, args) for p, name, args in _WHOLE]


def _bare(word: str) -> str:
    """Without the article: 'الاضاءه' -> 'اضاءه', 'للاحمر' -> 'احمر'."""
    if word.startswith("لل") and len(word) > 4:
        return word[2:]
    return word[2:] if word.startswith("ال") and len(word) > 3 else word


def _known(word: str) -> bool:
    return any(word in s for s in (_COLOR, _LIGHT, _TARGET, _EFFECT, _SET, _JOIN, _FILLER))


def _lighting(words: list[str]) -> ToolCall | None:
    colors: list[str] = []
    effect = target = None
    light = False
    verbs: set[str] = set()
    i = 0
    while i < len(words):
        w = _bare(words[i])
        pair = f"{w} {_bare(words[i + 1])}" if i + 1 < len(words) else ""
        if pair in _COLOR:
            colors.append(_COLOR[pair])
            i += 2
            continue
        if not _known(w) and w not in _OFF | _ON | _UP | _DOWN and len(w) > 3 and w[0] in "ول":
            rest = _bare(w[1:])          # "وازرق" = and blue, "لاحمر" = to red
            if rest in _COLOR or rest in _TARGET or rest in _EFFECT:
                w = rest
        if w in _COLOR:
            colors.append(_COLOR[w])
        elif w in _LIGHT:
            light = True
        elif w in _TARGET:
            if target and target != _TARGET[w]:
                target = "all"
            else:
                target = _TARGET[w]
        elif w in _EFFECT:
            if effect:
                return None
            effect = _EFFECT[w]
        elif w in _OFF | _ON | _UP | _DOWN or w in _SET:
            verbs.add(w)
        elif w not in _JOIN:
            return None
        i += 1
    if not light and not target:
        return None                      # "شغل احمر" could be a song
    extra = {"target": target} if target and target != "all" else {}
    if colors or effect:
        if verbs & (_OFF | _UP | _DOWN) or len(colors) > 4:
            return None
        args: dict = dict(extra)
        if colors:
            args["colors"] = colors
        if effect:
            args["effect"] = effect
        return ToolCall(None, "rgb_set_lighting", args)
    if len(verbs) != 1:
        return None
    if verbs & _OFF:
        return ToolCall(None, "rgb_power", {"on": False, **extra})
    if verbs & _ON:
        return ToolCall(None, "rgb_power", {"on": True, **extra})
    if verbs & (_UP | _DOWN):
        return ToolCall(None, "rgb_set_lighting", {"brightness_change": 25 if verbs & _UP else -25, **extra})
    return None


def _volume(text: str) -> ToolCall | None:
    m = re.fullmatch(r"(\w+) (?:ال)?صوت(?: (شوي|شويه|كثير|مره))?", text)
    if m and m.group(1) in _UP | _DOWN:
        step = 25 if m.group(2) in ("كثير", "مره") else 10
        return ToolCall(None, "set_volume", {"change": step if m.group(1) in _UP else -step})
    m = re.fullmatch(r"(?:(\w+) )?(?:ال)?صوت (?:(?:الي|علي) |ل ?)(\d{1,3}) ?(?:%|بالميه|في الميه)?", text) \
        or re.fullmatch(r"(?:(set) )?(?:the )?volume (?:to )?(\d{1,3}) ?%?", text)
    if m and int(m.group(2)) <= 100 and (m.group(1) in (None, "set") or m.group(1) in _UP | _DOWN | _SET):
        return ToolCall(None, "set_volume", {"level": int(m.group(2))})
    return None


def _theme(text: str, custom: dict) -> ToolCall | None:
    m = re.fullmatch(r"(?:(\w+) )?(?:ال)?(?:ثيم|مود|theme) (.+)", text)
    if not m or (m.group(1) and m.group(1) not in _SET | {"افتح", "حط"}):
        return None
    want = m.group(2)
    names = {_fold(k): k for k in _THEME_ALIASES}
    for key, th in {**THEMES, **custom}.items():
        names[_fold(key)] = key
        names[_fold(th.get("ar", key))] = key
    hit = names.get(want) or names.get(_bare(want))
    return ToolCall(None, "rgb_apply_theme", {"name": hit}) if hit else None


def _move(text: str, index) -> ToolCall | None:
    """'انقل ديسكورد للشاشة الثانية', 'حط هذا البرنامج في الشاشه اليمين'."""
    m = re.fullmatch(_MOVE + r" (.+?) (?:(?:الي|علي|في|ل|to|on) )?(?:لل|ال|ل)?شاشه (?:رقم )?(.+)", text) \
        or re.fullmatch(_MOVE + r" (.+?) (?:to|on) (.+?) (?:screen|monitor)", text)
    if not m:
        m = re.fullmatch(r"(?:انقله|انقلها|حطه|حطها|وده|ودها|خله|خلها)() (?:(?:الي|علي|في|ل) )?(?:لل|ال|ل)?شاشه (?:رقم )?(.+)", text)
        if not m:
            return None
    want = " ".join(_bare(w) for w in m.group(2).split())
    screen = next((k for k, names in _SCREEN.items()
                   if want in {" ".join(_bare(w) for w in n.split()) for n in names.split("|")}), None)
    if screen is None:
        return None
    who = " ".join(_bare(w) for w in m.group(1).split())
    if not who or who in _THIS:
        return ToolCall(None, "move_window", {"screen": screen})
    app = _installed(m.group(1), index)
    return ToolCall(None, "move_window", {"app": app, "screen": screen}) if app else None


def _installed(name: str, index) -> str | None:
    """The app's name when it is exactly one that is installed."""
    if index is None or not index.ready.is_set():
        return None
    hits = index.search(_APPS.get(_bare(name), name), limit=1)
    return hits[0].entry.name if hits and hits[0].score >= 101 else None


def _launch(text: str, index) -> ToolCall | None:
    m = re.fullmatch(r"(?:افتح|شغل|open|launch|start) (.+)", text)
    name = _installed(m.group(1), index) if m else None
    return ToolCall(None, "launch_app", {"name": name}) if name else None


def understand(text: str, index=None, custom_themes: dict | None = None) -> ToolCall | None:
    """One certain tool call for a simple command, or None (ask the AI)."""
    if "?" in text or "؟" in text:
        return None
    t = _fold(text)
    if not t or len(t) > 80:
        return None
    t = re.sub(r"(ال)?ار جي بي|آر جي بي", "اضاءه", t)
    t = re.sub(r"(ال)?(اضاءه|الوان|لون|انوار) (حقت |حق )?(ال)?(بي سي|جهاز|كمبيوتر)", "اضاءه", t)
    words = [w for w in t.split() if w not in _FILLER]
    t = " ".join(words)
    if not words:
        return None
    for rx, name, args in _WHOLE_RE:
        if rx.fullmatch(t):
            return ToolCall(None, name, dict(args))
    return _volume(t) or _theme(t, custom_themes or {}) or _lighting(words) or _move(t, index) or _launch(t, index)
