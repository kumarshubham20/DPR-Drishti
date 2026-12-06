"""Projects, their isolated document collections, and analysis runs.

Every document and every analysis belongs to exactly one project, so documents of different highway
projects can never be analysed or compared together.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime

import fitz
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from core.config import (ANALYSABLE, DOC_CATEGORIES, MAX_EXTRACT_BYTES, MAX_FILE_BYTES, PROJECT_CATEGORIES, PROJECT_STATUSES,
                         PROJECTS_DIR, SAMPLE)
from core.db import db, log, now, one, rows
from core.security import CAN_EDIT, accessible_project_ids, current_user, get_project_for, require
from core.storage import extract_zip, kind_of, sha1_file, sniff_ok, unique_path
from engine.parsers import classify
from services.analysis import ensure_sample_project, start_analysis

router = APIRouter(prefix="/api")
CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/\-]{1,39}$")
TYPE_TO_CATEGORY = {"DPR_MAIN": "DPR Report", "SCHEDULE_A": "Technical Schedule", "SCHEDULE_B": "Technical Schedule",
                    "SCHEDULE_C": "Technical Schedule", "SCHEDULE_D": "Technical Schedule", "TCS_SCHEDULE": "Technical Schedule",
                    "TCS_DRAWINGS": "Engineering Drawing", "PLAN_PROFILE": "Engineering Drawing", "COST_ESTIMATE": "Cost Estimate",
                    "TRAFFIC_REPORT": "Survey Report", "PAVEMENT_REPORT": "Investigation Report", "OTHER": "Supporting Document"}


class ProjectIn(BaseModel):
    code: str = Field(max_length=40)
    name: str = Field(max_length=150)
    nh_number: str = Field("", max_length=20)
    state: str = Field("", max_length=60)
    start_location: str = Field("", max_length=120)
    end_location: str = Field("", max_length=120)
    length_km: float | None = None
    description: str = Field("", max_length=2000)
    category: str = "Other"
    status: str = "Active"
    assigned_officer_id: int | None = None
    member_ids: list[int] = []


class ProjectPatch(BaseModel):
    name: str | None = Field(None, max_length=150)
    nh_number: str | None = Field(None, max_length=20)
    state: str | None = Field(None, max_length=60)
    start_location: str | None = Field(None, max_length=120)
    end_location: str | None = Field(None, max_length=120)
    length_km: float | None = None
    description: str | None = Field(None, max_length=2000)
    category: str | None = None
    status: str | None = None
    assigned_officer_id: int | None = None
    member_ids: list[int] | None = None


class DocPatch(BaseModel):
    category: str


def _validate(con, d: dict):
    if "name" in d and d["name"] is not None and not d["name"].strip():
        raise HTTPException(400, "Project name is required")
    if d.get("category") is not None and d["category"] not in PROJECT_CATEGORIES:
        raise HTTPException(400, "Unknown project category")
    if d.get("status") is not None and d["status"] not in PROJECT_STATUSES:
        raise HTTPException(400, "Unknown project status")
    if d.get("length_km") is not None and not (0 < d["length_km"] < 5000):
        raise HTTPException(400, "Project length must be between 0 and 5000 km")
    if d.get("nh_number") and not re.match(r"^[A-Za-z0-9 \-/]+$", d["nh_number"]):
        raise HTTPException(400, "Highway number may contain letters, numbers, spaces, - and /")
    ids = ([d["assigned_officer_id"]] if d.get("assigned_officer_id") else []) + list(d.get("member_ids") or [])
    for uid in ids:
        if not one(con.execute("SELECT id FROM users WHERE id = ? AND active = 1", (uid,))):
            raise HTTPException(400, "An assigned officer / member does not exist or is inactive")


def _set_members(con, pid: int, member_ids):
    con.execute("DELETE FROM project_members WHERE project_id = ?", (pid,))
    for uid in set(member_ids or []):
        con.execute("INSERT OR IGNORE INTO project_members (project_id, user_id) VALUES (?,?)", (pid, uid))


def _project_summary(con, p: dict) -> dict:
    pid = p["id"]
    docs = con.execute("SELECT COUNT(*), COALESCE(SUM(size),0) FROM documents WHERE project_id = ? AND state = 'active'", (pid,)).fetchone()
    last = one(con.execute("SELECT * FROM runs WHERE project_id = ? ORDER BY created_at DESC LIMIT 1", (pid,)))
    last_done = one(con.execute("SELECT * FROM runs WHERE project_id = ? AND status = 'done' ORDER BY created_at DESC LIMIT 1", (pid,)))
    officer = one(con.execute("SELECT id, full_name, designation FROM users WHERE id = ?", (p["assigned_officer_id"],))) if p["assigned_officer_id"] else None
    return {**p, "documents": docs[0], "documents_bytes": docs[1], "last_run": last, "last_done_run": last_done, "officer": officer,
            "runs": con.execute("SELECT COUNT(*) FROM runs WHERE project_id = ?", (pid,)).fetchone()[0]}


def _editable(con, user: dict, pid: int) -> dict:
    if user["role"] not in CAN_EDIT:
        raise HTTPException(403, "Your role does not allow this action")
    p = get_project_for(con, user, pid)
    if p["archived"]:
        raise HTTPException(409, "This project is archived. Restore it first.")
    return p


@router.get("/meta/options")
def options(user: dict = Depends(current_user)):
    return {"project_categories": PROJECT_CATEGORIES, "project_statuses": PROJECT_STATUSES, "document_categories": DOC_CATEGORIES}


@router.get("/projects")
def list_projects(q: str = "", state: str = "", status: str = "", archived: int = 0, user: dict = Depends(current_user)):
    with db() as con:
        ids = accessible_project_ids(con, user)
        sql, args = "SELECT * FROM projects WHERE archived = ?", [1 if archived else 0]
        if ids is not None:
            sql += f" AND id IN ({','.join('?' * len(ids)) or 'NULL'})"
            args += ids
        if q.strip():
            sql += " AND (name LIKE ? OR code LIKE ? OR nh_number LIKE ? OR start_location LIKE ? OR end_location LIKE ?)"
            args += [f"%{q.strip()}%"] * 5
        if state:
            sql += " AND state = ?"
            args.append(state)
        if status:
            sql += " AND status = ?"
            args.append(status)
        ps = rows(con.execute(sql + " ORDER BY is_sample DESC, updated_at DESC", args))
        states = sorted({r[0] for r in con.execute("SELECT DISTINCT state FROM projects WHERE state != ''").fetchall()})
        return {"projects": [_project_summary(con, p) for p in ps], "states": states}


@router.post("/projects")
def create_project(body: ProjectIn, user: dict = Depends(require(*CAN_EDIT))):
    d = body.model_dump()
    if not CODE.match(d["code"].strip()):
        raise HTTPException(400, "Project ID: 2–40 characters, letters, numbers, space . _ / -")
    with db() as con:
        _validate(con, d)
        if one(con.execute("SELECT id FROM projects WHERE code = ?", (d["code"].strip(),))):
            raise HTTPException(409, "A project with this Project ID already exists")
        cur = con.execute("""INSERT INTO projects (code, name, nh_number, state, start_location, end_location, length_km, description,
                             category, status, assigned_officer_id, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (d["code"].strip(), d["name"].strip(), d["nh_number"].strip(), d["state"].strip(), d["start_location"].strip(),
                           d["end_location"].strip(), d["length_km"], d["description"].strip(), d["category"], d["status"],
                           d["assigned_officer_id"], user["id"], now(), now()))
        pid = cur.lastrowid
        _set_members(con, pid, set(d["member_ids"]) | {user["id"]})
        log(con, user["id"], "Project created", pid, "project", pid, d["name"].strip())
        return _project_summary(con, one(con.execute("SELECT * FROM projects WHERE id = ?", (pid,))))


