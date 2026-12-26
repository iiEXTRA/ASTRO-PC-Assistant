"""Commands understood without the AI: right when simple, silent (None) when in doubt."""
import pytest

from astro_ai.apps.index import AppEntry, AppIndex
from astro_ai.brain.fastpath import understand

INDEX = AppIndex()
INDEX.set_entries([AppEntry("Discord", "lnk", "x"), AppEntry("Steam", "lnk", "x"), AppEntry("OBS Studio (64bit)", "lnk", "x")])


@pytest.mark.parametrize("text,name,args", [
    ("حول الإضاءة أبيض مع أزرق", "rgb_set_lighting", {"colors": ["white", "blue"]}),
    ("غيّر الإضاءة لأحمر.", "rgb_set_lighting", {"colors": ["red"]}),
    ("خلي الاضاءة بنفسجي وبرتقالي", "rgb_set_lighting", {"colors": ["purple", "orange"]}),
    ("حط الرامات وردي", "rgb_set_lighting", {"colors": ["pink"], "target": "ram"}),
    ("خل المراوح أزرق فاتح", "rgb_set_lighting", {"colors": ["light blue"], "target": "fans"}),
    ("خلي الإضاءة تتنفس", "rgb_set_lighting", {"effect": "breathing"}),
    ("غير لون البي سي أخضر", "rgb_set_lighting", {"colors": ["green"]}),
    ("change the lights to red", "rgb_set_lighting", {"colors": ["red"]}),
    ("طف الإضاءة", "rgb_power", {"on": False}),
    ("شغّل الإضاءة", "rgb_power", {"on": True}),
    ("خفف الإضاءة", "rgb_set_lighting", {"brightness_change": -25}),
    ("حط ثيم كوزي", "rgb_apply_theme", {"name": "كوزي"}),
    ("ثيم ذهبي وبنفسجي", "rgb_apply_theme", {"name": "gold purple"}),
    ("ارفع الصوت", "set_volume", {"change": 10}),
    ("وطي الصوت شوي", "set_volume", {"change": -10}),
    ("نزل الصوت إلى ٤٠", "set_volume", {"level": 40}),
    ("اكتم الصوت", "set_volume", {"muted": True}),
    ("وقف الأغنية", "media_control", {"action": "pause"}),
    ("وقف الشير", "discord_stop_share", {}),
    ("شارك شاشتي", "discord_share_screen", {"target": "screen"}),
    ("اطلع من الروم", "discord_leave_voice", {}),
    ("افتح الديسكورد", "launch_app", {"name": "Discord"}),
    ("يا أسترو شغل ستيم", "launch_app", {"name": "Steam"}),
    ("انقل Discord إلى الشاشة الرئيسية.", "move_window", {"app": "Discord", "screen": "main"}),
    ("انقل ديسكورد للشاشة الأولى", "move_window", {"app": "Discord", "screen": "1"}),
    ("حط ديسكورد في الشاشة اليمين", "move_window", {"app": "Discord", "screen": "right"}),
    ("انقل الديسكورد على الشاشة الثانية", "move_window", {"app": "Discord", "screen": "2"}),
    ("حط هذا البرنامج في الشاشة اليسار", "move_window", {"screen": "left"}),
    ("انقل هذا للشاشة اللي تحت", "move_window", {"screen": "below"}),
    ("اضع ديسكورد في الشاشة اليمين.", "move_window", {"app": "Discord", "screen": "right"}),
    ("انقله للشاشة الثالثة", "move_window", {"screen": "3"}),
    ("move steam to the second screen", "move_window", {"app": "Steam", "screen": "2"}),
])
def test_simple_commands(text, name, args):
    call = understand(text, INDEX)
    assert call is not None, text
    assert (call.name, call.args) == (name, args)


