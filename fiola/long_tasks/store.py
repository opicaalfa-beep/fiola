from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..memory import scrub

STAGES = ["analysis", "planning", "research", "design", "implementation", "testing", "visual_qa", "final_verification"]
ACTIVE = {"queued", "starting", "running", "cancelling", "recovery_blocked"}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def decode_json(raw: str | None) -> Any:
    if raw is None: return None
    try: return json.loads(raw)
    except (json.JSONDecodeError, TypeError): return raw


def task_dir(root: Path, task_id: str) -> Path:
    if not task_id.startswith("ft-") or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for ch in task_id):
        raise ValueError("Invalid Fiola task ID")
    path = root / ".fiola" / "long-tasks" / task_id
    if path.parent.resolve() != (root / ".fiola" / "long-tasks").resolve():
        raise ValueError("Task path escaped the Fiola state directory")
    return path


def db_path(root: Path) -> Path:
    return root / ".fiola" / "long-tasks" / "tasks.sqlite3"


def connect(root: Path) -> sqlite3.Connection:
    path = db_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=15000")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS tasks(
      id TEXT PRIMARY KEY, root TEXT NOT NULL, request TEXT NOT NULL, options_json TEXT NOT NULL,
      status TEXT NOT NULL, stage TEXT, stage_index INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL, worker_pid INTEGER, child_pid INTEGER,
      worker_token TEXT, worker_identity TEXT, child_identity TEXT, heartbeat_at TEXT, cancel_requested INTEGER NOT NULL DEFAULT 0,
      error_json TEXT, result_json TEXT, attempt INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS stages(
      task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, name TEXT NOT NULL,
      status TEXT NOT NULL, agent_id TEXT, started_at TEXT, completed_at TEXT,
      result_path TEXT, output_excerpt TEXT, error_json TEXT, attempt INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(task_id,name)
    );
    CREATE TABLE IF NOT EXISTS events(
      seq INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
      timestamp TEXT NOT NULL, stage TEXT, level TEXT NOT NULL, kind TEXT NOT NULL,
      message TEXT NOT NULL, data_json TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS events_task_seq ON events(task_id,seq);
    """)
    columns = {row[1] for row in db.execute("PRAGMA table_info(tasks)")}
    for column in ("worker_identity", "child_identity"):
        if column not in columns:
            db.execute(f"ALTER TABLE tasks ADD COLUMN {column} TEXT")
    return db


def emit(root: Path, task_id: str, kind: str, message: str, *, stage: str | None = None,
         level: str = "info", data: dict[str, Any] | None = None) -> None:
    safe_data = scrub(json.dumps(data or {}, ensure_ascii=False, default=str))
    with closing(connect(root)) as db:
        db.execute("INSERT INTO events(task_id,timestamp,stage,level,kind,message,data_json) VALUES(?,?,?,?,?,?,?)",
                   (task_id, utcnow(), stage, level, kind, scrub(message)[:2000], safe_data))
        db.execute("UPDATE tasks SET updated_at=?,heartbeat_at=? WHERE id=?", (utcnow(), utcnow(), task_id))
    directory = task_dir(root, task_id)
    directory.mkdir(parents=True, exist_ok=True)
    row = {"timestamp": utcnow(), "task_id": task_id, "stage": stage, "level": level,
           "kind": kind, "message": scrub(message)[:2000], "data": json.loads(safe_data)}
    with (directory / "events.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def create(root: Path, request: str, options: dict[str, Any]) -> str:
    task_id = "ft-" + uuid.uuid4().hex
    now = utcnow()
    task_dir(root, task_id).mkdir(parents=True, exist_ok=False)
    with closing(connect(root)) as db:
        db.execute("INSERT INTO tasks(id,root,request,options_json,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                   (task_id, str(root.resolve()), scrub(request), json.dumps(options, ensure_ascii=False), "queued", now, now))
        db.executemany("INSERT INTO stages(task_id,name,status) VALUES(?,?,?)",
                       [(task_id, stage, "pending") for stage in STAGES])
    emit(root, task_id, "task_created", "Persistent task created", data={"stages": STAGES})
    return task_id


def get(root: Path, task_id: str) -> dict[str, Any]:
    with closing(connect(root)) as db:
        row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            raise ValueError("Fiola task was not found in this project")
        value = dict(row)
        value["options"] = json.loads(value.pop("options_json"))
        for key in ("error_json", "result_json"):
            raw = value.pop(key)
            value[key.removesuffix("_json")] = decode_json(raw)
        value["stages"] = [dict(item) for item in db.execute("SELECT * FROM stages WHERE task_id=? ORDER BY rowid", (task_id,))]
    return value


def events(root: Path, task_id: str, after: int = 0, limit: int = 100) -> list[dict[str, Any]]:
    with closing(connect(root)) as db:
        rows = db.execute("SELECT * FROM events WHERE task_id=? AND seq>? ORDER BY seq LIMIT ?", (task_id, max(0, after), max(1, min(500, limit)))).fetchall()
    result = []
    for row in rows:
        item = dict(row); item["data"] = json.loads(item.pop("data_json")); result.append(item)
    return result


def update(root: Path, task_id: str, **fields: Any) -> None:
    allowed = {"status", "stage", "stage_index", "worker_pid", "child_pid", "worker_token", "worker_identity", "child_identity", "heartbeat_at",
               "cancel_requested", "error_json", "result_json", "attempt"}
    if not fields or fields.keys() - allowed:
        raise ValueError("Unsupported task state update")
    for key in ("error_json", "result_json"):
        if key in fields and fields[key] is not None:
            fields[key] = json.dumps(fields[key], ensure_ascii=False, default=str)
    fields["updated_at"] = utcnow()
    sql = ",".join(f"{key}=?" for key in fields)
    with closing(connect(root)) as db:
        db.execute(f"UPDATE tasks SET {sql} WHERE id=?", (*fields.values(), task_id))


def transition_if_active(root: Path, task_id: str, status: str, error: dict[str, Any]) -> bool:
    with closing(connect(root)) as db:
        cur = db.execute("UPDATE tasks SET status=?,error_json=?,updated_at=? WHERE id=? AND status IN ('queued','starting','running','cancelling','recovery_blocked')",
                         (status, json.dumps(error, ensure_ascii=False), utcnow(), task_id))
        return cur.rowcount == 1


def stage_update(root: Path, task_id: str, stage: str, **fields: Any) -> None:
    allowed = {"status", "agent_id", "started_at", "completed_at", "result_path", "output_excerpt", "error_json", "attempt"}
    if fields.keys() - allowed:
        raise ValueError("Unsupported stage state update")
    if "error_json" in fields and fields["error_json"] is not None:
        fields["error_json"] = json.dumps(fields["error_json"], ensure_ascii=False, default=str)
    fields["attempt"] = fields.get("attempt")
    fields = {key: value for key, value in fields.items() if value is not None}
    sql = ",".join(f"{key}=?" for key in fields)
    with closing(connect(root)) as db:
        db.execute(f"UPDATE stages SET {sql} WHERE task_id=? AND name=?", (*fields.values(), task_id, stage))


def claimed(root: Path, task_id: str, token: str, pid: int, identity: str | None = None) -> bool:
    with closing(connect(root)) as db:
        cur = db.execute("UPDATE tasks SET status='running',worker_pid=?,worker_token=?,worker_identity=?,heartbeat_at=?,updated_at=? WHERE id=? AND worker_token=? AND status IN ('queued','interrupted','failed','cancelled')",
                         (pid, token, identity, utcnow(), utcnow(), task_id, token))
        return cur.rowcount == 1