@router.get("/projects/{pid}")
def get_project(pid: int, user: dict = Depends(current_user)):
    with db() as con:
        p = get_project_for(con, user, pid)
        out = _project_summary(con, p)
        out["members"] = rows(con.execute("""SELECT u.id, u.full_name, u.designation, u.role FROM project_members m
                                             JOIN users u ON u.id = m.user_id WHERE m.project_id = ? ORDER BY u.full_name""", (pid,)))
        out["documents_list"] = _docs(con, pid)
        out["runs_list"] = rows(con.execute("""SELECT r.*, u.full_name AS by_name FROM runs r LEFT JOIN users u ON u.id = r.created_by
                                               WHERE r.project_id = ? ORDER BY r.created_at DESC""", (pid,)))
        out["can_edit"] = user["role"] in CAN_EDIT and not p["archived"]
        return out


@router.patch("/projects/{pid}")
def update_project(pid: int, body: ProjectPatch, user: dict = Depends(current_user)):
    with db() as con:
        p = _editable(con, user, pid)
        d = {k: v for k, v in body.model_dump(exclude_unset=True).items()}
        _validate(con, d)
        changed = []
        for f in ("name", "nh_number", "state", "start_location", "end_location", "length_km", "description", "category", "status", "assigned_officer_id"):
            if f in d and d[f] != p[f]:
                v = d[f].strip() if isinstance(d[f], str) else d[f]
                con.execute(f"UPDATE projects SET {f} = ? WHERE id = ?", (v, pid))
                changed.append(f)
        if d.get("member_ids") is not None:
            _set_members(con, pid, set(d["member_ids"]) | ({p["created_by"]} if p["created_by"] else set()))
            changed.append("members")
        con.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now(), pid))
        if changed:
            log(con, user["id"], "Project updated", pid, "project", pid, ", ".join(changed))
    return get_project(pid, user)


