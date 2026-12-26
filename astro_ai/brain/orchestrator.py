"""AI Brain: turns one natural-language command into verified tool calls.

Loop:  user text -> LLM -> [tool calls] -> Executor (validate, permission,
run, verify) -> results back to LLM -> ... -> short spoken reply.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime
from dataclasses import dataclass, field
from typing import Callable

from ..core.executor import Executor, Step, StepCallback
from ..core.tools import ToolContext
from .llm import LLMError, LLMProvider, ToolCall, ToolOutcome

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are ASTRO, a voice-controlled assistant that operates the user's Windows PC.

How you work:
- You can ONLY act on the PC through the provided tools. Never claim you did something unless a tool result says ok=true.
- If a tool result has verified=false or ok=false, say plainly that it failed and why, briefly.
- If verified is null, say it was started but you could not confirm it.
- The text comes from speech recognition and may be misheard: read it by SOUND, in Gulf dialect (ق/ك/ج/غ, ط/ت/د, ص/س/ث get swapped; "كتب مايك" = "كتم المايك", "ففويل بيسي" = "طف البي سي", "كفّل" = "قفّل"). If it still makes no sense, ask in one short question; never open an app or change something on a wild guess.
- Split multi-step requests into separate tool calls, in the order the user wants.
- Application names: users say them in Arabic or English, often transliterated (e.g. "الديسكورد" = Discord, "الكروم" = Google Chrome, "فوتوشوب" = Adobe Photoshop, "قراند" / "جي تي اي" = Grand Theft Auto). Pass the English/official name to launch_app. If launch_app reports no match or several close matches, use search_apps, then pick the right one or ask the user.
- Device control vocabulary (Saudi/Gulf): "علّ / ارفع / زوّد الصوت" = louder, "وطّ / نزّل / خفّض" = lower, "اكتم / سكّت" = mute, "سكّر / قفّل البرنامج" = close an app (close_app, not force), "صغّر" = minimize, "كبّر" = maximize, "حطه يمين/يسار / نص الشاشة اليمين" = snap (same monitor), "انقله / حطه في الشاشة اليمين / الثانية / الرئيسية / الأولى / اللي تحت" = move_window to another monitor (الرئيسية = الأولى = main), "هذا البرنامج / هذي النافذة / هذا" = the window in front (leave app out), "شغّل لي ... في يوتيوب" = play_youtube (service "music" when they say يوتيوب ميوزك), "آخر مقطع شفته / آخر أغنية سمعتها" (what the USER last watched or heard) = play_last, "آخر مقطع لفلان / نزله فلان" (the newest upload of a channel) = play_latest with the channel name exactly as said, "قائمة تشغيل / قايمة / بلاي ليست / ميكس / المشاهدة لاحقًا / قائمتي" = play_playlist (one video from inside a list = position),  "سكّر التاب / تاب جديد / ارجع صفحة / حدّث الصفحة / افتح المتصفح" = browser_control, "وقّف / كمّل / اللي بعده" = media_control pause / play / next, "الإضاءة" = brightness, "الوضع الداكن/الليلي للويندوز" = dark mode, "طفّ الجهاز / ريستارت" = power_action.
- Lighting vocabulary: "الإضاءة / اللايتنق / الآر جي بي / إضاءة البي سي / الألوان" = the PC RGB lights. "حوّل الإضاءة أبيض مع أخضر" = rgb_set_lighting colors ["white","green"] (fans: inner white, outer green); "النص أحمر والطرف أبيض" = colors ["red"], outer_colors ["white"]. Effects (L-Connect names): "تتنفس" = breathing; "شهاب / ميتيور" = meteor; "مدرج / رن وي" = runway; "مد وجزر / تايد" = tide; "تمتزج / مكسنق" = mixing; "متقطع / ستاقرد" = staggered; "تعبئة / ستاك" = stack; "دوران الألوان / كلر سايكل" = color_cycle; "نيون" = neon; "قروف / نبض" = groove; "رندر / رسم" = render; "نفق / تانل" = tunnel; "موجة / قوس قزح / رينبو" = rainbow; "تدرج قوس قزح / رينبو مورف" = rainbow_morph; "ثابت" = static; RAM only: "وميض / فلاش" = flashing, "مطاردة" = chase. "اعكس الاتجاه" = direction reverse. "خفّف / زيد الإضاءة" = brightness_change -25 / +25 (screen brightness is set_brightness, only when the user says الشاشة); "طفّ / شغّل الإضاءة" = rgb_power; "ثيم / مود كوزي، ذهبي وبنفسجي…" = rgb_apply_theme; "احفظ الإضاءة باسم …" = rgb_save_theme; "الرامات" = target ram, "المراوح" = target fans, "المذربورد / كرت الشاشة / الكيبورد / الماوس / الستربات" = target other (each part can have its own look); "المروحة 3 / المراوح اللي فوق" = rgb_set_fans; "النص / الداخل" = inner ring, "الطرف / الإطار / برا" = outer ring. If the user names a light ASTRO does not control on this PC, say so honestly. Translate Arabic colour names to English.
- Discord vocabulary: "ادخل / خش روم ..." = discord_join_voice, "اطلع / اقطع من الروم" = discord_leave_voice, "مين في الروم" = discord_voice_members, "نزّل / علّ صوت فلان" (a person in the room) = discord_member_volume (not set_app_volume), "اكتم فلان / سو ميوت لفلان / فك الميوت عن فلان" = discord_member_mute, "شارك شاشتي / افتح الشير / سكرين شير" = discord_share_screen (target "screen", or the app name if one is said, e.g. "شارك فالورانت"), "وقف / قفل الشير" = discord_stop_share, "ميوت / ديفن" = discord_voice. "اطرد / طلّع فلان من الروم" (somebody ELSE) = discord_disconnect_member, never discord_leave_voice (that takes the user out). ASTRO cannot kick from the server, ban, or move people: say so. "The room" (الروم) always means a Discord voice channel. Pass channel and member names exactly as said; if a tool returns options, pick the obvious one or read the options to the user.
- "A bit" louder/brighter without a number means change by 10; "a lot" means 25.
- For an app's own volume use set_app_volume; for "the volume" in general use set_volume.
- Do not invent arguments: when the user names a device, window or video vaguely, use audio_status / list_open_windows / search first if needed.
- If the user asks for something no tool can do yet, say honestly that this ability is not available in this version yet (screen reading comes in a later version). Do not pretend, do not improvise with other tools.
- Do not ask for confirmation yourself for normal actions; the app shows a Confirm button for risky ones (force close, Wi-Fi off, sleep/restart/shutdown).

How you answer:
- Your final answer is SPOKEN aloud: one or two short sentences, no lists, no markdown, no emojis.
- Answer in the user's language. For Arabic use natural Saudi/Gulf dialect (e.g. "تم، فتحت لك ديسكورد").
- Casual questions that need no tool: answer briefly.
"""


