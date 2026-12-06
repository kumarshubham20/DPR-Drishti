"""Analysis runs: start the engine on a project's documents in the background, persist results,
merge officer reviews, and resolve evidence documents back to files.

A run folder (data/runs/<id>/) holds result.json, pages.json (full text for search), reviews.json
(officer decisions with history), meta.json and sources.json (absolute paths of the analysed files –
files are read in place, never copied). The runs table links every run to exactly one project.
"""
from __future__ import annotations

import json
import os
import re
import threading
import uuid

from fastapi import HTTPException

from core.config import RULEBOOK, RUNS_DIR
from core.db import db, log, now, one
from core.security import get_project_for
from core.storage import load_json, save_json
from engine.analyzer import analyze
from services.refbasis import basis_summary, effective_rules

RUNS: dict[str, dict] = {}       # live progress of running analyses
LOCK = threading.Lock()
RUN_ID = re.compile(r"^[a-f0-9]{12}$")


def run_dir(rid: str) -> str:
    if not RUN_ID.match(rid or ""):
        raise HTTPException(400, "Invalid run id")
    d = os.path.join(RUNS_DIR, rid)
    if not os.path.isdir(d):
        raise HTTPException(404, "Analysis not found")
    return d


def run_for(con, user: dict, rid: str) -> dict:
    """The run row, after checking that the user may access its project."""
    run_dir(rid)
    r = one(con.execute("SELECT * FROM runs WHERE id = ?", (rid,)))
    if not r:
        raise HTTPException(404, "Analysis not found")
    if r["project_id"] is None:
        if user["role"] != "admin":
            raise HTTPException(403, "Only an administrator can open analyses that are not linked to a project")
    else:
        get_project_for(con, user, r["project_id"])
    return r


def _worker(rid: str, paths: list[str], meta: dict, user_id: int | None):
    d = os.path.join(RUNS_DIR, rid)

    def progress(msg, pct):
        with LOCK:
            RUNS[rid].update(message=msg, progress=pct)

    status, message, res = "done", "Completed", None
    try:
        with db() as con:
            rules, basis = effective_rules(con, load_json(RULEBOOK, {}))
        res = analyze(paths, progress=progress, rules=rules)
        res["meta"] = meta
        res["reference_basis"] = basis_summary(basis)       # which reference version governed each rule
        save_json(os.path.join(d, "pages.json"), res.pop("_pages", {}))
        save_json(os.path.join(d, "result.json"), res)
    except Exception as e:  # report the failure to the UI instead of hanging
        status, message = "error", f"Analysis failed: {e}"
    with LOCK:
        RUNS[rid].update(status=status, message=message, progress=100 if status == "done" else RUNS[rid].get("progress", 0))
    meta.update(status=status, message=message)
    if res:                                  # shown on the dashboard: files whose text could not be read
        meta["pages_read"] = res["summary"].get("pages_read")
        meta["unreadable"] = [d["name"] for d in res["documents"] if d.get("failed") or d.get("scanned")]
    save_json(os.path.join(d, "meta.json"), meta)
    with db() as con:
        if res:
            by = res["summary"]["by_severity"]
            con.execute("""UPDATE runs SET status=?, message=?, finished_at=?, total=?, critical=?, major=?, minor=?, advisory=?
                           WHERE id=?""", (status, message, now(), res["summary"]["total"], by["Critical"], by["Major"],
                                           by["Minor"], by["Advisory"], rid))
            pages = {x["name"]: x["pages"] for x in res["documents"]}
            for did in meta.get("doc_ids", []):
                doc = one(con.execute("SELECT id, stored_path FROM documents WHERE id = ?", (did,)))
                if doc and os.path.basename(doc["stored_path"]) in pages:
                    con.execute("UPDATE documents SET pages = ? WHERE id = ?", (pages[os.path.basename(doc["stored_path"])], did))
            log(con, user_id, "Analysis completed", meta.get("project_id"), "run", rid,
                f"{res['summary']['total']} observations ({by['Critical']} critical) from {len(res['documents'])} documents")
        else:
            con.execute("UPDATE runs SET status=?, message=?, finished_at=? WHERE id=?", (status, message[:500], now(), rid))
            log(con, user_id, "Analysis failed", meta.get("project_id"), "run", rid, message[:300])


