"""Everyday commands understood on the PC itself, without asking the AI (no network, instant).

Deliberately strict: every word of the sentence must be known and fit one simple command.
Anything else (a second request, a name, "not", a question, an unusual word) returns None and
goes to the AI as before, so a sentence is never half understood.

One exception: speech recognition mixes up letters that sound alike ("كتب مايك" for "كتم المايك").
A sentence that sounds almost exactly like ONE of the plain commands in `_SAID` counts as that
command. Shutting down always asks for confirmation, so a wrong guess can never do harm.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from ..rgb.colors import COLORS, THEMES, _ALIASES, _THEME_ALIASES
from .llm import ToolCall

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
# words that carry no meaning of their own
_FILLER = {"استرو", "astro", "يا", "لو", "سمحت", "تكفى", "ممكن", "لي", "ابي", "ابغى", "ابغاك", "ابيك", "الحين",
           "please", "the", "my", "طيب"}
_SET = {"حول", "حولي", "غير", "غيري", "غيرلي", "خل", "خلي", "خلوا", "حط", "حطي", "سو", "سوي", "سووا", "بدل", "اقلب", "شغل", "لون",
        "تصير", "يصير", "يكون", "تكون", "set", "change", "make", "turn", "switch", "color", "colour"}
_JOIN = {"مع", "و", "الى", "على", "ل", "and", "with", "to"}
_LIGHT = {"اضاءه", "اضائه", "اضاءة", "لايتنق", "انوار", "ليتات", "لمبات", "lights", "light", "lighting", "rgb"}
_TARGET = {"رامات": "ram", "رام": "ram", "ram": "ram", "مراوح": "fans", "fans": "fans",
           "كيبورد": "other", "كيبوره": "other", "ماوس": "other", "مذربورد": "other", "ستربات": "other",
           "keyboard": "other", "mouse": "other", "motherboard": "other"}
_EFFECT = {"ثابت": "static", "ثابته": "static", "static": "static", "تتنفس": "breathing", "يتنفس": "breathing",
           "تنفس": "breathing", "breathing": "breathing", "شهاب": "meteor", "ميتيور": "meteor", "meteor": "meteor",
           "نيون": "neon", "neon": "neon", "رينبو": "rainbow", "rainbow": "rainbow", "تمتزج": "mixing"}
_OFF = {"طف", "طفي", "اطفي", "اطف", "طفيلي"}
_ON = {"شغل", "شغلي", "ولع", "شب"}
_UP = {"علي", "عل", "ارفع", "زيد", "زود", "ازيد"}
_DOWN = {"وطي", "وط", "نزل", "خفض", "خفف", "قلل", "قصر", "قل"}
_APPS = {"ديسكورد": "Discord", "دسكورد": "Discord", "ستيم": "Steam", "كروم": "Google Chrome",
         "سبوتيفاي": "Spotify", "اوبرا": "Opera GX Browser", "اوبيرا": "Opera GX Browser",
         "روكت ليق": "Rocket League", "روكت ليج": "Rocket League", "روكت ليك": "Rocket League",
         "روكتليق": "Rocket League", "روكتليك": "Rocket League", "فورتنايت": "Fortnite", "فورت نايت": "Fortnite",
         "فالورانت": "VALORANT", "ماينكرافت": "Minecraft", "ماين كرافت": "Minecraft"}

_MOVE = r"(?:انقل|انقلي|اضع|ضع|ودي|ود|حط|حطي|خل|خلي|حول|حرك|ارسل|move|put|send)"
_THIS = {"هذا", "هذي", "هذا برنامج", "هذي برنامج", "برنامج", "هذي نافذه", "هذا نافذه", "نافذه", "ه", "this", "it",
         "this app", "this window", "window"}
_SCREEN = {"main": "رئيسيه|اساسيه|main|primary", "1": "اولي|وحده|1|first", "2": "ثانيه|2|second", "3": "ثالثه|3|third",
           "4": "رابعه|4|fourth", "right": "يمين|يمني|اللي يمين|اللي علي يمين|right",
           "left": "يسار|يسري|اللي يسار|اللي علي يسار|left", "above": "فوق|اللي فوق|علويه|top|upper",
           "below": "تحت|اللي تحت|سفليه|bottom|lower"}

_PC = r"(ال)?(بي سي|جهاز|كمبيوتر|كومبيوتر|pc|computer)"
_STOP = "(وقف|وقفي|قفل|اقفل|سكر|طف|طفي|اطفي|انهي|شيل|الغ|الغي)"
_UNDO = "(شيل|شيلي|فك|فكي|الغ|الغي|الغاء|طف|طفي|وقف)"
_DO = "((سو|سوي|سولي|حط|حطني|حطي|شغل|افتح|خلني|عطني) )?"
_WHOLE: list[tuple[str, str, dict]] = [
    (r"(افتح|شغل) (ال)?متصفح|open (the )?browser", "browser_control", {"action": "open"}),
    (r"(افتح|سو|سوي|حط) (ال)?(تاب|تبويب|تبويبه|صفحه) جديد[ه]?|new tab", "browser_control", {"action": "new_tab"}),
    (r"(سكر|قفل|اقفل|اغلق|طف|طفي) (هذا |هذي |ه)?(ال)?(تاب|تبويب|تبويبه|صفحه)|close( this)? tab",
     "browser_control", {"action": "close_tab"}),
    (r"ارجع( ل| علي)? ?(لل|ال)?صفحه( (اللي قبل|اللي قبلها|السابقه))?|رجع (ال)?صفحه|go back", "browser_control", {"action": "back"}),
    (r"(حدث|حدثلي|ريفرش|سو ريفرش|سو ريفرش ل) ?(ال|لل|ل)?(صفحه|تاب|موقع)|سو ريفرش|refresh( page)?", "browser_control",
     {"action": "refresh"}),
    (r"(اكتم|سكت) (ال)?صوت|mute( volume| sound)?", "set_volume", {"muted": True}),
    (r"(فك|الغ|الغي|شيل) (ال)?كتم( الصوت)?|رجع الصوت|unmute( volume| sound)?", "set_volume", {"muted": False}),
    (r"(وقف|وقفي) (ال)?(اغنيه|فيديو|مقطع|موسيقى)|pause( music| video)?", "media_control", {"action": "pause"}),
    (r"كمل (ال)?(اغنيه|فيديو|مقطع|موسيقى)|resume( music| video)?", "media_control", {"action": "play"}),
    (r"((ال)?(اغنيه|مقطع|فيديو) )?(التالي|التاليه|اللي بعده|اللي بعدها)|next( song| video| track)?",
     "media_control", {"action": "next"}),
    (r"(ال)?(اغنيه|مقطع|فيديو) (السابق|السابقه|اللي قبلها|اللي قبله)|previous( song| track)?",
     "media_control", {"action": "previous"}),
    (_STOP + r" (ال)?(شير|شير سكرين|بث|سكرين شير|مشاركه|مشاركه (ال)?شاشه)|stop (sharing|screen share|streaming)",
     "discord_stop_share", {}),
    (r"(شارك|شير) (شاشتي|ال?شاشه)|(افتح|شغل|سو|سوي|ابدا) (ال)?(شير|بث|سكرين شير|شير سكرين|مشاركه (ال)?شاشه)"
     r"|share screen", "discord_share_screen", {"target": "screen"}),
    (r"(اطلع|اخرج|اطلعني|طلعني|خرجني|اقطع) من (ال)?(روم|قناه|مكالمه)|leave (voice|room|call)", "discord_leave_voice", {}),
    (_DO + r"(ال)?(ميوت)|(اكتم|سكت|قفل|اقفل|سكر|طف|طفي|كتم|كاتم) (ال)?(مايك|مايكي|مايكروفون)"
     r"|(سو|سوي|شغل) (ال)?كتم (ال)?مايك|mute( me| mic| microphone)", "discord_voice", {"action": "mute"}),
    (_UNDO + r" (ال)?(ميوت|كتم (ال)?مايك)|(افتح|شغل) (ال)?(مايك|مايكي|مايكروفون)|unmute( me| mic| microphone)",
     "discord_voice", {"action": "unmute"}),
    (_DO + r"(ال)?(ديفن|دفن|ديفند|defend|deafen)|deafen( me)?", "discord_voice", {"action": "deafen"}),
    (_UNDO + r" (ال)?(ديفن|دفن)|undeafen( me)?", "discord_voice", {"action": "undeafen"}),
    (r"(مين|من) (اللي )?(في|ب|موجود في) ?(ال)?روم|who.?s in (voice|room)", "discord_voice_members", {}),
    (r"(طف|طفي|اطفي|سكر|قفل) " + _PC + r"|(shut ?down|turn off)( pc| computer)?", "power_action", {"action": "shutdown"}),
    (r"(اعد|عيد|سو|سوي) (ال)?(تشغيل|ريستارت|رستارت)( (ل)?" + _PC + r")?|رستر( " + _PC + r")?|restart( pc| computer)?",
     "power_action", {"action": "restart"}),
    (r"(نوم|نيم) " + _PC, "power_action", {"action": "sleep"}),
    (r"(الغ|الغي|وقف) (ال)?(اطفاء|ريستارت|اعاده تشغيل)|cancel shutdown", "cancel_shutdown", {}),
]
# How people say them: only for sentences that match nothing exactly (see _sounds_like)
_SAID: list[tuple[str, str, dict]] = [(p, name, args) for phrases, name, args in [
    ("اكتم المايك|سو ميوت|قفل المايك|كتم المايك", "discord_voice", {"action": "mute"}),
    ("شيل كتم المايك|الغ كتم المايك|شيل الميوت|فك الميوت|افتح المايك|شغل المايك|الغاء كتم المايك",
     "discord_voice", {"action": "unmute"}),
    ("سو ديفن|حطني ديفن", "discord_voice", {"action": "deafen"}),
    ("شيل الديفن|فك الديفن", "discord_voice", {"action": "undeafen"}),
    ("اطلع من الروم|طلعني من الروم|اخرج من الروم", "discord_leave_voice", {}),
    ("قفل الشير|وقف الشير|وقف البث|قفل سكرين شير|قفل مشاركة الشاشة|طف سكرين شير|طف الشير سكرين", "discord_stop_share", {}),
    ("شارك شاشتي|افتح سكرين شير|افتح الشير|افتح مشاركة الشاشة|شغل سكرين شير", "discord_share_screen", {"target": "screen"}),
    ("اكتم الصوت", "set_volume", {"muted": True}),
    ("ارفع الصوت|علي الصوت|زود الصوت", "set_volume", {"change": 10}),
    ("وطي الصوت|نزل الصوت|قصر الصوت|خفض الصوت", "set_volume", {"change": -10}),
    ("وقف الاغنية|وقف الفيديو|وقف المقطع", "media_control", {"action": "pause"}),
    ("كمل الاغنية|كمل الفيديو|كمل المقطع", "media_control", {"action": "play"}),
    ("المقطع السابق|الاغنية السابقة", "media_control", {"action": "previous"}),
    ("المقطع التالي|الاغنية التالية", "media_control", {"action": "next"}),
    ("طف الاضاءة|طفي الاضاءة", "rgb_power", {"on": False}),
    ("شغل الاضاءة", "rgb_power", {"on": True}),
    ("طف البي سي|طفي الجهاز|طف الكمبيوتر", "power_action", {"action": "shutdown"}),
    ("نوم الجهاز", "power_action", {"action": "sleep"}),
] for p in phrases.split("|")]
_SOUND_MIN, _SOUND_MARGIN = 86, 7
# negations and questions: never guessed at
_NO_GUESS = {"لا", "ما", "مو", "لاتطف", "لاتقفل", "وش", "ايش", "كم", "ليش", "كيف", "متي", "وين", "مين", "هل", "بدون", "الا",
             "not", "dont", "don't", "what", "how", "why", "is"}
_SOUND = str.maketrans({"ق": "ك", "غ": "ك", "ج": "ك", "ط": "ت", "ض": "د", "ص": "س", "ث": "س", "ش": "س", "ذ": "ز", "ظ": "ز",
                        "ح": "ه", "خ": "ه", "ع": "ا", "ء": "ا", "ئ": "ي"})


def _fold(text: str) -> str:
    t = text.strip().lower().translate(_DIGITS)
    t = re.sub("[أإآ]", "ا", t).replace("ة", "ه").replace("ى", "ي").replace("ؤ", "و")
    t = re.sub(r"[ً-ْـ]", "", t)
    return re.sub(r"[\s.,،!؛;:]+", " ", t).strip()


# folded the same way as the sentence
_FILLER = {_fold(w) for w in _FILLER}
_JOIN = {_fold(w) for w in _JOIN}
_LIGHT = {_fold(w) for w in _LIGHT}
_COLOR = {_fold(k): v for k, v in _ALIASES.items()} | {k: k for k in COLORS} | {"ازرق سماوي": "light blue"}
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
    light = both = False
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
            both = both or (w[0] == "و" and rest in _TARGET and light)   # "الاضاءه والرامات": everything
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
    extra = {"target": target} if target and target != "all" and not both else {}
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


def _volume(text: str, index=None) -> ToolCall | None:
    m = re.fullmatch(r"(\w+) (?:ال)?صوت(?: (شوي|شويه|كثير|مره))?", text)
    if m and m.group(1) in _UP | _DOWN:
        step = 25 if m.group(2) in ("كثير", "مره") else 10
        return ToolCall(None, "set_volume", {"change": step if m.group(1) in _UP else -step})
    m = re.fullmatch(r"(?:اكتم|سكت) (?:ال)?صوت (.+)", text)
    if m and (app := _installed(m.group(1), index)):
        return ToolCall(None, "set_app_volume", {"app": app, "muted": True})
    m = re.fullmatch(r"(?:(\w+) )?(?:ال)?صوت (\D+?)(?: (?:الي|علي) (\d{1,3}) ?(?:%|بالميه|في الميه)?)?", text)
    if m and m.group(1) in _UP | _DOWN and (app := _installed(m.group(2), index)):
        if m.group(3) is None:
            return ToolCall(None, "set_app_volume", {"app": app, "change": 10 if m.group(1) in _UP else -10})
        if int(m.group(3)) <= 100:
            return ToolCall(None, "set_app_volume", {"app": app, "level": int(m.group(3))})
        return None
    m = re.fullmatch(r"(?:(\w+) )?(?:ال)?صوت (?:(?:الي|علي) |ل ?)(\d{1,3}) ?(?:%|بالميه|في الميه)?", text) \
        or re.fullmatch(r"(?:(set) )?(?:the )?volume (?:to )?(\d{1,3}) ?%?", text)
    if m and int(m.group(2)) <= 100 and (m.group(1) in (None, "set") or m.group(1) in _UP | _DOWN | _SET):
        return ToolCall(None, "set_volume", {"level": int(m.group(2))})
    return None


def _theme(text: str, custom: dict) -> ToolCall | None:
    m = re.fullmatch(r"(?:(\w+) )?(?:ال)?(?:ثيم|مود|theme) (?:(?:ال|لل)?(?:اضاءه|بي سي) )?(?:الي )?(.+)", text)
    if not m or (m.group(1) and m.group(1) not in _SET | {"افتح", "حط"}):
        return None
    want = m.group(2)
    names = {_fold(k): k for k in _THEME_ALIASES}
    for key, th in {**THEMES, **custom}.items():
        names[_fold(key)] = key
        names[_fold(th.get("ar", key))] = key
    hit = names.get(want) or names.get(_bare(want))
    return ToolCall(None, "rgb_apply_theme", {"name": hit}) if hit else None


_RUN = r"(?:شغل|شغلي|فعل|فعلي|افتح|حط|حطي|حول|حولي|سو|سوي|جهز|جهزي|ابدا|ادخل|طبق|خلنا|خل|start|run|open|activate|enable|switch to|turn on)"
_MODE_WORD = r"(?:ل|ال|لل)?(?:وضعيه|وضعي|وضع|مود|mode)"


def mode_key(name: str) -> str:
    """'وضع المونتاج' and 'مونتاج' are the same name."""
    return " ".join(_bare(w) for w in re.sub(rf"^{_MODE_WORD} ", "", _fold(name)).split())


def _mode(text: str, modes: list[str], index=None, plain: bool = False) -> ToolCall | None:
    """A mode the user saved: 'شغل وضع المونتاج', a little misheard too. plain: only its name, 'مونتاج'."""
    if not modes:
        return None

    names = {mode_key(m): m for m in modes}
    if plain:
        m = re.fullmatch(rf"(?:({_RUN}) )?(.+)", text)
        hit = names.get(mode_key(m.group(2)))
        if hit and m.group(1) and _installed(m.group(2), index):
            return None                    # "افتح ديسكورد" is the app, whatever the modes are called
        return ToolCall(None, "run_mode", {"name": hit}) if hit else None
    m = re.fullmatch(rf"(?:{_RUN} )?(?:(?:لي|علي|الي|the|my) )*{_MODE_WORD} (.+)", text) \
        or re.fullmatch(rf"(?:{_RUN} )?(?:the |my )?(.+) mode", text)
    if not m:
        return None
    want = mode_key(m.group(1))
    if want in names:
        return ToolCall(None, "run_mode", {"name": names[want]})
    near = sorted(((fuzz.ratio(_sound(want), _sound(k)), v) for k, v in names.items()), reverse=True)
    if near[0][0] >= 80 and (len(near) == 1 or near[0][0] - near[1][0] >= 10):
        return ToolCall(None, "run_mode", {"name": near[0][1]})
    return None


def _move(text: str, index) -> ToolCall | None:
    """'انقل ديسكورد للشاشة الثانية', 'حط هذا البرنامج في الشاشه اليمين'."""
    m = re.fullmatch(_MOVE + r" (.+?) (?:(?:الي|علي|في|ل|to|on) )?(?:لل|ال|ل)?شاشه (?:رقم )?(.+)", text) \
        or re.fullmatch(_MOVE + r" (.+?) (?:to|on) (.+?) (?:screen|monitor)", text)
    if not m:
        m = re.fullmatch(r"(?:انقله|انقلها|حطه|حطها|وده|ودها|خله|خلها)() (?:(?:الي|علي|في|ل) )?(?:لل|ال|ل)?شاشه (?:رقم )?(.+)", text)
        if not m:   # "ابي ديسكورد في الشاشة الثانية": no verb, but then the app must be a real one
            m = re.fullmatch(r"(.+?) (?:في|علي) (?:ال)?شاشه (?:رقم )?(.+)", text)
            if not m or not _installed(m.group(1), index):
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
    name = re.sub(r"^ال(?=[a-z])", "", name)
    hits = index.search(_APPS.get(_bare(name), name), limit=1)
    return hits[0].entry.name if hits and hits[0].score >= 101 else None


def _launch(text: str, index) -> ToolCall | None:
    m = re.fullmatch(r"(?:افتح|شغل|open|launch|start) (?:لي )?(?:(?:ال)?لعبه |the game )?(.+)", text)
    name = _installed(m.group(1), index) if m else None
    return ToolCall(None, "launch_app", {"name": name}) if name else None


def _close(text: str, index) -> ToolCall | None:
    m = re.fullmatch(r"(?:سكر|سكري|قفل|اقفل|قفلوا|اغلق|كفل|طف|طفي|اطفي|close) (.+)", text)
    name = _installed(m.group(1), index) if m else None
    return ToolCall(None, "close_app", {"app": name}) if name else None


def _window(text: str, index) -> ToolCall | None:
    m = re.fullmatch(r"(كبر|صغر|نزل|maximize|minimize) (.+)", text)
    if not m or m.group(1) == "نزل":
        return None
    act = "maximize" if m.group(1) in ("كبر", "maximize") else "minimize"
    if " ".join(_bare(w) for w in m.group(2).split()) in _THIS:
        return ToolCall(None, "window_action", {"action": act})
    app = _installed(m.group(2), index)
    return ToolCall(None, "window_action", {"app": app, "action": act}) if app else None


_PLAY = r"(?:شغل|شغلي|شغله|افتح|افتحلي|حط|رجع|رجعلي|كمل|كملي|اعرض|play|open)"
_ON_YT = r"(?: (?:في|علي|من|ب|on|in) ?(?:ال)?(?:يوتيوب|youtube))"
_MUSIC = r"(?: (?:(?:في|علي|من|ب|on|in) ?)?(?:ال)?(?:(?:يوتيوب|youtube) ?)?(?:ميوزك|ميوزيك|ميوسك|music))"
_CLIP = {"مقطع": "video", "فيديو": "video", "فديو": "video", "حلقه": "video", "بودكاست": "video", "كليب": "video",
         "شي": "video", "يوتيوب": "video", "video": "video", "شورت": "short", "شورتس": "short", "short": "short",
         "بث": "live", "لايف": "live", "ستريم": "live"}
_SONGS = {"اغنيه", "اغنيتي", "صوتيه", "قصيده", "لطميه", "شيله", "نشيده", "موسيقي", "song"}
_SEEN = (r"(?:(?:اللي )?(?:كنت )?(?:انا )?(?:شفته|شفتها|شفت|اشوفه|اشوفها|طالعته|تابعته|اتابعه|فتحته|شغلته|شغلتها|"
         r"سمعته|سمعتها|سمعت|اسمعه|اسمعها)|i (?:watched|heard|played|listened to))")
_UPLOADED = r"(?:نزله|نزلها|نزلته|نزلتها|منزله|منزلها|رفعه|رفعها|رفعته|نشره|نشرته|حق|حقت|من قناه|في قناه|علي قناه)"
# "the last clip of <this>" is not a channel
_NOT_A_CHANNEL = re.compile(r"مبارا|ملخص|اهداف|مسلسل|فيلم|برنامج|لعبه| و(?:افتح|شغل|سكر|قفل|ارفع|وطي|خل|حط|بعد)|شفت|سمعت")


def _last(text: str) -> ToolCall | None:
    """'اخر مقطع شفته' (the user's own history) and 'اخر مقطع لفلان' (a channel's newest upload)."""
    text = re.sub(r"^(" + _PLAY + r") (?:ال)?يوتيوب (?:علي|في) ", r"\1 ", text)
    m = re.fullmatch(_PLAY + r" (?:نفس )?(?:ال)?(?:اخر|احدث|اجدد|last|latest|newest) (\S+) (.+)", text)
    if not m:
        return None
    thing, rest = m.group(1), m.group(2)
    if thing not in _CLIP and thing not in _SONGS:
        return None
    own = re.fullmatch(_SEEN + r"(?: انا)?(?P<m>" + _MUSIC + r")?(?P<y>" + _ON_YT + r")?(?: انا)?", rest)
    if own:
        kind = "song" if own.group("m") or (thing in _SONGS and not own.group("y")) else _CLIP.get(thing, "video")
        return None if kind == "live" else ToolCall(None, "play_last", {"what": kind})
    on_yt = bool(re.search(_ON_YT + "$", rest))
    rest = re.sub(_ON_YT + "$", "", rest)
    rest = re.sub(r" (?:في|علي|ب|من) ?(?:قناته|قناتها|قناتهم|حسابه)$", "", rest)
    rest = re.sub(_ON_YT + "$", "", rest)
    by = re.fullmatch(_UPLOADED + r" (?:ل(?=\S))?(.+)", rest) or re.fullmatch(r"(?:by|from|of) (.+)", rest)
    if by:
        name = by.group(1)
    elif rest.startswith("لل") and len(rest) > 4:
        name = "ال" + rest[2:]
    elif rest.startswith("ل") and len(rest) > 3:
        name = rest[1:]
    elif on_yt and len(rest.split()) <= 3:       # "اخر مقطع فالكونز في اليوتيوب"
        name = rest
    else:
        return None
    name = re.sub(r"^(?:ال)?(?:قناه|يوتيوبر) ", "", name)
    if len(name.split()) > 5 or _NOT_A_CHANNEL.search(" " + name):
        return None
    return ToolCall(None, "play_latest", {"channel": name, "what": _CLIP.get(thing, "video")})


_LIST = r"(?:ال)?(?:قائمه|قايمه|قائمت|قايمت|بلاي ?لي?ست|playlist)"
_SAVED = r"(?:(?:ال)?(?:محفوظه|موجوده|خاصه)(?: (?:عندي|فيني|في حسابي|بحسابي))?|حقتي|عندي|اللي (?:عندي|حفظتها|حافظها|محفوظه عندي|في حسابي))"


def _playlist(text: str) -> ToolCall | None:
    """'شغل قائمة X (لفلان) (عشوائي)', 'قائمتي X', 'كمل اخر قائمة', 'المشاهدة لاحقا', 'ميكس X'."""
    m = re.fullmatch(r"(شغل|شغلي|حط|كمل|كملي|رجع|افتح|play|continue|open) (.+)", text)
    if not m or re.search(r" و(?:افتح|شغل|سكر|قفل|ارفع|وطي|خل|حط|بعد)", text):
        return None
    verb, rest = m.groups()
    args: dict = {}
    if re.search(_MUSIC + "$", rest) and re.search("يوتيوب|youtube", rest):
        args["service"] = "music"
        rest = re.sub(_MUSIC + "$", "", rest)
    rest = re.sub(_ON_YT + "$", "", rest)
    mixed = re.sub(r" (?:بشكل |ب)?(?:عشوائي|عشوائيه|shuffled?|مخربط)$", "", rest)
    if mixed != rest:
        rest, args["shuffle"] = mixed, True
    if re.fullmatch(r"(?:(?:قائمه|قايمه) )?(?:ال)?(?:مشاهده لاحقا|watch later)", rest):
        return ToolCall(None, "play_playlist", {"which": "watch_later", **args})
    if re.fullmatch(r"(?:(?:قائمه|قايمه) )?(?:(?:ال)?(?:مقاطع|فيديوهات|اغاني) )(?:اللي )?(?:اعجبتني|عجبتني|معجب بها|المعجب بها)|liked videos", rest):
        return ToolCall(None, "play_playlist", {"which": "liked", **args})
    if re.fullmatch(r"(?:اخر )?(?:ال)?(?:ميكس|mix)(?: (?:حقي|اللي كنت (?:اسمعه|اشوفه)))?", rest):
        return ToolCall(None, "play_playlist", {"which": "mix", **args})
    mix = re.fullmatch(r"(?:ميكس|mix) (?:ل(?=\S{3}))?(.+)", rest)
    if mix and len(mix.group(1).split()) <= 6:
        return ToolCall(None, "play_playlist", {"which": "mix", "name": mix.group(1), **args})
    own = r"(?: (?:اللي )?(?:كنت )?(?:شغلتها|شفتها|سمعتها|اشوفها|اسمعها|وقفت عندها))?"
    if re.fullmatch(r"(?:نفس )?اخر " + _LIST + r"(?: (?:ال)?تشغيل)?" + own, rest) or (
            verb in ("كمل", "كملي", "continue") and re.fullmatch(_LIST + r"(?: (?:ال)?تشغيل)?" + own, rest)):
        return ToolCall(None, "play_playlist", {"which": "last", **args})
    m = re.fullmatch(_LIST + r"(?P<my>ي)?(?P<kind> (?:ال)?تشغيل)?(?P<my2> " + _SAVED + r")? (?P<name>.+)", rest)
    if not m or len(m.group("name").split()) > 7:
        return None
    # 'افتح قائمه ابدا' is Windows' own menu
    if verb in ("افتح", "open") and not (m.group("kind") or m.group("my") or re.match("(?:ال)?بلاي|playlist", rest)):
        return None
    name = m.group("name")
    end = re.fullmatch(r"(.+?) (?:" + _SAVED + r"|من (?:ال)?(?:محفوظات|قوايمي|قوائمي|حسابي|عندي))", name)
    name = end.group(1) if end else name
    name = re.sub(r"^(?:(?:اللي )?(?:اسمها|حقت)|باسم) ", "", name)
    if verb.startswith("كمل") or verb == "continue":
        args["resume"] = True
    if m.group("my") or m.group("my2") or end:
        return ToolCall(None, "play_playlist", {"which": "mine", "name": name, **args})
    by = re.fullmatch(r"(?:(?P<n>.+) )?(?:من|في|حق|حقت) قناه (?P<c>.+)", name)
    if by:
        return ToolCall(None, "play_playlist", {"which": "named", **({"name": by.group("n")} if by.group("n") else {}),
                                                "channel": by.group("c"), **args})
    if re.search(r"رقم|المقطع|شفت|سمعت|اعجب", name):
        return None
    return ToolCall(None, "play_playlist", {"which": "named", "name": name, **args})


_SITES = {"يوتيوب": "youtube.com", "youtube": "youtube.com", "يوتيوب ميوزك": "music.youtube.com",
          "يوتيوب ميوزيك": "music.youtube.com", "youtube music": "music.youtube.com", "قوقل": "google.com",
          "جوجل": "google.com", "google": "google.com", "جيميل": "mail.google.com", "ايميل": "mail.google.com",
          "gmail": "mail.google.com", "تويتر": "x.com", "twitter": "x.com", "اكس": "x.com", "تيك توك": "tiktok.com",
          "تيكتوك": "tiktok.com", "tiktok": "tiktok.com", "انستقرام": "instagram.com", "انستا": "instagram.com",
          "instagram": "instagram.com", "تويتش": "twitch.tv", "twitch": "twitch.tv", "كيك": "kick.com", "kick": "kick.com",
          "نتفلكس": "netflix.com", "netflix": "netflix.com", "شاهد": "shahid.mbc.net", "واتساب ويب": "web.whatsapp.com",
          "شات جي بي تي": "chatgpt.com", "chatgpt": "chatgpt.com", "ريديت": "reddit.com", "reddit": "reddit.com",
          "خرايط قوقل": "maps.google.com", "قوقل ماب": "maps.google.com", "امازون": "amazon.sa", "نون": "noon.com"}


def _site(text: str) -> ToolCall | None:
    """A well-known site (an installed app of that name came first)."""
    m = re.fullmatch(r"(?:افتح|شغل|ادخل|open|go to) (?:(?:ل|علي|موقع) ?)?(.+)", text)
    if not m:
        return None
    url = _SITES.get(m.group(1)) or _SITES.get(_bare(m.group(1)))
    return ToolCall(None, "open_website", {"url": url}) if url else None


def _search(text: str) -> ToolCall | None:
    """Only when the place is named: 'ابحث في قوقل عن X', 'دور X في اليوتيوب'."""
    where = r"(?:ال)?(?P<e>قوقل|جوجل|google|يوتيوب|youtube)"
    m = re.fullmatch(r"(?:ابحث|ابحثلي|دور|دورلي|search) (?:في|علي|ب|on) ?" + where + r" (?:عن|علي|for) (?P<q>.+)", text) \
        or re.fullmatch(r"(?:ابحث|ابحثلي|دور|دورلي|search) (?:(?:عن|علي|for) )?(?P<q>.+) (?:في|علي|ب|on) ?" + where, text)
    if not m:
        return None
    return ToolCall(None, "web_search", {"query": m.group("q"),
                                         "engine": "youtube" if m.group("e") in ("يوتيوب", "youtube") else "google"})


def _youtube(text: str) -> ToolCall | None:
    m = re.fullmatch(_PLAY + r" (.+?)" + _MUSIC, text)
    if m and "يوتيوب" in text + ("يوتيوب" if "youtube" in text else "") and not re.match(r"(?:ال)?(?:اخر|احدث|يوتيوب)", m.group(1)):
        return ToolCall(None, "play_youtube", {"query": m.group(1), "service": "music"})
    m = re.fullmatch(r"(?:شغل|شغلي|حط|افتح|play) (.+?) (?:في|علي|من|ب|on) ?(?:ال)?(?:يوتيوب|youtube)", text)
    if not m or re.match(r"(?:ال)?(?:اخر|احدث|اجدد)\b", m.group(1)) or "قناه" in m.group(1) or "قناته" in m.group(1) or m.group(1) in {"اغنيه", "مقطع", "فيديو", "شي", "اي شي", "الصوت"}:
        return None
    return ToolCall(None, "play_youtube", {"query": m.group(1)})


_DC = r"(?:(?:في|من|علي|حق|ب|on|in) )?(?:ال)?(?:ديسكورد?|دسكورد?|discord)"
_SHARE = (r"(?:(?:ال)?مشارك[هت] (?:ال)?(?:شاشه|شاشتي|سكرين)|(?:ال)?(?:شير|شيار|شر|share) ?(?:ال)?(?:سكرين|سكرن|screen)"
          r"|(?:ال)?(?:سكرين|screen) ?(?:شير|share))")
_SHARE_ON = {"افتح", "افتحي", "شغل", "شغلي", "سو", "سوي", "ابدا", "شارك", "حط", "فعل", "start", "open"}
_SHARE_OFF = {"طف", "طفي", "طفل", "اطفي", "طب", "تفي", "بفي", "بند", "بندي", "سكر", "قفل", "كفل", "اقفل", "اغلق", "وقف",
              "وقفي", "الغ", "الغي", "انهي", "شيل", "stop", "close", "end"}
_ORDINAL = {"رئيسيه": "", "اساسيه": "", "main": "", "اولي": "1", "واحد": "1", "وحده": "1", "ثانيه": "2", "اثنين": "2",
            "ثالثه": "3", "ثلاثه": "3", "رابعه": "4", "اربعه": "4", "1": "1", "2": "2", "3": "3", "4": "4"}
_TENS = {"عشره": 10, "عشرين": 20, "ثلاثين": 30, "اربعين": 40, "خمسين": 50, "ستين": 60, "سبعين": 70, "ثمانين": 80,
         "تسعين": 90, "ميه": 100, "مايه": 100, "ميتين": 200}


_ROOM = r"(?: (?:اللي )?(?:في|ب|من) ?(?:ال)?(?:روم|قناه|مكالمه)| (?:in|from) (?:the )?(?:room|voice))"
# not one person: several, the user, or something else that can be muted or made louder
_NOT_ONE = {"كل", "كلهم", "جميع", "ناس", "انا", "نفسي", "من", "في", "سيرفر", "روم", "واحد", "احد", "all", "everyone", "me",
            "from", "server", "مايك", "مايكي", "مايكروفون", "سماعه", "صوت", "لعبه", "العاب", "اغنيه", "اغاني", "مقطع",
            "فيديو", "موسيقي", "متصفح", "يوتيوب", "جهاز", "كمبيوتر", "كومبيوتر", "بي", "نظام", "ويندوز", "برنامج", "تطبيق",
            "ديسكورد", "دسكورد", "تلفزيون", "تنبيهات", "اشعارات", "هذا", "اضاءه", "شاشه", "ميوت", "كتم", "الي",
            "شوي", "شويه", "قليل", "كثير", "مره", "اخر"}
_LEVEL = "|".join(sorted(_TENS, key=len, reverse=True))


def _one(name: str, index) -> bool:
    words = name.split()
    return (1 <= len(words) <= 2 and not any(_bare(w) in _NOT_ONE or w in _TENS or re.search(r"\d", w) for w in words) and _bare(name) not in _APPS
            and not (len(words) == 2 and words[1].startswith("و")) and not _installed(name, index))


def _person(said: str, index) -> ToolCall | None:
    """Something done to ONE other person in the room: out of it, muted, louder or quieter. When nobody there
    has such a name nothing happens, and the AI looks at the sentence again."""
    m = re.fullmatch(rf"(?:اطرد|اطردي|kick) (.+?){_ROOM}?", said) \
        or re.fullmatch(rf"(?:طرد|اترد|اطري|اتري|طلع|طلعي|خرج|افصل) (.+?){_ROOM}", said)
    if m:
        return ToolCall(None, "discord_disconnect_member", {"member": m.group(1)}) if _one(m.group(1), index) else None
    said = re.sub(rf"{_ROOM}(?= |$)", "", said)
    everyone = r"(?P<all> (?:علي|عند|عن)? ?(?:ال|لل)كل| من (?:ال)?سيرفر| for everyone)?"
    for on, rx in ((False, r"(?:فك|فكي|شيل|شيلي|الغ|الغي|الغاء) (?:ال)?(?:ميوت|كتم) (?:(?:عن|من|علي|حق) )?(?:صوت )?(?P<who>.+?)"),
                   (False, r"unmute (?P<who>.+?)"),
                   (True, r"(?:(?:سو|سوي|حط|حطي|عط|اعط|عطي) )?(?:ال)?ميوت (?:(?:علي|عن) )?(?P<who>.+?)"),
                   (True, r"(?:اكتم|اكتمي|سكت|سكتي) (?:(?:ال)?صوت )?(?P<who>.+?)"),
                   (True, r"(?:حط|عط|اعط|عطي) (?P<who>.+?) ميوت"), (True, r"mute (?P<who>.+?)")):
        if m := re.fullmatch(rx + everyone, said):
            who = m.group("who")
            if re.match(r"(?:سو|سوي|عط|اعط|حط)?.*ميوت ل", said) and who.startswith("ل") and len(who) > 3:
                who = re.sub(r"^(?:لل|ل)", "", who)            # "ميوت لفلان"
            if not _one(who, index):
                return None
            return ToolCall(None, "discord_member_mute", {"member": who, "muted": on} | ({"everyone": True} if m.group("all") else {}))
    m = re.fullmatch(rf"(?:(\w+) )?(?:ال)?صوت (.+?)(?: (?:(?:الي|علي) )?(?:ل|ال)?(\d{{1,3}}|{_LEVEL}) ?(?:%|بالميه|في الميه)?)?"
                     r"(?: (شوي|شويه|قليل|كثير|مره|للاخر|(?:علي|الي) الاخر))?", said)
    if not m or m.group(1) not in _UP | _DOWN | _SET | {None} or not _one(m.group(2), index):
        return None
    who, much, up = m.group(2), m.group(4) or "", m.group(1) in _UP
    if m.group(3):
        level = int(m.group(3)) if m.group(3).isdigit() else _TENS[m.group(3)]
        return ToolCall(None, "discord_member_volume", {"member": who, "level": level}) if level <= 200 and not much else None
    if m.group(1) not in _UP | _DOWN:
        return None
    if much.endswith("اخر"):
        return ToolCall(None, "discord_member_volume", {"member": who, "level": 200 if up else 0})
    step = 10 if much in ("شوي", "شويه", "قليل") else 50 if much else 20
    return ToolCall(None, "discord_member_volume", {"member": who, "change": step if up else -step})


def _discord(text: str, index=None) -> ToolCall | None:
    """Screen sharing in the many ways it is said and heard, and the volume of one person in the room."""
    inside = re.sub(rf"(?:^| ){_DC}(?= |$)", " ", text)
    said = " ".join(inside.split())
    m = re.fullmatch(rf"(?:(\S+) )?(?:في )?{_SHARE}(?: (?:علي )?(?:لل|ل|ال)?(?:(?:شاشه|screen) )?(?:رقم )?(?:ال)?(\S+))?", said)
    if m:
        verb, screen = m.group(1), m.group(2)
        if verb in _SHARE_OFF and not screen:
            return ToolCall(None, "discord_stop_share", {})
        if (verb is None or verb in _SHARE_ON) and (screen is None or screen in _ORDINAL):
            return ToolCall(None, "discord_share_screen", {"target": f"screen {_ORDINAL.get(screen, '')}".strip()})
        return None
    return _person(said, index)


def _discord_with_name(text: str, raw: str, index) -> ToolCall | None:
    """Joining a room by name, or sharing one app."""
    text = re.sub(rf" {_DC}(?= |$)", "", text)
    m = re.fullmatch(r"(?:ادخل|دخلني|ادخلني|خش|خشر|انتقل|انقلني|ودني|وديني|join) (?:(?:الي|علي|في) )?(?:ال|لل|ل)?(?:روم|رمو|قناه|room)"
                     r"(?: (?:ال)?صوت(?:ي|يه)?)? (.+)", text)
    if m:
        words = m.group(1).split()
        if len(words) > 2 or any(w.startswith("و") and len(w) > 3 for w in words):
            return None                       # maybe a second request
        heard = {_fold(w): w for w in re.sub(r"[.,،!؛;:]+", " ", raw).split()}
        said = [heard.get(w, w) for w in words]                        # the name exactly as said
        return ToolCall(None, "discord_join_voice", {"channel": " ".join(said)})
    m = re.fullmatch(r"(?:شارك|شير|share) (.+)", text)
    app = _installed(m.group(1), index) if m else None
    return ToolCall(None, "discord_share_screen", {"target": app}) if app else None


def _sound(text: str) -> str:
    return re.sub(r"(.)\1+", r"\1", " ".join(_bare(w) for w in text.split()).translate(_SOUND))


_SAID_SOUND = [(_sound(_fold(p)), name, args) for p, name, args in _SAID]


def _sounds_like(text: str) -> ToolCall | None:
    """A misheard plain command: nearly the same sound as one command, and clearly not another."""
    words = text.split()
    if len(text) < 7 or not 2 <= len(words) <= 4 or _NO_GUESS & set(words):
        return None
    s = _sound(text)
    best: dict[str, tuple] = {}
    for phrase, name, args in _SAID_SOUND:
        score, key = fuzz.ratio(s, phrase), f"{name}{args}"
        if score > best.get(key, (0,))[0]:
            best[key] = (score, name, args)
    top = sorted(best.values(), key=lambda x: -x[0])[:2]
    if top[0][0] < _SOUND_MIN or top[0][0] - top[1][0] < _SOUND_MARGIN:
        return None
    return ToolCall(None, top[0][1], dict(top[0][2]))


def understand(text: str, index=None, custom_themes: dict | None = None, modes: list[str] | None = None) -> ToolCall | None:
    """One certain tool call for a simple command, or None (ask the AI)."""
    if "?" in text or "؟" in text:
        return None
    t = _fold(text)
    if not t or len(t) > 80:
        return None
    t = re.sub(r"\bال (?=[a-z])", "", t)               # "الـ Discord"
    t = re.sub(r"\b(ال)?بيسي\b", r"\1بي سي", t)
    t = re.sub(r"^طف في ", "طفي ", t)                  # how "طفي" is often heard
    t = re.sub(r" (عني|عنا)\b", "", t)
    t = re.sub(r"(ال)?ار جي بي|آر جي بي", "اضاءه", t)
    t = re.sub(r"(ال)?(اضاءه|الوان|لون|انوار) (حقت |حق )?(ال)?(بي سي|جهاز|كمبيوتر)", "اضاءه", t)
    if call := _mode(t, modes or []):
        return call
    words = [w for w in t.split() if w not in _FILLER]
    t = " ".join(words)
    if not words:
        return None
    # "... في الديسكورد": the rest must then be a Discord command
    short = re.sub(r" (?:(?:في|من|علي|حق|on|in) )?(?:ال)?(?:ديسكورد|دسكورد|discord)$", "", t)
    for sentence in dict.fromkeys((t, short)):
        for rx, name, args in _WHOLE_RE:
            if rx.fullmatch(sentence) and (sentence == t or name.startswith("discord")):
                return ToolCall(None, name, dict(args))
    if call := _mode(t, modes or [], index) or _mode(t, modes or [], index, plain=True):
        return call
    call = (_volume(t, index) or _theme(t, custom_themes or {}) or _lighting(words) or _move(t, index)
            or _discord(t, index) or _discord_with_name(t, text, index) or _last(t) or _playlist(t) or _youtube(t) or _search(t) or _window(t, index) or _close(t, index)
            or _launch(t, index) or _site(t))
    if call:
        return call
    guess = _sounds_like(short)
    return guess if guess and (short == t or guess.name.startswith("discord")) else None