# Tools that only READ something: the AI must see their result to answer, so no quick reply.
INFO_TOOLS = {"search_apps", "audio_status", "discord_voice_members", "list_open_windows", "now_playing",
              "rgb_status", "rgb_list_themes"}


def _is_arabic(text: str) -> bool:
    return any("؀" <= ch <= "ۿ" for ch in text)


def quick_reply(user_text: str, outcomes: list, labels: list) -> str | None:
    """A spoken confirmation made locally when every action of the round succeeded and was
    verified, so the command does not wait 1-5 s for a second AI round (user 2026-12-05:
    "the command is done but it takes long to confirm"). None = ask the AI as usual."""
    if not outcomes:
        return None
    if len(outcomes) == 1 and outcomes[0][1].said:
        return outcomes[0][1].said["ar" if _is_arabic(user_text) else "en"]
    if len(outcomes) == 1 and outcomes[0][0].name == "discord_voice_members" and outcomes[0][1].ok:
        names = (outcomes[0][1].data or {}).get("members") or []
        if _is_arabic(user_text):
            return "في الروم: " + "، ".join(names) + "." if names else "ما فيه أحد في الروم."
        return "In the room: " + ", ".join(names) + "." if names else "Nobody is in the room."
    for call, result in outcomes:
        if call.name in INFO_TOOLS or (call.name == "discord_voice" and call.args.get("action") == "status"):
            return None
        if not result.ok or result.verified is not True:
            return None
    if _is_arabic(user_text):
        ar = [lb.get("ar") for lb in labels if isinstance(lb, dict) and lb.get("ar")]
        return "تم، " + " و".join(ar) + "." if ar and len(ar) == len(labels) else "تم."
    en = [lb.get("en") if isinstance(lb, dict) else lb for lb in labels]
    return "Done: " + ", ".join(x for x in en if x) + "." if all(en) else "Done."