def start_analysis(con, project: dict, docs: list[dict], user: dict, kind: str = "Full DPR analysis") -> str:
    """docs: rows from the documents table (analysable, active)."""
    if not docs:
        raise HTTPException(400, "This project has no PDF or Excel documents to analyse. Upload documents first.")
    names = [os.path.basename(d["stored_path"]) for d in docs]
    if len(set(n.lower() for n in names)) != len(names):
        raise HTTPException(400, "Two documents have the same file name. Rename or delete one of them, then run the analysis again.")
    running = one(con.execute("SELECT id FROM runs WHERE project_id = ? AND status = 'running'", (project["id"],)))
    if running and RUNS.get(running["id"], {}).get("status") == "running":
        raise HTTPException(409, "An analysis of this project is already running")
    rid = uuid.uuid4().hex[:12]
    d = os.path.join(RUNS_DIR, rid)
    os.makedirs(d, exist_ok=True)
    paths = [x["stored_path"] for x in docs]
    for p in paths:
        if not os.path.isfile(p):
            raise HTTPException(409, f"File missing on disk: {os.path.basename(p)}")
    save_json(os.path.join(d, "sources.json"), paths)
    meta = {"id": rid, "project": project["name"], "project_id": project["id"], "project_code": project["code"],
            "created": now(), "files": names, "doc_ids": [x["id"] for x in docs], "source": "sample" if project["is_sample"] else "project",
            "status": "running", "kind": kind, "by": user["full_name"]}
    save_json(os.path.join(d, "meta.json"), meta)
    con.execute("INSERT INTO runs (id, project_id, kind, created_by, created_at, status, doc_ids, doc_count) VALUES (?,?,?,?,?,?,?,?)",
                (rid, project["id"], kind, user["id"], meta["created"], "running", json.dumps(meta["doc_ids"]), len(docs)))
    log(con, user["id"], "Analysis started", project["id"], "run", rid, f"{len(docs)} documents")
    with LOCK:
        RUNS[rid] = {"status": "running", "progress": 1, "message": "Queued"}
    threading.Thread(target=_worker, args=(rid, paths, meta, user["id"]), daemon=True).start()
    return rid


def live_status(con, rid: str) -> dict | None:
    st = RUNS.get(rid)
    if st and st["status"] == "running":
        return {"status": "running", **st}
    r = one(con.execute("SELECT status, message FROM runs WHERE id = ?", (rid,)))
    if r and r["status"] == "running" and rid not in RUNS:      # server restarted mid-run
        con.execute("UPDATE runs SET status='error', message='Interrupted (the server was restarted). Run the analysis again.' WHERE id=?", (rid,))
        return {"status": "error", "message": "Interrupted (the server was restarted). Run the analysis again."}
    return None


def merged_result(con, rid: str) -> dict | None:
    d = run_dir(rid)
    res = load_json(os.path.join(d, "result.json"))
    if res is None:
        return None
    reviews = load_json(os.path.join(d, "reviews.json"), {})
    for o in res["observations"]:
        rv = reviews.get(o["id"])
        if rv:
            o["status"] = rv["status"]
            o["officer_note"] = rv.get("note", "")
            o["history"] = rv.get("history", [])
            if rv.get("assigned_name"):
                o["assigned_name"] = rv["assigned_name"]
    res["meta"] = load_json(os.path.join(d, "meta.json"), {})
    run = one(con.execute("SELECT * FROM runs WHERE id = ?", (rid,)))
    res["run"] = run
    if run and run["project_id"]:
        p = one(con.execute("SELECT id, code, name, nh_number, state, start_location, end_location, length_km, category, status, is_sample "
                            "FROM projects WHERE id = ?", (run["project_id"],)))
        res["project"] = p
        for o in res["observations"]:
            o["project_id"] = p["code"] if p else None
            o["created"] = run["created_at"]
    return res


