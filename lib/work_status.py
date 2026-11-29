"""Read and pin Nasty Session Pit done / in-progress flags.

The daily judge writes the same JSON file. This module does not classify
sessions. A missing file means every session is in progress.
"""

from __future__ import annotations

import fcntl
import json
from datetime import datetime, timezone
from pathlib import Path

STATE_PATH = Path.home() / ".local" / "state" / "vesper-open-sessions" / "work_status.json"
LOCK_PATH = STATE_PATH.with_suffix(".lock")
SESSIONS = Path.home() / ".grok" / "sessions"


def done_ids() -> set[str]:
    rows = _read_state().get("sessions") or {}
    if not isinstance(rows, dict):
        return set()
    return {sid for sid, row in rows.items() if isinstance(row, dict) and row.get("done")}


def toggle_manual(session_id: str) -> bool:
    directory = _find_session_dir(session_id)
    mtime = _transcript_mtime_ns(directory)
    with _lock():
        data = _read_state()
        rows = data.setdefault("sessions", {})
        if not isinstance(rows, dict):
            rows = {}
            data["sessions"] = rows
        current = rows.get(session_id) if isinstance(rows.get(session_id), dict) else {}
        done = not bool(current.get("done"))
        rows[session_id] = {
            "done": done,
            "source": "manual",
            "reason": "manual",
            "transcript_mtime_ns": int(mtime),
            "judged_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        _write_state(data)
    return done


def _find_session_dir(session_id: str) -> Path | None:
    if not session_id or not SESSIONS.is_dir():
        return None
    matches = [path for path in SESSIONS.glob(f"*/{session_id}") if path.is_dir()]
    if not matches:
        return None
    matches.sort(key=lambda path: ("subagents" in path.parts, str(path)))
    return matches[0]


def _transcript_mtime_ns(directory: Path | None) -> int:
    if directory is None:
        return 0
    path = directory / "chat_history.jsonl"
    if not path.is_file():
        return 0
    return path.stat().st_mtime_ns


def _read_state() -> dict:
    if not STATE_PATH.is_file():
        return {"sessions": {}}
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"sessions": {}}
    if not isinstance(data, dict):
        return {"sessions": {}}
    if not isinstance(data.get("sessions"), dict):
        data["sessions"] = {}
    return data


def _write_state(data: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp = STATE_PATH.with_suffix(".json.tmp")
    tmp.write_text(payload, encoding="utf-8")
    tmp.replace(STATE_PATH)


class _lock:
    def __enter__(self):
        LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.handle = LOCK_PATH.open("a+")
        fcntl.flock(self.handle, fcntl.LOCK_EX)
        return self.handle

    def __exit__(self, exc_type, exc, tb):
        fcntl.flock(self.handle, fcntl.LOCK_UN)
        self.handle.close()
        return False
