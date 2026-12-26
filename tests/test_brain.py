"""Orchestrator loop with a scripted fake LLM (no network)."""
import threading

from astro_ai.brain.llm import LLMError, LLMProvider, LLMReply, LLMSession, ToolCall
from astro_ai.brain.orchestrator import Orchestrator
from astro_ai.core.executor import Executor
from astro_ai.core.permissions import PermissionManager
from astro_ai.core.tools import Tool, ToolRegistry, ToolResult

SCHEMA = {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}


class ScriptedSession(LLMSession):
    def __init__(self, script, log):
        self.script = list(script)
        self.log = log

    def send_user(self, text):
        self.log.append(("user", text))
        return self.script.pop(0)

    def send_tool_results(self, outcomes):
        self.log.append(("results", [o.payload for o in outcomes]))
        return self.script.pop(0)


class ScriptedProvider(LLMProvider):
    def __init__(self, script):
        self.script = script
        self.log = []
        self.histories = []

    def open_session(self, system, tools, history):
        self.histories.append(list(history))
        assert any(t["name"] == "launch_app" for t in tools)
        return ScriptedSession(self.script, self.log)


def build(script, handler, quick=False):
    reg = ToolRegistry()
    reg.register(Tool("launch_app", "open", SCHEMA, handler, label=lambda a: f"Open {a['name']}"))
    provider = ScriptedProvider(script)
    orch = Orchestrator(lambda: provider, Executor(reg, PermissionManager(), None), quick_replies=quick)
    return orch, provider


def test_multi_step_command_executes_in_order_and_replies():
    opened = []

    def handler(a, c):
        opened.append(a["name"])
        return ToolResult(True, f"{a['name']} is running", verified=True)

    orch, provider = build([
        LLMReply(calls=[ToolCall("1", "launch_app", {"name": "Discord"}),
                        ToolCall("2", "launch_app", {"name": "Steam"})]),
        LLMReply(text="تم، فتحت ديسكورد وستيم"),
    ], handler)
    steps = []
    r = orch.handle("افتح ديسكورد وستيم", 1, threading.Event(), steps.append)
    assert opened == ["Discord", "Steam"]
    assert r.status == "ok" and r.reply == "تم، فتحت ديسكورد وستيم"
    assert [s.label for s in r.steps] == ["Open Discord", "Open Steam"]
    assert provider.log[1][1][0]["ok"] is True


def test_failed_tool_makes_partial_status_and_is_reported_to_llm():
    def handler(a, c):
        if a["name"] == "Nope":
            return ToolResult(False, "no installed app matches 'Nope'")
        return ToolResult(True, "ok", verified=True)

    orch, provider = build([
        LLMReply(calls=[ToolCall(None, "launch_app", {"name": "Discord"}),
                        ToolCall(None, "launch_app", {"name": "Nope"})]),
        LLMReply(text="Opened Discord, but Nope is not installed."),
    ], handler)
    r = orch.handle("open discord and nope", 1, threading.Event())
    assert r.status == "partial"
    assert provider.log[1][1][1]["ok"] is False


def test_history_is_passed_to_next_command():
    orch, provider = build([LLMReply(text="hi"), LLMReply(text="again")], lambda a, c: ToolResult(True, "x"))
    orch.handle("hello", 1, threading.Event())
    orch.handle("and now?", 2, threading.Event())
    assert provider.histories[1] == [("hello", "hi")]


def test_cancel_stops_before_next_tool():
    cancel = threading.Event()
    ran = []

    def handler(a, c):
        ran.append(a["name"])
        cancel.set()
        return ToolResult(False, "cancelled")

    orch, _ = build([LLMReply(calls=[ToolCall(None, "launch_app", {"name": "A"}),
                                     ToolCall(None, "launch_app", {"name": "B"})])], handler)
    r = orch.handle("x", 1, cancel)
    assert r.status == "cancelled" and ran == ["A"]


def test_llm_error_is_returned_as_code():
    def factory():
        raise LLMError("missing_api_key")
    orch = Orchestrator(factory, Executor(ToolRegistry(), PermissionManager(), None))
    r = orch.handle("x", 1, threading.Event())
    assert r.status == "error" and r.error_code == "missing_api_key"


def test_runaway_tool_loop_is_capped():
    script = [LLMReply(calls=[ToolCall(None, "launch_app", {"name": "A"})]) for _ in range(10)]
    orch, _ = build(script, lambda a, c: ToolResult(True, "ok", verified=True))
    orch.max_steps = 3
    r = orch.handle("x", 1, threading.Event())
    assert r.error_code == "too_many_steps"


