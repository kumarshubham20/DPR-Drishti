"""Cross-document consistency: side-by-side entity comparison between the documents of one project.

Entities are matched by identifier and chainage (never by position), then their attributes are
compared. No document is assumed to be correct: a difference is shown with both values and both page
references, for the engineer to decide.

Sections:
  A. Schedule B ↔ DPR main report – structures (VUP, LVUP, PUP, flyovers, FOBs)
  B. TCS schedule ↔ Schedule B Cl. 2.10 – cross-section stretches
  C. TCS schedule ↔ TCS drawings – every TCS type needs a matching drawing
  D. Structure counts stated in different documents / tables
  E. Cost estimate workbook – arithmetic and consistency results
  F. Completeness – required documents and DPR chapters
"""
from __future__ import annotations

import re

MATCH, DIFF, CH_DIFF, MISS_A, MISS_B, UNCERTAIN = "Match", "Different", "Chainage differs", "Missing in A", "Missing in B", "Uncertain"
XDOC_KINDS = ("VUP", "LVUP", "SVUP", "PUP", "FLYOVER", "FOB")
KIND_NAMES = {"VUP": "Vehicular underpass", "LVUP": "Light vehicular underpass", "SVUP": "Small vehicular underpass",
              "PUP": "Pedestrian / cattle underpass", "FLYOVER": "Flyover", "FOB": "Foot over-bridge",
              "BOX_CULVERT": "Box culverts", "PIPE_CULVERT": "Pipe culverts", "MAJOR_BRIDGE": "Major bridges",
              "MINOR_BRIDGE": "Minor bridges"}


def km(ch: str | None):
    m = re.search(r"(?<!\d)(\d{1,3})\s?\+\s?(\d{3})(?!\d)", ch or "")
    return int(m.group(1)) + int(m.group(2)) / 1000 if m else None


def _spans(s):
    return re.sub(r"\s+", "", (s or "").lower()) or None


def shown(row: dict, f: str):
    """Value as the document prints it: a dash in the skew column is shown as a dash, not as a bare 0."""
    if f == "skew" and row.get("skew_text") == "-":
        return "– (dash, read as 0°)"
    return row.get(f)


def _status_counts(rows):
    out = {}
    for r in rows:
        out[r["status"]] = out.get(r["status"], 0) + 1
    return out


def structures_section(t: dict, rules: dict) -> dict:
    window = rules.get("chainage_match_tolerance_m", {}).get("match_window", 60) / 1000
    a_rows = [s for s in t.get("structures", []) if "Schedule B" in (s.get("doc") or "") and s["kind"] in XDOC_KINDS]
    b_rows = [s for s in t.get("structures", []) if "Schedule B" not in (s.get("doc") or "") and s["kind"] in XDOC_KINDS]
    if not a_rows or not b_rows:
        return {"key": "structures", "title": "Schedule B ↔ DPR main report – structures", "a": "Schedule B", "b": "DPR main report",
                "available": False, "reason": "Needs both Schedule B and the DPR main report with a structures table.", "rows": []}
    used, rows = set(), []
    for a in sorted(a_rows, key=lambda s: (s["kind"], km(s["chainage"]) or 0)):
        ka = km(a["chainage"])
        best, bd = None, None
        for j, b in enumerate(b_rows):
            if j in used or b["kind"] != a["kind"] or ka is None or km(b["chainage"]) is None:
                continue
            dd = abs(km(b["chainage"]) - ka)
            if dd <= window and (bd is None or dd < bd):
                best, bd = j, dd
        if best is None:
            rows.append({"entity": KIND_NAMES.get(a["kind"], a["kind"]), "kind": a["kind"], "status": MISS_B,
                         "a": a, "b": None, "diffs": [], "note": "Listed in Schedule B, not found in the DPR table"})
            continue
        used.add(best)
        b = b_rows[best]
        diffs = []
        if bd and bd > 0:
            diffs.append({"field": "Chainage", "a": a["chainage"], "b": b["chainage"]})
        for f, label in (("spans", "Spans"), ("skew", "Skew (°)"), ("width", "Width (m)"), ("clearance", "Vertical clearance (m)")):
            va, vb = a.get(f), b.get(f)
            if f == "spans":
                va, vb = _spans(va), _spans(vb)
            if va in (None, "") or vb in (None, ""):
                continue                       # not stated in one document: nothing to compare
            if (abs(float(va) - float(vb)) > 0.01) if isinstance(va, (int, float)) and isinstance(vb, (int, float)) else va != vb:
                diffs.append({"field": label, "a": shown(a, f), "b": shown(b, f)})
        status = MATCH if not diffs else (CH_DIFF if len(diffs) == 1 and diffs[0]["field"] == "Chainage" else DIFF)
        rows.append({"entity": KIND_NAMES.get(a["kind"], a["kind"]), "kind": a["kind"], "status": status, "a": a, "b": b, "diffs": diffs,
                     "note": ""})
    for j, b in enumerate(b_rows):
        if j not in used:
            rows.append({"entity": KIND_NAMES.get(b["kind"], b["kind"]), "kind": b["kind"], "status": MISS_A, "a": None, "b": b,
                         "diffs": [], "note": "In the DPR table, not found in Schedule B"})
    rows.sort(key=lambda r: (km((r["a"] or r["b"])["chainage"]) or 0))
    return {"key": "structures", "title": "Schedule B ↔ DPR main report – structures", "a": "Schedule B", "b": "DPR main report",
            "available": True, "rows": rows, "match_window_m": round(window * 1000),
            "fields": ["Chainage", "Spans", "Skew (°)", "Width (m)", "Vertical clearance (m)"]}


