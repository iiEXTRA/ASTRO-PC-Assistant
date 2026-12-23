"""Provider-agnostic LLM interface + the Gemini implementation.

A provider opens a *session* for one user command. The session hides
provider specifics (Gemini keeps "thought signatures" inside its own content
objects, for example), so the orchestrator only deals with:
  send_user(text) -> LLMReply
  send_tool_results([...]) -> LLMReply
Adding Ollama later = one more class implementing LLMProvider.
"""
from __future__ import annotations

import json
import logging
import queue
import re
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)

# Errors after which another model is worth trying (model retired, overloaded, or
# rate-limited: free-tier limits are per model).
FALLBACK_CODES = {"model_not_found", "model_busy", "quota_exceeded"}
MAX_BUSY = 3        # slow failures (timeouts / overload) allowed per request
MAX_ATTEMPTS = 6    # fast failures (404 / 429) are cheap, but still bounded
BUSY_COOLDOWN_S = 60.0
_FLASH_RE = re.compile(r"^(?:models/)?gemini-(\d+(?:\.\d+)?)-flash(-lite)?$")
# model -> (unavailable until [time.time()], reason code). Retired models never come back
# this run; rate-limited ones come back when Google says the quota resets.
_unavailable: dict[str, tuple[float, str]] = {}
_catalog: list[str] | None = None
_no_thinking_option: set[str] = set()   # models that answered 400 to thinking_level
_catalog_at = 0.0
CATALOG_TTL_S = 24 * 3600
_lock = threading.Lock()
# Persisted between runs (set by the app), so a restart does not re-try every model whose
# daily quota is used up or that Google retired: that cost 3-4 s on each first command.
_state_file: Path | None = None


def set_state_file(path) -> None:
    """Remember model cooldowns and the model catalog in this JSON file."""
    global _state_file, _catalog, _catalog_at
    _state_file = Path(path) if path else None
    if _state_file is None or not _state_file.exists():
        return
    try:
        data = json.loads(_state_file.read_text(encoding="utf-8"))
        now = time.time()
        for model, (until, code) in (data.get("unavailable") or {}).items():
            until = float("inf") if until is None else float(until)
            if until > now:
                _unavailable[model] = (until, str(code))
        at = float(data.get("catalog_at") or 0)
        if data.get("catalog") and now - at < CATALOG_TTL_S:
            _catalog, _catalog_at = list(data["catalog"]), at
    except Exception as exc:
        log.warning("could not read model state: %s", exc)


def _save_state() -> None:
    if _state_file is None:
        return
    try:
        data = {"unavailable": {m: [None if u == float("inf") else u, c] for m, (u, c) in _unavailable.items()},
                "catalog": _catalog, "catalog_at": _catalog_at}
        _state_file.write_text(json.dumps(data), encoding="utf-8")
    except Exception as exc:
        log.warning("could not save model state: %s", exc)


def _retry_after(msg: str) -> float | None:
    m = re.search(r"retryDelay'?\"?\s*:\s*'?\"?(\d+(?:\.\d+)?)s", msg)
    return float(m.group(1)) if m else None


def _mark_unavailable(model: str, code: str, msg: str) -> None:
    if code == "model_not_found":
        until = float("inf")
    elif code == "quota_exceeded":
        until = time.time() + (_retry_after(msg) or 60.0)
    else:
        until = time.time() + BUSY_COOLDOWN_S
    _unavailable[model] = (until, code)
    _save_state()


def _is_unavailable(model: str) -> bool:
    entry = _unavailable.get(model)
    if entry and entry[0] > time.time():
        return True
    _unavailable.pop(model, None)
    return False


def rank_flash_models(names: list[str]) -> list[str]:
    """Plain 'gemini-X-flash' models newest first, then '-lite' newest first.
    Image/preview/experimental variants are skipped."""
    full, lite = [], []
    for n in names:
        m = _FLASH_RE.match(n)
        if not m:
            continue
        short = n.removeprefix("models/")
        (lite if m.group(2) else full).append((float(m.group(1)), short))
    return [n for _, n in sorted(full, reverse=True)] + [n for _, n in sorted(lite, reverse=True)]


