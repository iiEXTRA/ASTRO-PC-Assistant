"""Gemini model fallback and error classification (no network)."""
import pytest

from astro_ai.brain import llm
from astro_ai.brain.llm import GeminiProvider, LLMError, _friendly, rank_flash_models


def test_rank_flash_models_newest_first_lite_last():
    names = ["models/gemini-2.5-flash", "models/gemini-3.5-flash-lite", "models/gemini-3.6-flash",
             "models/gemini-3.1-flash-image", "models/gemini-omni-flash-preview", "models/gemini-3.8-flash",
             "models/gemini-3.5-pro"]
    assert rank_flash_models(names) == ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-2.5-flash",
                                        "gemini-3.5-flash-lite"]


@pytest.mark.parametrize("msg,code", [
    ("404 NOT_FOUND. models/x is not found for API version v1", "model_not_found"),
    ("503 UNAVAILABLE. This model is currently experiencing high demand", "model_busy"),
    ("504 DEADLINE_EXCEEDED. Deadline expired", "model_busy"),
    ("400 API key not valid", "invalid_api_key"),
    ("429 RESOURCE_EXHAUSTED", "quota_exceeded"),
    ("[Errno 11001] getaddrinfo failed", "network_error"),
])
def test_friendly_codes(msg, code):
    assert _friendly(Exception(msg)) == code


def test_redact_hides_keys():
    assert "AIza" not in llm._redact("bad key AIzaSyA1234567890abcdefghijklmnop")



def _provider(model, catalog):
    p = object.__new__(GeminiProvider)
    p._model = model
    p._candidates = lambda: catalog
    return p


@pytest.fixture(autouse=True)
def _clean_cache():
    llm._unavailable.clear()
    yield
    llm._unavailable.clear()


def test_falls_back_and_marks_retired_model():
    p = _provider("gemini-old", ["gemini-3.8-flash", "gemini-3.6-flash"])
    calls = []

    def fn(model):
        calls.append(model)
        if model == "gemini-old":
            raise Exception("404 NOT_FOUND is not found")
        if model == "gemini-3.8-flash":
            raise Exception("503 UNAVAILABLE high demand")
        return "ok"

    assert p.call(fn) == "ok"
    assert calls == ["gemini-old", "gemini-3.8-flash", "gemini-3.6-flash"]
    assert p.model == "gemini-3.6-flash"
    assert llm._unavailable["gemini-old"][0] == float("inf")

    # Next command: the retired model is skipped without spending a request.
    calls.clear()
    p2 = _provider("gemini-old", ["gemini-3.8-flash", "gemini-3.6-flash"])
    assert p2.call(fn) == "ok"
    assert calls == ["gemini-3.6-flash"]


def test_no_fallback_for_bad_key():
    p = _provider("gemini-3.6-flash", ["gemini-3.5-flash"])
    calls = []

    def fn(model):
        calls.append(model)
        raise Exception("API key not valid")

    with pytest.raises(LLMError, match="invalid_api_key"):
        p.call(fn)
    assert calls == ["gemini-3.6-flash"]


def test_slow_failures_are_capped():
    p = _provider("a", ["b", "c", "d", "e"])
    calls = []

    def fn(model):
        calls.append(model)
        raise Exception("503 UNAVAILABLE")

    with pytest.raises(LLMError, match="model_busy"):
        p.call(fn)
    assert calls == ["a", "b", "c"]


def test_daily_limit_skips_model_until_reset():
    p = _provider("gemini-3.6-flash", ["gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"])
    calls = []

    def fn(model):
        calls.append(model)
        if model != "gemini-3.5-flash-lite":
            raise Exception("429 RESOURCE_EXHAUSTED quota {'retryDelay': '37258s'}")
        return "ok"

    assert p.call(fn) == "ok"
    assert calls == ["gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"]
    until, code = llm._unavailable["gemini-3.6-flash"]
    assert code == "quota_exceeded" and until != float("inf")
    assert until - __import__("time").time() > 37000

    calls.clear()
    assert _provider("gemini-3.6-flash", ["gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"]).call(fn) == "ok"
    assert calls == ["gemini-3.5-flash-lite"]


