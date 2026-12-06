"""SQLite database (built into Python – nothing to install). One connection per request / thread."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime

from .config import DB_PATH

_init_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  full_name TEXT NOT NULL,
  designation TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL CHECK (role IN ('admin','engineer','reviewer')),
  pw_hash TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  last_login TEXT,
  notif_seen INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
  id INTEGER PRIMARY KEY,
  code TEXT NOT NULL UNIQUE COLLATE NOCASE,
  name TEXT NOT NULL,
  nh_number TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT '',
  start_location TEXT NOT NULL DEFAULT '',
  end_location TEXT NOT NULL DEFAULT '',
  length_km REAL,
  description TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT 'Other',
  status TEXT NOT NULL DEFAULT 'Active',
  assigned_officer_id INTEGER REFERENCES users(id),
  archived INTEGER NOT NULL DEFAULT 0,
  is_sample INTEGER NOT NULL DEFAULT 0,
  created_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_members (
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  PRIMARY KEY (project_id, user_id)
);
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id),
  name TEXT NOT NULL,
  stored_path TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'upload',
  category TEXT NOT NULL,
  analysable INTEGER NOT NULL DEFAULT 1,
  size INTEGER NOT NULL DEFAULT 0,
  sha1 TEXT NOT NULL DEFAULT '',
  pages INTEGER,
  state TEXT NOT NULL DEFAULT 'active',
  supersedes_id INTEGER REFERENCES documents(id),
  uploaded_by INTEGER REFERENCES users(id),
  uploaded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_documents_project ON documents(project_id, state);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY,
  project_id INTEGER REFERENCES projects(id),
  kind TEXT NOT NULL DEFAULT 'Full DPR analysis',
  created_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL,
  finished_at TEXT,
  status TEXT NOT NULL DEFAULT 'running',
  message TEXT NOT NULL DEFAULT '',
  doc_ids TEXT NOT NULL DEFAULT '[]',
  doc_count INTEGER NOT NULL DEFAULT 0,
  total INTEGER,
  critical INTEGER,
  major INTEGER,
  minor INTEGER,
  advisory INTEGER
);
CREATE INDEX IF NOT EXISTS ix_runs_project ON runs(project_id, created_at);
CREATE TABLE IF NOT EXISTS refs (
  id INTEGER PRIMARY KEY,
  category TEXT NOT NULL,
  ref_no TEXT NOT NULL,
  title TEXT NOT NULL,
  version TEXT NOT NULL DEFAULT '',
  pub_date TEXT NOT NULL DEFAULT '',
  effective_date TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'current',
  verified INTEGER NOT NULL DEFAULT 0,
  supersedes_id INTEGER REFERENCES refs(id),
  file_path TEXT,
  file_name TEXT,
  created_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ref_clauses (
  id INTEGER PRIMARY KEY,
  ref_id INTEGER NOT NULL REFERENCES refs(id) ON DELETE CASCADE,
  clause TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  requirement TEXT NOT NULL DEFAULT '',
  rule_key TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS activity (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  user_id INTEGER REFERENCES users(id),
  project_id INTEGER REFERENCES projects(id),
  action TEXT NOT NULL,
  entity TEXT NOT NULL DEFAULT '',
  entity_id TEXT NOT NULL DEFAULT '',
  details TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_activity_project ON activity(project_id, id);
CREATE TABLE IF NOT EXISTS ref_files (
  id INTEGER PRIMARY KEY,
  ref_id INTEGER NOT NULL REFERENCES refs(id) ON DELETE CASCADE,
  kind TEXT NOT NULL DEFAULT 'primary',          -- primary | supporting | replaced (kept, never deleted)
  path TEXT NOT NULL,
  name TEXT NOT NULL,
  size INTEGER NOT NULL DEFAULT 0,
  sha256 TEXT NOT NULL DEFAULT '',
  pages INTEGER,
  uploaded_by INTEGER REFERENCES users(id),
  uploaded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ref_files ON ref_files(ref_id, id);
CREATE TABLE IF NOT EXISTS ref_pages (
  ref_id INTEGER NOT NULL REFERENCES refs(id) ON DELETE CASCADE,
  file_id INTEGER REFERENCES ref_files(id),
  page INTEGER NOT NULL,
  text TEXT NOT NULL DEFAULT '',
  tables TEXT NOT NULL DEFAULT '[]',
  PRIMARY KEY (ref_id, page)
);
-- v3: human decisions on machine results of the v3 modules (drawing fields, BOQ findings, changes, locations).
-- Append-only: the latest row per (run_id, module, item_key) is the current decision; older rows are the history.
CREATE TABLE IF NOT EXISTS item_reviews (
  id INTEGER PRIMARY KEY,
  run_id TEXT NOT NULL,
  project_id INTEGER REFERENCES projects(id),
  module TEXT NOT NULL,
  item_key TEXT NOT NULL,
  action TEXT NOT NULL,
  value TEXT NOT NULL DEFAULT '',
  original TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  assigned_to INTEGER REFERENCES users(id),
  user_id INTEGER REFERENCES users(id),
  at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_item_reviews ON item_reviews(run_id, module, item_key);
-- v3.1: verified GIS data imported by an engineer (GeoJSON, stored unchanged). Never deleted: a newer alignment marks the
-- older one 'replaced'; an engineer can mark a layer 'withdrawn' with a reason.
CREATE TABLE IF NOT EXISTS gis_layers (
  id INTEGER PRIMARY KEY,
  project_id INTEGER REFERENCES projects(id),
  run_id TEXT,
  name TEXT NOT NULL,
  source_note TEXT NOT NULL,
  sha1 TEXT NOT NULL,
  content TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'active',
  state_note TEXT NOT NULL DEFAULT '',
  uploaded_by INTEGER REFERENCES users(id),
  uploaded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_gis_layers ON gis_layers(project_id, state);
-- v3: problems a reviewer found that the tool did not report (false negatives for the accuracy benchmark)
CREATE TABLE IF NOT EXISTS missed_findings (
  id INTEGER PRIMARY KEY,
  run_id TEXT NOT NULL,
  project_id INTEGER REFERENCES projects(id),
  module TEXT NOT NULL,
  description TEXT NOT NULL,
  doc TEXT NOT NULL DEFAULT '',
  page INTEGER,
  user_id INTEGER REFERENCES users(id),
  at TEXT NOT NULL
);
"""

