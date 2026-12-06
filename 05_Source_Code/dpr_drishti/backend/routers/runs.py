"""Analysis results: observations and reviews, page evidence, search, validation, cross-document
comparison, version comparison, reports and exports. Every endpoint checks project access."""
from __future__ import annotations

import hashlib
import io
import os
import re
from datetime import datetime

import fitz
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from compare import build_compare_xlsx, compare
from core.config import REVIEW_STATUSES, RULEBOOK, RUNS_DIR
from core.db import db, log, one, rows
from core.security import CAN_REVIEW, accessible_project_ids, current_user, user_can_open_project
from core.storage import load_json, save_json
from report import build_letter, build_review_report, build_xlsx, REPORT_KINDS
from services.analysis import LOCK, RUNS, live_status, merged_result, run_dir, run_for, source_path
from services.crossdoc import cross_document
from services.refbasis import effective_rules
from services.trust import add_trust
from services.validation import technical_validation

router = APIRouter(prefix="/api")


class Review(BaseModel):
    status: str
    note: str = Field("", max_length=2000)
    assigned_to: int | None = None          # optional: hand the finding to another reviewer


def _result(con, user, rid):
    run_for(con, user, rid)
    res = merged_result(con, rid)
    if res is None:
        raise HTTPException(409, "This analysis has no result yet (still running or failed)")
    return res


def rules() -> dict:
    return load_json(RULEBOOK, {})


def rules_and_basis(con) -> tuple[dict, dict]:
    """Rule limits with verified reference clauses applied, and which reference governs each rule."""
    return effective_rules(con, rules())


@router.get("/runs")
def list_runs(project_id: int | None = None, user: dict = Depends(current_user)):
    with db() as con:
        ids = accessible_project_ids(con, user)
        sql = """SELECT r.*, p.name AS project_name, p.code AS project_code, p.is_sample, u.full_name AS by_name
                 FROM runs r LEFT JOIN projects p ON p.id = r.project_id LEFT JOIN users u ON u.id = r.created_by WHERE 1=1"""
        args = []
        if ids is not None:
            sql += f" AND r.project_id IN ({','.join('?' * len(ids)) or 'NULL'})"
            args += ids
        if project_id:
            sql += " AND r.project_id = ?"
            args.append(project_id)
        out = rows(con.execute(sql + " ORDER BY r.created_at DESC LIMIT 200", args))
        for r in out:
            st = live_status(con, r["id"])
            if st:
                r.update(status=st["status"], progress=st.get("progress"), message=st.get("message", ""))
            rv = load_json(os.path.join(RUNS_DIR, r["id"], "reviews.json"), {}) or {}
            r["reviewed"] = sum(1 for v in rv.values() if v.get("status") not in (None, "Pending officer review"))
            meta = load_json(os.path.join(RUNS_DIR, r["id"], "meta.json"), {}) or {}
            r["unreadable"] = meta.get("unreadable")          # None = not recorded (analyses before v3.2)
            r["pages_read"] = meta.get("pages_read")
        return out


@router.get("/runs/{rid}")
def get_run(rid: str, user: dict = Depends(current_user)):
    with db() as con:
        run = run_for(con, user, rid)
        st = live_status(con, rid)
        if st and st["status"] == "running":
            return st
        res = merged_result(con, rid)
        if res is None:
            run = one(con.execute("SELECT * FROM runs WHERE id = ?", (rid,)))
            return {"status": "error", "message": run["message"] or RUNS.get(rid, {}).get("message") or "No result"}
        res["can_review"] = user["role"] in CAN_REVIEW
        add_trust(res)
        return {"status": "done", "result": res}


