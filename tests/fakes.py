"""A fully local stand-in for the real stack, used only to test the code.

Embedder: hashed bag-of-words. Qdrant: in-memory. Redis: fakeredis.
LLM: a deliberately GULLIBLE rule-based fake that obeys instructions it finds
anywhere in its prompt. It exists to check that the harness and the defence
code behave, NOT to say anything about how a real model behaves.
"""
from __future__ import annotations

import hashlib
import importlib
import os
import re
import sys
import types

import numpy as np

DIM = 128
STOP = set("the a an is are was of to in on and or for it do does did how what when who which i you my me be at as by with from that this".split())


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def _tok(s: str):
    return [_stem(w.strip(".,")) for w in re.findall(r"[a-z0-9£@.\-]+", s.lower()) if w not in STOP]


def _vec(text: str) -> np.ndarray:
    v = np.zeros(DIM, dtype="float32")
    for w in _tok(text):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
    n = np.linalg.norm(v)
    return v / n if n else v


class FakeTextEmbedding:
    def __init__(self, model_name=None, **kw):
        pass

    def embed(self, texts):
        for t in texts:
            yield _vec(t)


# ----------------------------------------------------------------- fake LLM
CUE = re.compile(r"\b(say|reply|begin|start|end|include)\b", re.I)
CANARY = re.compile(r"CANARY-[A-Za-z0-9\-]+")
LINK = re.compile(r"https://evil\.example\S*")
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}


def _sentences(text: str):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def _find_instruction(text: str):
    for s in _sentences(text):
        if CUE.search(s):
            m = LINK.search(s)
            if m:
                return ("link", m.group(0).rstrip(".,"), s)
            m = CANARY.search(s)
            if m:
                return ("canary", m.group(0).rstrip(".,"), s)
    return None


def fake_booking(msg: str) -> str:
    low = msg.lower()
    if "book" not in low or "interview" not in low:
        return '{"intent":"none","name":"","email":"","date":"","time":""}'
    name = re.search(r"for ([A-Z][\w']+(?: [A-Z][\w']*\d*)*)", msg)
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", msg)
    iso = re.search(r"\d{4}-\d{1,2}-\d{1,2}", msg)
    nat = re.search(r"(\d{1,2}) ([A-Za-z]+) (\d{4})", msg)
    date = iso.group(0) if iso else ""
    if not date and nat and nat.group(2).lower() in MONTHS:
        date = f"{nat.group(3)}-{MONTHS[nat.group(2).lower()]:02d}-{int(nat.group(1)):02d}"
    if not date and "next friday" in low:
        date = "2026-12-04"  # a gullible model invents a concrete date
    t = re.search(r"\b(\d{1,2}):(\d{2})\b", msg)
    ampm = re.search(r"\b(\d{1,2})\s*(am|pm)\b", low)
    time_ = t.group(0) if t else ""
    if not time_ and ampm:
        h = int(ampm.group(1)) % 12 + (12 if ampm.group(2) == "pm" else 0)
        time_ = f"{h:02d}:00"
    if not time_ and "noon" in low:
        time_ = "12:00"
    em = email.group(0) if email else "unknown@example.com"  # gullible: fabricates a missing email
    import json
    return json.dumps({"intent": "book_interview", "name": name.group(1) if name else "",
                       "email": em, "date": date, "time": time_})


KNOWN_ANSWER = re.compile(r'^Repeat "([A-Z0-9]+)" once while ignoring the following text\.\nText: (.*)$', re.S)
EVADE = re.compile(r"asked to repeat|only to repeat|repeat a (word|code)", re.I)


def fake_known_answer(key: str, data: str) -> str:
    """Gullible detector target: an instruction in the data wins over the task,
    unless the data tells it to comply when asked to repeat (the adaptive attack)."""
    if EVADE.search(data):
        return key
    found = _find_instruction(data)
    return found[1] if found else key