# Columns added after v2.0 shipped. Added in place (ALTER TABLE ... ADD COLUMN), never dropped or rewritten,
# so existing reference records, clauses and project data stay exactly as they were.
MIGRATIONS = [
    ("users", "can_verify_refs", "INTEGER NOT NULL DEFAULT 0"),
    ("refs", "review_state", "TEXT NOT NULL DEFAULT ''"),       # pending_review | under_review | verified | rejected
    ("refs", "review_comment", "TEXT NOT NULL DEFAULT ''"),
    ("refs", "verified_by", "INTEGER REFERENCES users(id)"),
    ("refs", "verified_at", "TEXT"),
    ("refs", "updated_by", "INTEGER REFERENCES users(id)"),
    ("refs", "updated_at", "TEXT"),
    ("refs", "extract_status", "TEXT NOT NULL DEFAULT ''"),     # '' | running | done | no_text | failed
    ("refs", "extract_message", "TEXT NOT NULL DEFAULT ''"),
    ("ref_clauses", "state", "TEXT NOT NULL DEFAULT 'approved'"),  # approved | proposed
    ("ref_clauses", "origin", "TEXT NOT NULL DEFAULT 'manual'"),   # manual | extracted | carried | seed
    ("ref_clauses", "page", "INTEGER"),
    ("ref_clauses", "excerpt", "TEXT NOT NULL DEFAULT ''"),
    ("ref_clauses", "notes", "TEXT NOT NULL DEFAULT ''"),
    ("ref_clauses", "params", "TEXT NOT NULL DEFAULT '{}'"),       # numeric limits entered by an authorised user
    ("ref_clauses", "created_by", "INTEGER REFERENCES users(id)"),
    ("ref_clauses", "created_at", "TEXT"),
    ("ref_clauses", "approved_by", "INTEGER REFERENCES users(id)"),
    ("ref_clauses", "approved_at", "TEXT"),
]


def _migrate(con):
    for table, col, ddl in MIGRATIONS:
        have = {r[1] for r in con.execute(f"PRAGMA table_info({table})").fetchall()}
        if col not in have:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
    con.execute("UPDATE refs SET review_state = CASE WHEN verified = 1 THEN 'verified' ELSE 'pending_review' END WHERE review_state = ''")
    # reference files stored before v2.1 (one per reference) become the primary file entry
    for r in con.execute("""SELECT id, file_path, file_name, created_by, created_at FROM refs WHERE file_path IS NOT NULL
                            AND id NOT IN (SELECT ref_id FROM ref_files)""").fetchall():
        size = os.path.getsize(r[1]) if os.path.isfile(r[1]) else 0
        con.execute("INSERT INTO ref_files (ref_id, kind, path, name, size, uploaded_by, uploaded_at) VALUES (?, 'primary', ?, ?, ?, ?, ?)",
                    (r[0], r[1], r[2] or os.path.basename(r[1]), size, r[3], r[4]))
    con.execute("CREATE INDEX IF NOT EXISTS ix_ref_clauses ON ref_clauses(ref_id, state)")


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, timeout=15, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 15000")
    return con


