import threading

import pytest

from astro_ai.core.executor import Executor
from astro_ai.core.permissions import PermissionManager
from astro_ai.core.secrets import SecretStore
from astro_ai.core.storage import Storage
from astro_ai.core.tools import (Permission, Tool, ToolContext, ToolRegistry, ToolResult,
                                 ValidationError, validate_args)

SCHEMA = {"type": "object",
          "properties": {"name": {"type": "string"},
                         "level": {"type": "integer", "minimum": 0, "maximum": 100},
                         "mode": {"type": "string", "enum": ["a", "b"]}},
          "required": ["name"]}


def ctx():
    return ToolContext(command_id=None, cancel=threading.Event())


# ------------------------------------------------------------ validation --
def test_validate_accepts_and_coerces():
    assert validate_args(SCHEMA, {"name": " Discord ", "level": 40.0}) == {"name": "Discord", "level": 40}
    assert validate_args(SCHEMA, {"name": "x", "level": "35"})["level"] == 35


@pytest.mark.parametrize("args,msg", [
    ({}, "missing"),
    ({"name": "x", "evil": "rm -rf"}, "unknown parameter"),
    ({"name": "x", "level": 150}, "<= 100"),
    ({"name": "x", "level": True}, "integer"),
    ({"name": "x", "mode": "c"}, "one of"),
    ("not a dict", "object"),
])
def test_validate_rejects(args, msg):
    with pytest.raises(ValidationError, match=msg):
        validate_args(SCHEMA, args)


# -------------------------------------------------------------- executor --
def make_exec(tool, perms=None, storage=None):
    reg = ToolRegistry()
    reg.register(tool)
    return Executor(reg, perms or PermissionManager(), storage)


def test_executor_runs_safe_tool_and_reports_steps():
    calls = []
    tool = Tool("echo", "d", SCHEMA, lambda a, c: (calls.append(a), ToolResult(True, "ok", verified=True))[1])
    steps = []
    r = make_exec(tool).run("echo", {"name": "hi"}, ctx(), 1, steps.append)
    assert r.ok and calls == [{"name": "hi"}]
    assert [s.status for s in steps] == ["running", "ok"]


def test_executor_unknown_tool_and_bad_args_never_run():
    ran = []
    tool = Tool("echo", "d", SCHEMA, lambda a, c: ran.append(1) or ToolResult(True, "ok"))
    ex = make_exec(tool)
    assert not ex.run("shell", {"cmd": "format c:"}, ctx(), 1).ok
    assert not ex.run("echo", {"name": "x", "cmd": "x"}, ctx(), 2).ok
    assert ran == []


def test_executor_unverified_and_crash():
    t1 = Tool("u", "d", SCHEMA, lambda a, c: ToolResult(True, "started", verified=None))
    steps = []
    make_exec(t1).run("u", {"name": "x"}, ctx(), 1, steps.append)
    assert steps[-1].status == "unverified"

    def boom(a, c):
        raise RuntimeError("kaboom")
    r = make_exec(Tool("b", "d", SCHEMA, boom)).run("b", {"name": "x"}, ctx(), 1)
    assert not r.ok and "kaboom" in r.message


def test_confirm_tool_waits_for_user():
    perms = PermissionManager(timeout_s=5)
    asked = []

    def ask(prompt, level):
        asked.append((prompt, level))
        threading.Timer(0.1, perms.answer, args=(False,)).start()

    perms.set_ask_callback(ask)
    ran = []
    tool = Tool("del", "d", SCHEMA, lambda a, c: ran.append(1) or ToolResult(True, "deleted"),
                permission=Permission.CONFIRM, confirm_text=lambda a: f"Delete {a['name']}?")
    r = make_exec(tool, perms).run("del", {"name": "file.txt"}, ctx(), 1)
    assert asked == [("Delete file.txt?", Permission.CONFIRM)]
    assert not r.ok and ran == []

    perms.set_ask_callback(lambda p, l: threading.Timer(0.1, perms.answer, args=(True,)).start())
    assert make_exec(tool, perms).run("del", {"name": "f"}, ctx(), 1).ok
    assert ran == [1]


def test_confirm_without_ui_is_denied():
    tool = Tool("del", "d", SCHEMA, lambda a, c: ToolResult(True, "x"), permission=Permission.ADMIN)
    assert not make_exec(tool, PermissionManager(ask=None)).run("del", {"name": "x"}, ctx(), 1).ok


# --------------------------------------------------------- storage/secret --
def test_storage_settings_history_and_log(tmp_path):
    s = Storage(tmp_path / "t.db")
    assert s.get("hotkey.combo") == "Ctrl+Shift+Backspace"  # default
    s.set("hotkey.combo", "Alt+Space")
    assert s.get("hotkey.combo") == "Alt+Space"
    cid = s.add_command("voice", "افتح ديسكورد")
    s.log_action(cid, "launch_app", {"name": "Discord"}, "ok", "running")
    s.finish_command(cid, "تم", "ok")
    h = s.recent_commands(1)[0]
    assert (h.text, h.reply, h.status) == ("افتح ديسكورد", "تم", "ok")
    assert s.actions_for(cid)[0]["args"] == {"name": "Discord"}
    s.close()


def test_secret_is_encrypted_at_rest(tmp_path):
    s = Storage(tmp_path / "t.db")
    sec = SecretStore(s)
    sec.set("gemini_api_key", "AIzaSyTEST-not-real-1234")
    assert sec.get("gemini_api_key") == "AIzaSyTEST-not-real-1234"
    assert b"AIzaSyTEST" not in s.get_secret_blob("gemini_api_key")
    assert sec.hint("gemini_api_key").endswith("1234") and "AIza" not in sec.hint("gemini_api_key")
    sec.set("gemini_api_key", "")
    assert not sec.has("gemini_api_key")
    s.close()
