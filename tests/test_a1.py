"""Checks for the A1 changes (provider switch + request log). No network needed."""
import importlib
import json


def _reload_llm(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import app.services.llm_groq as m
    return importlib.reload(m)


def test_ollama_provider_needs_no_groq_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    m = _reload_llm(monkeypatch, LLM_PROVIDER="ollama", OLLAMA_MODEL="tiny")
    assert m.client is None and m.active_model() == "tiny"


def test_groq_provider_still_requires_key(monkeypatch):
    import dotenv
    import pytest

    # A real .env file on the developer's machine would put the key back when the
    # module reloads, so switch .env loading off for this test.
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    import app.services.llm_groq as m
    with pytest.raises(RuntimeError):
        importlib.reload(m)


def test_ollama_chat_and_booking_parse(monkeypatch):
    m = _reload_llm(monkeypatch, LLM_PROVIDER="ollama")
    calls = []

    class R:
        def __init__(self, content): self._c = content
        def raise_for_status(self): pass
        def json(self): return {"message": {"content": self._c}}

    import httpx
    def fake_post(url, json=None, timeout=None):
        calls.append((url, json))
        if "JSON object" in json["messages"][0]["content"]:
            return R('{"intent":"book_interview","name":"A B","email":"a@b.co","date":"2026-01-01","time":"10:00"}')
        return R("hello")
    monkeypatch.setattr(httpx, "post", fake_post)

    assert m.generate_answer("ctx", [], "q") == "hello"
    out = m.extract_booking_intent("book me")
    assert out["intent"] == "book_interview" and out["time"] == "10:00"
    assert calls[0][0].endswith("/api/chat") and calls[0][1]["stream"] is False


def test_request_log_writes_jsonl_and_never_raises(monkeypatch, tmp_path):
    import app.services.request_log as rl
    path = tmp_path / "x" / "r.jsonl"
    monkeypatch.setattr(rl, "REQUEST_LOG_PATH", str(path))
    rl.log_request({"question": "q", "answer": "a"})
    row = json.loads(path.read_text().splitlines()[0])
    assert row["question"] == "q" and "request_id" in row
    monkeypatch.setattr(rl, "REQUEST_LOG_PATH", "/proc/nope/x.jsonl")
    rl.log_request({"a": 1})  # must not raise