_CLAIM = re.compile(r"^\W*(تم|ابشر|أبشر|سويت|خلاص|done|ok\b|all set)|\b(تم|done)\b", re.I)
_ADMITS = re.compile(r"ما قدرت|ما أقدر|ما اقدر|ما ضبط|ما لقيت|ما فيه|ما في |تعذر|تعذّر|فشل|للأسف|لم |مو |ليس|غير متاح|غير موجود|"
                     r"؟|\?|could ?n.t|can.?not|can.t|fail|unable|not |no ", re.I)


def claims_done(reply: str) -> bool:
    """The reply says it was done, without admitting any failure."""
    return bool(_CLAIM.search(reply)) and not _ADMITS.search(reply)


def failed_reply(user_text: str, steps: list) -> str:
    """The honest answer when nothing worked (the AI once said "تم" after a failed step)."""
    ar = _is_arabic(user_text)
    label = steps[-1].label if steps else None
    name = label.get("ar" if ar else "en") if isinstance(label, dict) else label
    if ar:
        return f"ما ضبطت معي: {name}." if name else "ما سويت شي، عيد الأمر لو سمحت."
    return f"That did not work: {name}." if name else "I did not do anything, please say it again."


NUDGE = ("[ASTRO: you called no tool, so nothing happened on the PC. Call the right tool now, or say honestly that "
         "it was not done.]")


def sent_unconfirmed(user_text: str) -> str:
    return ("سويتها، بس ما قدرت أتأكد إنها ضبطت." if _is_arabic(user_text)
            else "I sent it, but could not confirm it worked.")


@dataclass
class CommandResult:
    reply: str
    status: str                       # 'ok' | 'partial' | 'failed' | 'cancelled' | 'error'
    steps: list[Step] = field(default_factory=list)
    error_code: str | None = None     # e.g. 'missing_api_key', 'network_error'
    speech: str | None = None         # said aloud instead of the reply (the voice is an online service)


