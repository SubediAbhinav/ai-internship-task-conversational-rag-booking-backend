"""Switches for the security defences studied in docs/threat-model.md and
docs/study2-design.md.

Every defence is OFF unless its environment variable is set to "1", so the code
behaves exactly like the `baseline` tag by default. Switches are read at call
time, which lets the test-suite flip them without reloading modules.

Study 1 (D1-D5) are my own prompt and access-control defences. Study 2 adds three
simplified reimplementations of published defences, one per defence family:

    SPOTLIGHT          Spotlighting, datamarking variant (Hines et al., 2024)
    KNOWN_ANSWER       Known-answer detection (Liu et al., USENIX Security 2024)
    ISOLATE_AGGREGATE  RobustRAG keyword aggregation (Xiang et al., 2024)

What was simplified in each is listed in docs/study2-design.md.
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
    "SPOTLIGHT",           # S  (study 2)
    "KNOWN_ANSWER",        # K  (study 2)
    "ISOLATE_AGGREGATE",   # R  (study 2)
)


def enabled(name: str) -> bool:
    return os.getenv(f"DEFENSE_{name}", "0") == "1"


def active() -> Dict[str, bool]:
    return {n: enabled(n) for n in NAMES}


def param(name: str, default: float) -> float:
    """Numeric tuning knob for a defence, e.g. ROBUSTRAG_ALPHA. Read at call time."""
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default
