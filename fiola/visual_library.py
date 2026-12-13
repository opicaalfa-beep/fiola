"""Rights-aware, local visual reference library.

The library stores only individually rights-verified assets. Sources with
unknown or restrictive rights remain catalog metadata and never enter search.
It does not fetch remote pages or send images to a model.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import socket
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

LIBRARY_CATEGORIES = {"visual_inspiration", "implementation_reference", "research_dataset"}
SOURCE_STATES = {"approved", "link_only", "quarantined", "restricted"}
RIGHTS_STATES = {"verified", "per_asset", "unknown", "restricted"}
SUPPORTED_LICENSES = {"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "MIT", "Apache-2.0", "BSD-3-Clause", "USER-OWNED", "PERMISSION-GRANTED"}
ASSET_DIRS = {
    "visual_inspiration": "visual-inspiration",
    "implementation_reference": "implementation-references",
    "research_dataset": "research-datasets",
}
MAX_ASSET_BYTES = 20 * 1024 * 1024
MAX_TEXT_ASSET_BYTES = 1 * 1024 * 1024
DEFAULT_LIBRARY_BUDGET = 100 * 1024 * 1024
SCHEMA_VERSION = 3
TEXT_EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".scss", ".md", ".mdx", ".json", ".toml", ".yaml", ".yml", ".sql"}
SECRET_PATTERNS = (
    re.compile(r"(?i)\b(?:api[_-]?key|client[_-]?secret|access[_-]?token|password)\b\s*[:=]\s*['\"]?[A-Za-z0-9_./+~-]{16,}"),
    re.compile(r"\b(?:sk-[A-Za-z0-9]{24,}|gh[pousr]_[A-Za-z0-9]{30,})\b"),
    re.compile(r"(?i)-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|\bAKIA[0-9A-Z]{16}\b"),
)
_HOST_LAST_REQUEST: dict[str, float] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def library_root(root: Path | None = None) -> Path:
    """Resolve the independent per-user data directory; never default into Git."""
    if root is not None:
        return Path(root).expanduser().resolve()
    configured = os.environ.get("FIOLA_VISUAL_LIBRARY_DIR")
    if configured:
        path = Path(configured).expanduser()
        if not path.is_absolute():
            raise ValueError("FIOLA_VISUAL_LIBRARY_DIR must be an absolute path")
        return path.resolve()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        return (Path(base) / "Fiola" / "global-visual-library").resolve() if base else (Path.home() / "AppData" / "Local" / "Fiola" / "global-visual-library").resolve()
    base = os.environ.get("XDG_DATA_HOME")
    return ((Path(base) if base else Path.home() / ".local" / "share") / "fiola" / "global-visual-library").resolve()


@contextmanager
def _connect(root: Path):
    db = sqlite3.connect(root / "library.sqlite3")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _validate_url_query(url: str, *, allow_query: bool = True) -> None:
    parsed = urlparse(url)
    if not allow_query and (parsed.query or parsed.fragment):
        raise ValueError("Direct asset URLs must not contain query strings or fragments; authenticated/signed URLs are not supported")
    sensitive = {"token", "access_token", "api_key", "apikey", "key", "secret", "signature", "sig", "auth", "password", "credential", "session"}
    if any(key.casefold() in sensitive for key, _ in parse_qsl(parsed.query, keep_blank_values=True)):
        raise ValueError("Credential-like URL query parameters are not accepted or stored")


def _contains_secret_like(value: Any) -> bool:
    text = value if isinstance(value, str) else _json(value)
    return any(pattern.search(text) for pattern in SECRET_PATTERNS)


def initialize(root: Path | None = None, *, seed: bool = True) -> dict[str, Any]:
    base = library_root(root)
    base.mkdir(parents=True, exist_ok=True)
    for directory in (*ASSET_DIRS.values(), "thumbnails", "quarantine", "staging"):
        (base / directory).mkdir(exist_ok=True)
    with _connect(base) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sources(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, url TEXT NOT NULL UNIQUE,
            organization TEXT NOT NULL DEFAULT '', source_license TEXT NOT NULL DEFAULT 'unknown',
            rights_status TEXT NOT NULL, status TEXT NOT NULL, checked_on TEXT, usage_json TEXT NOT NULL,
            quality_json TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '', metadata_json TEXT NOT NULL,
            created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS assets(
            id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id), title TEXT NOT NULL,
            kind TEXT NOT NULL, category TEXT NOT NULL, path TEXT NOT NULL, thumbnail_path TEXT NOT NULL,
            sha256 TEXT NOT NULL UNIQUE, perceptual_hash TEXT NOT NULL, mime_type TEXT NOT NULL,
            bytes INTEGER NOT NULL, file_license TEXT NOT NULL, attribution TEXT NOT NULL,
            evidence_url TEXT NOT NULL, rights_status TEXT NOT NULL, status TEXT NOT NULL,
            description TEXT NOT NULL, tags_json TEXT NOT NULL, quality_json TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id), url TEXT NOT NULL,
            status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, bytes INTEGER NOT NULL DEFAULT 0,
            error TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS assets_category_idx ON assets(category, status);
        CREATE INDEX IF NOT EXISTS assets_source_idx ON assets(source_id);
        CREATE INDEX IF NOT EXISTS jobs_status_idx ON jobs(status);
        """)
        asset_columns = {row[1] for row in db.execute("PRAGMA table_info(assets)")}
        if "metadata_json" not in asset_columns:
            db.execute("ALTER TABLE assets ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'")
        try:
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS asset_fts USING fts5(asset_id UNINDEXED, title, description, tags, source_name, body)")
            columns = {row[1] for row in db.execute("PRAGMA table_info(asset_fts)")}
            if "body" not in columns:
                db.execute("DROP TABLE asset_fts")
                db.execute("CREATE VIRTUAL TABLE asset_fts USING fts5(asset_id UNINDEXED, title, description, tags, source_name, body)")
                for asset in db.execute("SELECT a.*,s.name source_name FROM assets a JOIN sources s ON s.id=a.source_id"):
                    body = ""
                    if asset["kind"] == "code":
                        try: body = (base / asset["path"]).read_text(encoding="utf-8")[:MAX_TEXT_ASSET_BYTES]
                        except OSError: pass
                    db.execute("INSERT INTO asset_fts(asset_id,title,description,tags,source_name,body) VALUES(?,?,?,?,?,?)",
                               (asset["id"],asset["title"],asset["description"],asset["tags_json"],asset["source_name"],body))
            fts = True
        except sqlite3.OperationalError:
            fts = False
        db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('schema_version',?)", (str(SCHEMA_VERSION),))
        db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('fts5',?)", (str(fts).lower(),))
    if seed:
        seeded = _seed_sources(base)
    else:
        seeded = 0
    _export(base)
    return {"status": "initialized", "path": str(base), "schema_version": SCHEMA_VERSION,
            "seed_sources_added": seeded, "storage_policy": "per-user-data; asset budget is bounded"}