def tcs_section(t: dict) -> dict:
    a_rows, b_rows = t.get("tcs", []), t.get("tcs_schedule_b", [])
    title = "TCS schedule ↔ Schedule B Cl. 2.10 – cross-section stretches"
    if not a_rows or not b_rows:
        return {"key": "tcs", "title": title, "a": "TCS schedule", "b": "Schedule B", "available": False, "rows": [],
                "reason": "Needs both the TCS schedule and the TCS table in Schedule B (re-run the analysis if this check is older than v2.0)."}
    idx = {(r["from"], r["to"]): r for r in b_rows}
    used, rows = set(), []
    for a in a_rows:
        b = idx.get((a["from"], a["to"]))
        if not b:
            rows.append({"entity": f"{a['from']} – {a['to']}", "status": MISS_B, "a": a, "b": None, "diffs": [], "note": "Stretch not found in Schedule B"})
            continue
        used.add((b["from"], b["to"]))
        diffs = []
        if a["tcs"] != b["tcs"]:
            diffs.append({"field": "TCS type", "a": a["tcs"], "b": b["tcs"]})
        if a.get("length") is not None and b.get("length") is not None and abs(a["length"] - b["length"]) > 1:
            diffs.append({"field": "Length (m)", "a": a["length"], "b": b["length"]})
        rows.append({"entity": f"{a['from']} – {a['to']}", "status": DIFF if diffs else MATCH, "a": a, "b": b, "diffs": diffs, "note": ""})
    for b in b_rows:
        if (b["from"], b["to"]) not in used:
            rows.append({"entity": f"{b['from']} – {b['to']}", "status": MISS_A, "a": None, "b": b, "diffs": [], "note": "Stretch only in Schedule B"})
    return {"key": "tcs", "title": title, "a": "TCS schedule", "b": "Schedule B", "available": True, "rows": rows,
            "fields": ["TCS type", "Length (m)"]}


