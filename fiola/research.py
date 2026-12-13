"""Source-aware, expiring cache for reusable research (not automatic learning)."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .memory import connect, scrub


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _key(query: str) -> str:
    normalized = " ".join(query.casefold().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _ensure_table(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS research_cache (
        cache_key TEXT PRIMARY KEY,
        query TEXT NOT NULL,
        summary TEXT NOT NULL,
        sources_json TEXT NOT NULL,
        verified_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS research_cache_expiry ON research_cache(expires_at)")
    db.commit()


def store(root: Path, query: str, summary: str, sources: list[str], ttl_days: int = 30,
          verified_at: str | None = None) -> dict[str, Any]:
    query = scrub(query.strip())
    summary = scrub(summary.strip())
    if not query or not summary:
        raise ValueError("Research query and summary are required")
    if len(query) > 300 or len(summary) > 12_000:
        raise ValueError("Research query or summary exceeds the cache limit")
    if not 1 <= int(ttl_days) <= 3650:
        raise ValueError("ttl_days must be between 1 and 3650")
    clean_sources = [scrub(str(source).strip())[:1000] for source in sources if str(source).strip()][:20]
    if not clean_sources:
        raise ValueError("At least one source is required")
    checked = datetime.fromisoformat(verified_at.replace("Z", "+00:00")) if verified_at else _now()
    if checked.tzinfo is None:
        checked = checked.replace(tzinfo=timezone.utc)
    expires = checked + timedelta(days=int(ttl_days))
    sources_json = json.dumps(clean_sources, ensure_ascii=False)
    digest = hashlib.sha256((summary + "\n" + sources_json).encode("utf-8")).hexdigest()
    with closing(connect(root)) as db:
        _ensure_table(db)
        db.execute("""INSERT INTO research_cache(cache_key,query,summary,sources_json,verified_at,expires_at,content_hash)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT(cache_key) DO UPDATE SET
            query=excluded.query,summary=excluded.summary,sources_json=excluded.sources_json,
            verified_at=excluded.verified_at,expires_at=excluded.expires_at,content_hash=excluded.content_hash""",
                   (_key(query), query, summary, sources_json, checked.astimezone(timezone.utc).isoformat(),
                    expires.astimezone(timezone.utc).isoformat(), digest))
        db.commit()
    return {"status": "stored", "query": query, "source_count": len(clean_sources),
            "verified_at": checked.astimezone(timezone.utc).isoformat(), "expires_at": expires.astimezone(timezone.utc).isoformat(),
            "content_hash": digest}


def search(root: Path, query: str, limit: int = 3, now: datetime | None = None) -> list[dict[str, Any]]:
    db_path = root / ".fiola" / "memory.sqlite3"
    if not db_path.is_file():
        return []
    needle = " ".join(scrub(query).casefold().split())
    current_time = now or _now()
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    current = current_time.astimezone(timezone.utc).isoformat()
    with closing(connect(root)) as db:
        _ensure_table(db)
        rows = db.execute("SELECT * FROM research_cache WHERE expires_at > ? ORDER BY verified_at DESC", (current,)).fetchall()
    matches = []
    terms = set(re.findall(r"[\w-]+", needle))
    for row in rows:
        haystack = f"{row['query']} {row['summary']}".casefold()
        overlap = len(terms & set(re.findall(r"[\w-]+", haystack)))
        if needle and not overlap:
            continue
        matches.append({"query": row["query"], "summary": row["summary"], "sources": json.loads(row["sources_json"]),
                        "verified_at": row["verified_at"], "expires_at": row["expires_at"],
                        "content_hash": row["content_hash"], "relevance": overlap})
    matches.sort(key=lambda row: (row["relevance"], row["verified_at"]), reverse=True)
    return matches[:max(1, min(int(limit), 20))]