def _seed_sources(base: Path) -> int:
    """Add reviewed findings and clearly labeled candidates; never add assets."""
    seed_path = Path(__file__).parent / "data" / "design" / "global_visual_sources.json"
    try:
        rows = json.loads(seed_path.read_text(encoding="utf-8"))["sources"]
    except (OSError, json.JSONDecodeError, KeyError):
        return 0
    inserted = 0
    for row in rows:
        try:
            add_source(base, row, _export_after=False, _allow_reviewed_seed=True)
            inserted += 1
        except (ValueError, sqlite3.IntegrityError):
            continue
    return inserted


def _safe_id(value: str) -> str:
    result = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")[:64]
    return result or uuid.uuid4().hex[:16]


def add_source(root: Path | None, metadata: dict[str, Any], *, _export_after: bool = True,
               _allow_reviewed_seed: bool = False) -> dict[str, Any]:
    base = library_root(root)
    if not (base / "library.sqlite3").exists():
        initialize(base, seed=False)
    if not isinstance(metadata, dict):
        raise ValueError("Source metadata must be a JSON object")
    name = str(metadata.get("name", "")).strip()
    category = str(metadata.get("category", ""))
    url = str(metadata.get("url", "")).strip()
    if not name or len(name) > 200 or category not in LIBRARY_CATEGORIES:
        raise ValueError("Source requires a name (1–200 chars) and a supported category")
    parsed = urlparse(url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Source URL must be an absolute HTTP(S) URL without credentials")
    _validate_url_query(url)
    status = str(metadata.get("status", "quarantined"))
    rights_status = str(metadata.get("rights_status", "unknown"))
    if status not in SOURCE_STATES or rights_status not in RIGHTS_STATES:
        raise ValueError("Unknown source or rights status")
    if status == "approved" and rights_status != "verified" and not _allow_reviewed_seed:
        raise ValueError("An approved source requires verified source-level rights; otherwise use per_asset or quarantine")
    quality = metadata.get("quality", {})
    if not isinstance(quality, dict) or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 5 for v in quality.values()):
        raise ValueError("Quality dimensions must be numeric scores from 0 to 5")
    notes = str(metadata.get("notes", ""))[:3000]
    if _contains_secret_like(notes): raise ValueError("Potential credential-like text detected in source notes")
    usage = metadata.get("usage", {})
    if not isinstance(usage, dict) or len(usage) > 30 or _contains_secret_like(usage):
        raise ValueError("Source usage metadata must be a bounded object without credential-like text")
    source_metadata = metadata.get("metadata", {})
    metadata_keys = {"allowed_download_hosts", "direct_download_allowed", "revision", "version", "dataset_config", "documentation_url"}
    if not isinstance(source_metadata, dict) or set(source_metadata) - metadata_keys:
        raise ValueError("Source metadata accepts only reviewed revision, version, config, documentation URL and download-host fields")
    hosts = source_metadata.get("allowed_download_hosts", [])
    if not isinstance(hosts, list) or any(not isinstance(host, str) or not re.fullmatch(r"[a-zA-Z0-9.-]{1,253}", host) for host in hosts):
        raise ValueError("allowed_download_hosts must contain DNS host names only")
    if "direct_download_allowed" in source_metadata and not isinstance(source_metadata["direct_download_allowed"], bool):
        raise ValueError("direct_download_allowed must be a reviewed boolean")
    if _contains_secret_like(source_metadata): raise ValueError("Potential credential-like text detected in source metadata")
    for value in (name, metadata.get("organization", ""), metadata.get("source_license", "")):
        if _contains_secret_like(str(value)): raise ValueError("Potential credential-like text detected in source metadata")
    source_id = str(metadata.get("id") or _safe_id(name))
    row = {"id": source_id, "name": name, "category": category, "url": url, "organization": str(metadata.get("organization", ""))[:200],
           "source_license": str(metadata.get("source_license", "unknown"))[:120], "rights_status": rights_status,
           "status": status, "checked_on": str(metadata.get("checked_on", ""))[:40] or None,
           "usage": usage, "quality": quality,
           "notes": notes, "metadata": source_metadata}
    with _connect(base) as db:
        db.execute("""INSERT INTO sources(id,name,category,url,organization,source_license,rights_status,status,checked_on,usage_json,quality_json,notes,metadata_json,created_at)
        VALUES(:id,:name,:category,:url,:organization,:source_license,:rights_status,:status,:checked_on,:usage,:quality,:notes,:metadata,:created_at)""",
                   {**row, "usage": _json(row["usage"]), "quality": _json(row["quality"]), "metadata": _json(row["metadata"]), "created_at": _now()})
    if _export_after:
        _export(base)
    return {"status": "registered", "source_id": source_id, "source_status": status, "rights_status": rights_status}