def drawings_section(t: dict, obs: list) -> dict:
    sched = t.get("tcs", [])
    sheets = t.get("drawings", [])
    title = "TCS schedule ↔ TCS drawings – a drawing for every cross-section type"
    if not sched or not sheets:
        return {"key": "drawings", "title": title, "a": "TCS schedule", "b": "TCS drawings", "available": False, "rows": [],
                "reason": "Needs the TCS schedule and the TCS drawings."}
    flagged = [o for o in obs if o["check"] in ("C11-DWG-TCS", "C10-TCS-DRAWING")]
    rows = []
    for tid in sorted({s["tcs"] for s in sched}, key=lambda x: (int(re.sub(r"\D", "", x) or 0), x)):
        first = next(s for s in sched if s["tcs"] == tid)
        base = re.sub(r"[A-Z]$", "", tid)
        hit = [o for o in flagged if re.search(rf"\b{re.escape(tid)}\b", o["title"])]
        sh = [d for d in sheets if d["tcs"] in (tid, base)]
        if hit:
            st, note = DIFF, "; ".join(f"{o['id']}: {o['title']}" for o in hit)
        elif sh:
            st, note = MATCH, ""
        else:
            st, note = MISS_B, "No sheet with this TCS number was read from the drawings"
        rows.append({"entity": tid, "status": st, "note": note,
                     "a": {"desc": first["desc"], "doc": first["doc"], "page": first["page"]},
                     "b": {"sheets": [{"page": d["page"], "title": d["title"], "doc": d["doc"]} for d in sh[:4]]} if sh else None,
                     "diffs": [], "observations": [o["id"] for o in hit]})
    return {"key": "drawings", "title": title, "a": "TCS schedule", "b": "TCS drawings", "available": True, "rows": rows}


def counts_section(t: dict, ex: dict) -> dict:
    title = "Structure counts stated in different documents and tables"
    by = {}
    for c in t.get("counts", []):
        by.setdefault(c["item"], []).append({"source": c["doc"], "page": c["page"], "count": c["count"], "location": c.get("location", "")})
    for kind, n in (ex.get("structures_schedule_b") or {}).items():
        if kind in by or kind in ("VUP", "LVUP", "PUP", "FLYOVER", "FOB", "PIPE_CULVERT"):
            by.setdefault(kind, []).append({"source": "Schedule B detailed list (rows counted)", "page": None, "count": n, "location": ""})
    rows = []
    for item, vals in sorted(by.items()):
        distinct = sorted({v["count"] for v in vals})
        rows.append({"entity": KIND_NAMES.get(item, item.replace("_", " ").title()), "item": item,
                     "status": MATCH if len(distinct) == 1 else DIFF, "values": vals, "distinct": distinct})
    return {"key": "counts", "title": title, "available": bool(rows), "rows": rows,
            "reason": "" if rows else "No count statements were extracted (re-run the analysis if this check is older than v2.0)."}


def boq_section(t: dict, obs: list) -> dict:
    wbs = t.get("workbooks", [])
    rel = [o for o in obs if o["check"].startswith(("C09", "C02-TCS-WORKBOOK", "C08-COST"))]
    return {"key": "boq", "title": "Cost estimate / BOQ workbook – arithmetic and consistency", "available": bool(wbs or rel),
            "workbooks": wbs, "observations": [{"id": o["id"], "title": o["title"], "severity": o["severity"], "check": o["check"]} for o in rel],
            "not_supported": ["Unit-rate comparison against a schedule of rates (no verified rate schedule is loaded)"],
            "see_also": "DPR ↔ BOQ reconciliation (sub-estimate amounts and item quantities) is on the BOQ & cost tab.",
            "reason": "" if (wbs or rel) else "No cost-estimate workbook in this analysis."}


def completeness_section(res: dict, rules: dict) -> dict:
    present = {d["type"] for d in res.get("documents", [])}
    rows = []
    for key, label, sev in rules.get("required_documents", []):
        found = [d["name"] for d in res.get("documents", []) if d["type"] == key]
        rows.append({"entity": label, "status": MATCH if found else "Not found", "severity": sev, "documents": found})
    chapters = [o for o in res.get("observations", []) if o["check"] == "C10-CHAPTERS"]
    return {"key": "completeness", "title": "Completeness – documents expected in a DPR package", "available": True, "rows": rows,
            "present_types": sorted(present), "chapter_findings": [{"id": o["id"], "title": o["title"], "description": o["description"]} for o in chapters]}


def cross_document(res: dict, rules: dict) -> dict:
    t, obs, ex = res.get("tables", {}), res.get("observations", []), res.get("extracted", {})
    sections = [structures_section(t, rules), tcs_section(t), drawings_section(t, obs), counts_section(t, ex),
                boq_section(t, obs), completeness_section(res, rules)]
    for s in sections:
        s["summary"] = _status_counts(s.get("rows", []))
    return {"sections": sections}