@pytest.mark.parametrize("text", [
    "حول الإضاءة أبيض وافتح ديسكورد",       # two requests
    "لا تغير الإضاءة أحمر",                 # "don't"
    "الإضاءة أحمر؟", "وش لون الإضاءة",      # questions
    "خفف إضاءة الشاشة",                     # the monitor, not the RGB
    "شغل أحمر",                             # maybe a song
    "المراوح الداخل أحمر والطرف أبيض",       # inner / outer: the AI knows how
    "طف الإضاءة أحمر",                      # contradictory
    "شغل البي سي", "لا تطف الجهاز", "نزل الصوت 20", "ارفع الصوت إلى 140",
    "انقل فوتوشوب للشاشة الثانية", "حط ديسكورد يمين الشاشة", "حط ديسكورد يمين", "انقل ديسكورد للشاشة الكبيرة",
    "انقل ديسكورد للشاشة الثانية وافتح ستيم",
    "افتح OBS Studio", "وقف", "ثيم زحل", "", "شغل طلال مداح",
])
def test_doubtful_commands_go_to_the_ai(text):
    assert understand(text, INDEX) is None


@pytest.mark.parametrize("text,name,args", [
    ("اكتم المايك", "discord_voice", {"action": "mute"}),
    ("شغل، ميوت من الدسكورد.", "discord_voice", {"action": "mute"}),
    ("شيل كتم المايك", "discord_voice", {"action": "unmute"}),
    ("شيل الميوت عني في الديسكورد", "discord_voice", {"action": "unmute"}),
    ("حطني ديفن", "discord_voice", {"action": "deafen"}),
    ("طلعني من الروم", "discord_leave_voice", {}),
    ("مين في الروم", "discord_voice_members", {}),
    ("ادخل روم الديوانية", "discord_join_voice", {"channel": "الديوانية"}),
    ("قفّل شير سكرين في الدسكورد.", "discord_stop_share", {}),
    ("افتح لي مشاركة شاشة.", "discord_share_screen", {"target": "screen"}),
    ("شارك ستيم", "discord_share_screen", {"target": "Steam"}),
    ("وطي صوت الديسكورد", "set_app_volume", {"app": "Discord", "change": -10}),
    ("قفل ستيم", "close_app", {"app": "Steam"}),
    ("طف الجهاز", "power_action", {"action": "shutdown"}),      # always asks for confirmation
    ("طفي البيسي.", "power_action", {"action": "shutdown"}),
    ("حول إضاءة البي سي والرامات إلى أبيض وأزرق.", "rgb_set_lighting", {"colors": ["white", "blue"]}),
    ("حط ثيم البيسي الى كوزي.", "rgb_apply_theme", {"name": "كوزي"}),
    ("شغل طلال مداح في اليوتيوب", "play_youtube", {"query": "طلال مداح"}),
])
def test_everyday_gulf_commands(text, name, args):
    call = understand(text, INDEX)
    assert call is not None and (call.name, call.args) == (name, args)


@pytest.mark.parametrize("text,name", [      # really heard by the speech model
    ("كفّل مشاركة شاشة.", "discord_stop_share"), ("اغفل المايك.", "discord_voice"),
    ("إلغاء كتب مايك Discord.", "discord_voice"), ("المقطع السادق.", "media_control"),
])
def test_misheard_commands(text, name):
    assert understand(text, INDEX).name == name


@pytest.mark.parametrize("text", ["لا تكتم المايك", "وش صار في الشير", "قفل البيت", "افتح البيت", "سولف لي شوي",
                                  "ادخل روم الديوانية وسو ديفن", "افتح فلورا"])
def test_never_guesses_wildly(text):
    assert understand(text, INDEX) is None


def test_power_always_asks_first():
    from astro_ai.core.permissions import Permission
    from astro_ai.core.tools import ToolRegistry
    from astro_ai.system.tools import register_system_tools
    r = ToolRegistry()
    register_system_tools(r)
    assert r.get("power_action").permission is Permission.CONFIRM


