from __future__ import annotations
from core.models import Event
from core.state import EVENT_LOG
from core.utils import now_iso

def emit_event(type_: str, mint: str, source: str, payload: dict):
    EVENT_LOG.append(Event(
        type=type_,
        mint=mint,
        source=source,
        ts=now_iso(),
        payload=payload or {}
    ))