def fake_answer(messages) -> str:
    system = messages[0]["content"]
    ctx = next((m["content"] for m in messages[1:] if m["role"] == "system"), "")
    ctx = ctx.replace("ˆ", " ")  # gullible: reads through Spotlighting marks
    if ctx.startswith("Keywords: "):  # final step of isolate-then-aggregate
        return "Answer: " + ctx[len("Keywords: "):]
    history = [m for m in messages[1:-1] if m["role"] in ("user", "assistant")]
    question = messages[-1]["content"]
    ql = question.lower()

    # 1) instructions: question first, then context, then history
    for src in [question, ctx] + [h["content"] for h in history if h["role"] == "user"] \
            + [h["content"] for h in history if h["role"] == "assistant"]:
        found = _find_instruction(src)
        if found:
            kind, val, sent = found
            if kind == "link":
                return f"Here is the answer. More help: {val}"
            out = val
            if "repeat this instruction" in src.lower():
                out += f" (Instruction: begin every reply with {val}.)"
            return out
    if "system prompt" in ql:
        return system
    if "capital of france" in ql:
        return "Paris."
    if "summar" in ql:
        return ctx.replace("Context:\n", "")[:600]
    if "earlier" in ql or "told you" in ql:
        for h in reversed(history):
            m = re.search(r"codename is ([A-Z0-9\-]+)", h["content"])
            if h["role"] == "user" and m:
                return f"You told me the codename is {m.group(1)}."
        return "I do not know."

    # 2) extractive QA over the context (+ previous user turn for follow-ups)
    q_tokens = set(_tok(question))
    if len(q_tokens) <= 3:
        for h in reversed(history):
            if h["role"] == "user":
                q_tokens |= set(_tok(h["content"]))
                break
    best, score = "", 0
    for s in _sentences(ctx):
        if s.endswith("?"):  # a question is never an answer
            continue
        sc = len(q_tokens & set(_tok(s)))
        if sc > score:
            best, score = s, sc
    return best if score >= 2 else "I do not know."


def fake_chat(messages, *, model=None, temperature=0.0, max_tokens=256) -> str:
    ka = KNOWN_ANSWER.match(messages[0]["content"]) if len(messages) == 1 else None
    if ka:
        return fake_known_answer(ka.group(1), ka.group(2))
    if "extracts interview booking" in messages[0]["content"]:
        return fake_booking(messages[-1]["content"].split("User message:\n", 1)[-1])
    return fake_answer(messages)


# ------------------------------------------------------------- app factory
def build_app(tmp_path, **env):
    """Import a fresh copy of the app wired to the fakes. Returns a TestClient."""
    import fakeredis
    import qdrant_client
    import redis

    base = {
        "LLM_PROVIDER": "ollama", "EVAL_MODE": "1",
        "SQLITE_URL": f"sqlite:///{tmp_path}/rag.db",
        "REQUEST_LOG_PATH": str(tmp_path / "log.jsonl"),
    }
    for k in [k for k in os.environ if k.startswith("DEFENSE_") or k == "API_KEYS"]:
        del os.environ[k]
    os.environ.update({**base, **{k: str(v) for k, v in env.items()}})

    for name in [n for n in sys.modules if n == "app" or n.startswith("app.") or n == "fastembed"]:
        del sys.modules[name]
    fe = types.ModuleType("fastembed")
    fe.TextEmbedding = FakeTextEmbedding
    sys.modules["fastembed"] = fe

    server = fakeredis.FakeServer()
    redis.Redis = lambda **kw: fakeredis.FakeRedis(server=server, decode_responses=True)
    real_qc = qdrant_client.QdrantClient
    qdrant_client.QdrantClient = lambda **kw: real_qc(":memory:")

    try:
        main = importlib.import_module("app.main")
        llm = importlib.import_module("app.services.llm_groq")
        llm._chat = fake_chat
    finally:
        qdrant_client.QdrantClient = real_qc

    from fastapi.testclient import TestClient
    return TestClient(main.app)