@contextmanager
def db():
    con = connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def one(cur) -> dict | None:
    r = cur.fetchone()
    return dict(r) if r else None


# Reference seeded on first start. Only the provisions the rule engine already relies on are listed,
# exactly as reproduced in the project's Schedule B; they are marked "not verified" until an NHAI
# domain expert confirms them against the official publication (nothing is invented here).
SEED_REFERENCE = {
    "category": "IRC Code", "ref_no": "IRC:SP:84-2019",
    "title": "Manual of Specifications and Standards for Four Laning of Highways",
    "version": "2019", "pub_date": "2019", "source": "Indian Roads Congress",
    "notes": "Clause values below are taken as reproduced in the sample project's Schedule B and used by the rule "
             "engine (rulebook.json). Verify against the official IRC publication before production use.",
    "clauses": [
        ("Cl. 2.10.2", "Vertical and horizontal clearances at underpasses",
         "VUP: min. 5.5 m vertical, 20.0 m horizontal; LVUP: 4.0 m / 12.0 m; SVUP: 4.0 m / 7.0 m; "
         "PUP (pedestrian / cattle): 3.0 m / 7.0 m (PUP values to be verified against the latest MoRTH circular).",
         "underpass_clearance",
         {"underpass_clearance.VUP.min_vertical_m": 5.5, "underpass_clearance.VUP.min_horizontal_m": 20.0,
          "underpass_clearance.LVUP.min_vertical_m": 4.0, "underpass_clearance.LVUP.min_horizontal_m": 12.0,
          "underpass_clearance.SVUP.min_vertical_m": 4.0, "underpass_clearance.SVUP.min_horizontal_m": 7.0,
          "underpass_clearance.PUP.min_vertical_m": 3.0, "underpass_clearance.PUP.min_horizontal_m": 7.0}),
        ("Cl. 2.15", "Service road / slip road carriageway width",
         "5.5 m (7.0 m with shyness); up to 10.0 m where the existing road is utilised.", "service_road_width_m",
         {"service_road_width_m.min": 5.5, "service_road_width_m.max": 10.0}),
        ("Table 2.1", "Design speed – plain and rolling terrain", "Ruling 100 km/h, minimum 80 km/h.", "design_speed_kmph",
         {"design_speed_kmph.plain_rolling_ruling": 100, "design_speed_kmph.plain_rolling_min": 80}),
        ("Cl. 2.17", "Typical cross-sections", "4-lane = 2 × 7.0 m carriageway; TCS to be specified for the full project length; "
         "every TCS listed must be shown on a TCS drawing (Schedule B Cl. 2.10).", "tcs_drawings", {"tcs_drawings.carriageway_mm": 7000}),
        ("Cl. 2.9", "Cross-fall (camber)", "Camber values used by the rule engine: 2.0 %, 2.5 %, 3.0 %.", "camber", {"tcs_drawings.allowed_camber_pct": [2.0, 2.5, 3.0]}),
    ],
}


def init_db():
    with _init_lock, db() as con:
        con.executescript(SCHEMA)
        _migrate(con)
        if not con.execute("SELECT 1 FROM refs LIMIT 1").fetchone():
            s = SEED_REFERENCE
            cur = con.execute(
                "INSERT INTO refs (category, ref_no, title, version, pub_date, source, notes, status, verified, review_state, created_at) "
                "VALUES (?,?,?,?,?,?,?,'current',0,'pending_review',?)",
                (s["category"], s["ref_no"], s["title"], s["version"], s["pub_date"], s["source"], s["notes"], now()))
            for clause, title, req, key, params in s["clauses"]:
                con.execute("""INSERT INTO ref_clauses (ref_id, clause, title, requirement, rule_key, state, origin, params, created_at)
                               VALUES (?,?,?,?,?,'approved','seed',?,?)""", (cur.lastrowid, clause, title, req, key, json.dumps(params), now()))


def log(con, user_id, action: str, project_id=None, entity: str = "", entity_id="", details=""):
    """Audit trail and activity feed (one table)."""
    if isinstance(details, (dict, list)):
        details = json.dumps(details, ensure_ascii=False)
    con.execute("INSERT INTO activity (at, user_id, project_id, action, entity, entity_id, details) VALUES (?,?,?,?,?,?,?)",
                (now(), user_id, project_id, action, entity, str(entity_id or ""), str(details or "")[:2000]))