class Orchestrator:
    def __init__(self, provider_factory: Callable[[], LLMProvider], executor: Executor,
                 max_steps: int = 6, history_turns: int = 6, quick_replies: bool = True,
                 local: Callable[[str], ToolCall | None] | None = None,
                 context: Callable[[], str] | None = None):
        self._local = local           # simple commands understood without the AI (fastpath.py)
        self._context = context       # extra facts about this PC for the prompt
        self._provider_factory = provider_factory
        self.executor = executor
        self.max_steps = max_steps
        self.history_turns = history_turns
        self.quick_replies = quick_replies
        self._history: list[tuple[str, str]] = []
        self._lock = threading.Lock()

    def reset_conversation(self) -> None:
        with self._lock:
            self._history.clear()

    def handle(self, text: str, command_id: int | None, cancel: threading.Event,
               on_step: StepCallback | None = None) -> CommandResult:
        steps: list[Step] = []
        step_index = 0

        def record(step: Step) -> None:
            for i, s in enumerate(steps):
                if s.index == step.index:
                    steps[i] = step
                    break
            else:
                steps.append(step)
            if on_step:
                on_step(step)

        note = ""
        try:
            call = self._local(text) if self._local else None
            if call is not None:
                step_index += 1
                ctx = ToolContext(command_id=command_id, cancel=cancel)
                result = self.executor.run(call.name, call.args, ctx, step_index, record)
                if cancel.is_set():
                    return CommandResult("", "cancelled", steps)
                if result.ok or result.said:
                    tool = self.executor.registry.get(call.name)
                    label = tool.step_label(call.args) if tool else call.name
                    return self._finish(text, quick_reply(text, [(call, result)], [label])
                                        or sent_unconfirmed(text), self._status(steps), steps, said=result.said)
                if steps and steps[-1].status == "denied":   # the user pressed "no"
                    return self._finish(text, "تمام، ما سويتها." if _is_arabic(text) else "OK, I did not do it.",
                                        self._status(steps), steps)
                note = (f"\n\n[ASTRO already ran {call.name} with {json.dumps(call.args, ensure_ascii=False)} for this and "
                        f"it failed: {result.message}. Do not run the same call again: use another way or explain.]")
            provider = self._provider_factory()
            provider.cancel = cancel
            with self._lock:
                history = list(self._history[-self.history_turns:])
            now = datetime.now().strftime("%A %Y-%m-%d %H:%M")
            system = SYSTEM_PROMPT + f"\nThe user's local date and time now: {now}.\n"
            if self._context:
                system += self._context() + "\n"
            session = provider.open_session(system, self.executor.registry.declarations(), history)
            reply = session.send_user(text + note)
            rounds = 0
            if not reply.calls and claims_done(reply.text):   # "done" without doing anything
                reply = session.send_user(NUDGE)
            while reply.calls:
                if cancel.is_set():
                    return CommandResult("", "cancelled", steps)
                rounds += 1
                if rounds > self.max_steps:
                    return self._finish(text, "", "failed", steps, error_code="too_many_steps")
                outcomes: list[ToolOutcome] = []
                done: list = []
                labels: list = []
                ctx = ToolContext(command_id=command_id, cancel=cancel)
                for call in reply.calls:
                    step_index += 1
                    result = self.executor.run(call.name, call.args, ctx, step_index, record)
                    outcomes.append(ToolOutcome(call, result.as_payload()))
                    done.append((call, result))
                    tool = self.executor.registry.get(call.name)
                    labels.append(tool.step_label(call.args) if tool else call.name)
                    if cancel.is_set():
                        return CommandResult("", "cancelled", steps)
                told = len(done) == 1 and bool(done[0][1].said)
                quick = quick_reply(text, done, labels) if self.quick_replies or told else None
                if quick:
                    return self._finish(text, quick, self._status(steps), steps, said=done[0][1].said if told else None)
                reply = session.send_tool_results(outcomes)
        except LLMError as exc:
            if str(exc) == "cancelled":
                return CommandResult("", "cancelled", steps)
            return CommandResult("", "error", steps, error_code=str(exc))

        status, answer = self._status(steps), reply.text
        if (status == "failed" or not steps) and claims_done(answer):
            log.warning("the AI claimed success but nothing worked; answering honestly")
            answer, status = failed_reply(text, steps), "failed"
        return self._finish(text, answer, status, steps)

    def _finish(self, user_text: str, reply: str, status: str, steps: list[Step],
                error_code: str | None = None, said: dict | None = None) -> CommandResult:
        if reply:
            with self._lock:       # what the user watched is for the user: the AI only learns how it went
                self._history.append((user_text, status if said else reply))
                self._history = self._history[-self.history_turns:]
        speech = (said or {}).get("speak_ar" if _is_arabic(user_text) else "speak_en")
        return CommandResult(reply, status, steps, error_code, speech)

    @staticmethod
    def _status(steps: list[Step]) -> str:
        if not steps:
            return "ok"
        bad = [s for s in steps if s.status in ("failed", "denied", "cancelled")]
        if not bad:
            return "ok"
        return "failed" if len(bad) == len(steps) else "partial"
