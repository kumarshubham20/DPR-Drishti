"""v3 engineering intelligence endpoints: drawings, BOQ audit, change impact, GIS and trust.

Every endpoint checks project access through run_for(); every review is recorded in item_reviews
(append-only) and in the activity log. Machine results are computed from the run's own source files.
"""
from __future__ import annotations

import json
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from core.db import db, log, now, one, rows
from core.security import CAN_REVIEW, current_user, user_can_open_project
from services import drawings as dwg
from services.analysis import merged_result, run_dir, run_for, source_path

router = APIRouter(prefix="/api")

REVIEW_ACTIONS = {"drawing": ("confirmed", "corrected", "rejected", "entered")}


class FieldReview(BaseModel):
    doc: str = Field(..., max_length=300)
    page: int = Field(..., ge=1, le=100000)
    field: str = Field(..., max_length=40)
    action: str
    value: str = Field("", max_length=200)
    note: str = Field("", max_length=1000)


def _ctx(con, user, rid):
    run = run_for(con, user, rid)
    res = merged_result(con, rid)
    if res is None:
        raise HTTPException(409, "This analysis has no result yet (still running or failed)")
    return run, res


def _doc_rows(con, run) -> list[dict]:
    ids = json.loads(run["doc_ids"] or "[]")
    if not ids:
        return []
    return rows(con.execute(f"SELECT * FROM documents WHERE id IN ({','.join('?' * len(ids))})", ids))


def item_reviews(con, rid: str, module: str) -> list[dict]:
    return rows(con.execute("""SELECT r.*, u.full_name AS by_name, a.full_name AS assigned_name FROM item_reviews r
                               LEFT JOIN users u ON u.id = r.user_id LEFT JOIN users a ON a.id = r.assigned_to
                               WHERE r.run_id = ? AND r.module = ? ORDER BY r.id""", (rid, module)))


def _require_reviewer(user):
    if user["role"] not in CAN_REVIEW:
        raise HTTPException(403, "Your role does not allow reviewing")


# ----------------------------------------------------------------------------- drawings
def drawing_result(con, run, res) -> dict:
    rid = run["id"]
    docs = _doc_rows(con, run)
    cats = {d["name"]: d["category"] for d in docs}
    images = [(d["name"], d["stored_path"]) for d in rows(con.execute(
        "SELECT name, stored_path FROM documents WHERE project_id = ? AND state = 'active' AND category IN ('GAD', 'Engineering Drawing')",
        (run["project_id"],))) if d["name"].lower().endswith(dwg.IMAGE_EXT)] if run["project_id"] else []
    ext = dwg.extract_run(rid, run_dir(rid), res, cats, images, lambda n: source_path(rid, n))
    ext = json.loads(json.dumps(ext))          # cached object must not be modified in place
    dwg.apply_reviews(ext, [{"doc": r["item_key"].split("|")[0], "page": int(r["item_key"].split("|")[1]), "field": r["item_key"].split("|")[2],
                             **r} for r in item_reviews(con, rid, "drawing")])
    window = 0.06
    comparisons = dwg.compare_run(ext, res.get("tables", {}), window)
    return {"documents": ext["documents"], "comparisons": comparisons, "summary": dwg.summary(ext, comparisons),
            "fields": {k: {"label": v[0], "unit": v[1]} for k, v in dwg.FIELDS.items()}, "manual_fields": list(dwg.MANUAL_FIELDS),
            "limits": ["Values are read from the drawing's text layer (title block and labelled annotations). Drawn geometry and "
                       "dimension lines are not measured.",
                       "Sheets without a text layer and image files are not read (no OCR engine is installed); enter their values manually.",
                       "Every value shows the text it was read from. Confirm or correct it before relying on it."]}


@router.get("/runs/{rid}/drawings")
def get_drawings(rid: str, user: dict = Depends(current_user)):
    with db() as con:
        run, res = _ctx(con, user, rid)
        out = drawing_result(con, run, res)
        out["can_review"] = user["role"] in CAN_REVIEW
        return out