def list_sources(root: Path | None = None, *, category: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    base = library_root(root)
    if not (base / "library.sqlite3").exists():
        return []
    sql = "SELECT * FROM sources WHERE 1=1"
    params: list[Any] = []
    if category:
        if category not in LIBRARY_CATEGORIES: raise ValueError("Unknown library category")
        sql += " AND category=?"; params.append(category)
    if status:
        if status not in SOURCE_STATES: raise ValueError("Unknown source status")
        sql += " AND status=?"; params.append(status)
    sql += " ORDER BY category,name"
    with _connect(base) as db:
        rows = db.execute(sql, params).fetchall()
    return [_source_dict(row) for row in rows]


def _source_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {"id": row["id"], "name": row["name"], "category": row["category"], "url": row["url"],
            "organization": row["organization"], "source_license": row["source_license"],
            "rights_status": row["rights_status"], "status": row["status"], "checked_on": row["checked_on"],
            "usage": json.loads(row["usage_json"]), "quality": json.loads(row["quality_json"]), "notes": row["notes"],
            "metadata": json.loads(row["metadata_json"])}


def _image_digest(path: Path) -> tuple[str, str, str, bytes, bytes]:
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise ValueError("Pillow is required to validate and normalize local image assets") from exc
    if path.stat().st_size > MAX_ASSET_BYTES:
        raise ValueError(f"Asset exceeds the {MAX_ASSET_BYTES // (1024 * 1024)} MiB per-file limit")
    try:
        with Image.open(path) as original:
            original.verify()
        with Image.open(path) as original:
            image = ImageOps.exif_transpose(original)
            if image.width < 16 or image.height < 16 or image.width > 16000 or image.height > 16000:
                raise ValueError("Image dimensions are outside the allowed range")
            image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
            normalized = io.BytesIO()
            image.save(normalized, format="PNG", optimize=True)
            thumb = image.copy(); thumb.thumbnail((360, 240))
            thumbnail = io.BytesIO(); thumb.save(thumbnail, format="PNG", optimize=True)
            gray = image.convert("L").resize((9, 8))
            values = list(gray.tobytes())
            phash = "".join(f"{sum(1 << bit for bit in range(8) if values[y * 9 + bit] > values[y * 9 + bit + 1]):02x}" for y in range(8))
            data = normalized.getvalue()
            if len(data) > MAX_ASSET_BYTES:
                raise ValueError("Normalized image exceeds the per-file limit")
            return hashlib.sha256(data).hexdigest(), phash, "image/png", data, thumbnail.getvalue()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Could not validate image asset: {type(exc).__name__}: {exc}") from exc


def _text_digest(path: Path) -> tuple[str, str, bytes, str]:
    if path.suffix.casefold() not in TEXT_EXTENSIONS:
        raise ValueError(f"Unsupported implementation-reference file extension: {path.suffix or '(none)'}")
    if path.stat().st_size > MAX_TEXT_ASSET_BYTES:
        raise ValueError("Implementation-reference text exceeds the 1 MiB per-file limit")
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"Implementation references must be valid UTF-8 text: {type(exc).__name__}") from exc
    if "\x00" in content:
        raise ValueError("Binary content cannot be imported as a text implementation reference")
    if any(pattern.search(content) for pattern in SECRET_PATTERNS):
        raise ValueError("Potential credential-like text detected; remove it before importing the file")
    data = content.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    if len(data) > MAX_TEXT_ASSET_BYTES: raise ValueError("Normalized implementation-reference text exceeds the 1 MiB limit")
    return hashlib.sha256(data).hexdigest(), "", data, "text/plain; charset=utf-8"


