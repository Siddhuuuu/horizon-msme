"""In-memory ring buffer for live API, Consent Gate, and AI Tool audit tracing."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from threading import Lock
from typing import Any

_LOCK = Lock()
_BUFFER: deque[dict[str, Any]] = deque(maxlen=30)
_COUNTER = 0


def record_event(
    *,
    method: str,
    endpoint: str,
    actor: str,
    event_type: str,
    status: str,
    detail: str,
    scope_id: str | None = None,
) -> dict[str, Any]:
    global _COUNTER
    with _LOCK:
        _COUNTER += 1
        entry = {
            "id": _COUNTER,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "method": method,
            "endpoint": endpoint,
            "actor": actor,
            "event_type": event_type,
            "scope_id": scope_id,
            "status": status,
            "detail": detail,
        }
        _BUFFER.appendleft(entry)
        return entry


def get_events(limit: int = 20) -> list[dict[str, Any]]:
    with _LOCK:
        return list(_BUFFER)[:limit]


def clear_events() -> None:
    with _LOCK:
        _BUFFER.clear()
