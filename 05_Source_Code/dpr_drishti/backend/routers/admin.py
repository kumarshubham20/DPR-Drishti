"""Administrator tools: system information and database backups (local only)."""
from __future__ import annotations

import os
import platform
import re
import sqlite3
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from core.config import BACKUP_DIR, DATA_ROOT, DB_PATH, SAMPLE, VERSION
from core.db import db, log
from core.security import require

router = APIRouter(prefix="/api/admin")
BACKUP_NAME = re.compile(r"^drishti-\d{8}-\d{6}\.db$")


def _dir_size(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


@router.get("/system")
def system(user: dict = Depends(require("admin"))):
    with db() as con:
        counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("users", "projects", "documents", "runs", "refs", "activity")}
    return {"version": VERSION, "python": platform.python_version(), "platform": platform.platform(terse=True),
            "data_dir": DATA_ROOT, "db_bytes": os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0,
            "data_bytes": _dir_size(DATA_ROOT), "sample_available": os.path.isdir(SAMPLE), "counts": counts}


@router.get("/backups")
def list_backups(user: dict = Depends(require("admin"))):
    out = []
    for f in sorted(os.listdir(BACKUP_DIR), reverse=True):
        if BACKUP_NAME.match(f):
            p = os.path.join(BACKUP_DIR, f)
            out.append({"name": f, "bytes": os.path.getsize(p), "created": datetime.fromtimestamp(os.path.getmtime(p)).isoformat(timespec="seconds")})
    return out


@router.post("/backups")
def create_backup(user: dict = Depends(require("admin"))):
    """Consistent copy of the database (SQLite online backup). Uploaded files stay in data/projects."""
    name = f"drishti-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
    dest = os.path.join(BACKUP_DIR, name)
    src = sqlite3.connect(DB_PATH)
    try:
        dst = sqlite3.connect(dest)
        with dst:
            src.backup(dst)
        dst.close()
    finally:
        src.close()
    with db() as con:
        log(con, user["id"], "Database backup created", entity="backup", entity_id=name)
    return {"name": name, "bytes": os.path.getsize(dest)}


@router.get("/backups/{name}")
def download_backup(name: str, user: dict = Depends(require("admin"))):
    if not BACKUP_NAME.match(name):
        raise HTTPException(400, "Invalid backup name")
    p = os.path.join(BACKUP_DIR, name)
    if not os.path.isfile(p):
        raise HTTPException(404, "Backup not found")
    return FileResponse(p, filename=name, media_type="application/octet-stream")
