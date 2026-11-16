"""Switches for the security defences studied in docs/threat-model.md.

Every defence is OFF unless its environment variable is set to "1", so the code
behaves exactly like the `baseline` tag by default. Switches are read at call
time, which lets the test-suite flip them without reloading modules.
"""
from __future__ import annotations

import os
from typing import Dict

NAMES = (
    "UNTRUSTED_CONTEXT",   # D1
    "OWNER_SCOPING",       # D2
    "BOOKING_PROVENANCE",  # D3
    "MEMORY_LABELS",       # D4
    "SESSION_BINDING",     # D5
)


def enabled(name: str) -> bool:
    return os.getenv(f"DEFENSE_{name}", "0") == "1"


def active() -> Dict[str, bool]:
    return {n: enabled(n) for n in NAMES}