@pytest.mark.parametrize("text,name,args", [
    ("افتح مشاركة شاشة الشاشة الرئيسية.", "discord_share_screen", {"target": "screen"}),
    ("افتح مشاركة شاشة الشاشة رقم واحد.", "discord_share_screen", {"target": "screen 1"}),
    ("شير سكرين للشاشة الثانية", "discord_share_screen", {"target": "screen 2"}),
    ("شير سكرين", "discord_share_screen", {"target": "screen"}),
    ("شغل شير سكرين في الديسكورد", "discord_share_screen", {"target": "screen"}),
    ("افتح مشاركة شاشة في الديسكور.", "discord_share_screen", {"target": "screen"}),
    ("بنّد مشاركة الشاشة.", "discord_stop_share", {}),
    ("بفّي مشاركة الشاشة.", "discord_stop_share", {}),
    ("ادخل الروم الديوانية في Discord.", "discord_join_voice", {"channel": "الديوانية"}),
    ("خش روم الديوانية في الديسكورد", "discord_join_voice", {"channel": "الديوانية"}),
    ("انتقل إلى روم الاستراحة.", "discord_join_voice", {"channel": "الاستراحة"}),
    ("حطني Defend في الDiscord.", "discord_voice", {"action": "deafen"}),
    ("اطرد نوفا من روم الدسكورد.", "discord_disconnect_member", {"member": "نوفا"}),
    ("اترى نوفا من روم الدسكورد.", "discord_disconnect_member", {"member": "نوفا"}),
    ("طلع نوفا من الروم", "discord_disconnect_member", {"member": "نوفا"}),
    ("اطرد نوفا", "discord_disconnect_member", {"member": "نوفا"}),
    ("طلعني من الروم في الديسكورد", "discord_leave_voice", {}),
    ("اكتم نوفا", "discord_member_mute", {"member": "نوفا", "muted": True}),
    ("سو ميوت لنوفا في الروم", "discord_member_mute", {"member": "نوفا", "muted": True}),
    ("سوي ميوت على نوفا في الديسكورد", "discord_member_mute", {"member": "نوفا", "muted": True}),
    ("حط نوفا ميوت", "discord_member_mute", {"member": "نوفا", "muted": True}),
    ("اكتم نوفا للكل", "discord_member_mute", {"member": "نوفا", "muted": True, "everyone": True}),
    ("فك الميوت عن نوفا", "discord_member_mute", {"member": "نوفا", "muted": False}),
    ("شيل الميوت عن نوفا للكل", "discord_member_mute", {"member": "نوفا", "muted": False, "everyone": True}),
    ("فك الميوت", "discord_voice", {"action": "unmute"}),
    ("سو ميوت", "discord_voice", {"action": "mute"}),
    ("قلّل صوت ليان إلى عشرين.", "discord_member_volume", {"member": "ليان", "level": 20}),
    ("قلّ الصوت طارق لثلاثين.", "discord_member_volume", {"member": "طارق", "level": 30}),
    ("زيّد صوت طارق الى 50%", "discord_member_volume", {"member": "طارق", "level": 50}),
    ("وطي صوت نوفا", "discord_member_volume", {"member": "نوفا", "change": -20}),
    ("ارفع صوت نوفا شوي", "discord_member_volume", {"member": "نوفا", "change": 10}),
    ("علّ صوت نوفا على الآخر", "discord_member_volume", {"member": "نوفا", "level": 200}),
    ("خلي صوت نوفا في الروم 30%", "discord_member_volume", {"member": "نوفا", "level": 30}),
    ("قلّل، صوت نوفا في الروم إلى ثلاثين.", "discord_member_volume", {"member": "نوفا", "level": 30}),
    ("خلي صوت نوفا في Discord 200.", "discord_member_volume", {"member": "نوفا", "level": 200}),
])
def test_discord_as_people_say_it(text, name, args):
    call = understand(text, INDEX)
    assert call is not None and (call.name, call.args) == (name, args)


@pytest.mark.parametrize("text", ["اطرد نوفا من السيرفر", "اطرد الكل من الروم", "لا تطرد نوفا من الروم",
                                  "اطرد نوفا وطارق من الروم", "طلع نوفا", "لا تفتح مشاركة الشاشة", "بشير سكرين وسو ديفن",
                                  "وقف مشاركة الشاشة الثانية وافتح الأولى", "خل صوت اللعبة 30",
                                  "اكتم اللعبة", "نزل الصوت عشرين مرة", "اكتم الكل", "وطي صوت الأغنية", "نوفا"])
def test_discord_never_guessed(text):
    assert understand(text, INDEX) is None