def test_all_limited_reports_quota():
    p = _provider("a", ["a", "b"])

    def fn(model):
        raise Exception("429 RESOURCE_EXHAUSTED")

    with pytest.raises(LLMError, match="quota_exceeded"):
        p.call(fn)
    with pytest.raises(LLMError, match="quota_exceeded"):
        _provider("a", ["a", "b"]).call(fn)

def test_fallback_order_prefers_default_then_established_models():
    from astro_ai.brain.llm import fallback_order
    ranked = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-2.5-flash",
              "gemini-3.5-flash-lite"]
    assert fallback_order(ranked, "gemini-3.6-flash") == [
        "gemini-3.6-flash", "gemini-3.5-flash", "gemini-2.5-flash", "gemini-3.5-flash-lite",
        "gemini-3.8-flash"]



def test_friendly_uses_http_status_not_digits_in_text():
    class APIError(Exception):
        def __init__(self, code, msg):
            super().__init__(msg)
            self.code = code

    # A 429 whose retry delay contains "403" must not look like a bad key.
    assert _friendly(APIError(429, "RESOURCE_EXHAUSTED retryDelay: '24037s'")) == "quota_exceeded"
    assert _friendly(APIError(400, "API key not valid. Please pass a valid API key.")) == "invalid_api_key"
    assert _friendly(APIError(403, "PERMISSION_DENIED")) == "invalid_api_key"
    assert _friendly(APIError(503, "UNAVAILABLE")) == "model_busy"


def test_cooldowns_survive_restart(tmp_path):
    import time as _t
    state = tmp_path / "model_state.json"
    llm.set_state_file(state)
    try:
        llm._mark_unavailable("gemini-old", "model_not_found", "")
        llm._mark_unavailable("gemini-3.6-flash", "quota_exceeded", "retryDelay': '3600s'")
        llm._unavailable.clear()                      # "restart"
        llm.set_state_file(state)
        assert llm._unavailable["gemini-old"][0] == float("inf")
        assert llm._unavailable["gemini-3.6-flash"][0] > _t.time() + 3000
    finally:
        llm.set_state_file(None)
        llm._unavailable.clear()


def test_expired_cooldowns_are_not_restored(tmp_path):
    import json, time as _t
    state = tmp_path / "model_state.json"
    state.write_text(json.dumps({"unavailable": {"gemini-x": [_t.time() - 5, "quota_exceeded"]}}))
    llm.set_state_file(state)
    try:
        assert "gemini-x" not in llm._unavailable
    finally:
        llm.set_state_file(None)


def test_slow_model_is_raced_by_the_next_one(monkeypatch):
    import threading
    import time
    from astro_ai.brain import llm
    monkeypatch.setattr(llm, "HEDGE_AFTER_S", 0.2)
    monkeypatch.setattr(llm, "_unavailable", {})
    p = object.__new__(llm.GeminiProvider)
    p._model, p._candidates = "gemini-a-flash", lambda: ["gemini-a-flash", "gemini-b-flash"]
    release = threading.Event()

    def fn(model):
        if model == "gemini-a-flash":
            release.wait(5)
            return "slow"
        return "fast"
    t = time.monotonic()
    assert p.call(fn) == "fast" and time.monotonic() - t < 2
    release.set()
    assert p._model == "gemini-b-flash"


def test_gemini_answer_is_parsed_and_kept_for_the_next_round():
    from astro_ai.brain.llm import parse_reply
    data = {"candidates": [{"content": {"parts": [
        {"text": "hmm", "thought": True},
        {"functionCall": {"name": "set_volume", "args": {"level": 5}}, "thoughtSignature": "abc"}]}}]}
    reply, content = parse_reply(data)
    assert reply.calls[0].name == "set_volume" and reply.calls[0].args == {"level": 5} and reply.text == ""
    assert content["role"] == "model" and content["parts"][1]["thoughtSignature"] == "abc"