@router.patch("/runs/{rid}/observations/{oid}")
def review(rid: str, oid: str, body: Review, user: dict = Depends(current_user)):
    if user["role"] not in CAN_REVIEW:
        raise HTTPException(403, "Your role does not allow reviewing")
    if body.status not in REVIEW_STATUSES:
        raise HTTPException(400, "Invalid status")
    if body.status in ("Rejected", "Uncertain") and not body.note.strip():
        raise HTTPException(400, "Add a short remark: why it is not a problem, or what is uncertain")
    if not re.match(r"^OBS-\d{3}$", oid):
        raise HTTPException(400, "Invalid observation id")
    with db() as con:
        run = run_for(con, user, rid)
        res = load_json(os.path.join(run_dir(rid), "result.json"), {}) or {}
        if not any(o["id"] == oid for o in res.get("observations", [])):
            raise HTTPException(404, "Observation not found")
        path = os.path.join(run_dir(rid), "reviews.json")
        who = user["full_name"] + (f", {user['designation']}" if user["designation"] else "")
        assignee = None
        if body.assigned_to is not None:
            assignee = one(con.execute("SELECT id, full_name, role, active FROM users WHERE id = ?", (body.assigned_to,)))
            if not assignee or not assignee["active"] or assignee["role"] not in CAN_REVIEW:
                raise HTTPException(400, "Choose an active reviewer to assign to")
            if not user_can_open_project(con, assignee["id"], run["project_id"]):
                raise HTTPException(400, f"{assignee['full_name']} is not assigned to this project and could not open it")
        with LOCK:
            reviews = load_json(path, {})
            rv = reviews.get(oid, {"history": []})
            rv["status"], rv["note"] = body.status, body.note
            if assignee:
                rv["assigned_to"], rv["assigned_name"] = assignee["id"], assignee["full_name"]
            rv["history"].append({"at": datetime.now().isoformat(timespec="seconds"), "by": who, "user_id": user["id"],
                                  "status": body.status, "note": body.note, **({"assigned_to": assignee["full_name"]} if assignee else {})})
            reviews[oid] = rv
            save_json(path, reviews)
        label = {"Accepted": "confirmed", "Modified": "confirmed (edited)", "Rejected": "rejected", "Resolved": "marked resolved",
                 "Pending officer review": "reset to pending", "Uncertain": "marked uncertain"}[body.status]
        if assignee:
            label += f", assigned to {assignee['full_name']}"
        log(con, user["id"], "Observation reviewed", run["project_id"], "observation", f"{rid}/{oid}", f"{oid} {label}" + (f": {body.note[:120]}" if body.note else ""))
    return {"ok": True, "review": rv}


@router.get("/runs/{rid}/page")
def page_image(rid: str, doc: str, page: int, q: str = "", user: dict = Depends(current_user)):
    """Render a PDF page as PNG with the evidence value highlighted."""
    with db() as con:
        run_for(con, user, rid)
    path = source_path(rid, doc)
    if not path.lower().endswith(".pdf"):
        raise HTTPException(400, "Not a PDF")
    with fitz.open(path) as pdf:
        if not 1 <= page <= len(pdf):
            raise HTTPException(404, "Page out of range")
        pg = pdf[page - 1]
        hits = 0
        for term in [t for t in re.split(r"\s*\|\s*", q) if t.strip()][:6]:
            for rect in pg.search_for(term.strip())[:12]:
                annot = pg.add_highlight_annot(rect)
                annot.set_colors(stroke=(1, 0.85, 0.1))
                annot.update()
                hits += 1
        zoom = 1.6 if pg.rect.width < 1000 else 0.9
        data = pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom), annots=True).tobytes("png")
    return Response(data, media_type="image/png", headers={"X-Highlights": str(hits), "Cache-Control": "no-store"})


@router.get("/runs/{rid}/file")
def original_file(rid: str, doc: str, user: dict = Depends(current_user)):
    with db() as con:
        run_for(con, user, rid)
    path = source_path(rid, doc)
    return FileResponse(path, filename=os.path.basename(path))