@router.post("/projects/{pid}/archive")
def archive_project(pid: int, archived: bool = True, user: dict = Depends(current_user)):
    if user["role"] not in CAN_EDIT:
        raise HTTPException(403, "Your role does not allow this action")
    with db() as con:
        get_project_for(con, user, pid)
        con.execute("UPDATE projects SET archived = ?, updated_at = ? WHERE id = ?", (int(archived), now(), pid))
        log(con, user["id"], "Project archived" if archived else "Project restored", pid, "project", pid)
    return {"ok": True, "archived": archived}


# ------------------------------------------------------------------ documents
def _docs(con, pid: int) -> list[dict]:
    ds = rows(con.execute("""SELECT d.*, u.full_name AS uploaded_by_name FROM documents d LEFT JOIN users u ON u.id = d.uploaded_by
                             WHERE d.project_id = ? AND d.state != 'deleted' ORDER BY d.state, d.category, d.name""", (pid,)))
    last = one(con.execute("SELECT id, doc_ids, status FROM runs WHERE project_id = ? AND status IN ('done','error') ORDER BY created_at DESC LIMIT 1", (pid,)))
    analysed = set(json.loads(last["doc_ids"])) if last else set()
    from services.analysis import RUNS_DIR
    res_docs = {}
    if last and last["status"] == "done":
        from core.storage import load_json
        r = load_json(os.path.join(RUNS_DIR, last["id"], "result.json"), {}) or {}
        res_docs = {x["name"]: x for x in r.get("documents", [])}
    for d in ds:
        base = os.path.basename(d["stored_path"])
        d["file_name"] = base
        if not d["analysable"]:
            d["processing"], d["extraction"] = "Stored – format not analysed", "Not applicable"
        elif d["id"] in analysed and base in res_docs:
            x = res_docs[base]
            d["processing"] = "Processed"
            d["engine_type"] = x.get("type_label")
            d["extraction"] = ("Values and formulas read" if x.get("unit") == "sheets" else
                               "Scanned – text not readable (OCR not available)" if x.get("scanned") else "Text and tables extracted")
        elif d["id"] in analysed:
            d["processing"], d["extraction"] = "Failed", "Analysis failed – see history"
        else:
            d["processing"], d["extraction"] = "Not yet analysed", "Pending"
        d.pop("stored_path", None)
    return ds


@router.get("/projects/{pid}/documents")
def list_documents(pid: int, user: dict = Depends(current_user)):
    with db() as con:
        get_project_for(con, user, pid)
        return _docs(con, pid)


