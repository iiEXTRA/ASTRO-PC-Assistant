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
    "طف الجهاز", "وطي صوت الديسكورد", "نزل الصوت 20", "ارفع الصوت إلى 140",
    "انقل فوتوشوب للشاشة الثانية", "حط ديسكورد يمين الشاشة", "حط ديسكورد يمين", "انقل ديسكورد للشاشة الكبيرة",
    "انقل ديسكورد للشاشة الثانية وافتح ستيم",
    "افتح OBS Studio", "وقف", "ثيم زحل", "", "شغل طلال مداح",
])
def test_doubtful_commands_go_to_the_ai(text):
    assert understand(text, INDEX) is None