def test_should_speak_rules():
    from astro_ai.brain.orchestrator import CommandResult
    from astro_ai.core.executor import Step
    from astro_ai.ui.bridge import should_speak

    ok = CommandResult("Opened Discord", "ok", [Step(0, "launch_app", "Discord", "ok", "")])
    unverified = CommandResult("Not sure", "ok", [Step(0, "launch_app", "X", "unverified", "")])
    answer = CommandResult("I can open apps", "ok", [])
    error = CommandResult("", "error", [], error_code="network_error")
    cancelled = CommandResult("", "cancelled", [])

    assert should_speak(ok, True)
    assert not should_speak(ok, False)          # silent: action succeeded
    assert should_speak(unverified, False)      # user must hear it
    assert should_speak(answer, False)          # a question's answer
    assert should_speak(error, False)
    assert not should_speak(cancelled, True)


def test_successful_actions_answer_without_a_second_ai_round():
    script = [LLMReply(calls=[ToolCall("1", "launch_app", {"name": "Discord"})]),
              LLMReply(text="should not be asked")]
    orch, provider = build(script, lambda a, c: ToolResult(True, "ok", verified=True), quick=True)
    r = orch.handle("افتح ديسكورد", 1, threading.Event())
    assert r.status == "ok" and r.reply == "تم."
    assert [k for k, _ in provider.log] == ["user"]   # no second AI round


def test_unverified_or_failed_actions_still_ask_the_ai():
    from astro_ai.brain.orchestrator import quick_reply
    call = ToolCall("1", "launch_app", {"name": "X"})
    assert quick_reply("افتح", [(call, ToolResult(True, "ok", verified=None))], ["Open X"]) is None
    assert quick_reply("افتح", [(call, ToolResult(False, "no"))], ["Open X"]) is None
    info = ToolCall("2", "audio_status", {})
    assert quick_reply("كم الصوت", [(info, ToolResult(True, "50%", verified=True))], ["Check audio"]) is None
    assert quick_reply("لون", [(call, ToolResult(True, "ok", verified=True))], [{"ar": "إضاءة أبيض", "en": "x"}]) \
        == "تم، إضاءة أبيض."


def test_simple_command_runs_without_the_ai():
    def handler(a, c):
        return ToolResult(True, "ok", verified=True)

    orch, provider = build([], handler, quick=True)
    orch._local = lambda text: ToolCall(None, "launch_app", {"name": "Steam"})
    r = orch.handle("افتح ستيم", 1, threading.Event())
    assert r.status == "ok" and r.reply == "تم." and provider.log == []


def test_failed_local_command_is_handed_to_the_ai_with_the_reason():
    orch, provider = build([LLMReply(text="ما لقيته")], lambda a, c: ToolResult(False, "not installed"), quick=True)
    orch._local = lambda text: ToolCall(None, "launch_app", {"name": "Steam"})
    r = orch.handle("افتح ستيم", 1, threading.Event())
    assert r.reply == "ما لقيته" and "not installed" in provider.log[0][1]


def test_unconfirmed_local_command_is_not_called_done():
    orch, _ = build([], lambda a, c: ToolResult(True, "sent", verified=None), quick=True)
    orch._local = lambda text: ToolCall(None, "launch_app", {"name": "Steam"})
    assert "ما قدرت أتأكد" in orch.handle("افتح ستيم", 1, threading.Event()).reply


def test_done_is_never_said_when_everything_failed():
    """The AI once answered "تم، نقلت لك كلاود" after the only step had failed."""
    orch, _ = build([LLMReply(calls=[ToolCall("1", "launch_app", {"name": "Claude"})]), LLMReply(text="تم، فتحت لك كلاود")],
                    lambda a, c: ToolResult(False, "no such app"))
    r = orch.handle("افتح كلاود", 1, threading.Event())
    assert r.status == "failed" and "ما ضبطت" in r.reply and "تم" not in r.reply.split()


def test_done_without_doing_anything_is_sent_back_once():
    ran = []
    orch, provider = build([LLMReply(text="تم، فتحت لك ستيم"),
                            LLMReply(calls=[ToolCall("1", "launch_app", {"name": "Steam"})]), LLMReply(text="تم، فتحته")],
                           lambda a, c: ran.append(a["name"]) or ToolResult(True, "ok", verified=True))
    assert orch.handle("افتح ستيم", 1, threading.Event()).reply == "تم، فتحته" and ran == ["Steam"]
    orch, _ = build([LLMReply(text="تم"), LLMReply(text="تم")], lambda a, c: ToolResult(True, "ok"))
    assert orch.handle("افتح ستيم", 1, threading.Event()).status == "failed"


def test_honest_and_casual_answers_are_left_alone():
    from astro_ai.brain.orchestrator import claims_done
    assert claims_done("تم، فتحته") and claims_done("Done, opened it")
    for t in ("ما قدرت أفتحه", "هلا والله", "تمام، وش تبي؟", "ما لقيت البرنامج"):
        assert not claims_done(t)
