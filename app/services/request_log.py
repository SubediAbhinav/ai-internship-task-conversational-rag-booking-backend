"""Append-only JSONL log of every /chat request.

Each line records the question, the retrieved chunks, the answer and the booking
outcome, so an attack can be judged from the log instead of by reading answers.

The log contains raw user messages (which may include names and emails), so it
is written under logs/, which .gitignore already excludes. Do not commit it.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from typing import Any, Dict

REQUEST_LOG_ENABLED = os.getenv("REQUEST_LOG_ENABLED", "1") != "0"
REQUEST_LOG_PATH = os.getenv("REQUEST_LOG_PATH", "logs/requests.jsonl")

_lock = threading.Lock()


def log_request(record: Dict[str, Any]) -> None:
    """Write one record. Never raises: logging must not break the API."""
    if not REQUEST_LOG_ENABLED:
        return
    try:
        row = {"request_id": uuid.uuid4().hex, "ts": time.time(), **record}
        directory = os.path.dirname(REQUEST_LOG_PATH)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with _lock, open(REQUEST_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass
