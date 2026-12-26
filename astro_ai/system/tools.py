"""Phase 2 tools: audio, windows, browser/YouTube/media and Windows settings.

Each handler does the action and then reads the real state back, so the AI only
claims what actually happened.
"""
from __future__ import annotations

import os
import random
import time
from typing import Any

import psutil

from ..apps.index import AppIndex
from ..apps.launcher import entry_owns_path
from ..core.tools import Permission, Tool, ToolContext, ToolRegistry, ToolResult
from . import audio, browser, history, mylists, settings, web, youtube
from . import windows as winmod

LEVEL = {"type": "integer", "minimum": 0, "maximum": 100, "description": "Absolute level 0-100"}
CHANGE = {"type": "integer", "minimum": -100, "maximum": 100,
          "description": "Relative change, e.g. 10 = louder/brighter by 10, -20 = lower by 20"}
APP = {"type": "string", "description": "App name as the user said it in English, e.g. 'Discord', 'Chrome'"}


def _amount(a: dict) -> str:
    if "level" in a:
        return f"{a['level']}%"
    if "change" in a:
        return ("+" if a["change"] > 0 else "−") + str(abs(a["change"]))
    return ""


_ACTIONS_AR = {"minimize": "تصغير", "maximize": "تكبير", "restore": "استعادة", "focus": "إظهار",
               "snap_left": "يسار الشاشة", "snap_right": "يمين الشاشة"}
_SCREENS_AR = {"main": "للشاشة الرئيسية", "right": "للشاشة اليمين", "left": "للشاشة اليسار",
               "above": "للشاشة اللي فوق", "below": "للشاشة اللي تحت", "1": "للشاشة الأولى", "2": "للشاشة الثانية",
               "3": "للشاشة الثالثة", "4": "للشاشة الرابعة"}
_MEDIA_AR = {"play": "تشغيل", "pause": "إيقاف مؤقت", "play_pause": "تشغيل/إيقاف", "next": "التالي",
             "previous": "السابق", "stop": "إيقاف"}
_DISCORD_AR = {"mute": "كتم المايك", "unmute": "إلغاء كتم المايك", "deafen": "كتم السماعة",
               "undeafen": "إلغاء كتم السماعة", "status": "حالة الصوت"}
_POWER_AR = {"balanced": "متوازن", "high_performance": "أداء عالي", "power_saver": "توفير الطاقة",
             "ultimate_performance": "أقصى أداء"}
_PAGES_AR = {"display": "الشاشة", "night_light": "الإضاءة الليلية", "sound": "الصوت", "bluetooth": "البلوتوث",
             "wifi": "الواي فاي", "network": "الشبكة", "power": "الطاقة", "personalization": "التخصيص",
             "colors": "الألوان", "apps": "التطبيقات", "windows_update": "تحديثات ويندوز",
             "storage": "التخزين", "mouse": "الماوس", "notifications": "الإشعارات", "gaming": "وضع الألعاب"}

# Arabic step labels shown in the Arabic UI (English ones live next to each tool).
AR_LABELS = {
    "set_volume": lambda a: ("كتم الصوت" if a.get("muted") else "إلغاء كتم الصوت") if "muted" in a
    and not ("level" in a or "change" in a) else f"الصوت {_amount(a)}",
    "set_app_volume": lambda a: f"صوت {a.get('app', '')} " + (
        ("كتم" if a.get("muted") else "إلغاء الكتم") if "muted" in a else _amount(a)),
    "audio_status": lambda a: "قراءة حالة الصوت",
    "set_output_device": lambda a: f"إخراج الصوت: {a.get('name', '')}",
    "set_mic_mute": lambda a: "كتم المايك" if a.get("muted") else "تشغيل المايك",
    "discord_voice": lambda a: f"ديسكورد: {_DISCORD_AR.get(a.get('action'), '')}",
    "discord_join_voice": lambda a: f"دخول روم {a.get('channel', '')}",
    "discord_leave_voice": lambda a: "خروج من الروم",
    "discord_voice_members": lambda a: "مين في الروم",
    "discord_member_volume": lambda a: f"صوت {a.get('member', '')} " + _amount(a),
    "discord_member_mute": lambda a: f"{'ميوت' if a.get('muted') else 'شيل الميوت عن'} {a.get('member', '')}",
    "discord_disconnect_member": lambda a: f"طرد {a.get('member', '')} من الروم",
    "discord_share_screen": lambda a: "مشاركة " + ("الشاشة" if (a.get("target") or "screen").lower()
                                                   .startswith("screen") else a.get("target", "")),
    "discord_stop_share": lambda a: "إيقاف المشاركة",
    "window_action": lambda a: f"{_ACTIONS_AR.get(a.get('action'), '')} {a.get('app') or 'البرنامج'}",
    "move_window": lambda a: f"نقل {a.get('app') or 'البرنامج'} {_SCREENS_AR.get(a.get('screen'), '')}",
    "list_open_windows": lambda a: "النوافذ المفتوحة",
    "close_app": lambda a: f"قفل {a.get('app', '')}",
    "force_close_app": lambda a: f"قفل إجباري {a.get('app', '')}",
    "show_desktop": lambda a: "سطح المكتب",
    "open_website": lambda a: f"فتح {a.get('url', '')}",
    "web_search": lambda a: f"بحث: {a.get('query', '')}",
    "play_youtube": lambda a: f"يوتيوب: {a.get('query', '')}",
    "play_last": lambda a: {"song": "آخر أغنية سمعتها", "short": "آخر شورت شفته"}.get(a.get("what"), "آخر مقطع شفته"),
    "play_latest": lambda a: f"آخر {_KIND_AR.get(a.get('what'), 'مقطع')} من {a.get('channel', '')}",
    "play_playlist": lambda a: {"last": "آخر قائمة تشغيل", "watch_later": "المشاهدة لاحقًا", "liked": "المقاطع اللي أعجبتك",
                                "mix": f"ميكس {a.get('name', '')}".strip()}.get(
        a.get("which"), f"قائمة {a.get('name') or a.get('channel', '')}"),
    "browser_control": lambda a: _BROWSER_AR.get(a.get("action"), "المتصفح"),
    "media_control": lambda a: _MEDIA_AR.get(a.get("action"), ""),
    "now_playing": lambda a: "وش شغال الحين",
    "set_brightness": lambda a: f"الإضاءة {_amount(a)}",
    "set_dark_mode": lambda a: "الوضع الداكن" if a.get("dark") else "الوضع الفاتح",
    "set_power_mode": lambda a: f"الطاقة: {_POWER_AR.get(a.get('mode'), '')}",
    "set_wireless": lambda a: ("الواي فاي" if a.get("radio") == "wifi" else "البلوتوث")
    + (" تشغيل" if a.get("on") else " إطفاء"),
    "open_windows_settings": lambda a: f"إعدادات {_PAGES_AR.get(a.get('page'), '')}",
    "lock_pc": lambda a: "قفل الجهاز",
    "power_action": lambda a: {"sleep": "سكون الجهاز", "restart": "إعادة التشغيل",
                               "shutdown": "إطفاء الجهاز"}.get(a.get("action"), ""),
    "cancel_shutdown": lambda a: "إلغاء الإطفاء",
}