@router.post("/runs/{rid}/drawings/review")
def review_drawing_field(rid: str, body: FieldReview, user: dict = Depends(current_user)):
    _require_reviewer(user)
    if body.action not in REVIEW_ACTIONS["drawing"]:
        raise HTTPException(400, "Invalid action")
    if body.field not in dwg.FIELDS:
        raise HTTPException(400, "Unknown field")
    with db() as con:
        run, res = _ctx(con, user, rid)
        ext = drawing_result(con, run, res)
        doc = next((d for d in ext["documents"] if d["doc"] == body.doc), None)
        sheet = next((s for s in (doc or {}).get("sheets", []) if s["page"] == body.page), None)
        if not sheet:
            raise HTTPException(404, "Drawing sheet not found in this analysis")
        cur = next((f for f in sheet["fields"] if f["field"] == body.field), None)
        if body.action in ("confirmed", "rejected") and not cur:
            raise HTTPException(400, "There is no extracted value to confirm or reject")
        if body.action == "entered" and body.field not in dwg.MANUAL_FIELDS:
            raise HTTPException(400, "This value cannot be entered manually")
        value = ""
        if body.action in ("corrected", "entered"):
            try:
                value = dwg.validate_manual(body.field, body.value)
            except ValueError as e:
                raise HTTPException(400, str(e)) from None
        if body.action == "rejected" and not body.note.strip():
            raise HTTPException(400, "Say why the value is wrong")
        original = json.dumps((cur or {}).get("extracted_value", (cur or {}).get("value", "")), ensure_ascii=False) if cur else ""
        con.execute("""INSERT INTO item_reviews (run_id, project_id, module, item_key, action, value, original, note, user_id, at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (rid, run["project_id"], "drawing", f"{body.doc}|{body.page}|{body.field}", body.action, value, original,
                     body.note.strip(), user["id"], now()))
        label = dwg.FIELDS[body.field][0]
        log(con, user["id"], "Drawing value reviewed", run["project_id"], "drawing", f"{rid}/{body.doc}/{body.page}",
            f"{body.doc} p.{body.page} – {label}: {body.action}" + (f" → {value}" if value else "") + (f" ({body.note.strip()[:100]})" if body.note.strip() else ""))
    return {"ok": True}


# ----------------------------------------------------------------------------- generic finding reviews (BOQ, changes, locations)
ITEM_ACTIONS = ("confirmed", "rejected", "uncertain", "assigned", "expected", "inconsistency", "reopened")
ITEM_MODULES = ("boq", "change", "geo", "ocr", "recon")


class ItemReview(BaseModel):
    module: str
    key: str = Field(..., min_length=1, max_length=300)
    action: str
    note: str = Field("", max_length=1000)
    assigned_to: int | None = None


def latest_reviews(con, rid: str, module: str) -> dict:
    out = {}
    for r in item_reviews(con, rid, module):
        cur = out.setdefault(r["item_key"], {"history": []})
        cur["history"].append({k: r[k] for k in ("action", "note", "by_name", "at", "assigned_name")})
        if r["action"] == "assigned":
            cur["assigned_to"], cur["assigned_name"] = r["assigned_to"], r["assigned_name"]
        else:
            cur.update(action=r["action"], note=r["note"], by_name=r["by_name"], at=r["at"])
    return out


def record_item_review(con, user, run, body: ItemReview, valid_keys: set, label: str):
    if body.module not in ITEM_MODULES:
        raise HTTPException(400, "Unknown module")
    if body.action not in ITEM_ACTIONS:
        raise HTTPException(400, "Invalid action")
    if body.key not in valid_keys:
        raise HTTPException(404, "Item not found in this analysis")
    if body.action in ("rejected", "uncertain") and not body.note.strip():
        raise HTTPException(400, "Add a short reason")
    assignee = None
    if body.action == "assigned":
        u = one(con.execute("SELECT id, full_name, role, active FROM users WHERE id = ?", (body.assigned_to or 0,)))
        if not u or not u["active"] or u["role"] not in CAN_REVIEW:
            raise HTTPException(400, "Choose an active reviewer to assign to")
        if not user_can_open_project(con, u["id"], run["project_id"]):
            raise HTTPException(400, f"{u['full_name']} is not assigned to this project and could not open it")
        assignee = u["id"]
    con.execute("""INSERT INTO item_reviews (run_id, project_id, module, item_key, action, note, assigned_to, user_id, at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (run["id"], run["project_id"], body.module, body.key, body.action, body.note.strip(), assignee, user["id"], now()))
    log(con, user["id"], "Finding reviewed", run["project_id"], body.module, f"{run['id']}/{body.key}"[:200],
        f"{label}: {body.action}" + (f" ({body.note.strip()[:120]})" if body.note.strip() else ""))


# ----------------------------------------------------------------------------- BOQ audit
from services import boq as boq_svc  # noqa: E402


def boq_result(con, run) -> dict:
    rid = run["id"]
    res = merged_result(con, rid) or {}
    names = [d["name"] for d in res.get("documents", []) if d.get("type") == "COST_ESTIMATE"]
    wbs = []
    for n in names:
        try:
            wbs.append((n, source_path(rid, n)))
        except HTTPException:
            pass
    out = json.loads(json.dumps(boq_svc.audit_run(run_dir(rid), wbs)))
    rv = latest_reviews(con, rid, "boq")
    for wb in out["workbooks"]:
        for f in wb["findings"]:
            f["review"] = rv.get(f"{wb['workbook']}|{f['key']}")
    out["missing"] = [n for n in names if n not in {w for w, _ in wbs}]
    out["limits"] = ["Values are the results Excel last calculated and saved in the workbook; formulas are not re-evaluated.",
                     "Rates are never judged: no verified market-rate basis is available.",
                     "Repeated descriptions are reported for verification only – they are often legitimate for different locations."]
    return out


@router.get("/runs/{rid}/boq")
def get_boq(rid: str, user: dict = Depends(current_user)):
    with db() as con:
        run, _res = _ctx(con, user, rid)
        out = boq_result(con, run)
        out["can_review"] = user["role"] in CAN_REVIEW
        return out


@router.post("/runs/{rid}/items/review")
def review_item(rid: str, body: ItemReview, user: dict = Depends(current_user)):
    _require_reviewer(user)
    with db() as con:
        run, _res = _ctx(con, user, rid)
        if body.module == "boq":
            out = boq_result(con, run)
            keys = {f"{wb['workbook']}|{f['key']}": f for wb in out["workbooks"] for f in wb["findings"]}
            label = f"BOQ {keys[body.key]['id']} {keys[body.key]['title']}" if body.key in keys else "BOQ"
        elif body.module == "change":
            rid_a = body.key.split(">", 1)[0]
            keys = {f"{rid_a}>{c['key']}": c for c in change_result(con, user, rid_a, rid)["changes"]} if ">" in body.key else {}
            label = f"Change {keys[body.key]['label']}" if body.key in keys else "Change"
        elif body.module == "geo":
            keys = geo_keys(geo_result(con, run))
            label = keys.get(body.key, "Location")
        elif body.module == "ocr":
            keys = {f"{d['doc']}|{pg['page']}": f"OCR text {d['doc']} p.{pg['page']}" for d in ocr_result(con, run, _res)["documents"]
                    for pg in d["pages"]}
            label = keys.get(body.key, "OCR text")
        elif body.module == "recon":
            keys = {r["key"]: f"Quantity reconciliation {r['item']}" for r in recon_result(con, run, _res)["rows"]}
            label = keys.get(body.key, "Quantity reconciliation")
        else:
            raise HTTPException(400, "Unknown module")
        record_item_review(con, user, run, body, set(keys), label)
    return {"ok": True}


# ----------------------------------------------------------------------------- OCR (scanned pages)
from engine import ocr as ocr_engine  # noqa: E402


def ocr_result(con, run, res) -> dict:
    """OCR output per document, kept apart from the text layer, with each page's officer verification."""
    rv = latest_reviews(con, run["id"], "ocr")
    docs = []
    for d in res.get("documents", []):
        o = d.get("ocr")
        if not o:
            continue
        pages = [dict(pg, review=rv.get(f"{d['name']}|{pg['page']}")) for pg in o.get("pages", [])]
        docs.append({"doc": d["name"], "status": o.get("status"), "engine": o.get("engine"), "message": o.get("message", ""),
                     "low_text_pages": d.get("low_text_pages", []), "not_processed": o.get("not_processed", []), "pages": pages})
    return {"engine_installed": ocr_engine.engine_name(), "documents": docs,
            "rules": ["OCR text is shown for checking only. It is never used by the automated checks.",
                      "Each page stays 'needs human verification' until an officer confirms, rejects or marks it uncertain.",
                      f"Lines below {int(ocr_engine.LOW_CONFIDENCE * 100)}% engine confidence, or with characters that do not "
                      "belong in an English document, are flagged per page. A page is 'not readable' when nothing reliable was read."],
            "known_limits": ocr_engine.KNOWN_LIMITS}


@router.get("/runs/{rid}/ocr")
def get_ocr(rid: str, user: dict = Depends(current_user)):
    with db() as con:
        run, res = _ctx(con, user, rid)
        out = ocr_result(con, run, res)
        out["can_review"] = user["role"] in CAN_REVIEW
        return out


# ----------------------------------------------------------------------------- DPR ↔ BOQ quantity reconciliation
from services import recon as recon_svc  # noqa: E402


def recon_result(con, run, res) -> dict:
    rid = run["id"]
    wbs, pdfs = [], []
    for d in res.get("documents", []):
        if d.get("failed"):
            continue
        target = wbs if d.get("type") == "COST_ESTIMATE" else pdfs if (d.get("type") in ("DPR_MAIN", "PRESENTATION", "OTHER")
                                                                         and d["name"].lower().endswith(".pdf")) else None
        if target is None:
            continue
        try:
            target.append((d["name"], source_path(rid, d["name"])))
        except HTTPException:
            pass
    out = json.loads(json.dumps(recon_svc.reconcile(run_dir(rid), pdfs, boq_svc.audit_run(run_dir(rid), wbs))))
    rv = latest_reviews(con, rid, "recon")
    for r in out["rows"]:
        r["review"] = rv.get(r["key"])
    return out


@router.get("/runs/{rid}/reconciliation")
def get_reconciliation(rid: str, user: dict = Depends(current_user)):
    with db() as con:
        run, res = _ctx(con, user, rid)
        out = recon_result(con, run, res)
        out["can_review"] = user["role"] in CAN_REVIEW
        return out


# ----------------------------------------------------------------------------- change impact
from core.config import RULEBOOK  # noqa: E402
from core.storage import load_json  # noqa: E402
from services import changes as chg  # noqa: E402
from services.crossdoc import cross_document  # noqa: E402


def _docs_of(con, run, res) -> list[dict]:
    types = {d["name"]: d.get("type") for d in res.get("documents", [])}
    return [{"id": d["id"], "name": d["name"], "sha1": d["sha1"], "supersedes_id": d["supersedes_id"], "type": types.get(d["name"]),
             "category": d["category"], "uploaded_at": d["uploaded_at"]} for d in _doc_rows(con, run)]


def change_result(con, user, rid_a: str, rid_b: str) -> dict:
    if rid_a == rid_b:
        raise HTTPException(400, "Choose two different analyses")
    run_a, res_a = _ctx(con, user, rid_a)
    run_b, res_b = _ctx(con, user, rid_b)
    if run_a["project_id"] != run_b["project_id"]:
        raise HTTPException(400, "Both analyses must belong to the same project")
    if run_a["created_at"] > run_b["created_at"]:
        run_a, res_a, run_b, res_b = run_b, res_b, run_a, res_a
    docs_a, docs_b = _docs_of(con, run_a, res_a), _docs_of(con, run_b, res_b)
    docs = chg.document_changes(docs_a, docs_b)
    changes = chg.diff(res_a, res_b, boq_result(con, run_a), boq_result(con, run_b))
    xdoc = cross_document(res_b, load_json(RULEBOOK, {}))
    chg.impacts(changes, res_a, res_b, {d["name"]: d["type"] for d in docs_b}, docs, xdoc)
    rv = latest_reviews(con, run_b["id"], "change")
    for c in changes:
        c["review"] = rv.get(f"{run_a['id']}>{c['key']}")
        c["review_key"] = f"{run_a['id']}>{c['key']}"
    summary = {}
    for c in changes:
        summary[c["classification"]] = summary.get(c["classification"], 0) + 1
    meta = lambda r: {"id": r["id"], "created_at": r["created_at"], "kind": r["kind"], "doc_count": r["doc_count"]}  # noqa: E731
    return {"a": meta(run_a), "b": meta(run_b), "documents": docs, "changes": changes, "summary": summary,
            "by_area": {a: sum(1 for c in changes if c["area"] == a) for a in ("structure", "tcs", "parameter", "stretch", "boq")},
            "rules": ["A change is not an error. 'Confirmed inconsistency' means the newer documents disagree with each other; "
                      "'Potential downstream impact' means a dependent document was not revised; 'Expected revision' is set only by a reviewer.",
                      "Earlier documents, analyses and observations are kept unchanged; nothing is marked resolved automatically."]}


@router.get("/changes")
def get_changes(a: str, b: str, user: dict = Depends(current_user)):
    with db() as con:
        out = change_result(con, user, a, b)
        out["can_review"] = user["role"] in CAN_REVIEW
        return out


# ----------------------------------------------------------------------------- GIS
import hashlib  # noqa: E402
import re  # noqa: E402

import fitz  # noqa: E402
from fastapi import File, Form, UploadFile  # noqa: E402
from fastapi.responses import Response  # noqa: E402

from core.config import map_config  # noqa: E402
from core.security import CAN_EDIT  # noqa: E402
from services import geo as geo_svc  # noqa: E402
from services import gis_import  # noqa: E402

_parsed_cache: dict = {}
_toc_cache: dict = {}
RELATED_WINDOW_KM = 0.1


def _layer_rows(con, run) -> list[dict]:
    if run["project_id"]:
        q, a = "l.project_id = ?", (run["project_id"],)
    else:
        q, a = "l.project_id IS NULL AND l.run_id = ?", (run["id"],)
    return rows(con.execute(f"""SELECT l.id, l.project_id, l.run_id, l.name, l.source_note, l.sha1, l.content, l.state, l.state_note,
                                      l.uploaded_at, u.full_name AS uploaded_by FROM gis_layers l LEFT JOIN users u ON u.id = l.uploaded_by
                               WHERE {q} ORDER BY l.id""", a))


def _parsed(layer) -> dict:
    k = (layer["id"], layer["sha1"])
    if k not in _parsed_cache:
        _parsed_cache[k] = gis_import.parse(layer["content"].encode("utf-8"))
    return _parsed_cache[k]


def _layers(con, run) -> list[dict]:
    return [{**{k: v for k, v in L.items() if k != "content"}, "parsed": _parsed(L)} for L in _layer_rows(con, run)]


def _geo_reviews(con, run) -> dict:
    """Point decisions belong to the analysis; decisions on imported GIS data (keys "L…") hold for the whole project."""
    rv = {k: v for k, v in latest_reviews(con, run["id"], "geo").items() if not k.startswith("L")}
    where, arg = ("r.project_id = ?", run["project_id"]) if run["project_id"] else ("r.run_id = ?", run["id"])
    lrows = rows(con.execute(f"""SELECT r.*, u.full_name AS by_name, a.full_name AS assigned_name FROM item_reviews r
                                LEFT JOIN users u ON u.id = r.user_id LEFT JOIN users a ON a.id = r.assigned_to
                                WHERE {where} AND r.module = 'geo' AND r.item_key LIKE 'L%' ORDER BY r.id""", (arg,)))
    for r in lrows:
        cur = rv.setdefault(r["item_key"], {"history": []})
        cur["history"].append({k: r[k] for k in ("action", "note", "by_name", "at", "assigned_name")})
        if r["action"] == "assigned":
            cur["assigned_to"], cur["assigned_name"] = r["assigned_to"], r["assigned_name"]
        else:
            cur.update(action=r["action"], note=r["note"], by_name=r["by_name"], at=r["at"])
    return rv


def geo_result(con, run) -> dict:
    rid = run["id"]
    res = merged_result(con, rid) or {}
    pages = load_json(os.path.join(run_dir(rid), "pages.json"), {}) or {}
    out = geo_svc.build(pages, res, _layers(con, run), _geo_reviews(con, run))
    obs = res.get("observations", [])
    out["observations_by_chainage"] = sum(1 for o in obs if geo_svc.CH.search(o.get("title", "")))
    return out


def geo_keys(g: dict) -> dict:
    keys = {p["key"]: f"Location {p['name']}" for p in g["points"]}
    keys.update({ln["key"]: f"Alignment {ln['layer']}" for ln in g["alignment"]["lines"]})
    return keys


@router.get("/gis/config")
def get_gis_config(user: dict = Depends(current_user)):
    return map_config()


@router.get("/runs/{rid}/gis")
def get_gis(rid: str, user: dict = Depends(current_user)):
    with db() as con:
        run, _res = _ctx(con, user, rid)
        out = geo_result(con, run)
        out["can_review"] = user["role"] in CAN_REVIEW
        out["can_import"] = user["role"] in CAN_EDIT
        out["map"] = map_config()
        return out


@router.post("/runs/{rid}/gis/layers")
async def import_gis_layer(rid: str, file: UploadFile = File(...), source_note: str = Form(...), declaration: str = Form(""),
                           user: dict = Depends(current_user)):
    if user["role"] not in CAN_EDIT:
        raise HTTPException(403, "Only an engineer or administrator can import GIS data")
    name = os.path.basename(file.filename or "")[:200]
    if not re.search(r"\.(geo)?json$", name, re.I):
        raise HTTPException(400, "Choose a GeoJSON file (.geojson or .json)")
    note = (source_note or "").strip()
    if len(note) < 10 or len(note) > 500:
        raise HTTPException(400, "Describe where the data comes from (10 to 500 characters), e.g. the survey or drawing it was taken from")
    if declaration != "yes":
        raise HTTPException(400, "Confirm that the coordinates come from a verified source")
    raw = await file.read(gis_import.MAX_BYTES + 1)
    try:
        parsed = gis_import.parse(raw)
    except ValueError as ex:
        raise HTTPException(400, str(ex)) from None
    sha1 = hashlib.sha1(raw).hexdigest()
    with db() as con:
        run, _res = _ctx(con, user, rid)
        existing = _layer_rows(con, run)
        if any(L["sha1"] == sha1 and L["state"] == "active" for L in existing):
            raise HTTPException(409, "This file is already imported for this project")
        cur = con.execute("""INSERT INTO gis_layers (project_id, run_id, name, source_note, sha1, content, state, uploaded_by, uploaded_at)
                             VALUES (?,?,?,?,?,?, 'active', ?, ?)""",
                          (run["project_id"], rid, name, note, sha1, raw.decode("utf-8-sig"), user["id"], now()))
        lid = cur.lastrowid
        replaced = []
        if parsed["lines"]:
            for L in existing:
                if L["state"] == "active" and _parsed(L)["lines"]:
                    con.execute("UPDATE gis_layers SET state = 'replaced', state_note = ? WHERE id = ?", (f"Alignment replaced by import #{lid} ({name})", L["id"]))
                    replaced.append(L["id"])
        c = parsed["counts"]
        log(con, user["id"], "GIS data imported", run["project_id"], "gis_layer", lid,
            f"{name}: {c['lines']} line(s), {c['points']} point(s), {c['rejected']} refused; source: {note[:120]}"
            + (f"; replaced layer(s) {', '.join(map(str, replaced))}" if replaced else ""))
    return {"ok": True, "layer_id": lid, "counts": parsed["counts"], "rejected": parsed["rejected"], "warnings": parsed["warnings"],
            "replaced": replaced}


class LayerWithdraw(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)


def _layer_for(con, run, lid: int) -> dict:
    L = next((x for x in _layer_rows(con, run) if x["id"] == lid), None)
    if not L:
        raise HTTPException(404, "GIS layer not found for this project")
    return L


@router.post("/runs/{rid}/gis/layers/{lid}/withdraw")
def withdraw_gis_layer(rid: str, lid: int, body: LayerWithdraw, user: dict = Depends(current_user)):
    if user["role"] not in CAN_EDIT:
        raise HTTPException(403, "Only an engineer or administrator can withdraw GIS data")
    with db() as con:
        run, _res = _ctx(con, user, rid)
        L = _layer_for(con, run, lid)
        if L["state"] == "withdrawn":
            raise HTTPException(409, "This layer is already withdrawn")
        con.execute("UPDATE gis_layers SET state = 'withdrawn', state_note = ? WHERE id = ?", (body.reason.strip(), lid))
        log(con, user["id"], "GIS data withdrawn", run["project_id"], "gis_layer", lid, f"{L['name']}: {body.reason.strip()[:200]}")
    return {"ok": True}


@router.get("/runs/{rid}/gis/layers/{lid}/file")
def download_gis_layer(rid: str, lid: int, user: dict = Depends(current_user)):
    with db() as con:
        run, _res = _ctx(con, user, rid)
        L = _layer_for(con, run, lid)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", L["name"]) or "layer.geojson"
    return Response(L["content"], media_type="application/geo+json",
                    headers={"Content-Disposition": f'attachment; filename="{safe}"'})


def _chapter(rid: str, doc: str, page: int) -> str:
    if not doc or not page or not doc.lower().endswith(".pdf"):
        return ""
    try:
        path = source_path(rid, doc)
    except HTTPException:
        return ""
    if path not in _toc_cache:
        try:
            with fitz.open(path) as d:
                _toc_cache[path] = d.get_toc(simple=True)
        except Exception:                      # noqa: BLE001 – a damaged outline only loses the chapter reference
            _toc_cache[path] = []
    best, best_pg = "", 0
    for _lvl, title, pg in _toc_cache[path]:
        if pg and best_pg <= pg <= page:
            best, best_pg = title, pg
    best = re.sub(r"\s+", " ", best or "").strip()
    return best[:80] + ("…" if len(best) > 80 else "")


def _chainages_in(text: str) -> list[tuple[float, float]]:
    """Single chainages and 'a to b' / 'a – b' ranges in a text, as (from, to) km."""
    t = str(text or "")
    out, used = [], []
    for m in re.finditer(r"(\d{1,3})\+(\d{3})\s*(?:to|–|-|—|−)\s*(?:km\s*)?(\d{1,3})\+(\d{3})", t):
        a, b = int(m.group(1)) + int(m.group(2)) / 1000, int(m.group(3)) + int(m.group(4)) / 1000
        out.append((min(a, b), max(a, b)))
        used.append((m.start(), m.end()))
    for m in geo_svc.CH.finditer(t):
        if not any(s <= m.start() < e for s, e in used):
            k = int(m.group(1)) + int(m.group(2)) / 1000
            out.append((k, k))
    return out


MAX_RANGE_KM = 5.0          # a range longer than this (e.g. the whole project) says nothing about one location


def _hits(text, ch, w=RELATED_WINDOW_KM) -> bool:
    return any(a - w <= ch <= b + w for a, b in _chainages_in(text) if b - a <= MAX_RANGE_KM)


def geo_related(con, user, run, res, key: str) -> dict:
    g = geo_result(con, run)
    p = next((x for x in g["points"] if x["key"] == key), None)
    if not p:
        raise HTTPException(404, "Location not found in this analysis")
    rid = run["id"]
    out = {"key": key, "chainage": p.get("chainage"), "window_m": round(RELATED_WINDOW_KM * 1000)}
    if p["source"] == "document":
        out["source"] = {"doc": p["doc"], "page": p["page"], "chapter": _chapter(rid, p["doc"], p["page"]), "method": p["method"], "text": p["snippet"]}
    else:
        out["source"] = {"layer": p["layer"], "layer_id": p["layer_id"], "feature_index": p["feature_index"], "source_note": p["source_note"]}
    ch = p.get("chainage")
    if ch is None:
        out["note"] = "This location has no chainage in its source, so no other record can be linked to it by chainage."
        return out
    near = lambda c: c is not None and abs(c - ch) <= RELATED_WINDOW_KM  # noqa: E731
    t = res.get("tables", {})
    sb = [s for s in t.get("structures", []) if near(geo_svc._km(s.get("chainage")))]
    out["schedule_b"] = [{**s, "chapter": _chapter(rid, s["doc"], s["page"])} for s in sb if "Schedule B" in (s.get("doc") or "")]
    out["dpr_structures"] = [{**s, "chapter": _chapter(rid, s["doc"], s["page"])} for s in sb if "Schedule B" not in (s.get("doc") or "")]
    out["tcs"] = [r for r in t.get("tcs", []) if (geo_svc._km(r.get("from")) or 1e9) - 1e-6 <= ch <= (geo_svc._km(r.get("to")) or -1) + 1e-6]
    out["stretches"] = [r for r in t.get("stretches", []) if (geo_svc._km(r.get("from")) or 1e9) - 1e-6 <= ch <= (geo_svc._km(r.get("to")) or -1) + 1e-6]
    obs = []
    for o in res.get("observations", []):
        txt = " ".join([o.get("title", ""), o.get("description", "")] + [f"{e.get('value', '')} {e.get('location', '')}" for e in o.get("evidence", [])])
        if _hits(txt, ch):
            ev = next((e for e in o.get("evidence", []) if e.get("page")), (o.get("evidence") or [{}])[0])
            obs.append({"id": o["id"], "title": o["title"], "severity": o["severity"], "status": o.get("status"), "doc": ev.get("doc"), "page": ev.get("page"),
                        "chapter": ev.get("chapter", "")})
    out["observations"] = obs
    try:
        dw = drawing_result(con, run, res)
        sheets = []
        for d in dw["documents"]:
            for sh in d.get("sheets", []):
                f = next((x for x in sh.get("fields", []) if x["field"] == "chainage"), None)
                vals = (f or {}).get("value") or []
                vals = vals if isinstance(vals, list) else [vals]
                if any(near(v if isinstance(v, (int, float)) else geo_svc._km(v)) for v in vals):
                    title = next((x.get("value") for x in sh["fields"] if x["field"] == "title"), "")
                    no = next((x.get("value") for x in sh["fields"] if x["field"] == "drawing_no"), "")
                    sheets.append({"doc": d["doc"], "page": sh["page"], "title": str(title or "")[:120], "drawing_no": str(no or "")})
        out["drawings"] = sheets
    except Exception as ex:                    # noqa: BLE001 – one unavailable module must not hide the others
        out["drawings_error"] = f"{type(ex).__name__}"
    try:
        xd = cross_document(res, load_json(RULEBOOK, {}))
        sec = next((x for x in xd["sections"] if x["key"] == "structures"), None)
        out["comparison"] = [{"entity": r["entity"], "status": r["status"], "diffs": r["diffs"], "note": r.get("note", ""),
                              "a": r["a"], "b": r["b"]} for r in (sec or {}).get("rows", [])
                             if near(geo_svc._km((r["a"] or r["b"] or {}).get("chainage")))]
        out["comparison_available"] = bool(sec and sec.get("available"))
    except Exception as ex:                    # noqa: BLE001
        out["comparison_error"] = f"{type(ex).__name__}"
    try:
        from routers.runs import rules_and_basis
        from services.validation import technical_validation
        R, basis = rules_and_basis(con)
        val = technical_validation(res, R, basis)
        out["validation"] = [{**r, "group": grp.get("title", "")} for grp in val.get("groups", []) for r in grp.get("rows", [])
                             if _hits(f"{r.get('element', '')} {r.get('value', '')}", ch)][:30]
    except Exception as ex:                    # noqa: BLE001
        out["validation_error"] = f"{type(ex).__name__}"
    try:
        bq = boq_result(con, run)
        items = [{"workbook": wb["workbook"], "sheet": it.get("sheet"), "row": it.get("row"), "item_no": it.get("no"),
                  "description": str(it.get("description", ""))[:200], "quantity": it.get("qty"), "unit": it.get("qty_unit"), "amount": it.get("amount")}
                 for wb in bq["workbooks"] for it in wb.get("items", []) if _hits(it.get("description", ""), ch)]
        out["boq"] = items[:30]
    except Exception as ex:                    # noqa: BLE001
        out["boq_error"] = f"{type(ex).__name__}"
    out["changes"] = []
    if run["project_id"]:
        prev = one(con.execute("""SELECT id FROM runs WHERE project_id = ? AND status = 'done' AND created_at < ? AND id <> ?
                                  ORDER BY created_at DESC LIMIT 1""", (run["project_id"], run["created_at"], rid)))
        if prev:
            try:
                ch_out = change_result(con, user, prev["id"], rid)
                out["changes"] = [{"label": c["label"], "classification": c["classification"], "old": c["old"], "new": c["new"]}
                                  for c in ch_out["changes"] if near(geo_svc._km(c.get("chainage")))]
                out["changes_against"] = prev["id"]
            except HTTPException as ex:
                out["changes_error"] = ex.detail
    return out


@router.get("/runs/{rid}/gis/related")
def get_gis_related(rid: str, key: str, user: dict = Depends(current_user)):
    with db() as con:
        run, res = _ctx(con, user, rid)
        return geo_related(con, user, run, res, key[:300])


# ----------------------------------------------------------------------------- accuracy and trust
from core.security import accessible_project_ids  # noqa: E402
from services import trust as trust_svc  # noqa: E402

MISSED_MODULES = ("observations", "drawing", "boq", "geo", "change")


class MissedIn(BaseModel):
    module: str
    description: str = Field(..., min_length=5, max_length=1000)
    doc: str = Field("", max_length=300)
    page: int | None = Field(None, ge=1, le=100000)


class BenchmarkIn(BaseModel):
    complete: bool
    note: str = Field("", max_length=1000)


@router.get("/trust")
def get_trust(project_id: int | None = None, user: dict = Depends(current_user)):
    with db() as con:
        ids = accessible_project_ids(con, user)
        sql = """SELECT r.*, p.code AS project_code, p.name AS project_name FROM runs r LEFT JOIN projects p ON p.id = r.project_id
                 WHERE r.status = 'done'"""
        args = []
        if ids is not None:
            sql += f" AND r.project_id IN ({','.join('?' * len(ids)) or 'NULL'})"
            args += ids
        if project_id:
            sql += " AND r.project_id = ?"
            args.append(project_id)
        runs = rows(con.execute(sql + " ORDER BY r.created_at DESC LIMIT 200", args))
        out = trust_svc.metrics(con, runs)
        out["can_review"] = user["role"] in CAN_REVIEW
        return out


@router.get("/runs/{rid}/missed")
def list_missed(rid: str, user: dict = Depends(current_user)):
    with db() as con:
        run_for(con, user, rid)
        items = rows(con.execute("""SELECT m.*, u.full_name AS by_name FROM missed_findings m LEFT JOIN users u ON u.id = m.user_id
                                    WHERE m.run_id = ? ORDER BY m.id""", (rid,)))
        done = one(con.execute("""SELECT r.action, r.at, u.full_name AS by_name FROM item_reviews r LEFT JOIN users u ON u.id = r.user_id
                                  WHERE r.run_id = ? AND r.module = 'benchmark' ORDER BY r.id DESC LIMIT 1""", (rid,)))
        return {"items": items, "benchmark": done, "can_review": user["role"] in CAN_REVIEW}


@router.post("/runs/{rid}/missed")
def add_missed(rid: str, body: MissedIn, user: dict = Depends(current_user)):
    _require_reviewer(user)
    if body.module not in MISSED_MODULES:
        raise HTTPException(400, "Unknown module")
    with db() as con:
        run, res = _ctx(con, user, rid)
        if body.doc and body.doc not in {d["name"] for d in res.get("documents", [])}:
            raise HTTPException(400, "Document is not part of this analysis")
        cur = con.execute("INSERT INTO missed_findings (run_id, project_id, module, description, doc, page, user_id, at) VALUES (?,?,?,?,?,?,?,?)",
                          (rid, run["project_id"], body.module, body.description.strip(), body.doc, body.page, user["id"], now()))
        log(con, user["id"], "Missed problem logged", run["project_id"], "benchmark", f"{rid}/{cur.lastrowid}",
            f"{body.module}: {body.description.strip()[:150]}")
    return {"ok": True, "id": cur.lastrowid}


@router.post("/runs/{rid}/benchmark")
def mark_benchmark(rid: str, body: BenchmarkIn, user: dict = Depends(current_user)):
    _require_reviewer(user)
    with db() as con:
        run, res = _ctx(con, user, rid)
        if body.complete:
            rv = load_json(os.path.join(run_dir(rid), "reviews.json"), {}) or {}
            pending = [o["id"] for o in res.get("observations", []) if (rv.get(o["id"]) or {}).get("status", "Pending officer review") == "Pending officer review"]
            if pending:
                raise HTTPException(409, f"{len(pending)} finding(s) are not reviewed yet (e.g. {', '.join(pending[:3])}). Review every finding first.")
        con.execute("""INSERT INTO item_reviews (run_id, project_id, module, item_key, action, note, user_id, at)
                       VALUES (?,?,?,?,?,?,?,?)""", (rid, run["project_id"], "benchmark", "run", "completed" if body.complete else "reopened",
                                                      body.note.strip(), user["id"], now()))
        log(con, user["id"], "Benchmark review " + ("completed" if body.complete else "reopened"), run["project_id"], "benchmark", rid, body.note.strip()[:150])
    return {"ok": True}


class DatasetIn(BaseModel):
    kind: str
    note: str = Field("", max_length=1000)


@router.post("/runs/{rid}/dataset")
def label_dataset(rid: str, body: DatasetIn, user: dict = Depends(current_user)):
    """Label an analysis as real documents or a synthetic fixture, so accuracy figures keep the two apart."""
    _require_reviewer(user)
    if body.kind not in ("real", "synthetic"):
        raise HTTPException(400, "Choose real or synthetic")
    with db() as con:
        run, _res = _ctx(con, user, rid)
        con.execute("""INSERT INTO item_reviews (run_id, project_id, module, item_key, action, note, user_id, at)
                       VALUES (?,?,?,?,?,?,?,?)""", (rid, run["project_id"], "dataset", "run", body.kind, body.note.strip(), user["id"], now()))
        log(con, user["id"], "Analysis labelled " + body.kind, run["project_id"], "benchmark", rid, body.note.strip()[:150])
    return {"ok": True}
