"""Project-local SQLite memory with basic secret scrubbing and JSON portability."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path(".fiola/memory.sqlite3")
SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*['\"]?[^\s'\"]+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
]


def scrub(value: str) -> str:
    for pattern in SECRET_PATTERNS:
        value = pattern.sub("[REDACTED]", value)
    return value


def connect(root: Path) -> sqlite3.Connection:
    path = root / DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS memories (
        id INTEGER PRIMARY KEY, category TEXT NOT NULL, content TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT 'user', confidence TEXT NOT NULL DEFAULT 'confirmed',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        UNIQUE(category, content))""")
    db.execute("CREATE INDEX IF NOT EXISTS memories_category ON memories(category)")
    db.execute("""CREATE TABLE IF NOT EXISTS memory_versions (
        id INTEGER PRIMARY KEY, memory_id INTEGER NOT NULL, category TEXT NOT NULL, content TEXT NOT NULL,
        source TEXT NOT NULL, confidence TEXT NOT NULL, saved_at TEXT NOT NULL,
        FOREIGN KEY(memory_id) REFERENCES memories(id))""")
    db.commit()
    return db


def add(root: Path, content: str, category: str = "project", source: str = "user",
        confidence: str = "confirmed") -> tuple[int, bool]:
    content = scrub(content.strip())
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(connect(root)) as db:
        before = db.total_changes
        cur = db.execute("""INSERT INTO memories(category,content,source,confidence,created_at,updated_at)
          VALUES(?,?,?,?,?,?) ON CONFLICT(category,content) DO UPDATE SET
          source=excluded.source, confidence=excluded.confidence, updated_at=excluded.updated_at""",
                         (category, content, source, confidence, now, now))
        db.commit()
        changed = db.total_changes > before
        row = db.execute("SELECT id FROM memories WHERE category=? AND content=?", (category, content)).fetchone()
        return int(row[0]), changed


def search(root: Path, query: str = "", category: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    if not (root / DB_PATH).exists():return []
    sql = "SELECT * FROM memories WHERE 1=1"
    args: list[Any] = []
    if query:
        escaped=scrub(query).replace("\\","\\\\").replace("%","\\%").replace("_","\\_")
        sql += " AND content LIKE ? ESCAPE '\\'"
        args.append(f"%{escaped}%")
    if category:
        sql += " AND category = ?"
        args.append(category)
    sql += " ORDER BY updated_at DESC LIMIT ?"
    args.append(max(limit, min(limit*20,1000)) if query else limit)
    with closing(connect(root)) as db:
        rows=[dict(row) for row in db.execute(sql,args)]
    if query:
        terms=set(re.findall(r"[\w-]+",query.casefold()))
        def score(row):
            content=row["content"].casefold(); exact=3 if query.casefold() in content else 0
            overlap=len(terms & set(re.findall(r"[\w-]+",content)))
            return (exact+overlap, row["updated_at"])
        rows.sort(key=score,reverse=True)
    return rows[:limit]


def update(root: Path, memory_id: int, content: str, category: str | None = None,
           source: str | None = None, confidence: str | None = None) -> bool:
    now=datetime.now(timezone.utc).isoformat(timespec="seconds")
    content=scrub(content.strip())
    with closing(connect(root)) as db:
        old=db.execute("SELECT * FROM memories WHERE id=?",(memory_id,)).fetchone()
        if not old:return False
        db.execute("INSERT INTO memory_versions(memory_id,category,content,source,confidence,saved_at) VALUES(?,?,?,?,?,?)",
                   (old["id"],old["category"],old["content"],old["source"],old["confidence"],now))
        db.execute("UPDATE memories SET category=?,content=?,source=?,confidence=?,updated_at=? WHERE id=?",
                   (category or old["category"],content,source or old["source"],confidence or old["confidence"],now,memory_id))
        db.commit()
        return True


def versions(root: Path, memory_id: int) -> list[dict[str,Any]]:
    with closing(connect(root)) as db:
        return [dict(row) for row in db.execute("SELECT * FROM memory_versions WHERE memory_id=? ORDER BY id DESC",(memory_id,))]


def export(root: Path, destination: Path) -> int:
    rows = search(root, limit=100000)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(rows)


def import_file(root: Path, source: Path) -> int:
    rows = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("Memory import must be a JSON array")
    count = 0
    for row in rows:
        if not isinstance(row, dict) or not row.get("content"):
            continue
        add(root, str(row["content"]), str(row.get("category", "project")),
            str(row.get("source", "import")), str(row.get("confidence", "confirmed")))
        count += 1
    return count