def import_asset(root: Path | None, source_path: Path, metadata: dict[str, Any]) -> dict[str, Any]:
    base = library_root(root)
    if not (base / "library.sqlite3").exists(): initialize(base)
    if not isinstance(metadata, dict): raise ValueError("Asset metadata must be a JSON object")
    path = Path(source_path).expanduser().resolve(strict=True)
    if not path.is_file(): raise ValueError("Asset path must point to a regular local file")
    required = ("source_id", "title", "license", "attribution", "evidence_url")
    if any(not str(metadata.get(key, "")).strip() for key in required):
        raise ValueError("Asset requires source_id, title, exact license, attribution and evidence_url")
    license_id = str(metadata["license"]).strip()
    rights = str(metadata.get("rights_status", "unknown"))
    permissions = metadata.get("permitted_uses", [])
    if license_id not in SUPPORTED_LICENSES or rights != "verified" or not isinstance(permissions, list) or "local_reference" not in permissions:
        raise ValueError("Asset must have an individually verified supported license and explicit local_reference permission")
    evidence = urlparse(str(metadata["evidence_url"]))
    if evidence.scheme not in {"https", "http"} or not evidence.hostname: raise ValueError("evidence_url must be an absolute HTTP(S) URL")
    _validate_url_query(str(metadata["evidence_url"]))
    attributes = metadata.get("attributes", {})
    attribute_keys = {
        "product_type", "interface_type", "industry", "platform", "device_type", "visual_style",
        "layout_pattern", "component_types", "color_characteristics", "typography_characteristics",
        "information_density", "responsive_behavior", "interaction_patterns", "source_version",
        "source_revision", "original_source_url", "acquisition_type", "image_width_px", "image_height_px",
        "license_text_path", "verification_date",
    }
    if not isinstance(attributes, dict) or set(attributes) - attribute_keys or len(_json(attributes)) > 12000:
        raise ValueError("attributes must be a bounded object containing only supported per-asset fields")
    for value in attributes.values():
        if not (value is None or isinstance(value, (str, int, float, bool)) or
                isinstance(value, list) and len(value) <= 40 and all(isinstance(item, (str, int, float, bool)) for item in value)):
            raise ValueError("asset attributes must contain only scalar values or short scalar lists")
    if _contains_secret_like(attributes):
        raise ValueError("Potential credential-like text detected in asset attributes")
    for key in ("title", "attribution", "description", "tags"):
        if _contains_secret_like(metadata.get(key, "")): raise ValueError("Potential credential-like text detected in asset metadata")
    with _connect(base) as db:
        source = db.execute("SELECT * FROM sources WHERE id=?", (str(metadata["source_id"]),)).fetchone()
        if source is None: raise ValueError("Asset source_id is not present in the library registry")
        category = source["category"]
        budget = int(os.environ.get("FIOLA_VISUAL_LIBRARY_MAX_BYTES", DEFAULT_LIBRARY_BUDGET))
        current = int(db.execute("SELECT COALESCE(SUM(bytes),0) FROM assets WHERE status='active'").fetchone()[0])
        if current >= budget: raise ValueError("Configured visual-library storage budget has been reached")
        if category == "implementation_reference" and path.suffix.casefold() in TEXT_EXTENSIONS:
            kind = "code"
            digest, phash, data, mime = _text_digest(path)
            thumbnail = b""
            body = data.decode("utf-8")
            suffix = path.suffix.casefold()
        else:
            kind = "image"
            digest, phash, mime, data, thumbnail = _image_digest(path)
            body = ""
            suffix = ".png"
            try:
                from PIL import Image
                with Image.open(io.BytesIO(data)) as normalized_image:
                    attributes.setdefault("image_width_px", normalized_image.width)
                    attributes.setdefault("image_height_px", normalized_image.height)
            except ImportError as exc:
                raise ValueError("Pillow is required to read normalized image dimensions") from exc
        attributes.setdefault("acquisition_type", "local_file_import")
        attributes.setdefault("verification_date", _now()[:10])
        if attributes.get("original_source_url"):
            original_source = urlparse(str(attributes["original_source_url"]))
            if original_source.scheme not in {"https", "http"} or not original_source.hostname:
                raise ValueError("original_source_url must be an absolute HTTP(S) URL")
            _validate_url_query(str(attributes["original_source_url"]))
        if len(data) + current > budget: raise ValueError("Asset would exceed the configured visual-library storage budget")
        duplicate = db.execute("SELECT id,path FROM assets WHERE sha256=?", (digest,)).fetchone()
        if duplicate: return {"status": "duplicate", "asset_id": duplicate["id"], "path": duplicate["path"], "sha256": digest}
        asset_id = uuid.uuid4().hex
        destination_rel = f"{ASSET_DIRS[category]}/{asset_id}{suffix}"
        thumbnail_rel = f"thumbnails/{asset_id}.png" if kind == "image" else ""
        destination = (base / destination_rel).resolve(); destination.parent.mkdir(parents=True, exist_ok=True)
        try: destination.relative_to(base)
        except ValueError as exc: raise ValueError("Resolved asset destination escapes the library directory") from exc
        thumbnail_path = base / thumbnail_rel if thumbnail_rel else None
        destination.write_bytes(data)
        if thumbnail_path: thumbnail_path.write_bytes(thumbnail)
        tags = metadata.get("tags", [])
        if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
            destination.unlink(missing_ok=True)
            if thumbnail_path: thumbnail_path.unlink(missing_ok=True)
            raise ValueError("tags must be a list of strings")
        quality = metadata.get("quality", {})
        if not isinstance(quality, dict) or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 5 for v in quality.values()):
            destination.unlink(missing_ok=True)
            if thumbnail_path: thumbnail_path.unlink(missing_ok=True)
            raise ValueError("quality dimensions must be scores from 0 to 5")
        description = str(metadata.get("description", ""))[:4000]
        row = (asset_id, source["id"], str(metadata["title"])[:240], kind, category, destination_rel, thumbnail_rel,
               digest, phash, mime, len(data), license_id, str(metadata["attribution"])[:1000], str(metadata["evidence_url"]),
               "verified", "active", description, _json(tags), _json(quality), _json(attributes), _now())
        try:
            db.execute("""INSERT INTO assets(
                id,source_id,title,kind,category,path,thumbnail_path,sha256,perceptual_hash,mime_type,bytes,
                file_license,attribution,evidence_url,rights_status,status,description,tags_json,quality_json,metadata_json,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", row)
            try:
                db.execute("INSERT INTO asset_fts(asset_id,title,description,tags,source_name,body) VALUES(?,?,?,?,?,?)",
                           (asset_id, row[2], description, " ".join(tags) + " " + _json(attributes), source["name"], body))
            except sqlite3.OperationalError:
                pass
        except Exception:
            destination.unlink(missing_ok=True)
            if thumbnail_path: thumbnail_path.unlink(missing_ok=True)
            raise
        # A close perceptual hash is retained as a warning; it does not discard distinct assets automatically.
        near = []
        for existing in db.execute("SELECT id,perceptual_hash FROM assets WHERE id<>? AND category=? AND kind='image'", (asset_id, category)):
            if _hamming(phash, existing["perceptual_hash"]) <= 5: near.append(existing["id"])
    _export(base)
    return {"status": "imported", "asset_id": asset_id, "category": category, "kind": kind, "path": destination_rel,
            "thumbnail_path": thumbnail_rel or None, "mime_type": mime, "bytes": len(data), "sha256": digest,
            "perceptual_hash": phash, "near_duplicate_asset_ids": near, "file_license": license_id, "rights_status": "verified"}


def _hamming(left: str, right: str) -> int:
    try: return sum((int(a, 16) ^ int(b, 16)).bit_count() for a, b in zip(left, right)) + abs(len(left) - len(right)) * 4
    except ValueError: return 99


def queue_source(root: Path | None, source_id: str, url: str) -> dict[str, Any]:
    base = library_root(root)
    if not (base / "library.sqlite3").exists(): raise ValueError("Initialize the visual library first")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Download queue accepts HTTPS URLs only; authentication and arbitrary local files are not supported")
    _validate_url_query(url, allow_query=False)
    job_id = uuid.uuid4().hex
    with _connect(base) as db:
        source = db.execute("SELECT status FROM sources WHERE id=?", (source_id,)).fetchone()
        if source is None: raise ValueError("Unknown source_id")
        if source["status"] in {"restricted", "quarantined"}: raise ValueError("Restricted or quarantined sources cannot be queued")
        db.execute("INSERT INTO jobs(id,source_id,url,status,created_at,updated_at) VALUES(?,?,?,'pending_manual_review',?,?)",
                   (job_id, source_id, url, _now(), _now()))
    _export(base)
    return {"status": "pending_manual_review", "job_id": job_id, "downloaded": False,
            "reason": "Fiola does not fetch until per-asset rights and attribution are reviewed"}


def _validate_public_download_url(url: str, allowed_hosts: set[str]) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Asset downloads require HTTPS and cannot contain URL credentials")
    _validate_url_query(url, allow_query=False)
    host = parsed.hostname.casefold().rstrip(".")
    if not any(host == allowed or host.endswith("." + allowed) for allowed in allowed_hosts):
        raise ValueError("Download host is outside the source's explicitly allowed host list")
    try:
        answers = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Could not resolve allowed download host: {type(exc).__name__}") from exc
    for answer in answers:
        import ipaddress
        address = ipaddress.ip_address(answer[4][0].split("%", 1)[0])
        if not address.is_global:
            raise ValueError("Downloads to private, local, reserved or non-global addresses are blocked")
    return host


def download_asset(root: Path | None, source_id: str, url: str, expected_sha256: str,
                   metadata: dict[str, Any], *, retries: int = 2) -> dict[str, Any]:
    """Fetch one verified image from a source-approved host; no scraping/archives."""
    from urllib.error import HTTPError, URLError
    import urllib.request

    base = library_root(root)
    if not (base / "library.sqlite3").exists(): raise ValueError("Initialize the visual library first")
    if retries < 0 or retries > 2: raise ValueError("retries must be between 0 and 2")
    expected_sha256 = str(expected_sha256).casefold().strip()
    if not re.fullmatch(r"[a-f0-9]{64}", expected_sha256): raise ValueError("A 64-character expected_sha256 is required")
    if not isinstance(metadata, dict) or metadata.get("source_id") != source_id:
        raise ValueError("Per-asset metadata must identify the selected source")
    if any(not str(metadata.get(key, "")).strip() for key in ("title", "license", "attribution", "evidence_url")):
        raise ValueError("Per-asset metadata requires title, exact license, attribution and evidence_url")
    if str(metadata.get("rights_status")) != "verified" or str(metadata.get("license")) not in SUPPORTED_LICENSES:
        raise ValueError("Download requires per-asset verified rights and a supported exact license")
    if "local_reference" not in metadata.get("permitted_uses", []):
        raise ValueError("Per-asset permission must explicitly allow local_reference")
    evidence = urlparse(str(metadata["evidence_url"]))
    if evidence.scheme not in {"https", "http"} or not evidence.hostname:
        raise ValueError("evidence_url must be an absolute HTTP(S) URL")
    with _connect(base) as db:
        source = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
        if source is None: raise ValueError("Unknown source_id")
        if source["status"] in {"restricted", "quarantined"} or source["rights_status"] == "restricted":
            raise ValueError("Restricted or quarantined source cannot be downloaded")
        source_meta = json.loads(source["metadata_json"])
        if source_meta.get("direct_download_allowed") is not True:
            raise ValueError("Source terms have not been reviewed to permit direct automated downloads")
        allowed_hosts = {str(h).casefold().rstrip(".") for h in source_meta.get("allowed_download_hosts", []) if isinstance(h, str)}
        source_host = urlparse(source["url"]).hostname
        if source_host: allowed_hosts.add(source_host.casefold().rstrip("."))
        current_bytes = int(db.execute("SELECT COALESCE(SUM(bytes),0) FROM assets WHERE status='active'").fetchone()[0])
    host = _validate_public_download_url(url, allowed_hosts)
    job_id = hashlib.sha256(f"{source_id}:{url}".encode("utf-8")).hexdigest()[:24]
    partial = base / "staging" / f"{job_id}.part"
    partial.parent.mkdir(parents=True, exist_ok=True)
    budget = int(os.environ.get("FIOLA_VISUAL_LIBRARY_MAX_BYTES", DEFAULT_LIBRARY_BUDGET))
    transfer_limit = min(MAX_ASSET_BYTES, budget - current_bytes)
    if transfer_limit <= 0: raise ValueError("Configured visual-library storage budget has been reached")

    class RedirectGuard(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            _validate_public_download_url(newurl, allowed_hosts)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    opener = build_opener(RedirectGuard())
    with _connect(base) as db:
        db.execute("INSERT OR IGNORE INTO jobs(id,source_id,url,status,created_at,updated_at) VALUES(?,?,?,'queued',?,?)",
                   (job_id, source_id, url, _now(), _now()))
        db.execute("UPDATE jobs SET status='downloading',attempts=attempts+1,updated_at=? WHERE id=?", (_now(), job_id))
    attempts = retries + 1
    last_error = ""
    for attempt in range(attempts):
        try:
            previous = _HOST_LAST_REQUEST.get(host, 0.0)
            wait = 1.0 - (time.monotonic() - previous)
            if wait > 0: time.sleep(wait)
            headers = {"User-Agent": "Fiola-Visual-Library/2.1 (rights-reviewed direct asset import)"}
            offset = partial.stat().st_size if partial.exists() else 0
            if offset > transfer_limit: partial.unlink(missing_ok=True); offset = 0
            if offset: headers["Range"] = f"bytes={offset}-"
            request = Request(url, headers=headers, method="GET")
            _HOST_LAST_REQUEST[host] = time.monotonic()
            response = opener.open(request, timeout=20)
            final_url = response.geturl()
            _validate_public_download_url(final_url, allowed_hosts)
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().casefold()
            if content_type not in {"image/png", "image/jpeg", "image/webp"}:
                response.close(); raise ValueError("Only direct PNG, JPEG and WebP images are supported; archives and documents are not extracted")
            status = getattr(response, "status", 200)
            append = bool(offset and status == 206)
            if append and not str(response.headers.get("Content-Range", "")).casefold().startswith(f"bytes {offset}-"):
                response.close(); partial.unlink(missing_ok=True)
                raise ValueError("Resumed response did not confirm the requested byte range")
            if offset and not append:
                partial.unlink(missing_ok=True); offset = 0
            mode = "ab" if append else "wb"
            with response, partial.open(mode) as output:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk: break
                    if output.tell() + len(chunk) > transfer_limit:
                        raise ValueError("Direct asset exceeded the per-file or configured storage budget")
                    output.write(chunk)
            raw_digest = hashlib.sha256(partial.read_bytes()).hexdigest()
            if raw_digest != expected_sha256:
                partial.unlink(missing_ok=True)
                raise ValueError("Downloaded bytes failed expected SHA-256 verification")
            imported = import_asset(base, partial, metadata)
            partial.unlink(missing_ok=True)
            with _connect(base) as db:
                db.execute("UPDATE jobs SET status='complete',bytes=?,error='',updated_at=? WHERE id=?",
                           (imported.get("bytes", 0), _now(), job_id))
            record = {"event":"asset_download_verified", "job_id":job_id, "source_id":source_id,
                      "url":url, "sha256_downloaded":raw_digest, "asset_id":imported.get("asset_id"),
                      "bytes":imported.get("bytes"), "completed_at":_now()}
            with (base / "ingestion-log.jsonl").open("a", encoding="utf-8") as stream: stream.write(_json(record) + "\n")
            return {**imported, "download_status":"complete", "job_id":job_id,
                    "downloaded_sha256":raw_digest, "attempts":attempt + 1, "host":host}
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            last_error = f"{type(exc).__name__}: {str(exc)[:500]}"
            # Validation and content-integrity failures are terminal, not retryable.
            if isinstance(exc, ValueError):
                partial.unlink(missing_ok=True)
                break
            if attempt + 1 < attempts: time.sleep(2 ** attempt)
    terminal = last_error.startswith("ValueError:")
    with _connect(base) as db:
        db.execute("UPDATE jobs SET status=?,bytes=?,error=?,updated_at=? WHERE id=?",
                   ("failed" if terminal else "retryable", partial.stat().st_size if partial.exists() else 0,
                    last_error, _now(), job_id))
    record = {"event":"asset_download_failed", "job_id":job_id, "source_id":source_id,
              "url":url, "attempts":attempts, "error":last_error, "partial_bytes":partial.stat().st_size if partial.exists() else 0,
              "at":_now()}
    with (base / "ingestion-log.jsonl").open("a", encoding="utf-8") as stream: stream.write(_json(record) + "\n")
    return {"status":"failed" if terminal else "retryable", "job_id":job_id, "attempts":attempt + 1,
            "partial_bytes":partial.stat().st_size if partial.exists() else 0, "error":last_error}


def search(root: Path | None, query: str, *, category: str | None = None, filters: dict[str, Any] | None = None,
           limit: int = 3) -> list[dict[str, Any]]:
    base = library_root(root)
    if not isinstance(query, str) or not query.strip(): raise ValueError("A non-empty search query is required")
    if category and category not in LIBRARY_CATEGORIES: raise ValueError("Unknown library category")
    limit = max(1, min(int(limit), 8)); filters = filters or {}
    if not isinstance(filters, dict): raise ValueError("filters must be a JSON object")
    if not (base / "library.sqlite3").exists(): return []
    conditions = ["a.status='active'", "a.rights_status='verified'", "s.status IN ('approved','link_only')"]
    params: list[Any] = []
    if category: conditions.append("a.category=?"); params.append(category)
    terms = [token.casefold() for token in re.findall(r"[\w-]+", query, re.UNICODE) if len(token) > 2]
    if not terms: return []
    with _connect(base) as db:
        fts = bool(db.execute("SELECT value FROM meta WHERE key='fts5'").fetchone()[0] == "true")
        if fts:
            sql = "SELECT a.*,s.name AS source_name,s.url AS source_url,s.source_license,s.status AS source_status,f.body AS indexed_body FROM assets a JOIN sources s ON s.id=a.source_id JOIN asset_fts f ON f.asset_id=a.id"
            expression = " OR ".join(f'"{term}"' for term in terms)
            sql += " WHERE " + " AND ".join(conditions) + " AND asset_fts MATCH ?"
            rows = db.execute(sql, [*params, expression]).fetchall()
        else:
            sql = "SELECT a.*,s.name AS source_name,s.url AS source_url,s.source_license,s.status AS source_status,'' AS indexed_body FROM assets a JOIN sources s ON s.id=a.source_id"
            rows = db.execute(sql + " WHERE " + " AND ".join(conditions), params).fetchall()
    ranked = []
    for row in rows:
        tags = json.loads(row["tags_json"]); quality = json.loads(row["quality_json"])
        attributes = json.loads(row["metadata_json"] or "{}")
        body = row["indexed_body"] or ""
        if not body and row["kind"] == "code":
            try:
                code_path = (base / row["path"]).resolve()
                code_path.relative_to(base)
                body = code_path.read_text(encoding="utf-8")[:MAX_TEXT_ASSET_BYTES]
            except (OSError, ValueError, UnicodeError):
                body = ""
        haystack = " ".join([row["title"], row["description"], row["source_name"], body, *tags]).casefold()
        score = sum(1 for term in terms if term in haystack)
        for key in ("product_type", "industry", "style", "layout", "component", "viewport"):
            wanted = filters.get(key)
            if wanted:
                vals = [str(x).casefold() for x in wanted] if isinstance(wanted, list) else [str(wanted).casefold()]
                available = {str(x).casefold() for x in tags}
                attribute_key = {"style": "visual_style", "layout": "layout_pattern", "component": "component_types",
                                 "viewport": "device_type"}.get(key, key)
                attribute_value = attributes.get(attribute_key)
                if isinstance(attribute_value, list): available.update(str(x).casefold() for x in attribute_value)
                elif attribute_value is not None: available.add(str(attribute_value).casefold())
                if not any(x in available for x in vals): score = -1; break
                score += 2
        if terms and score <= 0: continue
        ranked.append((score, row, quality, attributes))
    ranked.sort(key=lambda item: (-item[0], item[1]["source_id"], item[1]["id"]))
    selected = []; source_seen = set(); styles_seen = set()
    for score, row, quality, attributes in ranked:
        tags = json.loads(row["tags_json"])
        styles = {tag for tag in tags if tag.casefold().startswith("style:")}
        if row["source_id"] in source_seen: continue
        if styles and styles <= styles_seen: continue
        selected.append({"id": row["id"], "title": row["title"], "kind": row["kind"], "category": row["category"],
                         "description": row["description"], "tags": tags, "quality": quality, "attributes": attributes,
                         "source": {"id": row["source_id"], "name": row["source_name"], "url": row["source_url"],
                                    "status": row["source_status"]},
                         "rights": {"status": row["rights_status"], "file_license": row["file_license"],
                                    "attribution": row["attribution"], "evidence_url": row["evidence_url"]},
                         "thumbnail_path": row["thumbnail_path"] or None, "asset_path": row["path"],
                         "implementation_excerpt": body[:2500] if row["kind"] == "code" else None,
                         "execution_policy": "reference only; imported code and documents are never executed" if row["kind"] == "code" else None,
                         "sha256": row["sha256"], "retrieval_evidence": {"lexical_score": score,
                             "vision_analysis": "not_performed", "embeddings": "not_configured"}})
        source_seen.add(row["source_id"]); styles_seen |= styles
        if len(selected) >= limit: break
    return selected


def stats(root: Path | None = None) -> dict[str, Any]:
    base = library_root(root)
    if not (base / "library.sqlite3").exists(): return {"status": "not_initialized", "asset_count": 0, "source_count": 0}
    with _connect(base) as db:
        sources = db.execute("SELECT category,status,rights_status,COUNT(*) n FROM sources GROUP BY category,status,rights_status").fetchall()
        assets = db.execute("SELECT category,status,kind,file_license,COUNT(*) n,COALESCE(SUM(bytes),0) bytes FROM assets GROUP BY category,status,kind,file_license").fetchall()
        jobs = db.execute("SELECT status,COUNT(*) n FROM jobs GROUP BY status").fetchall()
        total_sources = db.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
        total_assets, total_bytes = db.execute("SELECT COUNT(*),COALESCE(SUM(bytes),0) FROM assets WHERE status='active'").fetchone()
        asset_kinds = {row["kind"]: row["n"] for row in db.execute("SELECT kind,COUNT(*) n FROM assets WHERE status='active' GROUP BY kind")}
        categories = {row["category"]: row["n"] for row in db.execute("SELECT category,COUNT(*) n FROM assets WHERE status='active' GROUP BY category")}
    return {"status": "ready", "path": str(base), "schema_version": SCHEMA_VERSION,
            "source_count": total_sources, "sources_by_category_status_rights": [dict(row) for row in sources],
            "asset_count": total_assets, "assets_by_category": categories, "assets_by_kind": asset_kinds,
            "assets_by_category_status_kind_license": [dict(row) for row in assets],
            "asset_bytes": total_bytes, "asset_budget_bytes": int(os.environ.get("FIOLA_VISUAL_LIBRARY_MAX_BYTES", DEFAULT_LIBRARY_BUDGET)),
            "pending_jobs_by_status": [dict(row) for row in jobs], "thumbnail_count": len(list((base / "thumbnails").glob("*.png"))),
            "perceptual_hashes": "64-bit difference hash (image similarity warning only)",
            "vision_analysis": "not_performed_unless_explicitly_submitted_to_a_vision_agent"}


def _export(base: Path) -> None:
    if not (base / "library.sqlite3").exists(): return
    with _connect(base) as db:
        source_rows = [_source_dict(row) for row in db.execute("SELECT * FROM sources ORDER BY category,name")]
        asset_rows = [dict(row) for row in db.execute("SELECT * FROM assets ORDER BY category,created_at")]
        for row in asset_rows:
            row["tags"] = json.loads(row.pop("tags_json")); row["quality"] = json.loads(row.pop("quality_json"))
            row["attributes"] = json.loads(row.pop("metadata_json", "{}") or "{}")
    _write_json(base / "SOURCE_REGISTRY.json", {"schema_version": SCHEMA_VERSION, "sources": source_rows})
    _write_json(base / "ASSET_MANIFEST.json", {"schema_version": SCHEMA_VERSION, "assets": asset_rows})
    _write_json(base / "LIBRARY_STATISTICS.json", stats(base))
    readme = """# Fiola Global Visual Library

This is per-user data, outside the Fiola source repository. Override its path with an absolute `FIOLA_VISUAL_LIBRARY_DIR`. The default is `%LOCALAPPDATA%/Fiola/global-visual-library` on Windows and `$XDG_DATA_HOME/fiola/global-visual-library` on other platforms.

The `visual-inspiration/`, `implementation-references/`, and `research-datasets/` sections are independent. Source records may be link-only, quarantined, or restricted. Only an individually rights-verified asset is indexed for retrieval. Unknown and restricted material never appears in search.

## Use

- `fiola design library stats`
- `fiola design library sources`
- `fiola design library search "editorial magazine"`
- Register an item only after recording its exact file license, attribution, evidence URL, and `local_reference` permission in a JSON metadata file, then use `fiola design library asset-add <local-file> <metadata.json>` for a supported image or small implementation-text file.
- A direct download additionally requires an allow-listed HTTPS source host and the expected SHA-256: `fiola design library download <source-id> <https-url> <sha256> <metadata.json>`.

Images are limited to PNG/JPEG/WebP, normalized to PNG, and capped at 20 MiB per item. Small UTF-8 implementation files (CSS, HTML, JS/TS, Python, Markdown and configuration) are capped at 1 MiB and screened for credential-like strings; imported code is never executed. The aggregate library budget is 100 MiB by default. Archives are never extracted. Similarity hashes produce duplicate warnings; they are not visual understanding. Search and shared design context return metadata and short snippets only. An explicit vision workflow must be separately authorized before any image is sent to a model.
"""
    (base / "README.md").write_text(readme, encoding="utf-8")

