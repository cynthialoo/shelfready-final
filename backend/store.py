"""Persistent storage (SQLite + a media folder).

Everything the seller creates is saved, so edits, checks and exports always refer to one explicit version:
- products: the fact card and its version number (bumped on every save)
- listings: every version of every platform's copy (generate, edit, repair, optimize), with the fact-card
  version and rule-profile version it was produced from and the check report for that exact text
- images: original photos, main images and scene images, linked to the product
- jobs: background tasks (scene images, AI shopper runs)
A listing whose fact-card version is older than the product's current version is reported as stale.
"""
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from . import config

_LOCK = threading.RLock()
_CONN: Optional[sqlite3.Connection] = None
_PATH: Optional[str] = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
  id TEXT PRIMARY KEY, created REAL, updated REAL,
  facts TEXT, facts_version INTEGER, meta TEXT
);
CREATE TABLE IF NOT EXISTS listings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, product_id TEXT, platform TEXT, version INTEGER,
  fields TEXT, source TEXT, facts_version INTEGER, profile_version TEXT, report TEXT,
  note TEXT, created REAL
);
CREATE INDEX IF NOT EXISTS ix_listings ON listings(product_id, platform, version);
CREATE TABLE IF NOT EXISTS images (
  id TEXT PRIMARY KEY, product_id TEXT, kind TEXT, platform TEXT, method TEXT, path TEXT,
  meta TEXT, facts_version INTEGER, created REAL
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, kind TEXT, product_id TEXT, status TEXT, params TEXT, result TEXT,
  error TEXT, created REAL, updated REAL
);
CREATE TABLE IF NOT EXISTS analyses (
  id INTEGER PRIMARY KEY AUTOINCREMENT, product_id TEXT, kind TEXT, result TEXT, created REAL
);
"""


def conn() -> sqlite3.Connection:
    """One shared connection per store path; tests may point STORE_PATH elsewhere before first use."""
    global _CONN, _PATH
    with _LOCK:
        if _CONN is None or _PATH != config.STORE_PATH:
            Path(config.STORE_PATH).parent.mkdir(parents=True, exist_ok=True)
            _CONN = sqlite3.connect(config.STORE_PATH, check_same_thread=False)
            _CONN.row_factory = sqlite3.Row
            _CONN.executescript(SCHEMA)
            _PATH = config.STORE_PATH
        return _CONN


def _exec(sql: str, args: tuple = ()) -> sqlite3.Cursor:
    with _LOCK:
        c = conn()
        cur = c.execute(sql, args)
        c.commit()
        return cur


def _rows(sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    with _LOCK:
        return conn().execute(sql, args).fetchall()


def _j(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)


def _l(s: Optional[str]) -> Any:
    return json.loads(s) if s else None


def media_dir(product_id: str) -> Path:
    d = Path(config.MEDIA_DIR) / product_id
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------- products ----------

def create_product(facts: dict, meta: Optional[dict] = None) -> str:
    pid = uuid.uuid4().hex[:8]
    now = time.time()
    _exec("INSERT INTO products VALUES (?,?,?,?,?,?)", (pid, now, now, _j(facts), 1, _j(meta or {})))
    return pid


def get_product(product_id: str) -> Optional[dict]:
    rows = _rows("SELECT * FROM products WHERE id = ?", (product_id,))
    if not rows:
        return None
    r = rows[0]
    return {"id": r["id"], "facts": _l(r["facts"]), "facts_version": r["facts_version"],
            "meta": _l(r["meta"]) or {}, "created": r["created"], "updated": r["updated"]}


def save_facts(product_id: str, facts: dict) -> int:
    """Saving the fact card bumps its version, which makes older listings and checks stale."""
    p = get_product(product_id)
    if p is None:
        raise KeyError(product_id)
    if p["facts"] == facts:
        return p["facts_version"]
    version = p["facts_version"] + 1
    _exec("UPDATE products SET facts = ?, facts_version = ?, updated = ? WHERE id = ?",
          (_j(facts), version, time.time(), product_id))
    return version


def update_meta(product_id: str, **changes) -> dict:
    p = get_product(product_id)
    meta = {**p["meta"], **changes}
    _exec("UPDATE products SET meta = ?, updated = ? WHERE id = ?", (_j(meta), time.time(), product_id))
    return meta


def list_products() -> list[dict]:
    return [{"id": r["id"], "created": r["created"], "updated": r["updated"],
             "name": (_l(r["facts"]).get("product_name") or {}).get("value")}
            for r in _rows("SELECT * FROM products ORDER BY updated DESC")]


# ---------- listings ----------

def add_listing(product_id: str, platform: str, fields: dict, source: str, facts_version: int,
                profile_version: str, report: Optional[dict] = None, note: str = "") -> dict:
    with _LOCK:
        last = _rows("SELECT MAX(version) AS v FROM listings WHERE product_id = ? AND platform = ?",
                     (product_id, platform))[0]["v"] or 0
        cur = _exec("INSERT INTO listings (product_id, platform, version, fields, source, facts_version, "
                    "profile_version, report, note, created) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (product_id, platform, last + 1, _j(fields), source, facts_version, profile_version,
                     _j(report), note, time.time()))
    return get_listing_by_id(cur.lastrowid)


def _listing(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "product_id": r["product_id"], "platform": r["platform"], "version": r["version"],
            "fields": _l(r["fields"]), "source": r["source"], "facts_version": r["facts_version"],
            "profile_version": r["profile_version"], "report": _l(r["report"]), "note": r["note"],
            "created": r["created"]}


def get_listing_by_id(listing_id: int) -> Optional[dict]:
    rows = _rows("SELECT * FROM listings WHERE id = ?", (listing_id,))
    return _listing(rows[0]) if rows else None


def latest_listing(product_id: str, platform: str) -> Optional[dict]:
    rows = _rows("SELECT * FROM listings WHERE product_id = ? AND platform = ? ORDER BY version DESC LIMIT 1",
                 (product_id, platform))
    return _listing(rows[0]) if rows else None


def get_listing_version(product_id: str, platform: str, version: int) -> Optional[dict]:
    rows = _rows("SELECT * FROM listings WHERE product_id = ? AND platform = ? AND version = ?",
                 (product_id, platform, version))
    return _listing(rows[0]) if rows else None


def listing_history(product_id: str, platform: str) -> list[dict]:
    return [_listing(r) for r in _rows(
        "SELECT * FROM listings WHERE product_id = ? AND platform = ? ORDER BY version", (product_id, platform))]


def latest_listings(product_id: str) -> dict[str, dict]:
    rows = _rows("SELECT DISTINCT platform FROM listings WHERE product_id = ?", (product_id,))
    return {r["platform"]: latest_listing(product_id, r["platform"]) for r in rows}


def set_report(listing_id: int, report: dict) -> None:
    _exec("UPDATE listings SET report = ? WHERE id = ?", (_j(report), listing_id))


# ---------- images ----------

def add_image(product_id: str, kind: str, data: bytes, ext: str = "png", platform: str = "",
              method: str = "", meta: Optional[dict] = None, facts_version: int = 0) -> dict:
    image_id = uuid.uuid4().hex[:10]
    path = media_dir(product_id) / f"{kind}_{platform or 'all'}_{method or 'x'}_{image_id}.{ext}"
    path.write_bytes(data)
    _exec("INSERT INTO images VALUES (?,?,?,?,?,?,?,?,?)",
          (image_id, product_id, kind, platform, method, str(path), _j(meta or {}), facts_version, time.time()))
    return get_image(image_id)


def _image(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "product_id": r["product_id"], "kind": r["kind"], "platform": r["platform"],
            "method": r["method"], "path": r["path"], "meta": _l(r["meta"]) or {},
            "facts_version": r["facts_version"], "created": r["created"], "url": f"/media/{r['id']}"}


def get_image(image_id: str) -> Optional[dict]:
    rows = _rows("SELECT * FROM images WHERE id = ?", (image_id,))
    return _image(rows[0]) if rows else None


def list_images(product_id: str, kind: Optional[str] = None) -> list[dict]:
    if kind:
        rows = _rows("SELECT * FROM images WHERE product_id = ? AND kind = ? ORDER BY created", (product_id, kind))
    else:
        rows = _rows("SELECT * FROM images WHERE product_id = ? ORDER BY created", (product_id,))
    return [_image(r) for r in rows]


def update_image_meta(image_id: str, **changes) -> dict:
    img = get_image(image_id)
    meta = {**img["meta"], **changes}
    _exec("UPDATE images SET meta = ? WHERE id = ?", (_j(meta), image_id))
    return get_image(image_id)


# ---------- jobs ----------

def create_job(kind: str, product_id: str, params: dict) -> str:
    job_id = uuid.uuid4().hex[:12]
    now = time.time()
    _exec("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
          (job_id, kind, product_id, "queued", _j(params), None, None, now, now))
    return job_id


def update_job(job_id: str, status: str, result: Any = None, error: Optional[str] = None) -> None:
    _exec("UPDATE jobs SET status = ?, result = COALESCE(?, result), error = ?, updated = ? WHERE id = ?",
          (status, _j(result) if result is not None else None, error, time.time(), job_id))


def get_job(job_id: str) -> Optional[dict]:
    rows = _rows("SELECT * FROM jobs WHERE id = ?", (job_id,))
    if not rows:
        return None
    r = rows[0]
    return {"id": r["id"], "kind": r["kind"], "product_id": r["product_id"], "status": r["status"],
            "params": _l(r["params"]), "result": _l(r["result"]), "error": r["error"],
            "created": r["created"], "updated": r["updated"]}


# ---------- analyses (AI shopper / uniqueness results) ----------

def add_analysis(product_id: str, kind: str, result: dict) -> int:
    return _exec("INSERT INTO analyses (product_id, kind, result, created) VALUES (?,?,?,?)",
                 (product_id, kind, _j(result), time.time())).lastrowid


def latest_analysis(product_id: str, kind: str) -> Optional[dict]:
    rows = _rows("SELECT * FROM analyses WHERE product_id = ? AND kind = ? ORDER BY id DESC LIMIT 1",
                 (product_id, kind))
    return _l(rows[0]["result"]) if rows else None
