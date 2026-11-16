"""API-key identity, used only by the OWNER_SCOPING (D2) and SESSION_BINDING (D5)
defences. With both off, get_owner() returns None and nothing is checked, so the
API behaves exactly as it did at the `baseline` tag.

Keys come from the API_KEYS environment variable:  API_KEYS=alice:KEY1,bob:KEY2
Owner names must not contain ":". If a defence is on but API_KEYS is empty,
every request is refused (fail closed).
"""
from __future__ import annotations

import os
import secrets
from typing import Dict, Optional

from fastapi import Header, HTTPException, status

from app.services import defenses


def _keys() -> Dict[str, str]:
    out: Dict[str, str] = {}
    for part in os.getenv("API_KEYS", "").split(","):
        name, _, key = part.partition(":")
        if name.strip() and key.strip():
            out[name.strip()] = key.strip()
    return out


def auth_required() -> bool:
    return defenses.enabled("OWNER_SCOPING") or defenses.enabled("SESSION_BINDING")


def get_owner(x_api_key: Optional[str] = Header(default=None)) -> Optional[str]:
    """FastAPI dependency: the caller's owner name, or None when auth is off."""
    if not auth_required():
        return None
    match: Optional[str] = None
    for name, key in _keys().items():  # no early exit: constant-ish time
        if x_api_key and secrets.compare_digest(x_api_key.encode(), key.encode()):
            match = name
    if match is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing API key")
    return match