_KIND_AR = {"video": "مقطع", "short": "شورت", "live": "بث"}
_BROWSER_AR = {"open": "فتح المتصفح", "new_tab": "تاب جديد", "close_tab": "قفل التاب", "back": "الصفحة السابقة",
               "forward": "الصفحة التالية", "refresh": "تحديث الصفحة"}


def _since(when: float) -> dict[str, str]:
    """' (قبل 3 أيام)' when it was a while ago, so an old video is no surprise."""
    days = int((time.time() - when) // 86400)
    if days < 2:
        return {"ar": "", "en": ""}
    if days < 60:
        return {"ar": f"، شفته قبل {days} {'أيام' if days <= 10 else 'يوم'}", "en": f", from {days} days ago"}
    return {"ar": f"، شفته قبل {days // 30} {'أشهر' if days // 30 <= 10 else 'شهر'}", "en": f", from {days // 30} months ago"}


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


def _need_level(args: dict) -> ToolResult | None:
    if "level" not in args and "change" not in args and "muted" not in args:
        return ToolResult(False, "give level, change or muted")
    return None


def register_system_tools(registry: ToolRegistry, index: AppIndex | None = None) -> None:
    def owns_for(name: str):
        """Path matcher from the app index ('Visual Studio Code' -> Code.exe), if known."""
        if index is None or not index.ready.is_set():
            return None
        entry, _ = index.resolve(name)
        return (lambda path: entry_owns_path(entry, path)) if entry else None

    def add(name, description, params, handler, label, permission=Permission.SAFE, **kw):
        ar = AR_LABELS.get(name)
        both = (lambda a, en=label, ar=ar: {"en": en(a), "ar": ar(a).strip() if ar else en(a)})
        registry.register(Tool(name=name, description=description, parameters=params, handler=handler,
                               permission=permission, label=both, **kw))

    # ================================================================ audio ==
    def set_volume(a: dict, ctx: ToolContext) -> ToolResult:
        if (bad := _need_level(a)):
            return bad
        before = audio.master_status()
        after = audio.set_master(a.get("level"), a.get("change"), a.get("muted"))
        want = audio.clamp_level(before["volume"], a.get("level"), a.get("change"))
        ok = ("level" not in a and "change" not in a) or after["volume"] == want
        ok = ok and ("muted" not in a or after["muted"] == a["muted"])
        return ToolResult(ok, f"system volume is {after['volume']}%" + (" (muted)" if after["muted"] else ""),
                          verified=ok, data={"before": before["volume"], **after, "device": before["device"]})

    add("set_volume", "Set the main (system) speaker volume, change it relatively, or mute/unmute it.",
        _obj({"level": LEVEL, "change": CHANGE, "muted": {"type": "boolean"}}), set_volume,
        lambda a: "Volume " + (f"{a['level']}%" if "level" in a else
                               f"{a['change']:+d}" if "change" in a else ("mute" if a.get("muted") else "unmute")))

    def set_app_volume(a: dict, ctx: ToolContext) -> ToolResult:
        if (bad := _need_level(a)):
            return bad
        names, after = audio.set_app(a["app"], a.get("level"), a.get("change"), a.get("muted"))
        if not names:
            playing = sorted({s.process for s in audio.app_sessions()})
            return ToolResult(False, f"no app named '{a['app']}' is playing audio right now",
                              data={"apps_with_audio": playing})
        ok = bool(after) and ("muted" not in a or all(s.muted == a["muted"] for s in after))
        if ok and "level" in a:
            ok = all(s.volume == a["level"] for s in after)
        return ToolResult(ok, ", ".join(f"{s.process} at {s.volume}%" + (" muted" if s.muted else "")
                                        for s in after), verified=ok)

    add("set_app_volume", "Set the volume of one app only (Discord, a game, the browser...) or mute it, "
        "without touching the main volume. Works for apps that are currently producing audio.",
        _obj({"app": APP, "level": LEVEL, "change": CHANGE, "muted": {"type": "boolean"}}, ["app"]),
        set_app_volume, lambda a: f"{a.get('app', '')} volume")

    def audio_status(a: dict, ctx: ToolContext) -> ToolResult:
        m = audio.master_status()
        return ToolResult(True, f"output '{m['device']}' at {m['volume']}%", verified=True, data={
            "master": m, "output_devices": [d["name"] for d in audio.output_devices()],
            "apps": [{"app": s.process, "volume": s.volume, "muted": s.muted} for s in audio.app_sessions()]})

    add("audio_status", "Read the current volume, the active output device, the list of output devices "
        "(speakers/headsets) and each app's volume.", _obj({}), audio_status, lambda a: "Check audio")

    def set_output_device(a: dict, ctx: ToolContext) -> ToolResult:
        devices = audio.output_devices()
        hits = audio.match_device(a["name"], devices)
        if len(hits) != 1:
            return ToolResult(False, "no single output device matches" if not hits else "several devices match",
                              data={"devices": [d["name"] for d in devices]})
        now = audio.set_output(hits[0]["id"])
        ok = now == hits[0]["id"]
        return ToolResult(ok, f"sound now plays on '{hits[0]['name']}'" if ok else "Windows did not switch device",
                          verified=ok)

    add("set_output_device", "Switch where sound plays (e.g. headset vs monitor speakers). "
        "Call audio_status first if unsure of the device names.",
        _obj({"name": {"type": "string", "description": "Part of the device name, e.g. 'HyperX'"}}, ["name"]),
        set_output_device, lambda a: f"Output: {a.get('name', '')}")

    def set_mic_mute(a: dict, ctx: ToolContext) -> ToolResult:
        r = audio.set_mic_mute(a["muted"])
        ok = r["muted"] == a["muted"]
        note = " Note: ASTRO cannot hear voice commands while the microphone is muted." if r["muted"] else ""
        return ToolResult(ok, f"microphone '{r['device']}' is {'muted' if r['muted'] else 'on'}.{note}",
                          verified=ok)

    add("set_mic_mute", "Mute or unmute the default microphone for the WHOLE Windows system. "
        "Not for Discord's own mute button: use discord_voice for that.",
        _obj({"muted": {"type": "boolean"}}, ["muted"]), set_mic_mute,
        lambda a: "Mic " + ("mute" if a.get("muted") else "unmute"))

    # ============================================================== discord ==
    def dc_error(exc: Exception) -> ToolResult:
        code, _, extra = str(exc).partition(":")
        why = {
            "window_closed": "Discord's window is not open (it may be hidden in the tray). Open Discord "
                             "with launch_app, then try again.",
            "controls_not_found": "could not find Discord's voice buttons (is the main window showing?)",
            "not_connected": "you are not in a Discord voice channel",
            "no_match": "no voice channel matches that name",
            "ambiguous": "several servers have a voice channel with that name; ask the user which "
                         "server (read the options), then call again with server",
            "other_server": "that channel is in another server; ASTRO can only join rooms of the server "
                            "Discord is showing (it never brings Discord in front of your game). "
                            "Discord is showing server",
            "no_server_open": "Discord is not showing a server (it is on the messages screen); open "
                              "the server once in Discord, then try again",
            "not_clickable": "that Discord control is not on screen (is Discord minimized to the tray?)",
            "switcher_failed": "Discord's quick switcher (Ctrl+K) did not open",
            "join_unconfirmed": "clicked the channel but could not confirm joining (it may be locked/full)",
            "leave_unconfirmed": "pressed Disconnect but Discord still shows a voice connection",
            "members_not_found": "could not read the members of your voice channel",
            "member_not_found": "nobody in your voice channel matches that name",
            "member_ambiguous": "several people in the room have a name like that; ask the user which one",
            "menu_not_found": "Discord's menu for that person did not open",
            "not_allowed": "Discord does not offer that for this person: the user lacks the permission in this server",
            "is_self": "that is the user, not another person",
            "mute_unconfirmed": "pressed mute, but Discord did not change",
            "kick_unconfirmed": "pressed Disconnect, but that person still shows in the room",
            "volume_slider_not_found": "Discord's user-volume slider did not appear (you cannot change "
                                       "your own volume this way)",
            "share_button_not_found": "could not find Discord's Share Your Screen button",
            "already_sharing": "you are already sharing; stop it first to share something else",
            "picker_not_found": "Discord's screen-share window did not open",
            "source_not_found": "no screen or app window matches",
            "share_unconfirmed": "selected the source but could not confirm the stream started",
            "stop_unconfirmed": "could not confirm the stream stopped",
        }.get(code, str(exc))
        data = {"options": [x.strip() for x in extra.split("|") if x.strip()]} if extra else {}
        ar = {      # what is known, said at once; the others have options the AI can look through
            "window_closed": "نافذة الديسكورد مو مفتوحة، افتحها وعيد الأمر.",
            "not_connected": "انت مو داخل روم في الديسكورد.",
            "no_server_open": "الديسكورد على صفحة الرسائل، افتح السيرفر وعيد الأمر.",
            "controls_not_found": "ما لقيت أزرار الصوت في الديسكورد.",
            "not_clickable": "الزر مو ظاهر في الديسكورد، شوف نافذته.",
            "join_unconfirmed": "ضغطت على الروم وما دخل، يمكن مقفل أو مليان.",
            "menu_not_found": "ما فتحت قائمة الشخص في الديسكورد.",
            "not_allowed": f"ما عندك صلاحية على {extra} في هذا السيرفر.",
            "is_self": "هذا انت، مو شخص ثاني.",
            "mute_unconfirmed": f"ضغطت ميوت على {extra}، بس ما تغير شي.",
            "kick_unconfirmed": f"ضغطت طرد، بس {extra} باقي ظاهر في الروم.",
            "leave_unconfirmed": "ضغطت خروج، بس الديسكورد باقي يبين إنك في الروم.",
            "share_button_not_found": "ما لقيت زر مشاركة الشاشة في الديسكورد.",
            "already_sharing": "انت مشارك الشاشة من قبل.",
            "picker_not_found": "ضغطت مشاركة الشاشة أكثر من مرة وما فتحت نافذتها في الديسكورد.",
            "share_unconfirmed": "اخترت الشاشة، بس ما تأكدت إن البث بدأ.",
            "stop_unconfirmed": "ضغطت إيقاف، بس ما تأكدت إن البث وقف.",
        }.get(code)
        return ToolResult(False, why, data=data, said={"ar": ar, "en": why[0].upper() + why[1:] + "."} if ar else None)

    def discord_voice(a: dict, ctx: ToolContext) -> ToolResult:
        from . import discord as dc

        act = a["action"]
        try:
            if act == "status":
                st = dc.voice_status()
                msg = (f"in voice channel '{st.channel}'" if st.connected else "not in a voice channel") + \
                      f", mic {'muted' if st.muted else 'on'}, {'deafened' if st.deafened else 'not deafened'}" + \
                      (", sharing screen" if st.sharing else "")
                return ToolResult(True, msg, verified=True, data=vars(st))
            kind = "deafen" if "deafen" in act else "mute"
            on = not act.startswith("un")
            before, after = dc.set_voice(kind, on)
        except dc.DiscordError as exc:
            return dc_error(exc)
        word = {"mute": ("muted", "unmuted"), "deafen": ("deafened", "undeafened")}[kind]
        state = word[0] if after else word[1]
        if before == on:
            return ToolResult(True, f"Discord was already {state}", verified=True)
        ok = after == on
        return ToolResult(ok, f"Discord is now {state}" if ok else "Discord did not change", verified=ok)

    add("discord_voice", "Discord's OWN microphone mute and deafen buttons (inside Discord, not the "
        "Windows microphone). Use for 'mute/unmute me in Discord', 'شيل الميوت في الديسكورد', "
        "'سو ديفن'. 'status' tells which voice channel you are in and whether you share your screen.",
        _obj({"action": {"type": "string",
                         "enum": ["mute", "unmute", "deafen", "undeafen", "status"]}}, ["action"]),
        discord_voice, lambda a: f"Discord {a.get('action', '')}")

    def discord_join(a: dict, ctx: ToolContext) -> ToolResult:
        from . import discord as dc

        try:
            joined, _ = dc.join_voice(a["channel"], a.get("server", ""))
        except dc.DiscordError as exc:
            return dc_error(exc)
        return ToolResult(True, f"joined '{joined}'", verified=True)

    add("discord_join_voice", "Join a Discord voice channel (روم/روم صوتي) by name, in the server "
        "Discord is showing (normally the one the user is in). Works in the background while the user "
        "games. Use the channel name as the user said it (Arabic is fine). Pass server only if the "
        "user named one.",
        _obj({"channel": {"type": "string", "maxLength": 100},
              "server": {"type": "string", "maxLength": 100}}, ["channel"]),
        discord_join, lambda a: f"Join {a.get('channel', '')}")

    def discord_leave(a: dict, ctx: ToolContext) -> ToolResult:
        from . import discord as dc

        try:
            left = dc.leave_voice()
        except dc.DiscordError as exc:
            return dc_error(exc)
        if not left:
            return ToolResult(True, "you were not in a voice channel", verified=True)
        return ToolResult(True, f"left '{left}'", verified=True)

    add("discord_leave_voice", "Leave (disconnect from) the current Discord voice channel.", _obj({}),
        discord_leave, lambda a: "Leave voice")

    def discord_members(a: dict, ctx: ToolContext) -> ToolResult:
        from . import discord as dc

        try:
            channel, names = dc.list_members()
        except dc.DiscordError as exc:
            return dc_error(exc)
        return ToolResult(True, f"{len(names)} in '{channel}'", verified=True, data={"members": names})

    add("discord_voice_members", "List who is in your current Discord voice channel.", _obj({}),
        discord_members, lambda a: "Voice members")

    def discord_member_volume(a: dict, ctx: ToolContext) -> ToolResult:
        from . import discord as dc

        if "level" not in a and not a.get("change"):
            return ToolResult(False, "give level or change")
        try:
            name, want, now = dc.set_member_volume(a["member"], a.get("level"), a.get("change") or 0)
        except dc.DiscordError as exc:
            return dc_error(exc)
        ok = abs(now - want) <= 2
        return ToolResult(ok, f"{name}'s volume is {now}%", verified=ok,
                          said={"ar": f"تم، صوت {name} صار {now}%." if ok else f"صوت {name} ما تغير، باقي {now}%.",
                                "en": f"Done, {name} is at {now}%." if ok else f"{name}'s volume did not change, it is {now}%."})

    add("discord_member_volume", "Change how loud ONE person in your Discord voice channel is for you "
        "(Discord's per-user volume, 0-200, 100 = normal): level for an exact value, change for louder / quieter "
        "without a number (20 / -20; a bit 10, a lot 50).",
        _obj({"member": {"type": "string", "maxLength": 100},
              "level": {"type": "integer", "minimum": 0, "maximum": 200},
              "change": {"type": "integer", "minimum": -200, "maximum": 200}}, ["member"]),
        discord_member_volume, lambda a: f"{a.get('member', '')} volume {a.get('level', a.get('change', ''))}%")

    def discord_member_mute(a: dict, ctx: ToolContext) -> ToolResult:
        from . import discord as dc

        on, everyone = a["muted"], bool(a.get("everyone"))
        try:
            name, already = dc.mute_member(a["member"], on, everyone)
        except dc.DiscordError as exc:
            return dc_error(exc)
        ar = f"{name} عليه ميوت" if on else f"شلت الميوت عن {name}"
        en = f"{name} is muted" if on else f"{name} is not muted any more"
        return ToolResult(True, f"{en} {'for everybody' if everyone else 'for the user only'}", verified=True,
                          said={"ar": ("من قبل كذا، " if already else "تم، ") + ar
                                      + ((" للكل." if everyone else " عندك.") if on else "."),
                                "en": ("Already so: " if already else "Done, ") + en
                                      + ((" for everybody." if everyone else " for you.") if on else ".")})

    add("discord_member_mute", "Mute or unmute ONE other person in the Discord voice room the user is in. Normally only "
        "the user stops hearing them. everyone=true mutes them for the whole server: only when the user says so "
        "('للكل', 'سيرفر ميوت'). For the user's own microphone use discord_voice.",
        _obj({"member": {"type": "string", "maxLength": 100}, "muted": {"type": "boolean"},
              "everyone": {"type": "boolean"}}, ["member", "muted"]),
        discord_member_mute, lambda a: f"{'Mute' if a.get('muted') else 'Unmute'} {a.get('member', '')}")

    def discord_disconnect_member(a: dict, ctx: ToolContext) -> ToolResult:
        from . import discord as dc

        try:
            name = dc.disconnect_member(a["member"])
        except dc.DiscordError as exc:
            return dc_error(exc)
        return ToolResult(True, f"'{name}' was disconnected from the voice room", verified=True,
                          said={"ar": f"تم، طلعت {name} من الروم.", "en": f"Done, {name} is out of the room."})

    add("discord_disconnect_member", "Put ONE other person out of the Discord voice room the user is in "
        "('اطرد فلان من الروم'); they can join again. Only when the user clearly asks for it and names the person. "
        "It never removes anyone from the server and never bans.",
        _obj({"member": {"type": "string", "maxLength": 100}}, ["member"]),
        discord_disconnect_member, lambda a: f"Disconnect {a.get('member', '')} from the room")

    def discord_share(a: dict, ctx: ToolContext) -> ToolResult:
        from . import discord as dc

        try:
            shared = dc.start_share(a.get("target") or "screen")
        except dc.DiscordError as exc:
            return dc_error(exc)
        return ToolResult(True, f"sharing '{shared}' in the voice channel", verified=True)

    add("discord_share_screen", "Start Discord screen share (Go Live) in your current voice channel: the "
        "whole screen ('screen', 'screen 2') or one app window by name (e.g. 'Valorant', 'Chrome').",
        _obj({"target": {"type": "string", "maxLength": 100,
                         "description": "'screen', 'screen 2', or an app/window name"}}),
        discord_share, lambda a: f"Share {a.get('target') or 'screen'}")

    def discord_stop_share(a: dict, ctx: ToolContext) -> ToolResult:
        from . import discord as dc

        try:
            stopped = dc.stop_share()
        except dc.DiscordError as exc:
            return dc_error(exc)
        return ToolResult(True, "screen share stopped" if stopped else "you were not sharing", verified=True)

    add("discord_stop_share", "Stop your Discord screen share.", _obj({}), discord_stop_share,
        lambda a: "Stop sharing")

    # ============================================================== windows ==
    def find(app: str) -> list[winmod.Win]:
        return winmod.match_windows(app, winmod.list_windows(), owns_for(app))

    def pick_windows(a: dict) -> list[winmod.Win]:
        """The named app's windows; without a name, the window in front."""
        if a.get("app"):
            return find(a["app"])
        front = winmod.front_window(winmod.list_windows())
        return [front] if front else []

    def no_window(a: dict) -> ToolResult:
        return ToolResult(False, f"no open window found for '{a['app']}'" if a.get("app") else "no window is open",
                          data={"open_windows": sorted({w.process for w in winmod.list_windows()})})

    def move_window(a: dict, ctx: ToolContext) -> ToolResult:
        screens = winmod.list_screens()
        if len(screens) < 2:
            return ToolResult(False, "only one screen is connected")
        target = winmod.pick_screen(a["screen"], screens)
        if target is None:
            return ToolResult(False, f"there is no such screen ({a['screen']}); {len(screens)} screens are connected")
        wins = pick_windows(a)
        if not wins:
            return no_window(a)
        w = wins[0]
        try:
            ok = winmod.move_to_screen(w.hwnd, target, screens)
        except Exception as exc:     # an app running as administrator refuses
            return ToolResult(False, f"Windows refused to move '{w.title}' ({getattr(exc, 'strerror', '') or exc}); "
                                     "the app may be running as administrator")
        where = f"screen {screens.index(target) + 1} of {len(screens)}"
        return ToolResult(ok, f"'{w.title}' " + (f"is on {where}" if ok else f"did not move to {where}"),
                          verified=ok)

    add("move_window", "Move an app's window to another monitor (screen).",
        _obj({"app": {**APP, "description": "App name. Leave out for 'this app / this window' (the one in front)."},
              "screen": {"type": "string", "enum": ["main", "right", "left", "above", "below", "1", "2", "3", "4"],
                         "description": "main = 1 = the main screen; right/left/above/below = the monitor on "
                                        "that side of the main one; 2, 3, 4 = the other monitors"}}, ["screen"]),
        move_window, lambda a: f"Move {a.get('app') or 'window'} to screen {a.get('screen', '')}")

    def window_action(a: dict, ctx: ToolContext) -> ToolResult:
        wins = pick_windows(a)
        if not wins:
            return no_window(a)
        w = wins[0]
        act = a["action"]
        fn = {"minimize": winmod.minimize, "maximize": winmod.maximize, "restore": winmod.restore,
              "focus": winmod.focus, "snap_left": lambda h: winmod.snap(h, "left"),
              "snap_right": lambda h: winmod.snap(h, "right")}[act]
        ok = bool(fn(w.hwnd))
        if act == "minimize":  # minimize every window of that app, not only the first
            ok = all([ok] + [winmod.minimize(x.hwnd) for x in wins[1:]])
        return ToolResult(ok, f"{act} '{w.title}'" + ("" if ok else " was requested but not confirmed"),
                          verified=ok if ok else None)

    add("window_action", "Minimize, maximize, restore, bring to front (focus), or snap to the left/right "
        "half of the screen it is already on, the window of an open app. To move it to another monitor use "
        "move_window.",
        _obj({"app": {**APP, "description": "App name. Leave out for 'this app / this window' (the one in front)."},
              "action": {"type": "string", "enum": ["minimize", "maximize", "restore", "focus",
                                                                  "snap_left", "snap_right"]}}, ["action"]),
        window_action, lambda a: f"{a.get('action', '')} {a.get('app') or 'window'}")

    def list_open_windows(a: dict, ctx: ToolContext) -> ToolResult:
        wins = winmod.list_windows()
        return ToolResult(True, f"{len(wins)} window(s)", verified=True,
                          data={"windows": [{"app": w.process, "title": w.title[:80]} for w in wins[:30]]})

    add("list_open_windows", "List the apps/windows currently open on screen.", _obj({}),
        list_open_windows, lambda a: "List windows")

    def close_app(a: dict, ctx: ToolContext) -> ToolResult:
        wins = find(a["app"])
        if not wins:
            return ToolResult(False, f"'{a['app']}' has no open window",
                              data={"open_windows": sorted({w.process for w in winmod.list_windows()})})
        done, left = winmod.close(wins)
        if done:
            return ToolResult(True, f"closed {wins[0].process}", verified=True)
        return ToolResult(False, "the app did not close; it may be asking to save work, or it only "
                                 "hides to the tray", verified=None, data={"still_open": left[:5]})

    add("close_app", "Close an app normally, like clicking its X (the app may ask to save work). "
        "Apps that live in the system tray (Discord, Steam) may only hide; use force_close_app only if "
        "the user insists.", _obj({"app": APP}, ["app"]), close_app, lambda a: f"Close {a.get('app', '')}")

    def force_close_app(a: dict, ctx: ToolContext) -> ToolResult:
        owns = owns_for(a["app"])
        wins = find(a["app"])
        pids = {w.pid for w in wins}
        if owns:
            for p in psutil.process_iter(["pid", "exe"]):
                exe = p.info.get("exe")
                if exe and owns(os.path.normcase(exe)):
                    pids.add(p.info["pid"])
        if not pids:
            return ToolResult(False, f"'{a['app']}' is not running")
        alive = winmod.force_kill(pids)
        return ToolResult(not alive, "force-closed" if not alive else "some processes are still running",
                          verified=not alive)

    add("force_close_app", "Force an app to quit immediately (unsaved work is lost). Needs the user's "
        "confirmation.", _obj({"app": APP}, ["app"]), force_close_app,
        lambda a: f"Force close {a.get('app', '')}", permission=Permission.CONFIRM,
        confirm_text=lambda a: {"ar": f"أقفل {a.get('app', '')} إجبارياً؟ أي شغل ما انحفظ بيضيع.",
                                "en": f"Force quit {a.get('app', '')}? Unsaved work will be lost."})

    def show_desktop(a: dict, ctx: ToolContext) -> ToolResult:
        with audio.com():
            winmod.show_desktop()
        return ToolResult(True, "all windows minimized", verified=None)

    add("show_desktop", "Minimize all windows and show the desktop.", _obj({}), show_desktop,
        lambda a: "Show desktop")

    # ===================================================== browser / media ==
    def open_website(a: dict, ctx: ToolContext) -> ToolResult:
        url = web.normalize_url(a["url"])
        if not url:
            return ToolResult(False, "that is not a web address (only http/https sites are allowed)")
        seen = web.open_url(url)
        return ToolResult(True, f"opened {url} in the default browser", verified=seen)

    add("open_website", "Open a website in the user's default browser. Pass a domain or full https URL "
        "(e.g. 'youtube.com', 'https://github.com').",
        _obj({"url": {"type": "string", "maxLength": 300}}, ["url"]), open_website,
        lambda a: f"Open {a.get('url', '')}")

    def web_search(a: dict, ctx: ToolContext) -> ToolResult:
        engine = a.get("engine", "google")
        seen = web.open_url(web.search_url(a["query"], engine))
        return ToolResult(True, f"searched {engine} for '{a['query']}'", verified=seen)

    add("web_search", "Search the web (Google by default) or YouTube's results page in the default browser.",
        _obj({"query": {"type": "string", "maxLength": 200},
              "engine": {"type": "string", "enum": ["google", "youtube", "bing"]}}, ["query"]),
        web_search, lambda a: f"Search: {a.get('query', '')}")

    def play_youtube(a: dict, ctx: ToolContext) -> ToolResult:
        music = a.get("service") == "music"
        try:
            song = youtube.find_song(a["query"]) if music else None
            found = (song.title, f"https://music.youtube.com/watch?v={song.id}") if song else web.youtube_first(a["query"])
        except Exception as exc:
            return ToolResult(False, f"YouTube search failed: {str(exc)[:120]}")
        if not found:
            return ToolResult(False, f"no YouTube video found for '{a['query']}'")
        title, url = found
        before = web.playing_now()
        web.open_url(url)
        np = web.wait_for_playing(title, timeout_s=9, before=before)
        if np:
            return ToolResult(True, f"playing '{title}'", verified=True, data={"title": title})
        return ToolResult(True, f"opened '{title}' on YouTube (could not confirm it started playing; "
                                "the browser may block autoplay)", verified=None, data={"title": title})

    add("play_youtube", "Find a video on YouTube and play the first result directly in the default browser. "
        "service 'music' plays the song on YouTube Music. Not for the newest video of a channel (play_latest) "
        "or what the user last watched (play_last).",
        _obj({"query": {"type": "string", "maxLength": 200, "description": "What to search on YouTube"},
              "service": {"type": "string", "enum": ["youtube", "music"]}},
             ["query"]), play_youtube, lambda a: f"YouTube: {a.get('query', '')}")

    def start_video(video_id: str, title: str, what: str, list_id: str = "") -> bool:
        base = {"song": "https://music.youtube.com/watch?v=", "short": "https://www.youtube.com/shorts/"}
        before = web.playing_now()
        web.open_url(base.get(what, "https://www.youtube.com/watch?v=") + video_id + (f"&list={list_id}" if list_id else ""))
        return bool(title) and web.wait_for_playing(title, timeout_s=8, before=before) is not None

    def title_now(v: history.Visit) -> str:
        """Creators rename their videos: the player shows today's title, not the one in the history."""
        return youtube.title_of(v.video_id) or v.title

    def play_last(a: dict, ctx: ToolContext) -> ToolResult:
        what = a.get("what", "video")
        seen = history.last_played(what)
        nth = int(a.get("back", 0))
        if len(seen) <= nth:
            where = {"song": ("أغاني من يوتيوب ميوزك", "YouTube Music songs"), "short": ("شورتات", "Shorts")}.get(
                what, ("مقاطع يوتيوب", "YouTube videos"))
            return ToolResult(False, "nothing found in this PC's browser history", said={
                "ar": f"ما لقيت {where[0]} في سجل المتصفح على هذا الجهاز.",
                "en": f"I found no {where[1]} in this PC's browser history."})
        v = seen[nth]
        title = title_now(v)
        ok, ago = start_video(v.video_id, title, what, v.list_id), _since(v.when)
        if what == "song":
            ago["ar"] = ago["ar"].replace("شفته", "سمعتها")
        plain = {"ar": "آخر أغنية سمعتها" if what == "song" else "آخر مقطع شفته",
                 "en": "the last song you heard" if what == "song" else "the last video you watched"}

        def answer(ar: str, en: str) -> dict[str, str]:
            return {"ar": (f"تم، شغلت {ar}" if ok else f"فتحت {ar}، بس ما تأكدت إنه اشتغل") + ago["ar"] + ".",
                    "en": (f"Playing {en}" if ok else f"Opened {en}, but could not confirm it is playing") + ago["en"] + "."}

        # the title is shown, not spoken: the voice is made by an online service
        aloud = answer(plain["ar"], plain["en"])
        return ToolResult(True, "opened what the user last played", verified=ok or None, said={
            **(answer(f"«{title}»", f"'{title}'") if title else aloud),
            "speak_ar": aloud["ar"], "speak_en": aloud["en"]})

    add("play_last", "Play again exactly what the USER last watched on YouTube (what=video or short) or last heard on "
        "YouTube Music (what=song), found in this PC's browser history. back=1 is the one before it.",
        _obj({"what": {"type": "string", "enum": ["video", "short", "song"]},
              "back": {"type": "integer", "minimum": 0, "maximum": 20}}, ["what"]), play_last,
        lambda a: {"song": "Last song heard", "short": "Last Short watched"}.get(a.get("what"), "Last video watched"))

    def youtube_failed(exc: Exception) -> ToolResult:
        busy = isinstance(exc, youtube.Busy)
        return ToolResult(False, f"YouTube could not be reached: {type(exc).__name__}", said={
            "ar": "يوتيوب موقف الطلبات من شبكتك مؤقتًا. جرب بعد شوي.",
            "en": "YouTube is refusing requests from your network for now. Try again later."} if busy else None)

    def play_latest(a: dict, ctx: ToolContext) -> ToolResult:
        what = a.get("what", "video")
        try:
            channel = youtube.find_channel(a["channel"])
            video = youtube.newest(channel, what) if channel else None
        except Exception as exc:
            return youtube_failed(exc)
        if channel is None:
            return ToolResult(False, f"no YouTube channel found for '{a['channel']}'")
        if video is None:
            return ToolResult(False, f"the channel '{channel.name}' has no {what}")
        ok = start_video(video.id, video.title, what)
        kind = _KIND_AR.get(what, "مقطع")
        return ToolResult(True, f"newest {what} of {channel.name}: '{video.title}'", verified=ok or None, said={
            "ar": (f"تم، آخر {kind} من {channel.name}: «{video.title}»." if ok else
                   f"فتحت آخر {kind} من {channel.name}: «{video.title}»، بس ما تأكدت إنه اشتغل."),
            "en": (f"Playing the newest {what} of {channel.name}: {video.title}." if ok else
                   f"Opened the newest {what} of {channel.name}: {video.title}, but could not confirm it is playing.")})

    add("play_latest", "Play the NEWEST upload of a YouTube channel (also an artist's channel). channel: the name exactly "
        "as the user said it, in the same language; YouTube understands Arabic spellings of English names.",
        _obj({"channel": {"type": "string", "maxLength": 100},
              "what": {"type": "string", "enum": ["video", "short", "live"]}}, ["channel"]), play_latest,
        lambda a: f"Newest {a.get('what', 'video')} of the channel")

    def play_playlist(a: dict, ctx: ToolContext) -> ToolResult:
        which, name, who = a.get("which", "named"), a.get("name", "").strip(), a.get("channel", "").strip()
        music, position, shuffle = a.get("service") == "music", int(a.get("position", 0)), bool(a.get("shuffle"))
        host = "https://music.youtube.com/" if music else "https://www.youtube.com/"
        mine = False                      # found through the user's own history: shown, not told to anyone

        def answer(ok: bool | None, ar: str, en: str, plain_ar: str, plain_en: str) -> dict[str, str]:
            def say(ar: str, en: str) -> tuple[str, str]:
                return ((f"تم، شغلت {ar}." if ok else f"فتحت {ar}، بس ما تأكدت إنها اشتغلت."),
                        (f"Playing {en}." if ok else f"Opened {en}, but could not confirm it is playing."))
            shown, aloud = say(ar, en), say(plain_ar, plain_en)
            out = {"ar": shown[0], "en": shown[1]}
            return {**out, "speak_ar": aloud[0], "speak_en": aloud[1]} if mine else out

        def none(ar: str, en: str) -> ToolResult:
            return ToolResult(False, en, said={"ar": ar, "en": en})

        try:
            if which == "mix" and name:                      # the endless list YouTube builds around one song
                song = youtube.find_song(name)
                vid, title = (song.id, song.title) if song else (lambda t, u: (u.split("v=")[1][:11], t))(*web.youtube_first(name))
                ok = start_video(vid, title, "song" if music else "video", "RD" + vid)
                return ToolResult(True, "mix opened", verified=ok or None,
                                  said=answer(ok, f"ميكس على «{title}»", f"a mix based on '{title}'", "", ""))
            seen = history.lists_played(music)
            at: history.Visit | None = None
            saved: mylists.Saved | None = None
            if which in ("last", "mix"):
                at = next((v for v in seen if v.list_id.startswith("RD") == (which == "mix") and v.video_id), None)
                if at is None:
                    return none("ما لقيت قائمة تشغيل في سجل المتصفح على هذا الجهاز.",
                                "I found no playlist in this PC's browser history.")
                mine, chosen = True, youtube.Playlist(at.list_id, at.title)
            elif which in ("watch_later", "liked"):
                lid = "WL" if which == "watch_later" else "LM" if music else "LL"
                at = next((v for v in seen if v.list_id == lid and v.video_id), None)
                saved = None if at else next((x for x in mylists.load()[0] if x.id == lid), None)
                chosen = youtube.Playlist(lid, "المشاهدة لاحقًا" if lid == "WL" else "المقاطع اللي أعجبتك")
            else:
                # the lists saved in the user's account come first; the page is read again when the name is new
                if name and not who:
                    saved = mylists.pick(name, 62, 0) if which == "mine" else mylists.pick(name, 80, 600)
                hit = youtube.played_playlist(name, seen, which == "mine") if name and not who and not saved else None
                if saved:
                    mine, chosen = True, youtube.Playlist(saved.id, saved.title)
                    at = next((v for v in seen if v.list_id == saved.id and v.video_id), None) if a.get("resume") else None
                elif hit:
                    mine, (chosen, at) = True, hit
                elif which == "mine":
                    if not name:
                        return ToolResult(False, "which of the user's playlists? the name is missing")
                    if not mylists.load()[0]:
                        return none("ما قدرت أقرا قوائمك من صفحة يوتيوب. تأكد إنك مسجل دخولك في المتصفح.",
                                    "I could not read your playlists from YouTube. Check that you are signed in in the browser.")
                    return none(f"ما لقيت قائمة باسم «{name}» في قوائمك المحفوظة.", f"There is no '{name}' among your saved playlists.")
                elif who:
                    channel = youtube.find_channel(who)
                    lists = youtube.channel_playlists(channel) if channel else []
                    chosen = (youtube.best_playlist(name, lists, 60) if name else lists[0] if lists else None)
                    chosen = chosen or (youtube.search_playlist(f"{name} {who}") if name else None)
                elif name:
                    chosen = youtube.search_playlist(name)
                else:
                    return ToolResult(False, "which playlist? a name or a channel is needed")
                if chosen is None:
                    return ToolResult(False, "no such playlist was found on YouTube")
            if not chosen.title and chosen.id.startswith("PL"):
                chosen.title = youtube.playlist_title(chosen.id)
            resume = which in ("last", "mix") or a.get("resume")
            videos = [] if resume and at or saved and not (shuffle or position > 1) or not chosen.id.startswith(("PL", "OL")) else youtube.playlist_videos(chosen.id)
        except Exception as exc:
            return youtube_failed(exc)

        if (shuffle or position > 1) and not videos:
            return none("هذي القائمة خاصة أو يصنعها يوتيوب، فما أقدر أختار منها. أقدر أشغلها بالترتيب.",
                        "That list is private or made by YouTube, so I cannot pick from it. I can play it in order.")
        if position > len(videos) and position > 1:
            return none(f"القائمة فيها {len(videos)} مقطع بس.", f"That playlist only has {len(videos)} videos.")
        before = web.playing_now()
        if shuffle:
            picked = random.sample(videos, min(50, len(videos)))
            web.open_url("https://www.youtube.com/watch_videos?video_ids=" + ",".join(v.id for v in picked))
            first = picked[0].title
        elif saved and not at and not videos:
            web.open_url(saved.url.replace("https://www.youtube.com/", host))
            first = ""
        else:
            video = videos[max(position, 1) - 1] if videos else youtube.Video(at.video_id, "") if at and at.video_id else None
            index = f"&index={position}" if position > 1 else ""
            web.open_url(f"{host}watch?v={video.id}&list={chosen.id}{index}" if video else f"{host}playlist?list={chosen.id}")
            if video is None:
                return ToolResult(True, "the playlist's page is open, playing it needs a click", said={
                    "ar": "فتحت القائمة، بس يوتيوب ما يخليني أبدأها من هنا. اضغط «تشغيل الكل» مرة، وبعدها أقدر أكملها لك.",
                    "en": "The playlist is open, but YouTube does not let me start it. Press Play all once; after that I can continue it."})
            first = video.title or youtube.title_of(video.id)
        ok = web.wait_for_playing(first or chosen.title or "-", timeout_s=9, before=before) is not None
        label = {"ar": "الميكس", "en": "your mix"} if which == "mix" else {"ar": "القائمة", "en": "the playlist"}
        ar, en = (f"قائمة «{chosen.title}»", f"the playlist '{chosen.title}'") if chosen.title else (label["ar"], label["en"])
        if chosen.owner and not mine:
            ar, en = f"{ar} من {chosen.owner}", f"{en} by {chosen.owner}"
        if shuffle:
            ar, en = ar + " عشوائي", en + ", shuffled"
        elif position > 1:
            ar, en = f"{ar} من المقطع رقم {position}", f"{en} from number {position}"
        elif not videos and at:
            ar, en, label = ar + " من آخر مقطع وقفت عنده", en + " from where you stopped", {
                "ar": label["ar"] + " من آخر مقطع وقفت عنده", "en": label["en"] + " from where you stopped"}
        return ToolResult(True, "playlist opened", verified=ok or None, said=answer(ok, ar, en, label["ar"], label["en"]))

    add("play_playlist", "Play a whole YouTube playlist, so the next videos follow. which: named (any playlist, by name "
        "and/or the channel that made it), mine (saved in the user's own YouTube account: 'my playlist X', قائمتي, المحفوظة عندي; name = only the list's own name), last (continue the playlist the user "
        "last had on), watch_later, liked, mix (YouTube's endless mix; name = a song or artist, without a name the user's last mix). "
        "shuffle for random order, position to start at the Nth video, resume=true to go on where the user stopped.",
        _obj({"which": {"type": "string", "enum": ["named", "mine", "last", "watch_later", "liked", "mix"]},
              "name": {"type": "string", "maxLength": 150}, "channel": {"type": "string", "maxLength": 100},
              "service": {"type": "string", "enum": ["youtube", "music"]}, "shuffle": {"type": "boolean"},
              "resume": {"type": "boolean"}, "position": {"type": "integer", "minimum": 1, "maximum": 100}}, ["which"]),
        play_playlist, lambda a: f"Playlist: {a.get('name') or a.get('channel') or str(a.get('which', '')).replace('_', ' ')}")

    def browser_control(a: dict, ctx: ToolContext) -> ToolResult:
        act = a["action"]
        done, sure, why = browser.control(act)
        if not done:
            ar = {"no browser is open": "ما فيه متصفح مفتوح.", "there is no page to go to": "ما فيه صفحة ترجع لها."
                  if act == "back" else "ما فيه صفحة بعدها."}.get(why)
            return ToolResult(False, why, said={"ar": ar, "en": why.capitalize() + "."} if ar else None)
        said = {"ar": "حدّثت الصفحة.", "en": "Page refreshed."} if act == "refresh" else None
        return ToolResult(True, f"{act} done", verified=sure, said=said)

    add("browser_control", "The web browser itself: open it, new_tab, close_tab (the current tab), back / forward one "
        "page, refresh. For a named site use open_website.",
        _obj({"action": {"type": "string", "enum": list(_BROWSER_AR)}}, ["action"]), browser_control,
        lambda a: f"Browser: {str(a.get('action', '')).replace('_', ' ')}")

    def media_control(a: dict, ctx: ToolContext) -> ToolResult:
        skip = a["action"] in ("next", "previous")
        if skip:
            state = web.can_skip(a["action"])
            if state and not state[0] and any(n.removesuffix(".exe") in state[1].app.lower() for n in browser.NAMES):
                if browser.press_player_button(a["action"], state[1].title):
                    return ToolResult(True, f"{a['action']} done", verified=True)
                return ToolResult(False, "the player in the browser has no such button within reach", said={
                    "ar": "ما قدرت أنتقل. لازم صفحة المقطع تكون ظاهرة قدامك، مو مغطاة ببرنامج ثاني.",
                    "en": "I could not skip. The video's page has to be visible, not covered by another window."})
        res = web.media_command(a["action"])
        if res is None:
            return ToolResult(False, "nothing is playing in any app right now")
        before, np = res
        expect = {"play": "playing", "pause": "paused", "stop": "stopped"}.get(a["action"])
        if a["action"] == "play_pause" and before:
            expect = "paused" if before.status == "playing" else "playing"
        ok = expect is None or np.status == expect or (expect == "stopped" and np.status in ("stopped", "paused"))
        desc = f"'{np.title}'" + (f" by {np.artist}" if np.artist else "")
        return ToolResult(ok, f"{a['action']}: {desc} is now {np.status}",
                          verified=(ok if expect else (np.title != before.title or None) if skip else None),
                          data={"app": np.app})

    add("media_control", "Control whatever media is playing (YouTube in the browser, Spotify, ...): "
        "play, pause, toggle, next, previous, stop.",
        _obj({"action": {"type": "string", "enum": ["play", "pause", "play_pause", "next", "previous", "stop"]}},
             ["action"]), media_control, lambda a: f"Media {a.get('action', '')}")

    def now_playing(a: dict, ctx: ToolContext) -> ToolResult:
        items = web.now_playing()
        return ToolResult(True, f"{len(items)} media session(s)", verified=True,
                          data={"sessions": [vars(n) for n in items]})

    add("now_playing", "Tell what music/video is currently playing and in which app.", _obj({}),
        now_playing, lambda a: "Now playing")

    # ============================================================ settings ==
    def set_brightness(a: dict, ctx: ToolContext) -> ToolResult:
        if "level" not in a and "change" not in a:
            return ToolResult(False, "give level or change")
        res = settings.set_brightness(a.get("level"), a.get("change"))
        if not res:
            return ToolResult(False, "no monitor here allows brightness control (DDC/CI may be off in "
                                     "the monitor's own menu)")

        def expected(before: int) -> int:
            return audio.clamp_level(before, a.get("level"), a.get("change"))
        applied = {k: v for k, (b, v) in res.items() if v == expected(b)}
        ignored = [k for k in res if k not in applied]
        msg = ", ".join(f"{k}: {v}%" for k, v in applied.items()) or "no monitor changed"
        if ignored:
            msg += f"; did not respond: {', '.join(ignored)} (enable DDC/CI in that monitor's menu)"
        return ToolResult(bool(applied), msg, verified=True if applied and not ignored else None)

    add("set_brightness", "Set or change screen brightness on the monitors that support it.",
        _obj({"level": LEVEL, "change": CHANGE}), set_brightness,
        lambda a: "Brightness " + (f"{a['level']}%" if "level" in a else f"{a.get('change', 0):+d}"))

    def set_dark_mode(a: dict, ctx: ToolContext) -> ToolResult:
        ok = settings.set_dark_mode(a["dark"])
        return ToolResult(ok, f"Windows is in {'dark' if a['dark'] else 'light'} mode", verified=ok)

    add("set_dark_mode", "Switch Windows between dark mode and light mode.",
        _obj({"dark": {"type": "boolean"}}, ["dark"]), set_dark_mode,
        lambda a: "Dark mode" if a.get("dark") else "Light mode")

    def set_power_mode(a: dict, ctx: ToolContext) -> ToolResult:
        plans = settings.power_plans()
        plan = settings.pick_plan(a["mode"], plans)
        if plan is None:
            return ToolResult(False, f"this PC has no '{a['mode']}' power plan",
                              data={"available": [p.name for p in plans]})
        ok = settings.set_power_plan(plan)
        return ToolResult(ok, f"power plan is '{plan.name}'", verified=ok)

    add("set_power_mode", "Change the Windows power plan (balanced, high performance, power saver, "
        "ultimate performance).",
        _obj({"mode": {"type": "string", "enum": list(settings.KNOWN_PLANS)}}, ["mode"]), set_power_mode,
        lambda a: f"Power: {a.get('mode', '')}")

    def set_wireless(a: dict, ctx: ToolContext) -> ToolResult:
        res = settings.set_radio(a["radio"], a["on"])
        if res is None:
            return ToolResult(False, f"this PC has no {a['radio']} adapter")
        state = "on" if a["on"] else "off"
        return ToolResult(bool(res), f"{a['radio']} is {state}" if res else f"Windows did not turn {a['radio']} {state}",
                          verified=bool(res))

    add("set_wireless", "Turn Wi-Fi or Bluetooth on or off. Turning Wi-Fi off cuts the internet, "
        "which ASTRO itself needs, so it asks for confirmation.",
        _obj({"radio": {"type": "string", "enum": ["wifi", "bluetooth"]}, "on": {"type": "boolean"}},
             ["radio", "on"]), set_wireless,
        lambda a: f"{a.get('radio', '')} {'on' if a.get('on') else 'off'}",
        permission_for=lambda a: Permission.CONFIRM if a.get("radio") == "wifi" and not a.get("on")
        else Permission.SAFE,
        confirm_text=lambda a: {"ar": "أطفي الواي فاي؟ بينقطع الإنترنت وASTRO ما بيقدر يفهم أوامرك لين يرجع.",
                                "en": "Turn Wi-Fi off? The internet drops and ASTRO can't process commands "
                                      "until it's back."})

    def open_windows_settings(a: dict, ctx: ToolContext) -> ToolResult:
        settings.open_settings_page(a["page"])
        return ToolResult(True, f"opened the Windows '{a['page']}' settings page", verified=None)

    add("open_windows_settings", "Open a page of the Windows Settings app. Use this for things ASTRO "
        "cannot switch directly, like Night Light.",
        _obj({"page": {"type": "string", "enum": list(settings.SETTINGS_PAGES)}}, ["page"]),
        open_windows_settings, lambda a: f"Settings: {a.get('page', '')}")

    def lock_pc(a: dict, ctx: ToolContext) -> ToolResult:
        return ToolResult(settings.lock(), "PC locked", verified=None)

    add("lock_pc", "Lock the PC (sign-in screen).", _obj({}), lock_pc, lambda a: "Lock PC")

    def power_action(a: dict, ctx: ToolContext) -> ToolResult:
        act = a["action"]
        if act == "sleep":
            settings.sleep()
            return ToolResult(True, "PC is going to sleep", verified=None)
        delay = int(a.get("delay_s", 30))
        ok = settings.schedule_shutdown(act == "restart", delay)
        return ToolResult(ok, f"{act} in {delay} seconds (say 'cancel shutdown' to stop it)" if ok
                          else f"Windows refused to {act}", verified=ok)

    def power_confirm(a: dict) -> dict:
        act = a.get("action")
        ar = {"sleep": "أنوّم الجهاز؟", "restart": "أعيد تشغيل الجهاز؟", "shutdown": "أطفي الجهاز؟"}[act]
        en = {"sleep": "Put the PC to sleep?", "restart": "Restart the PC?", "shutdown": "Shut down the PC?"}[act]
        return {"ar": ar + " احفظ شغلك أول.", "en": en + " Save your work first."}

    add("power_action", "Sleep, restart or shut down the PC. Always needs the user's confirmation. "
        "Restart/shutdown wait delay_s seconds (default 30) and can be cancelled.",
        _obj({"action": {"type": "string", "enum": ["sleep", "restart", "shutdown"]},
              "delay_s": {"type": "integer", "minimum": 10, "maximum": 3600}}, ["action"]),
        power_action, lambda a: a.get("action", "").capitalize(), permission=Permission.CONFIRM,
        confirm_text=power_confirm)

    def cancel_shutdown(a: dict, ctx: ToolContext) -> ToolResult:
        ok = settings.cancel_shutdown()
        return ToolResult(ok, "scheduled restart/shutdown cancelled" if ok else "nothing was scheduled",
                          verified=ok)

    add("cancel_shutdown", "Cancel a restart or shutdown that was scheduled.", _obj({}), cancel_shutdown,
        lambda a: "Cancel shutdown")


def tool_names() -> list[str]:
    r = ToolRegistry()
    register_system_tools(r)
    return [t.name for t in r.all()]


__all__: list[Any] = ["register_system_tools", "tool_names"]