def fallback_order(ranked: list[str], preferred: str) -> list[str]:
    """Order to try models in: the tested default, then established models
    (same version or older, newest first), then newer ones last, because brand-new
    releases are the ones most often overloaded."""
    def version(name: str) -> float:
        m = _FLASH_RE.match(name)
        return float(m.group(1)) if m else 0.0

    pv = version(preferred)
    head = [preferred] if preferred in ranked else []
    if preferred.endswith("-lite"):
        # A fast "lite" default (2026-12-05: 3.1-flash-lite answers in ~1 s, 3.5-flash-lite in
        # 1-5 s): fall back to other lite models first, the slower full Flash models last.
        lites = [m for m in ranked if m.endswith("-lite") and m != preferred]
        fulls = [m for m in ranked if not m.endswith("-lite")]
        return (head + [m for m in lites if version(m) <= pv] + [m for m in lites if version(m) > pv]
                + fulls)
    older = [m for m in ranked if m != preferred and version(m) <= pv]
    newer = [m for m in ranked if m != preferred and version(m) > pv]
    return head + older + newer


@dataclass
class ToolCall:
    id: str | None
    name: str
    args: dict[str, Any]


@dataclass
class LLMReply:
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)


@dataclass
class ToolOutcome:
    call: ToolCall
    payload: dict[str, Any]


class LLMError(RuntimeError):
    """Raised with a short, user-presentable reason (no secrets inside)."""


class LLMSession(ABC):
    @abstractmethod
    def send_user(self, text: str) -> LLMReply: ...

    @abstractmethod
    def send_tool_results(self, outcomes: list[ToolOutcome]) -> LLMReply: ...


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    def open_session(self, system: str, tools: list[dict[str, Any]],
                     history: list[tuple[str, str]]) -> LLMSession: ...


# ---------------------------------------------------------------- Gemini ----
API = "https://generativelanguage.googleapis.com/v1beta"
HEDGE_AFTER_S = 2.5     # no answer yet: ask the next model too and take whichever is first
_http_client = None
_http_lock = threading.Lock()
_last_used = 0.0


class APIError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def _http():
    """One HTTP client for the whole run: the connection to Google stays open, so a command does
    not pay for a new TLS handshake. (The google-genai SDK took 3-12 s just to import.)"""
    global _http_client
    with _http_lock:
        if _http_client is None:
            import httpx

            _http_client = httpx.Client(limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=240))
        return _http_client


def _request(method: str, path: str, api_key: str, timeout_s: float, body: dict | None = None,
             params: dict | None = None) -> dict:
    global _last_used
    # the key travels in a header, never in the URL (URLs end up in logs)
    r = _http().request(method, f"{API}/{path}", json=body, params=params, timeout=timeout_s,
                        headers={"x-goog-api-key": api_key})
    _last_used = time.time()
    if r.status_code >= 400:
        raise APIError(r.status_code, f"{r.status_code} {r.text[:2000]}")
    return r.json()


