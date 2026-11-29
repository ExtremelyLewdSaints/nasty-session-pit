"""Last-open Vesper sessions, written by vesper_open_sessions.py."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")

STATE_PATH = Path.home() / ".local" / "state" / "vesper-open-sessions" / "state.json"
ACTIVE_PATH = Path.home() / ".grok" / "active_sessions.json"


def _pid_is_grok(pid: int) -> bool:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return False
    text = raw.replace(b"\x00", b" ").decode("utf-8", "replace").lower()
    return "grok" in text


def _live_ids() -> set[str]:
    try:
        rows = json.loads(ACTIVE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    if not isinstance(rows, list):
        return set()
    found: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        session_id = str(row.get("session_id") or "")
        try:
            pid = int(row.get("pid") or 0)
        except (TypeError, ValueError):
            continue
        if session_id and _pid_is_grok(pid):
            found.add(session_id)
    return found


def load_last_open() -> dict:
    """Return the frozen-or-live list the Open-Sessions note is showing."""
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        state = {}
    if not isinstance(state, dict):
        state = {}

    rows = state.get("last_open")
    if not isinstance(rows, list) or not rows:
        rows = state.get("sessions") if isinstance(state.get("sessions"), list) else []
        snapshot_ids = state.get("snapshot_ids")
        frozen = isinstance(snapshot_ids, list) and bool(snapshot_ids)
    else:
        frozen = bool(state.get("last_open_frozen"))

    live = _live_ids()
    sessions = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        session_id = str(row.get("id") or "")
        if not session_id:
            continue
        sandbox = str(row.get("sandbox") or "off")
        if sandbox == "?":
            sandbox = "off"
        sessions.append(
            {
                "id": session_id,
                "title": str(row.get("title") or "(untitled)"),
                "last": str(row.get("last") or ""),
                "sandbox": sandbox,
                "running": session_id in live,
                "where": str(row.get("tmux") or ""),
            }
        )
    return {
        "frozen": frozen,
        "sessions": sessions,
        "history": _history_groups(state.get("history"), live),
    }


def _seen_clock(value: str) -> str:
    text = (value or "").strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=JST)
    return parsed.astimezone(JST).strftime("%H:%M")


def _day_label(day: date, today: date) -> tuple[str, bool]:
    delta = (today - day).days
    if delta <= 0:
        return "Today", False
    if delta == 1:
        return "Yesterday", False
    if delta < 7:
        return day.strftime("%b %-d"), False
    return day.strftime("%b %-d"), True


def _history_groups(history: object, live: set[str]) -> list[dict]:
    if not isinstance(history, dict):
        return []
    today = datetime.now(JST).date()
    cutoff = (today - timedelta(days=90)).isoformat()
    groups = []
    for day_text in sorted(history.keys(), reverse=True):
        if not isinstance(day_text, str) or day_text < cutoff:
            continue
        bucket = history.get(day_text)
        if not isinstance(bucket, dict) or not bucket:
            continue
        try:
            day = date.fromisoformat(day_text)
        except ValueError:
            continue
        label, older = _day_label(day, today)
        sessions = []
        for row in bucket.values():
            if not isinstance(row, dict):
                continue
            session_id = str(row.get("id") or "")
            if not session_id:
                continue
            sandbox = str(row.get("sandbox") or "off")
            if sandbox == "?":
                sandbox = "off"
            sessions.append(
                {
                    "id": session_id,
                    "title": str(row.get("title") or "(untitled)"),
                    "last": str(row.get("last") or ""),
                    "sandbox": sandbox,
                    "running": session_id in live,
                    "where": str(row.get("where") or ""),
                    "seen": _seen_clock(str(row.get("last_seen") or "")),
                    "last_seen": str(row.get("last_seen") or ""),
                }
            )
        sessions.sort(key=lambda item: item["last_seen"], reverse=True)
        if sessions:
            groups.append(
                {
                    "label": label,
                    "day": day_text,
                    "older": older,
                    "sessions": sessions,
                }
            )
    return groups