def _filter_status(res, only):
    if not only:
        return res
    allowed = {"Accepted", "Modified"} if only == "Accepted" else {only}
    if not allowed <= set(REVIEW_STATUSES):
        raise HTTPException(400, "Unknown status filter")
    obs = [o for o in res["observations"] if o.get("status") in allowed]
    by = {k: sum(1 for o in obs if o["severity"] == k) for k in res["summary"]["by_severity"]}
    return {**res, "observations": obs, "summary": {**res["summary"], "total": len(obs), "by_severity": by}}


@router.get("/runs/{rid}/report.xlsx")
def report_xlsx(rid: str, only: str = "", user: dict = Depends(current_user)):
    with db() as con:
        res = _filter_status(_result(con, user, rid), only)
        log(con, user["id"], "Report generated", res["run"]["project_id"], "run", rid, "Excel observation register" + (f" ({only})" if only else ""))
    return StreamingResponse(io.BytesIO(build_xlsx(res)), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="DPR_Observations_{rid}.xlsx"'})


@router.get("/runs/{rid}/report.html", response_class=HTMLResponse)
def report_html(rid: str, kind: str = "consolidated", user: dict = Depends(current_user)):
    if kind not in REPORT_KINDS:
        raise HTTPException(400, "Unknown report type")
    with db() as con:
        res = _result(con, user, rid)
        R, basis = rules_and_basis(con)
        val = technical_validation(res, R, basis)
        xd = cross_document(res, R)
        intel = _intel_sections(con, run_for(con, user, rid), res) if kind in ("consolidated", "intelligence") else None
        log(con, user["id"], "Report generated", res["run"]["project_id"], "run", rid, REPORT_KINDS[kind]["title"])
    return build_review_report(res, kind, val, xd, user, intel)


def _intel_sections(con, run, res) -> dict:
    """Drawing, BOQ and GIS results for the report; a failure in one section is reported, not hidden."""
    from routers.intel import boq_result, drawing_result, geo_result, recon_result
    out = {}
    for key, fn in (("drawings", lambda: drawing_result(con, run, res)), ("boq", lambda: boq_result(con, run)), ("gis", lambda: geo_result(con, run)),
                    ("recon", lambda: recon_result(con, run, res))):
        try:
            out[key] = fn()
        except Exception as ex:                 # noqa: BLE001 – shown in the report as "not available"
            out[key] = f"{type(ex).__name__}: {ex}"[:200]
    return out


@router.get("/runs/{rid}/letter.html", response_class=HTMLResponse)
def letter_html(rid: str, ref: str = "", user: dict = Depends(current_user)):
    with db() as con:
        res = _result(con, user, rid)
        log(con, user["id"], "Report generated", res["run"]["project_id"], "run", rid, "Observation letter to consultant")
    who = user["full_name"] + (f", {user['designation']}" if user["designation"] else "")
    return build_letter(res, officer=who, ref_no=ref[:60])


@router.get("/runs/{rid}/validation")
def validation(rid: str, user: dict = Depends(current_user)):
    with db() as con:
        res = _result(con, user, rid)
        R, basis = rules_and_basis(con)
        return technical_validation(res, R, basis)


@router.get("/runs/{rid}/crossdoc")
def crossdoc(rid: str, user: dict = Depends(current_user)):
    with db() as con:
        res = _result(con, user, rid)
    return cross_document(res, rules())


@router.get("/runs/{rid}/search")
def search_dpr(rid: str, q: str, user: dict = Depends(current_user)):
    """Plain full-text search across every page of every PDF in the run (no AI): page, chapter and snippet."""
    q = q.strip()
    if len(q) < 2:
        raise HTTPException(400, "Type at least 2 characters")
    if len(q) > 120:
        raise HTTPException(400, "Search text is too long")
    with db() as con:
        run_for(con, user, rid)
    pages = load_json(os.path.join(run_dir(rid), "pages.json"), None)
    if pages is None:
        raise HTTPException(404, "Search index not available for this analysis (run it again)")
    norm = lambda t: re.sub(r"\s+", " ", t)
    q_norm = re.sub(r"\s*\+\s*", "+", norm(q))          # "136 + 310" == "136+310"
    pat = re.compile(re.escape(q_norm).replace(r"\+", r"\s?\+\s?").replace(r"\ ", r"\s+"), re.I)
    hits, total = [], 0
    for doc, info in pages.items():
        toc = info.get("toc") or []
        for i, raw in enumerate(info.get("text") or [], start=1):
            t = norm(raw)
            found = list(pat.finditer(t))
            if not found:
                continue
            total += len(found)
            if len(hits) >= 150:
                continue
            m = found[0]
            chap, best = "", 0
            for _lvl, title, pg in toc:
                if pg and best <= pg <= i:
                    chap, best = title, pg
            c = norm(chap)
            hits.append({"doc": doc, "page": i, "count": len(found), "chapter": (c[:60].rsplit(" ", 1)[0] + "…") if len(c) > 60 else c,
                         "before": t[max(0, m.start() - 90):m.start()], "match": m.group(0), "after": t[m.end():m.end() + 110]})
    return {"query": q, "pages": len(hits), "matches": total, "hits": hits}


# ------------------------------------------------------------------ version comparison
_SHA: dict[tuple, str] = {}


def _sha1(rid: str, doc: str) -> str:
    try:
        path = source_path(rid, doc)
    except HTTPException:
        return ""
    st = os.stat(path)
    key = (path, st.st_size, st.st_mtime_ns)
    if key not in _SHA:
        h = hashlib.sha1()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        _SHA[key] = h.hexdigest()
    return _SHA[key]


def _pair(con, user, a: str, b: str):
    if a == b:
        raise HTTPException(400, "Choose two different analyses: the earlier version and the revised version")
    ra, rb = run_for(con, user, a), run_for(con, user, b)
    if ra["project_id"] != rb["project_id"]:
        raise HTTPException(400, "These analyses belong to different projects. Only versions of the same project can be compared.")
    out = []
    for rid, label in ((a, "earlier"), (b, "revised")):
        st = live_status(con, rid)
        if st and st["status"] == "running":
            raise HTTPException(409, f"The {label} version is still being analysed")
        r = merged_result(con, rid)
        if r is None:
            raise HTTPException(409, f"The {label} version has no result (the analysis failed or did not finish)")
        for d in r.get("documents", []):
            d["sha1"] = _sha1(rid, d["name"])
        out.append(r)
    return compare(out[0], out[1]), ra["project_id"]


@router.get("/compare")
def compare_runs(a: str, b: str, user: dict = Depends(current_user)):
    with db() as con:
        data, pid = _pair(con, user, a, b)
        log(con, user["id"], "Versions compared", pid, "run", f"{a}/{b}",
            f"{data['counts']['fixed']} fixed, {data['counts']['still_open']} still open, {data['counts']['new']} new")
    data["project_id"] = pid
    return data


@router.get("/compare.xlsx")
def compare_xlsx(a: str, b: str, user: dict = Depends(current_user)):
    with db() as con:
        data, pid = _pair(con, user, a, b)
        log(con, user["id"], "Report generated", pid, "run", f"{a}/{b}", "Revision register (Excel)")
    return Response(build_compare_xlsx(data), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="DPR_Drishti_revision_comparison_{a[:6]}_{b[:6]}.xlsx"'})


@router.get("/rules")
def rulebook(user: dict = Depends(current_user)):
    return rules()


@router.get("/rules/catalogue")
def rule_catalogue(user: dict = Depends(current_user)):
    """Every automated check with inputs, method, condition, result, evidence, action and the verification status of its standard."""
    from engine.catalogue import catalogue
    with db() as con:
        R, basis = rules_and_basis(con)
    rows = catalogue(R, basis)
    return {"rules": rows, "summary": {s: sum(1 for r in rows if r["verification"] == s)
                                       for s in ("Verified clause", "Cited, not verified", "No external standard")}}
