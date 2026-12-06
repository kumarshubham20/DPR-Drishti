"""Engineering reference library: IRC codes, MoRTH specifications, NHAI / Ministry circulars.

Two independent states per reference:
  lifecycle  current (shown as "Active") · superseded · withdrawn
  review     pending_review → under_review → verified   (or rejected)

Permissions
  administrator          everything, including verification and withdrawal
  reviewer               add and edit references, move them under review, manage clauses;
                         verifies only if an administrator authorised the account (can_verify_refs)
  engineer               propose references, upload documents, propose clauses; edits only own
                         unverified proposals; verifies only if authorised
History is never overwritten: a new edition is a new record (the old one is marked superseded only
when the new edition is verified), replaced files are kept, and every change is in the audit trail.
Only approved clauses of verified, active, in-force references are used by technical validation
(services/refbasis.py).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import shutil

import pymupdf
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from core.config import MAX_REF_FILE_BYTES, REF_CATEGORIES, REFS_DIR, RULEBOOK
from core.db import db, log, now, one, rows
from core.security import can_verify_refs, current_user
from core.storage import load_json, safe_name, unique_path
from services.refbasis import clean_params, effective_rules, param_meta, params_text
from services.refextract import start_extraction

router = APIRouter(prefix="/api")
RULE_KEYS = {
    "underpass_clearance": "Underpass vertical / horizontal clearance",
    "service_road_width_m": "Service / slip road width",
    "design_speed_kmph": "Design speed",
    "tcs_drawings": "TCS drawings – carriageway width",
    "camber": "TCS drawings – camber",
    "tcs_continuity": "TCS for the full project length",
}
REF_STATUSES = ("current", "superseded", "withdrawn")
REVIEW_STATES = ("pending_review", "under_review", "verified", "rejected")
CATEGORY_ALIASES = {"irc": "IRC Code", "morth": "MoRTH Specification", "nhai": "NHAI Circular", "ministry": "Ministry Circular",
                    "mortH".lower(): "MoRTH Specification", "other": "Other verified document"}
DATE_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
WAIT_EXTRACTION = False          # tests set this so extraction finishes inside the request
META_FIELDS = ("category", "ref_no", "title", "version", "pub_date", "effective_date", "source", "notes")
LABELS = {"category": "category", "ref_no": "reference number", "title": "title", "version": "version", "pub_date": "publication date",
          "effective_date": "effective date", "source": "issuing authority", "notes": "technical notes", "status": "status"}


# ------------------------------------------------------------------ models
class RefPatch(BaseModel):
    category: str | None = None
    ref_no: str | None = Field(None, max_length=60)
    title: str | None = Field(None, max_length=200)
    version: str | None = Field(None, max_length=40)
    pub_date: str | None = Field(None, max_length=20)
    effective_date: str | None = Field(None, max_length=20)
    source: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=4000)
    status: str | None = None
    verified: bool | None = None          # kept for older clients: true = verify, false = reopen


class ReviewIn(BaseModel):
    action: str                            # under_review | verify | reject | reopen
    comment: str = Field("", max_length=1000)


class ClauseIn(BaseModel):
    clause: str = Field(max_length=40)
    title: str = Field("", max_length=200)
    requirement: str = Field("", max_length=4000)
    rule_key: str = ""
    notes: str = Field("", max_length=2000)
    page: int | None = Field(None, ge=1, le=100000)
    params: dict = Field(default_factory=dict)
    approve: bool = False


class ApproveIn(BaseModel):
    """Optional corrections made while reviewing; omitted fields keep the proposed values."""
    clause: str | None = Field(None, max_length=40)
    title: str | None = Field(None, max_length=200)
    requirement: str | None = Field(None, max_length=4000)
    rule_key: str | None = None
    notes: str | None = Field(None, max_length=2000)
    page: int | None = Field(None, ge=1, le=100000)
    params: dict | None = None


# ------------------------------------------------------------------ helpers
def _get(con, rid: int) -> dict:
    r = one(con.execute("SELECT * FROM refs WHERE id = ?", (rid,)))
    if not r:
        raise HTTPException(404, "Reference not found")
    return r


def _clause(con, cid: int) -> dict:
    c = one(con.execute("SELECT * FROM ref_clauses WHERE id = ?", (cid,)))
    if not c:
        raise HTTPException(404, "Clause not found")
    return c


def _public(r: dict) -> dict:
    r = dict(r)
    r["has_file"] = bool(r.pop("file_path", None))
    r["verified"] = r.get("review_state") == "verified"
    return r


def _is_reviewer(user) -> bool:
    return user["role"] in ("admin", "reviewer")


def perms(user: dict, r: dict) -> dict:
    verifier = can_verify_refs(user)
    locked = r["status"] == "superseded"
    own = r.get("created_by") == user["id"]
    verified = r["review_state"] == "verified"
    can_edit = not locked and (_is_reviewer(user) or (own and not verified)) and (not verified or verifier)
    return {"edit": can_edit, "review": not locked and _is_reviewer(user) and r["review_state"] in ("pending_review", "rejected"),
            "verify": not locked and verifier and r["status"] == "current" and not verified,
            "reject": not locked and verifier and r["review_state"] in ("pending_review", "under_review"),
            "reopen": not locked and verifier and verified,
            "upload_primary": can_edit and not verified, "upload_supporting": not locked,
            "new_edition": r["status"] == "current", "extract": not locked and (can_edit or _is_reviewer(user)),
            "add_clause": not locked, "approve_clauses": not locked and verifier,
            "withdraw": user["role"] == "admin" and r["status"] == "current",
            "reactivate": user["role"] == "admin" and r["status"] == "withdrawn"}


def clause_perms(user: dict, c: dict, r: dict) -> dict:
    p = perms(user, r)
    verifier = can_verify_refs(user)
    own = c.get("created_by") == user["id"]
    proposed = c["state"] == "proposed"
    return {"edit": r["status"] != "superseded" and (verifier or (proposed and (_is_reviewer(user) or own))),
            "approve": proposed and p["approve_clauses"],
            "delete": r["status"] != "superseded" and ((proposed and (_is_reviewer(user) or own)) or user["role"] == "admin")}


def _check_dates(*vals):
    for v in vals:
        if v and not DATE_RE.match(v):
            raise HTTPException(400, "Dates must be written as YYYY, YYYY-MM or YYYY-MM-DD")


def _check_category(category: str) -> str:
    if category in REF_CATEGORIES:
        return category
    alias = CATEGORY_ALIASES.get((category or "").strip().lower())
    if alias:
        return alias
    raise HTTPException(400, "Choose a valid category (IRC, MoRTH, NHAI, Ministry or Other)")


def _allowed_initial_state(user: dict, wanted: str) -> str:
    wanted = wanted or "pending_review"
    if wanted not in ("pending_review", "under_review", "verified"):
        raise HTTPException(400, "A new reference can start as pending review, under review or verified")
    if wanted == "verified" and not can_verify_refs(user):
        raise HTTPException(403, "Your account is not authorised to mark references verified. Save it as pending review.")
    if wanted == "under_review" and not _is_reviewer(user):
        raise HTTPException(403, "Engineers propose references; a reviewer moves them under review")
    return wanted


async def _receive_pdf(file: UploadFile) -> dict:
    """Stream an upload to a temporary file, enforcing size, PDF signature, readability and no password."""
    name = os.path.basename(file.filename or "")[:150]
    if not name.lower().endswith(".pdf"):
        raise HTTPException(400, "Reference documents must be PDF files (.pdf)")
    tmp = unique_path(REFS_DIR, f"upload-{os.urandom(6).hex()}.part.pdf")
    h, size = hashlib.sha256(), 0
    try:
        with open(tmp, "wb") as out:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > MAX_REF_FILE_BYTES:
                    raise HTTPException(413, "Reference file is larger than 200 MB")
                h.update(chunk)
                out.write(chunk)
        if size == 0:
            raise HTTPException(400, "The file is empty")
        with open(tmp, "rb") as f:
            if not f.read(5).startswith(b"%PDF"):
                raise HTTPException(400, "The file is not a valid PDF (wrong file signature)")
        try:
            d = pymupdf.open(tmp)
            locked, pages = d.needs_pass, d.page_count
            d.close()
        except Exception:
            raise HTTPException(400, "The PDF could not be opened (damaged file)") from None
        if locked:
            raise HTTPException(400, "Password-protected PDFs cannot be read. Upload an unprotected copy.")
    except HTTPException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return {"tmp": tmp, "name": name, "size": size, "sha256": h.hexdigest(), "pages": pages}


def _store_file(con, rid: int, f: dict, kind: str, user: dict) -> int:
    folder = os.path.join(REFS_DIR, str(rid))
    os.makedirs(folder, exist_ok=True)
    dest = unique_path(folder, safe_name(f["name"]))
    shutil.move(f["tmp"], dest)
    if kind == "primary":
        con.execute("UPDATE ref_files SET kind = 'replaced' WHERE ref_id = ? AND kind = 'primary'", (rid,))
        con.execute("UPDATE refs SET file_path = ?, file_name = ? WHERE id = ?", (dest, f["name"], rid))
    cur = con.execute("""INSERT INTO ref_files (ref_id, kind, path, name, size, sha256, pages, uploaded_by, uploaded_at)
                         VALUES (?,?,?,?,?,?,?,?,?)""", (rid, kind, dest, f["name"], f["size"], f["sha256"], f["pages"], user["id"], now()))
    return cur.lastrowid


def _touch(con, rid, user):
    con.execute("UPDATE refs SET updated_by = ?, updated_at = ? WHERE id = ?", (user["id"], now(), rid))


def _short(v) -> str:
    v = "" if v is None else str(v)
    return (v[:60] + "…") if len(v) > 60 else (v or "–")


def _apply_verify(con, r: dict, user: dict, comment: str):
    con.execute("""UPDATE refs SET review_state = 'verified', verified = 1, verified_by = ?, verified_at = ?, review_comment = ?
                   WHERE id = ?""", (user["id"], now(), comment, r["id"]))
    if r.get("supersedes_id"):
        old = one(con.execute("SELECT * FROM refs WHERE id = ?", (r["supersedes_id"],)))
        if old and old["status"] == "current":
            con.execute("UPDATE refs SET status = 'superseded' WHERE id = ?", (old["id"],))
            log(con, user["id"], "Reference superseded", entity="reference", entity_id=old["id"],
                details=f"{old['ref_no']} {old['version']} superseded by verified edition {r['ref_no']} {r['version']}")


# ------------------------------------------------------------------ read
@router.get("/references/meta")
def ref_meta(user: dict = Depends(current_user)):
    return {"categories": list(REF_CATEGORIES), "statuses": list(REF_STATUSES), "review_states": list(REVIEW_STATES),
            "rule_keys": RULE_KEYS, "params": param_meta(load_json(RULEBOOK, {})),
            "me": {"can_verify": can_verify_refs(user), "is_reviewer": _is_reviewer(user), "is_admin": user["role"] == "admin"}}


@router.get("/references")
def list_refs(q: str = "", category: str = "", status: str = "", review_state: str = "", text: int = 0,
              user: dict = Depends(current_user)):
    sql = """SELECT r.*, u.full_name AS by_name, v.full_name AS verified_by_name,
               (SELECT COUNT(*) FROM ref_clauses c WHERE c.ref_id = r.id AND c.state = 'approved') AS clauses,
               (SELECT COUNT(*) FROM ref_clauses c WHERE c.ref_id = r.id AND c.state = 'proposed') AS proposed,
               (SELECT COUNT(*) FROM ref_files f WHERE f.ref_id = r.id) AS files
             FROM refs r LEFT JOIN users u ON u.id = r.created_by LEFT JOIN users v ON v.id = r.verified_by WHERE 1=1"""
    args: list = []
    if q.strip():
        like = f"%{q.strip()}%"
        cond = "r.ref_no LIKE ? OR r.title LIKE ? OR r.source LIKE ? OR r.version LIKE ? OR r.category LIKE ? OR r.notes LIKE ?"
        args += [like] * 6
        if text:
            cond += " OR r.id IN (SELECT ref_id FROM ref_pages WHERE text LIKE ?) OR r.id IN (SELECT ref_id FROM ref_clauses WHERE clause LIKE ? OR title LIKE ? OR requirement LIKE ?)"
            args += [like] * 4
        sql += f" AND ({cond})"
    if category:
        sql += " AND r.category = ?"
        args.append(category)
    if status:
        sql += " AND r.status = ?"
        args.append(status)
    if review_state:
        sql += " AND r.review_state = ?"
        args.append(review_state)
    with db() as con:
        items = [_public(r) for r in rows(con.execute(sql + " ORDER BY r.category, r.ref_no, r.id DESC", args))]
        _, basis = effective_rules(con, load_json(RULEBOOK, {}))
        stats = {"total": con.execute("SELECT COUNT(*) FROM refs").fetchone()[0]}
        for st in REVIEW_STATES:
            stats[st] = con.execute("SELECT COUNT(*) FROM refs WHERE review_state = ? AND status = 'current'", (st,)).fetchone()[0]
        stats["superseded"] = con.execute("SELECT COUNT(*) FROM refs WHERE status = 'superseded'").fetchone()[0]
        stats["withdrawn"] = con.execute("SELECT COUNT(*) FROM refs WHERE status = 'withdrawn'").fetchone()[0]
        stats["with_document"] = con.execute("SELECT COUNT(DISTINCT ref_id) FROM ref_files").fetchone()[0]
    governing = {}
    for k, b in basis.items():
        if b["verified"]:
            governing.setdefault(b["ref_id"], []).append(RULE_KEYS.get(k, k))
    for it in items:
        it["governs"] = governing.get(it["id"], [])
    return {"items": items, "stats": stats}


@router.get("/references/import-template.csv")
def import_template(user: dict = Depends(current_user)):
    body = ("category,reference_number,title,version,publication_date,effective_date,issuing_authority,notes\r\n"
            "IRC,IRC:XX-YYYY,Title as printed on the publication,YYYY,YYYY-MM-DD,YYYY-MM-DD,Indian Roads Congress,optional notes\r\n")
    return Response(body, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="reference-import-template.csv"'})


@router.get("/references/{rid}")
def get_ref(rid: int, user: dict = Depends(current_user)):
    with db() as con:
        r = _get(con, rid)
        clauses = rows(con.execute("""SELECT c.*, u.full_name AS created_by_name, a.full_name AS approved_by_name FROM ref_clauses c
                                      LEFT JOIN users u ON u.id = c.created_by LEFT JOIN users a ON a.id = c.approved_by
                                      WHERE c.ref_id = ? ORDER BY CASE c.state WHEN 'approved' THEN 0 ELSE 1 END, c.id""", (rid,)))
        files = rows(con.execute("""SELECT f.id, f.kind, f.name, f.size, f.sha256, f.pages, f.uploaded_at, u.full_name AS by_name FROM ref_files f
                                    LEFT JOIN users u ON u.id = f.uploaded_by WHERE f.ref_id = ? ORDER BY f.id DESC""", (rid,)))
        history, cur, seen = [], r, {rid}
        while cur.get("supersedes_id") and cur["supersedes_id"] not in seen:
            cur = one(con.execute("SELECT * FROM refs WHERE id = ?", (cur["supersedes_id"],)))
            if not cur:
                break
            seen.add(cur["id"])
            history.append(_public(cur))
        newer = rows(con.execute("SELECT * FROM refs WHERE supersedes_id = ? ORDER BY id DESC", (rid,)))
        activity = rows(con.execute("""SELECT a.at, a.action, a.details, u.full_name AS by_name FROM activity a LEFT JOIN users u ON u.id = a.user_id
                                       WHERE a.entity = 'reference' AND a.entity_id = ? ORDER BY a.id DESC LIMIT 100""", (str(rid),)))
        names = {x["id"]: x["full_name"] for x in rows(con.execute("SELECT id, full_name FROM users"))}
        pages = con.execute("SELECT COUNT(*), SUM(json_array_length(tables)) FROM ref_pages WHERE ref_id = ?", (rid,)).fetchone()
        _, basis = effective_rules(con, load_json(RULEBOOK, {}))
    governs = [{"rule_key": k, "rule": RULE_KEYS.get(k, k), **b} for k, b in basis.items() if b.get("ref_id") == rid]
    for c in clauses:
        c["params"] = json.loads(c.get("params") or "{}")
        c["perms"] = clause_perms(user, c, r)
    return {**_public(r), "clause_list": clauses, "files": files, "older_versions": history, "newer_versions": [_public(x) for x in newer],
            "activity": activity, "governs": governs, "perms": perms(user, r),
            "created_by_name": names.get(r["created_by"]), "verified_by_name": names.get(r["verified_by"]),
            "updated_by_name": names.get(r["updated_by"]), "extracted_pages": pages[0] or 0, "extracted_tables": pages[1] or 0}


@router.get("/references/{rid}/pages/{page}")
def ref_page(rid: int, page: int, user: dict = Depends(current_user)):
    with db() as con:
        _get(con, rid)
        p = one(con.execute("SELECT page, text, tables FROM ref_pages WHERE ref_id = ? AND page = ?", (rid, page)))
    if not p:
        raise HTTPException(404, "No extracted text for this page")
    return {"page": p["page"], "text": p["text"], "tables": json.loads(p["tables"] or "[]")}


@router.get("/references/{rid}/file")
def ref_file(rid: int, user: dict = Depends(current_user)):
    with db() as con:
        f = one(con.execute("SELECT * FROM ref_files WHERE ref_id = ? AND kind = 'primary' ORDER BY id DESC LIMIT 1", (rid,)))
        if not f:
            _get(con, rid)
    if not f or not os.path.isfile(f["path"]):
        raise HTTPException(404, "No document file is stored for this reference")
    return FileResponse(f["path"], filename=f["name"], media_type="application/pdf")


@router.get("/references/files/{fid}")
def ref_file_by_id(fid: int, user: dict = Depends(current_user)):
    with db() as con:
        f = one(con.execute("SELECT * FROM ref_files WHERE id = ?", (fid,)))
    if not f or not os.path.isfile(f["path"]):
        raise HTTPException(404, "File not found")
    return FileResponse(f["path"], filename=f["name"], media_type="application/pdf")


# ------------------------------------------------------------------ create / edit
@router.post("/references")
async def create_ref(category: str = Form(""), ref_no: str = Form(""), title: str = Form(""), version: str = Form(""),
                     pub_date: str = Form(""), effective_date: str = Form(""), source: str = Form(""), notes: str = Form(""),
                     review_state: str = Form(""), verified: bool = Form(False), supersedes_id: int | None = Form(None),
                     clauses_json: str = Form("[]"), extract: bool = Form(True), file: UploadFile | None = File(None),
                     user: dict = Depends(current_user)):
    category = _check_category(category)
    ref_no, title, version = ref_no.strip()[:60], title.strip()[:200], version.strip()[:40]
    pub_date, effective_date = pub_date.strip()[:20], effective_date.strip()[:20]
    if not ref_no or not title:
        raise HTTPException(400, "Reference number and title are required")
    _check_dates(pub_date, effective_date)
    state = _allowed_initial_state(user, "verified" if verified and not review_state else review_state)
    try:
        clauses_in = [ClauseIn(**c) for c in json.loads(clauses_json or "[]")][:200]
    except Exception:
        raise HTTPException(400, "Clause rows are not valid") from None
    for c in clauses_in:
        if not c.clause.strip():
            raise HTTPException(400, "Every clause row needs a clause number")
    f = await _receive_pdf(file) if file is not None and file.filename else None
    try:
        with db() as con:
            old = _get(con, supersedes_id) if supersedes_id else None
            if old and old["status"] != "current":
                raise HTTPException(409, "A new edition can only be added to the active version")
            dup = one(con.execute("""SELECT id FROM refs WHERE category = ? AND ref_no = ? COLLATE NOCASE AND version = ? COLLATE NOCASE
                                     AND status != 'withdrawn'""", (category, ref_no, version)))
            if dup:
                raise HTTPException(409, f"{ref_no} {version or ''} is already in the library – open it, or add a new edition with a different version")
            cur = con.execute("""INSERT INTO refs (category, ref_no, title, version, pub_date, effective_date, source, notes, status, verified,
                                 review_state, supersedes_id, created_by, created_at, updated_by, updated_at)
                                 VALUES (?,?,?,?,?,?,?,?,'current',0,?,?,?,?,?,?)""",
                              (category, ref_no, title, version, pub_date, effective_date, source.strip()[:200], notes.strip()[:4000],
                               "pending_review" if state == "verified" else state, supersedes_id, user["id"], now(), user["id"], now()))
            rid = cur.lastrowid
            if old:
                con.execute("""INSERT INTO ref_clauses (ref_id, clause, title, requirement, rule_key, state, origin, page, excerpt, notes, params,
                               created_by, created_at, approved_by, approved_at)
                               SELECT ?, clause, title, requirement, rule_key, state, 'carried', NULL, '', notes, params, ?, ?, approved_by, approved_at
                               FROM ref_clauses WHERE ref_id = ? AND state = 'approved'""", (rid, user["id"], now(), old["id"]))
                log(con, user["id"], "Reference edition added", entity="reference", entity_id=rid,
                    details=f"{ref_no} {version} – new edition of {old['ref_no']} {old['version']} (previous edition kept)")
                log(con, user["id"], "New edition proposed", entity="reference", entity_id=old["id"], details=f"{ref_no} {version}")
            else:
                log(con, user["id"], "Reference added", entity="reference", entity_id=rid,
                    details=f"{ref_no} {version} ({category}) – {'proposed' if state == 'pending_review' else state.replace('_', ' ')}")
            approve = can_verify_refs(user)
            for c in clauses_in:
                params = _params_or_400(c.rule_key, c.params)
                con.execute("""INSERT INTO ref_clauses (ref_id, clause, title, requirement, rule_key, state, origin, page, notes, params,
                               created_by, created_at, approved_by, approved_at) VALUES (?,?,?,?,?,?,'manual',?,?,?,?,?,?,?)""",
                            (rid, c.clause.strip(), c.title.strip(), c.requirement.strip(), c.rule_key, "approved" if approve else "proposed",
                             c.page, c.notes.strip(), json.dumps(params), user["id"], now(), user["id"] if approve else None, now() if approve else None))
            file_id = None
            if f:
                file_id = _store_file(con, rid, f, "primary", user)
                log(con, user["id"], "Reference document uploaded", entity="reference", entity_id=rid,
                    details=f"{f['name']} ({f['pages']} pages, sha256 {f['sha256'][:12]}…)")
            r = _get(con, rid)
            if state == "verified":
                _apply_verify(con, r, user, "Verified on entry")
                log(con, user["id"], "Reference verified", entity="reference", entity_id=rid, details=f"{ref_no} {version}")
            out = _public(_get(con, rid))
    finally:
        if f and os.path.exists(f["tmp"]):
            os.remove(f["tmp"])
    if f and extract:
        _extract(rid, user)
    return out


def _params_or_400(rule_key: str, params) -> dict:
    if rule_key and rule_key not in RULE_KEYS:
        raise HTTPException(400, "Unknown validation rule")
    try:
        return clean_params(rule_key, params)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.patch("/references/{rid}")
def update_ref(rid: int, body: RefPatch, user: dict = Depends(current_user)):
    with db() as con:
        r = _get(con, rid)
        p = perms(user, r)
        changes = []
        meta_change = any(getattr(body, f) is not None and getattr(body, f).strip() != (r[f] or "") for f in META_FIELDS)
        if meta_change and not p["edit"]:
            if r["status"] == "superseded":
                raise HTTPException(409, "Superseded editions are kept unchanged as history")
            if r["review_state"] == "verified":
                raise HTTPException(403, "This reference is verified. Only an authorised verifier can change it – or add a new edition.")
            raise HTTPException(403, "Engineers can edit only their own references that are not yet verified")
        if body.category is not None:
            body.category = _check_category(body.category)
        _check_dates(body.pub_date, body.effective_date)
        for f in META_FIELDS:
            v = getattr(body, f)
            if v is not None and v.strip() != (r[f] or ""):
                if f in ("ref_no", "title") and not v.strip():
                    raise HTTPException(400, "Reference number and title are required")
                con.execute(f"UPDATE refs SET {f} = ? WHERE id = ?", (v.strip(), rid))
                changes.append(f"{LABELS[f]}: {_short(r[f])} → {_short(v.strip())}")
        if body.status is not None and body.status != r["status"]:
            if body.status not in REF_STATUSES:
                raise HTTPException(400, "Status must be active (current), superseded or withdrawn")
            if user["role"] != "admin":
                raise HTTPException(403, "Only an administrator can withdraw, reactivate or supersede a reference")
            con.execute("UPDATE refs SET status = ? WHERE id = ?", (body.status, rid))
            changes.append(f"status: {r['status']} → {body.status}")
        if changes:
            _touch(con, rid, user)
            log(con, user["id"], "Reference updated", entity="reference", entity_id=rid, details=f"{r['ref_no']}: " + "; ".join(changes))
    if body.verified is not None:
        if body.verified and r["review_state"] != "verified":
            review(rid, ReviewIn(action="verify"), user)
        elif not body.verified and r["review_state"] == "verified":
            review(rid, ReviewIn(action="reopen", comment="Marked not verified"), user)
    with db() as con:
        return _public(_get(con, rid))


@router.post("/references/{rid}/review")
def review(rid: int, body: ReviewIn, user: dict = Depends(current_user)):
    with db() as con:
        r = _get(con, rid)
        p = perms(user, r)
        a, comment = body.action, body.comment.strip()
        if a == "under_review":
            if not p["review"]:
                raise HTTPException(403, "Only a reviewer or administrator can take a pending reference under review")
            con.execute("UPDATE refs SET review_state = 'under_review', review_comment = ? WHERE id = ?", (comment, rid))
            msg = "Reference taken under review"
        elif a == "verify":
            if not p["verify"]:
                raise HTTPException(403, "Your account is not authorised to verify references" if r["status"] == "current"
                                    else "Only active references can be verified")
            _apply_verify(con, r, user, comment)
            msg = "Reference verified"
        elif a == "reject":
            if not p["reject"]:
                raise HTTPException(403, "Your account is not authorised to reject references")
            if not comment:
                raise HTTPException(400, "Give the reason for rejecting this reference")
            con.execute("UPDATE refs SET review_state = 'rejected', verified = 0, review_comment = ? WHERE id = ?", (comment, rid))
            msg = "Reference rejected"
        elif a == "reopen":
            if not p["reopen"]:
                raise HTTPException(403, "Your account is not authorised to change a verified reference")
            con.execute("""UPDATE refs SET review_state = 'pending_review', verified = 0, review_comment = ? WHERE id = ?""", (comment, rid))
            msg = "Verification withdrawn"
        else:
            raise HTTPException(400, "Unknown review action")
        _touch(con, rid, user)
        log(con, user["id"], msg, entity="reference", entity_id=rid,
            details=f"{r['ref_no']} {r['version']}: {r['review_state'].replace('_', ' ')} → {one(con.execute('SELECT review_state FROM refs WHERE id = ?', (rid,)))['review_state'].replace('_', ' ')}"
                    + (f" – {comment}" if comment else ""))
        return _public(_get(con, rid))


# ------------------------------------------------------------------ files and extraction
@router.post("/references/{rid}/files")
async def upload_ref_file(rid: int, kind: str = Form("primary"), extract: bool = Form(True), file: UploadFile = File(...),
                          user: dict = Depends(current_user)):
    if kind not in ("primary", "supporting"):
        raise HTTPException(400, "Kind must be primary or supporting")
    with db() as con:
        r = _get(con, rid)
        p = perms(user, r)
    if kind == "primary" and not p["upload_primary"]:
        if r["review_state"] == "verified":
            raise HTTPException(409, "This reference is verified: its document cannot be replaced. Add a new edition instead.")
        raise HTTPException(403, "You cannot replace the document of this reference (upload it as a supporting document)")
    if kind == "supporting" and not p["upload_supporting"]:
        raise HTTPException(409, "Superseded editions are kept unchanged as history")
    f = await _receive_pdf(file)
    try:
        with db() as con:
            had = con.execute("SELECT COUNT(*) FROM ref_files WHERE ref_id = ? AND kind = 'primary'", (rid,)).fetchone()[0]
            fid = _store_file(con, rid, f, kind, user)
            _touch(con, rid, user)
            log(con, user["id"], "Reference document uploaded" if kind == "primary" else "Supporting document uploaded", entity="reference",
                entity_id=rid, details=f"{f['name']} ({f['pages']} pages, sha256 {f['sha256'][:12]}…)"
                + (" – previous document kept as a replaced version" if kind == "primary" and had else ""))
    finally:
        if os.path.exists(f["tmp"]):
            os.remove(f["tmp"])
    if kind == "primary" and extract:
        _extract(rid, user)
    return {"id": fid, "name": f["name"], "pages": f["pages"], "kind": kind}


def _extract(rid: int, user: dict):
    with db() as con:
        f = one(con.execute("SELECT * FROM ref_files WHERE ref_id = ? AND kind = 'primary' ORDER BY id DESC LIMIT 1", (rid,)))
    if not f:
        raise HTTPException(400, "Upload the reference document first")
    start_extraction(rid, f["id"], f["path"], user["id"], wait=WAIT_EXTRACTION)


@router.post("/references/{rid}/extract")
def extract_ref(rid: int, user: dict = Depends(current_user)):
    with db() as con:
        r = _get(con, rid)
    if not perms(user, r)["extract"]:
        raise HTTPException(403, "You cannot run extraction on this reference")
    if r["extract_status"] == "running":
        raise HTTPException(409, "Extraction is already running")
    _extract(rid, user)
    with db() as con:
        return _public(_get(con, rid))


# ------------------------------------------------------------------ clauses
@router.post("/references/{rid}/clauses")
def add_clause(rid: int, body: ClauseIn, user: dict = Depends(current_user)):
    if not body.clause.strip():
        raise HTTPException(400, "Clause number is required")
    params = _params_or_400(body.rule_key, body.params)
    with db() as con:
        r = _get(con, rid)
        if not perms(user, r)["add_clause"]:
            raise HTTPException(409, "Superseded editions are kept unchanged as history")
        approve = body.approve and can_verify_refs(user)
        if body.approve and not approve:
            raise HTTPException(403, "Your account is not authorised to approve clauses; save it as proposed")
        if one(con.execute("SELECT id FROM ref_clauses WHERE ref_id = ? AND clause = ? COLLATE NOCASE", (rid, body.clause.strip()))):
            raise HTTPException(409, f"{body.clause.strip()} is already recorded for this reference")
        cur = con.execute("""INSERT INTO ref_clauses (ref_id, clause, title, requirement, rule_key, state, origin, page, notes, params,
                             created_by, created_at, approved_by, approved_at) VALUES (?,?,?,?,?,?,'manual',?,?,?,?,?,?,?)""",
                          (rid, body.clause.strip(), body.title.strip(), body.requirement.strip(), body.rule_key,
                           "approved" if approve else "proposed", body.page, body.notes.strip(), json.dumps(params), user["id"], now(),
                           user["id"] if approve else None, now() if approve else None))
        _touch(con, rid, user)
        log(con, user["id"], "Clause added" if approve else "Clause proposed", entity="reference", entity_id=rid,
            details=f"{r['ref_no']} {body.clause.strip()}" + (f" – limits: {params_text(params)}" if params else ""))
        return one(con.execute("SELECT * FROM ref_clauses WHERE id = ?", (cur.lastrowid,)))


@router.patch("/clauses/{cid}")
def update_clause(cid: int, body: ClauseIn, user: dict = Depends(current_user)):
    if not body.clause.strip():
        raise HTTPException(400, "Clause number is required")
    params = _params_or_400(body.rule_key, body.params)
    with db() as con:
        c = _clause(con, cid)
        r = _get(con, c["ref_id"])
        if not clause_perms(user, c, r)["edit"]:
            raise HTTPException(403, "Approved clauses can only be changed by an authorised verifier" if c["state"] == "approved"
                                else "You cannot edit this clause")
        old_params = json.loads(c["params"] or "{}")
        changes = [f"{k}: {_short(c[k])} → {_short(v)}" for k, v in (("clause", body.clause.strip()), ("title", body.title.strip()),
                   ("requirement", body.requirement.strip()), ("rule_key", body.rule_key), ("page", body.page), ("notes", body.notes.strip()))
                   if (c[k] or "") != (v or "")]
        if old_params != params:
            changes.append(f"limits: {params_text(old_params)} → {params_text(params)}")
        con.execute("""UPDATE ref_clauses SET clause = ?, title = ?, requirement = ?, rule_key = ?, page = ?, notes = ?, params = ? WHERE id = ?""",
                    (body.clause.strip(), body.title.strip(), body.requirement.strip(), body.rule_key, body.page, body.notes.strip(),
                     json.dumps(params), cid))
        if changes:
            _touch(con, r["id"], user)
            log(con, user["id"], "Clause updated", entity="reference", entity_id=r["id"], details=f"{c['clause']}: " + "; ".join(changes))
        return one(con.execute("SELECT * FROM ref_clauses WHERE id = ?", (cid,)))


@router.post("/clauses/{cid}/approve")
def approve_clause(cid: int, body: ApproveIn, user: dict = Depends(current_user)):
    with db() as con:
        c = _clause(con, cid)
        r = _get(con, c["ref_id"])
        if not clause_perms(user, c, r)["approve"]:
            raise HTTPException(403, "Your account is not authorised to approve clauses" if c["state"] == "proposed" else "Clause is already approved")
        new = {k: (getattr(body, k) if getattr(body, k) is not None else c[k]) for k in ("clause", "title", "requirement", "rule_key", "notes", "page")}
        new = {k: (v.strip() if isinstance(v, str) else v) for k, v in new.items()}
        if not new["clause"]:
            raise HTTPException(400, "Clause number is required")
        if not new["requirement"]:
            raise HTTPException(400, "Write the requirement as stated in the publication before approving")
        params = _params_or_400(new["rule_key"], body.params if body.params is not None else json.loads(c["params"] or "{}"))
        dup = one(con.execute("SELECT id FROM ref_clauses WHERE ref_id = ? AND clause = ? COLLATE NOCASE AND id != ?", (r["id"], new["clause"], cid)))
        if dup:
            raise HTTPException(409, f"{new['clause']} is already recorded for this reference")
        con.execute("""UPDATE ref_clauses SET clause = ?, title = ?, requirement = ?, rule_key = ?, notes = ?, page = ?, params = ?,
                       state = 'approved', approved_by = ?, approved_at = ? WHERE id = ?""",
                    (new["clause"], new["title"] or "", new["requirement"], new["rule_key"] or "", new["notes"] or "", new["page"], json.dumps(params),
                     user["id"], now(), cid))
        _touch(con, r["id"], user)
        log(con, user["id"], "Clause approved", entity="reference", entity_id=r["id"],
            details=f"{r['ref_no']} {new['clause']}" + (f" (p.{c['page']}, {c['origin']})" if c["page"] else f" ({c['origin']})")
            + (f" – rule: {RULE_KEYS[new['rule_key']]}" if new["rule_key"] else "") + (f" – limits: {params_text(params)}" if params else ""))
        return one(con.execute("SELECT * FROM ref_clauses WHERE id = ?", (cid,)))


@router.delete("/clauses/{cid}")
def delete_clause(cid: int, user: dict = Depends(current_user)):
    with db() as con:
        c = _clause(con, cid)
        r = _get(con, c["ref_id"])
        if not clause_perms(user, c, r)["delete"]:
            raise HTTPException(403, "Only an administrator can remove an approved clause" if c["state"] == "approved"
                                else "You cannot remove this clause")
        con.execute("DELETE FROM ref_clauses WHERE id = ?", (cid,))
        _touch(con, r["id"], user)
        log(con, user["id"], "Clause removed" if c["state"] == "approved" else "Proposed clause discarded", entity="reference",
            entity_id=r["id"], details=f"{c['clause']} {c['title'][:80]}")
    return {"ok": True}


@router.post("/references/{rid}/clauses/discard-proposed")
def discard_proposed(rid: int, user: dict = Depends(current_user)):
    with db() as con:
        r = _get(con, rid)
        if not (_is_reviewer(user) and r["status"] != "superseded"):
            raise HTTPException(403, "Only a reviewer or administrator can discard proposed clauses in bulk")
        n = con.execute("DELETE FROM ref_clauses WHERE ref_id = ? AND state = 'proposed' AND origin = 'extracted'", (rid,)).rowcount
        log(con, user["id"], "Proposed clauses discarded", entity="reference", entity_id=rid, details=f"{n} extracted candidates")
    return {"discarded": n}


# ------------------------------------------------------------------ import (CSV / Excel metadata)
IMPORT_COLS = {"category": "category", "reference_number": "ref_no", "ref_no": "ref_no", "reference number": "ref_no", "title": "title",
               "version": "version", "edition": "version", "publication_date": "pub_date", "publication date": "pub_date",
               "effective_date": "effective_date", "effective date": "effective_date", "issuing_authority": "source",
               "issuing authority": "source", "authority": "source", "notes": "notes"}


def _read_table(name: str, data: bytes) -> list[dict]:
    if name.lower().endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        return list(csv.DictReader(io.StringIO(text)))
    if name.lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        it = ws.iter_rows(values_only=True)
        head = [str(h or "").strip() for h in next(it, [])]
        return [{head[i]: ("" if v is None else str(v)) for i, v in enumerate(r) if i < len(head)} for r in it if any(v not in (None, "") for v in r)]
    raise HTTPException(400, "Import a .csv or .xlsx file (download the template)")


@router.post("/references/import")
async def import_refs(file: UploadFile = File(...), commit: bool = Form(False), user: dict = Depends(current_user)):
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "Import file is larger than 5 MB")
    raw = _read_table(file.filename or "", data)
    if not raw:
        raise HTTPException(400, "The file has no data rows")
    if len(raw) > 500:
        raise HTTPException(400, "Import at most 500 references at a time")
    out, seen = [], set()
    with db() as con:
        for i, rr in enumerate(raw, start=2):
            row = {IMPORT_COLS[k.strip().lower()]: (v or "").strip() for k, v in rr.items() if k and k.strip().lower() in IMPORT_COLS}
            errs = []
            try:
                row["category"] = _check_category(row.get("category", ""))
            except HTTPException as e:
                errs.append(e.detail)
            if not row.get("ref_no"):
                errs.append("reference number missing")
            if not row.get("title"):
                errs.append("title missing")
            for f in ("pub_date", "effective_date"):
                if row.get(f) and not DATE_RE.match(row[f]):
                    errs.append(f"{LABELS[f]} must be YYYY, YYYY-MM or YYYY-MM-DD")
            key = (row.get("category"), (row.get("ref_no") or "").lower(), (row.get("version") or "").lower())
            if not errs and (key in seen or one(con.execute("""SELECT id FROM refs WHERE category = ? AND ref_no = ? COLLATE NOCASE
                                                              AND version = ? COLLATE NOCASE AND status != 'withdrawn'""",
                                                           (row["category"], row["ref_no"], row.get("version", ""))))):
                errs.append("already in the library (or repeated in this file)")
            seen.add(key)
            out.append({"row": i, "data": row, "errors": errs})
        created = []
        if commit:
            for o in out:
                if o["errors"]:
                    continue
                d = o["data"]
                cur = con.execute("""INSERT INTO refs (category, ref_no, title, version, pub_date, effective_date, source, notes, status, verified,
                                     review_state, created_by, created_at, updated_by, updated_at) VALUES (?,?,?,?,?,?,?,?,'current',0,'pending_review',?,?,?,?)""",
                                  (d["category"], d["ref_no"][:60], d["title"][:200], d.get("version", "")[:40], d.get("pub_date", ""),
                                   d.get("effective_date", ""), d.get("source", "")[:200], d.get("notes", "")[:4000], user["id"], now(), user["id"], now()))
                created.append(cur.lastrowid)
                log(con, user["id"], "Reference added", entity="reference", entity_id=cur.lastrowid,
                    details=f"{d['ref_no']} {d.get('version', '')} – imported from {os.path.basename(file.filename or '')[:60]} (pending review)")
    return {"rows": out, "valid": sum(1 for o in out if not o["errors"]), "invalid": sum(1 for o in out if o["errors"]),
            "created": created, "committed": commit}
