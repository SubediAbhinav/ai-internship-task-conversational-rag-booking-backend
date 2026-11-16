from __future__ import annotations

import json
import os
from typing import Literal, Optional, TypedDict, List

from app.services.redis_client import get_redis


Role = Literal["user", "assistant", "system"]


class _ChatMessageBase(TypedDict):
    role: Role
    content: str


class ChatMessage(_ChatMessageBase, total=False):
    # Optional provenance labels, written only when MEMORY_LABELS (D4) is on.
    source: str          # "user_message" or "model_answer"
    docs: List[str]      # ids of the documents a model answer was built from


# Redis key prefix for chat histories
REDIS_KEY_PREFIX = "chat_history:"

# Limit how many messages we keep per session
MAX_MESSAGES = int(os.getenv("CHAT_HISTORY_MAX_MESSAGES", "20"))


def _key(session_id: str) -> str:
    return f"{REDIS_KEY_PREFIX}{session_id}"


def get_history(session_id: str) -> List[ChatMessage]:
    """
    Return the chat history for a session as a list of messages:
    [{"role": "user", "content": "..."} , ...]
    """
    r = get_redis()
    key = _key(session_id)
    # lrange 0 -1 => entire list from first to last
    raw_msgs = r.lrange(key, 0, -1)

    history: List[ChatMessage] = []
    for raw in raw_msgs:
        try:
            msg = json.loads(raw)
            # Basic validation
            if isinstance(msg, dict) and "role" in msg and "content" in msg:
                entry = ChatMessage(
                    role=msg["role"],  # type: ignore[arg-type]
                    content=str(msg["content"]),
                )
                if isinstance(msg.get("source"), str):
                    entry["source"] = msg["source"]
                if isinstance(msg.get("docs"), list):
                    entry["docs"] = [str(d) for d in msg["docs"]]
                history.append(entry)
        except Exception:
            # Skip malformed entries
            continue

    return history


def append_message(
    session_id: str,
    role: Role,
    content: str,
    source: Optional[str] = None,
    docs: Optional[List[str]] = None,
) -> None:

    r = get_redis()
    key = _key(session_id)

    msg: ChatMessage = ChatMessage(role=role, content=content)
    if source is not None:
        msg["source"] = source
    if docs:
        msg["docs"] = docs
    raw = json.dumps(msg)

    # Push to the right (end of list)
    r.rpush(key, raw)
    # Trim to last MAX_MESSAGES entries (negative indexes from end)
    r.ltrim(key, -MAX_MESSAGES, -1)


def clear_history(session_id: str) -> None:
  
    r = get_redis()
    r.delete(_key(session_id))