def _guess_category(path: str) -> str:
    name = os.path.basename(path)
    text = ""
    if path.lower().endswith(".pdf"):
        try:
            with fitz.open(path) as pdf:
                text = " ".join(pdf[i].get_text() for i in range(min(2, len(pdf))))[:6000]
        except Exception:
            text = ""
    try:
        t = classify(name, text) if path.lower().endswith(ANALYSABLE) else "OTHER"
    except Exception:
        t = "OTHER"
    return TYPE_TO_CATEGORY.get(t, "Supporting Document")


def _page_count(path: str):
    if path.lower().endswith(".pdf"):
        try:
            with fitz.open(path) as pdf:
                return len(pdf)
        except Exception:
            return None
    return None


@router.post("/projects/{pid}/documents")
async def upload_documents(pid: int, files: list[UploadFile] = File(...), category: str = Form("auto"),
                           revision: bool = Form(False), user: dict = Depends(current_user)):
    """Store files in the project's own folder. ZIPs are unpacked safely. Nothing is silently dropped:
    every file ends up in added / duplicates / rejected (with a reason)."""
    if category != "auto" and category not in DOC_CATEGORIES:
        raise HTTPException(400, "Unknown document category")
    with db() as con:
        p = _editable(con, user, pid)
    fdir = os.path.join(PROJECTS_DIR, str(pid), "files")
    tmp = os.path.join(PROJECTS_DIR, str(pid), "incoming-" + datetime.now().strftime("%H%M%S%f"))
    os.makedirs(fdir, exist_ok=True)
    os.makedirs(tmp, exist_ok=True)
    added, duplicates, rejected, superseded = [], [], [], []
    try:
        candidates, budget = [], [MAX_EXTRACT_BYTES]
        for uf in files:
            raw = os.path.basename((uf.filename or "").replace("\\", "/"))
            if not raw:
                continue
            k = kind_of(raw)
            if k == "reject":
                rejected.append({"name": raw, "reason": "file type not accepted (use PDF, Excel, ZIP or common office / drawing formats)"})
                continue
            dest = unique_path(tmp, raw)
            size = 0
            with open(dest, "wb") as out:
                while chunk := await uf.read(1 << 20):
                    size += len(chunk)
                    if size > MAX_FILE_BYTES:
                        break
                    out.write(chunk)
            if size > MAX_FILE_BYTES:
                os.remove(dest)
                rejected.append({"name": raw, "reason": "larger than 1 GB"})
                continue
            if size == 0:
                os.remove(dest)
                rejected.append({"name": raw, "reason": "empty file"})
                continue
            if not sniff_ok(dest):
                os.remove(dest)
                rejected.append({"name": raw, "reason": "the content does not match the file extension (damaged or renamed file)"})
                continue
            if k == "zip":
                extract_zip(dest, tmp, candidates, rejected, budget)
                os.remove(dest)
            else:
                candidates.append(dest)
        with db() as con:
            existing = {r["sha1"]: r for r in rows(con.execute(
                "SELECT id, name, sha1 FROM documents WHERE project_id = ? AND state = 'active'", (pid,)))}
            names = {r[0].lower() for r in con.execute("SELECT name FROM documents WHERE project_id = ? AND state != 'deleted'", (pid,)).fetchall()}
            for c in candidates:
                leaf = os.path.basename(c)
                if not sniff_ok(c):
                    rejected.append({"name": leaf, "reason": "the file is damaged or its content does not match the extension"})
                    continue
                h = sha1_file(c)
                if h in existing:
                    duplicates.append({"name": leaf, "duplicate_of": existing[h]["name"]})
                    continue
                name = leaf
                base, ext = os.path.splitext(leaf)
                i = 2
                while name.lower() in names:
                    name, i = f"{base} ({i}){ext}", i + 1
                final = os.path.join(fdir, name)
                if os.path.exists(final):
                    final = unique_path(fdir, name)
                    name = os.path.basename(final)
                shutil.move(c, final)
                analysable = int(name.lower().endswith(ANALYSABLE))
                cat = category if category != "auto" else (_guess_category(final) if analysable else "Supporting Document")
                sup = None
                if revision and analysable:
                    old = one(con.execute("""SELECT id, name FROM documents WHERE project_id = ? AND state = 'active' AND analysable = 1
                                             AND category = ? AND id NOT IN (SELECT COALESCE(supersedes_id,0) FROM documents)
                                             ORDER BY uploaded_at LIMIT 1""", (pid, cat)))
                    if old and _same_kind(old["name"], name):
                        con.execute("UPDATE documents SET state = 'superseded' WHERE id = ?", (old["id"],))
                        sup = old["id"]
                        superseded.append({"name": old["name"], "by": name})
                cur = con.execute("""INSERT INTO documents (project_id, name, stored_path, source, category, analysable, size, sha1, pages,
                                     supersedes_id, uploaded_by, uploaded_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                                  (pid, name, final, "upload", cat, analysable, os.path.getsize(final), h, _page_count(final), sup, user["id"], now()))
                existing[h] = {"id": cur.lastrowid, "name": name, "sha1": h}
                names.add(name.lower())
                added.append({"id": cur.lastrowid, "name": name, "category": cat, "analysable": bool(analysable)})
            if added:
                log(con, user["id"], "Documents uploaded", pid, "project", pid,
                    f"{len(added)} file(s): " + ", ".join(a["name"] for a in added[:5]) + ("…" if len(added) > 5 else ""))
            con.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now(), pid))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not added and not duplicates and rejected:
        msg = "No file could be added. " + "; ".join(f"{r['name']}: {r['reason']}" for r in rejected[:4])
        if any(r["name"].lower().endswith(".rar") for r in rejected):
            msg += ". RAR files cannot be opened here: unpack them or save them as .zip."
        raise HTTPException(400, msg)
    return {"added": added, "duplicates": duplicates, "rejected": rejected, "superseded": superseded}


def _same_kind(a: str, b: str) -> bool:
    """A revised file replaces an older one only when they are clearly the same document (e.g. 'Schedule B')."""
    from engine.parsers import classify as cl
    try:
        ta, tb = cl(a, ""), cl(b, "")
    except Exception:
        return False
    return ta == tb and ta != "OTHER"


def _doc_for(con, user: dict, did: int) -> dict:
    d = one(con.execute("SELECT * FROM documents WHERE id = ? AND state != 'deleted'", (did,)))
    if not d:
        raise HTTPException(404, "Document not found")
    get_project_for(con, user, d["project_id"])
    return d


@router.patch("/documents/{did}")
def update_document(did: int, body: DocPatch, user: dict = Depends(current_user)):
    if body.category not in DOC_CATEGORIES:
        raise HTTPException(400, "Unknown document category")
    with db() as con:
        d = _doc_for(con, user, did)
        _editable(con, user, d["project_id"])
        con.execute("UPDATE documents SET category = ? WHERE id = ?", (body.category, did))
        log(con, user["id"], "Document category changed", d["project_id"], "document", did, f"{d['name']}: {body.category}")
    return {"ok": True}


@router.delete("/documents/{did}")
def delete_document(did: int, user: dict = Depends(current_user)):
    with db() as con:
        d = _doc_for(con, user, did)
        _editable(con, user, d["project_id"])
        con.execute("UPDATE documents SET state = 'deleted' WHERE id = ?", (did,))
        if d["supersedes_id"]:                       # bring back the version it replaced
            con.execute("UPDATE documents SET state = 'active' WHERE id = ? AND state = 'superseded'", (d["supersedes_id"],))
        log(con, user["id"], "Document deleted", d["project_id"], "document", did, d["name"])
    # NHAI sample files are read in place and are never deleted from disk
    if d["source"] == "upload" and os.path.abspath(d["stored_path"]).startswith(os.path.abspath(PROJECTS_DIR)):
        try:
            os.remove(d["stored_path"])
        except OSError:
            pass
    return {"ok": True}


@router.get("/documents/{did}/file")
def document_file(did: int, user: dict = Depends(current_user)):
    with db() as con:
        d = _doc_for(con, user, did)
    if not os.path.isfile(d["stored_path"]):
        raise HTTPException(404, "File missing on disk")
    return FileResponse(d["stored_path"], filename=d["name"])


@router.get("/documents/{did}/preview")
def document_preview(did: int, page: int = 1, user: dict = Depends(current_user)):
    with db() as con:
        d = _doc_for(con, user, did)
    if not d["stored_path"].lower().endswith(".pdf"):
        raise HTTPException(400, "Preview is available for PDF files")
    with fitz.open(d["stored_path"]) as pdf:
        if not 1 <= page <= len(pdf):
            raise HTTPException(404, "Page out of range")
        pg = pdf[page - 1]
        z = 0.6 if pg.rect.width < 1000 else 0.3
        data = pg.get_pixmap(matrix=fitz.Matrix(z, z)).tobytes("png")
    return Response(data, media_type="image/png", headers={"Cache-Control": "private, max-age=600"})


# ------------------------------------------------------------------ analyses
@router.post("/projects/{pid}/analyses")
def run_analysis(pid: int, user: dict = Depends(current_user)):
    with db() as con:
        p = _editable(con, user, pid)
        docs = rows(con.execute("SELECT * FROM documents WHERE project_id = ? AND state = 'active' AND analysable = 1 ORDER BY id", (pid,)))
        rid = start_analysis(con, p, docs, user)
    return {"id": rid}


def _sample_paths() -> list[str]:
    if not os.path.isdir(SAMPLE):
        return []
    out = []
    for base, _, names in os.walk(SAMPLE):
        if "_zips" in base:
            continue
        out += [os.path.join(base, n) for n in names if n.lower().endswith(ANALYSABLE)]
    if not out:                                   # sample folder holds only the downloaded zips: unpack once
        zips = [os.path.join(b, n) for b, _, ns in os.walk(SAMPLE) for n in ns if n.lower().endswith(".zip")]
        if zips:
            dest = os.path.join(PROJECTS_DIR, "_sample_unpacked")
            os.makedirs(dest, exist_ok=True)
            got, budget = [], [MAX_EXTRACT_BYTES]
            existing = [os.path.join(dest, n) for n in os.listdir(dest)]
            if existing:
                return [p for p in existing if p.lower().endswith(ANALYSABLE)]
            for z in zips:
                extract_zip(z, dest, got, [], budget)
            out = [p for p in got if p.lower().endswith(ANALYSABLE)]
    return sorted(out)


@router.post("/demo")
def demo(user: dict = Depends(require(*CAN_EDIT))):
    """Open the NHAI sample project (created on first use, files read in place) and analyse it."""
    paths = _sample_paths()
    if not paths:
        raise HTTPException(404, "The NHAI sample data was not found. Put it in a folder named 'sample_data' next to the 'dpr_drishti' folder.")
    with db() as con:
        pid = ensure_sample_project(con)
        p = one(con.execute("SELECT * FROM projects WHERE id = ?", (pid,)))
        if p["archived"]:
            con.execute("UPDATE projects SET archived = 0 WHERE id = ?", (pid,))
        have = {r[0] for r in con.execute("SELECT stored_path FROM documents WHERE project_id = ? AND state != 'deleted'", (pid,)).fetchall()}
        n_new = 0
        for path in paths:
            if path in have:
                continue
            con.execute("""INSERT INTO documents (project_id, name, stored_path, source, category, analysable, size, sha1, pages, uploaded_by, uploaded_at)
                           VALUES (?,?,?,?,?,1,?,?,?,?,?)""",
                        (pid, os.path.basename(path), path, "sample", _guess_category(path), os.path.getsize(path), sha1_file(path),
                         _page_count(path), user["id"], now()))
            n_new += 1
        if n_new:
            log(con, user["id"], "Documents uploaded", pid, "project", pid, f"{n_new} NHAI sample file(s) registered (read in place)")
        docs = rows(con.execute("SELECT * FROM documents WHERE project_id = ? AND state = 'active' AND analysable = 1 ORDER BY id", (pid,)))
        rid = start_analysis(con, p, docs, user)
    return {"project_id": pid, "id": rid}