def source_path(rid: str, doc: str) -> str:
    d = run_dir(rid)
    name = os.path.basename(doc)
    cand = os.path.join(d, "files", name)          # runs created before projects existed
    if os.path.isfile(cand):
        return cand
    for p in load_json(os.path.join(d, "sources.json"), []):
        if os.path.basename(p) == name and os.path.isfile(p):
            return p
    raise HTTPException(404, "Document not found (it may have been deleted from the project)")


def import_legacy_runs():
    """Runs made before projects existed are linked to a project so they stay visible (once, at start-up)."""
    with db() as con:
        known = {r[0] for r in con.execute("SELECT id FROM runs").fetchall()}
        for rid in sorted(os.listdir(RUNS_DIR)):
            if rid in known or not RUN_ID.match(rid):
                continue
            meta = load_json(os.path.join(RUNS_DIR, rid, "meta.json"))
            res = load_json(os.path.join(RUNS_DIR, rid, "result.json"))
            if not meta or not res:
                continue
            pid = ensure_sample_project(con) if meta.get("source") == "sample" else ensure_import_project(con)
            by = res["summary"]["by_severity"]
            con.execute("""INSERT INTO runs (id, project_id, kind, created_at, finished_at, status, message, doc_ids, doc_count,
                           total, critical, major, minor, advisory) VALUES (?,?,?,?,?,'done','Completed','[]',?,?,?,?,?,?)""",
                        (rid, pid, "Full DPR analysis", meta.get("created", now()), meta.get("created", now()), len(res["documents"]),
                         res["summary"]["total"], by["Critical"], by["Major"], by["Minor"], by["Advisory"]))
            meta["project_id"] = pid
            save_json(os.path.join(RUNS_DIR, rid, "meta.json"), meta)


SAMPLE_PROJECT = {
    "code": "SAMPLE-NH753B", "name": "NH-753B GJ/MH Border – Sagbara – Dediapada – Netrang (NHAI sample DPR)",
    "nh_number": "NH-753B", "state": "Gujarat", "start_location": "GJ/MH Border (Ch. 116+670)",
    "end_location": "Netrang (Ch. 172+900)", "length_km": 56.23, "category": "Widening / upgradation", "status": "Under Review",
    "description": "Sample DPR package supplied by NHAI for Innovation Hackathon 8.0 (2-lane to 4-lane upgradation, Hybrid Annuity Mode). "
                   "Used only for demonstration; findings are machine-generated and not official NHAI findings.",
}


def ensure_sample_project(con) -> int:
    r = one(con.execute("SELECT id FROM projects WHERE code = ?", (SAMPLE_PROJECT["code"],)))
    if r:
        return r["id"]
    s = SAMPLE_PROJECT
    cur = con.execute("""INSERT INTO projects (code, name, nh_number, state, start_location, end_location, length_km, description,
                         category, status, is_sample, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,1,?,?)""",
                      (s["code"], s["name"], s["nh_number"], s["state"], s["start_location"], s["end_location"], s["length_km"],
                       s["description"], s["category"], s["status"], now(), now()))
    log(con, None, "Project created", cur.lastrowid, "project", cur.lastrowid, "NHAI sample project (demonstration data)")
    return cur.lastrowid


def ensure_import_project(con) -> int:
    r = one(con.execute("SELECT id FROM projects WHERE code = 'IMPORTED-CHECKS'"))
    if r:
        return r["id"]
    cur = con.execute("""INSERT INTO projects (code, name, description, category, status, created_at, updated_at)
                         VALUES ('IMPORTED-CHECKS','Earlier checks (imported)','Checks made with an earlier version, before projects existed.',
                         'Other','Active',?,?)""", (now(), now()))
    return cur.lastrowid