class GeminiProvider(LLMProvider):
    name = "gemini"
    cancel: threading.Event | None = None    # set by the orchestrator: stop waiting when the user cancels

    def __init__(self, api_key: str, model: str, timeout_s: float = 12.0):
        if not api_key:
            raise LLMError("missing_api_key")
        self._key = api_key
        self._model = model
        self._timeout = timeout_s

    @property
    def model(self) -> str:
        return self._model

    def open_session(self, system, tools, history):
        return _GeminiSession(self, system, tools, history)

    def warm(self) -> None:
        """Open the connection (and learn the model list) before the user finishes speaking."""
        if _catalog is None or time.time() - _catalog_at > CATALOG_TTL_S:
            self._candidates()
        elif time.time() - _last_used > 60:
            _request("GET", "models", self._key, 6.0, params={"pageSize": 1})

    def _list_models(self) -> list[str]:
        names, token = [], None
        for _ in range(10):
            params = {"pageSize": 200, **({"pageToken": token} if token else {})}
            data = _request("GET", "models", self._key, 8.0, params=params)
            names += [m["name"] for m in data.get("models", [])
                      if "generateContent" in m.get("supportedGenerationMethods", [])]
            token = data.get("nextPageToken")
            if not token:
                break
        return names

    def _candidates(self) -> list[str]:
        global _catalog, _catalog_at
        from ..config import DEFAULTS
        default = DEFAULTS["ai.model"]
        with _lock:
            if _catalog and _catalog[0] != default and default in _catalog:
                _catalog = fallback_order(rank_flash_models(_catalog), default)
            if _catalog is None or time.time() - _catalog_at > CATALOG_TTL_S:
                _catalog = fallback_order(rank_flash_models(self._list_models()), default)
                _catalog_at = time.time()
                _save_state()
            return list(_catalog)

    def _order(self) -> list[str]:
        try:
            others = self._candidates()
        except Exception as exc:  # listing failed (offline?): only the chosen model
            log.warning("could not list Gemini models: %s", _redact(str(exc))[:200])
            others = []
        return [self._model] + [m for m in others if m != self._model]

    def call(self, fn: Callable[[str], Any]) -> Any:
        """Run fn(model). A retired, overloaded or rate-limited model is skipped (and remembered
        as such) in favour of the next Flash model the key can use. A model that is merely slow
        gets a second one started next to it: the first answer wins. fn only asks for an answer
        (tools run later), so asking twice can never do anything twice."""
        order = [self._model]
        expanded = False
        if _is_unavailable(self._model):
            order, expanded = self._order(), True
        answers: queue.Queue = queue.Queue()
        running: dict[str, float] = {}
        busy = attempts = i = 0
        last_code: str | None = None

        def ask(model: str) -> None:
            try:
                answers.put((model, fn(model), None))
            except Exception as exc:
                answers.put((model, None, exc))

        def start_next() -> bool:
            nonlocal order, expanded, i, attempts
            while attempts < MAX_ATTEMPTS:
                if i >= len(order):
                    if expanded:
                        return False
                    order, expanded, i = self._order(), True, 0
                    continue
                model = order[i]
                i += 1
                if model in running or _is_unavailable(model):
                    continue
                attempts += 1
                running[model] = time.monotonic()
                threading.Thread(target=ask, args=(model,), name="gemini", daemon=True).start()
                return True
            return False

        if not start_next():
            raise LLMError(_unavailable.get(self._model, (0, "quota_exceeded"))[1])
        hedge_at = time.monotonic() + HEDGE_AFTER_S
        while True:
            if self.cancel is not None and self.cancel.is_set():
                raise LLMError("cancelled")
            try:
                model, result, exc = answers.get(timeout=0.1)
            except queue.Empty:
                if hedge_at and time.monotonic() >= hedge_at:
                    hedge_at = 0.0
                    if len(running) == 1:
                        start_next()
                continue
            running.pop(model, None)
            if exc is None:
                for slow, since in running.items():   # it lost by seconds: skip it for a minute
                    if time.monotonic() - since >= HEDGE_AFTER_S:
                        _mark_unavailable(slow, "model_busy", "")
                if model != self._model:
                    log.warning("Gemini answered with fallback model %s", model)
                    self._model = model  # the rest of this command stays on it
                return result
            code = _friendly(exc)
            msg = _redact(str(exc))
            log.warning("Gemini %s failed: %s", model, msg[:300])
            if code in FALLBACK_CODES:
                _mark_unavailable(model, code, msg)
                last_code = code
                busy += code == "model_busy"
                if busy < MAX_BUSY and start_next():
                    continue
            else:
                last_code = code
            if not running:
                raise LLMError(last_code) from exc

    def generate(self, model: str, body: dict) -> dict:
        return _request("POST", f"models/{model}:generateContent", self._key, self._timeout, body)

    def test_connection(self) -> str:
        """Tiny request used by Settings → 'Test'. Returns the model name that answered."""
        body = {"contents": [{"role": "user", "parts": [{"text": "ping"}]}]}
        self.call(lambda m: self.generate(m, body))
        return self._model


class _GeminiSession(LLMSession):
    def __init__(self, provider: GeminiProvider, system: str, tools, history):
        self._p = provider
        self._body: dict[str, Any] = {"systemInstruction": {"parts": [{"text": system}]}}
        if tools:
            self._body["tools"] = [{"functionDeclarations": [
                {"name": d["name"], "description": d["description"], "parametersJsonSchema": d["parameters"]}
                for d in tools]}]
        self._contents: list[dict] = []
        for user_text, reply in history:
            self._contents.append({"role": "user", "parts": [{"text": user_text}]})
            self._contents.append({"role": "model", "parts": [{"text": reply}]})

    def _generate(self) -> LLMReply:
        contents = list(self._contents)

        def gen(m: str) -> dict:
            cfg: dict[str, Any] = {"temperature": 0.2}
            # Gemini 3 models "think" before answering; picking tools needs very little of it and
            # minimal thinking answers faster. Models that reject the option get the plain config.
            if m.startswith("gemini-3") and m not in _no_thinking_option:
                try:
                    return self._p.generate(m, {**self._body, "contents": contents, "generationConfig": {
                        **cfg, "thinkingConfig": {"thinkingLevel": "minimal"}}})
                except APIError as exc:
                    if exc.code != 400 or "api key" in str(exc).lower():
                        raise
                    _no_thinking_option.add(m)
                    log.info("Gemini %s does not take a thinking level; using the plain request", m)
            return self._p.generate(m, {**self._body, "contents": contents, "generationConfig": cfg})

        reply, content = parse_reply(self._p.call(gen))
        self._contents.append(content)   # untouched: it carries the model's thought signatures
        return reply

    def send_user(self, text: str) -> LLMReply:
        self._contents.append({"role": "user", "parts": [{"text": text}]})
        return self._generate()

    def send_tool_results(self, outcomes: list[ToolOutcome]) -> LLMReply:
        parts = []
        for o in outcomes:
            fr: dict[str, Any] = {"name": o.call.name, "response": o.payload}
            if o.call.id:
                fr["id"] = o.call.id
            parts.append({"functionResponse": fr})
        self._contents.append({"role": "user", "parts": parts})
        return self._generate()


def parse_reply(data: dict) -> tuple[LLMReply, dict]:
    """Gemini's JSON answer -> (reply, the content object to send back next round)."""
    content = ((data.get("candidates") or [{}])[0] or {}).get("content") or {}
    parts = content.get("parts") or []
    if not parts:
        raise LLMError("ai_error: empty response from Gemini")
    calls = [ToolCall(id=p["functionCall"].get("id"), name=p["functionCall"].get("name", ""),
                      args=dict(p["functionCall"].get("args") or {})) for p in parts if "functionCall" in p]
    # Skip the model's internal reasoning parts; only the answer is spoken.
    text = "" if calls else "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    return LLMReply(text=text, calls=calls), {"role": "model", **content}


def _friendly(exc: Exception) -> str:
    """Map SDK / network errors to short reasons. Never include the API key."""
    msg = str(exc)
    low = msg.lower()
    # Prefer the real HTTP status from the SDK: matching "403" in the text misfired on
    # quota errors whose retryDelay happened to contain those digits (e.g. '24037s').
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        if code == 429:
            return "quota_exceeded"
        if code == 404:
            return "model_not_found"
        if code in (500, 502, 503, 504):
            return "model_busy"
        if code in (401, 403) or (code == 400 and ("api key" in low or "api_key" in low)):
            return "invalid_api_key"
        return "ai_error: " + _redact(msg.split("\n")[0])[:160]
    if "api key not valid" in low or "api_key_invalid" in low or "permission_denied" in low or "401" in msg or "403" in msg:
        return "invalid_api_key"
    if "429" in msg or "resource_exhausted" in low or "quota" in low:
        return "quota_exceeded"
    if "404" in msg or "not_found" in low or "is not found" in low:
        return "model_not_found"
    if ("503" in msg or "504" in msg or "unavailable" in low or "deadline" in low
            or "overloaded" in low or "high demand" in low or "read operation timed out" in low):
        return "model_busy"
    if "timed out" in low or "timeout" in low or "connect" in low or "getaddrinfo" in low or "network" in low:
        return "network_error"
    return "ai_error: " + _redact(msg.split("\n")[0])[:160]


def _redact(text: str) -> str:
    """Strip anything that looks like a Google API key before logging."""
    return re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "***", text)
