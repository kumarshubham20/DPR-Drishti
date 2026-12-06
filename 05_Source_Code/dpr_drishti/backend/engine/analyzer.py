"""Orchestrates one DPR review run: classify → extract → validate → observations."""
from __future__ import annotations

import os
import re
import time
from collections import Counter

from . import checks as C
from . import ocr
from .excel_audit import audit_workbook
from .models import Evidence
from .parsers import (DOC_TYPES, classify, design_limits, fmt_ch, norm_tcs, parse_counts, parse_parameters,
                      parse_stretches, parse_structures, parse_tcs_drawings, parse_tcs_segments)
from .pdf_extract import load_pdf

SUPPORTED = (".pdf", ".xlsx", ".xlsm")


def _ft(r):
    w = f"{r['width']:g} m " if r.get("width") else ""
    return f"{'' if r['present'] else 'no '}{w}{r['kind']} road"


def analyze(paths: list[str], progress=None, rules: dict | None = None) -> dict:
    """rules: limits in force (rulebook with verified reference clauses applied); default the built-in rule book."""
    token = C.ACTIVE_RULES.set(rules) if rules else None
    try:
        return _analyze(paths, progress)
    finally:
        if token is not None:
            C.ACTIVE_RULES.reset(token)


def _read_one(p, name, docs, wbs, doc_types, doc_rows):
    if p.lower().endswith(".pdf"):
        d = load_pdf(p, name=name)
        dtype = classify(name, d.full_text()[:8000])
        docs[name] = (d, dtype)
        pages, chars = d.page_count, sum(len(t) for t in d.pages_text)
        scanned = d.page_count > 0 and chars / max(1, d.page_count) < 40
        row = {"name": name, "type": dtype, "type_label": DOC_TYPES[dtype], "pages": pages,
               "text_chars": chars, "scanned": scanned}
        thin = ocr.low_text_pages(d.pages_text)
        # Drawing sheets often carry little text by nature; OCR is attempted only for whole scanned
        # documents or for text documents with some image-only pages. OCR text stays separate (row["ocr"]).
        if thin and (scanned or len(thin) < pages):
            row["low_text_pages"] = thin
            row["ocr"] = ocr.ocr_pages(p, thin)
        doc_rows.append(row)
    else:
        wa = audit_workbook(p, name)
        dtype = classify(name, " ".join(wa.sheets).lower())
        wbs.append(wa)
        doc_rows.append({"name": name, "type": dtype, "type_label": DOC_TYPES[dtype], "pages": len(wa.sheets),
                         "text_chars": None, "scanned": False, "unit": "sheets"})
    doc_types.setdefault(dtype, []).append(name)


def _analyze(paths: list[str], progress=None) -> dict:
    t0 = time.time()
    say = progress or (lambda msg, pct: None)
    docs, wbs, doc_types, doc_rows = {}, [], {}, []

    files = [p for p in paths if p.lower().endswith(SUPPORTED)]
    skipped = [os.path.basename(p) for p in paths if not p.lower().endswith(SUPPORTED)]
    failed = []
    for i, p in enumerate(files):
        name = os.path.basename(p)
        say(f"Reading {name}", 5 + int(55 * i / max(1, len(files))))
        try:
            _read_one(p, name, docs, wbs, doc_types, doc_rows)
        except Exception as e:            # one damaged file must not stop the review of the others
            failed.append({"name": name, "error": str(e)[:300]})
            doc_rows.append({"name": name, "type": "OTHER", "type_label": "Could not be read", "pages": 0, "text_chars": 0,
                             "scanned": False, "failed": True, "error": f"Could not be read: {str(e)[:200]}"})
    if files and len(failed) == len(files):
        raise ValueError("None of the documents could be read: " + "; ".join(f"{f['name']} ({f['error']})" for f in failed[:3]))

    say("Extracting schedules, structures and parameters", 65)
    by_type = lambda t: [docs[n][0] for n in doc_types.get(t, []) if n in docs]
    all_pdfs = [d for d, _ in docs.values()]
    limits = design_limits(by_type("SCHEDULE_B") + by_type("SCHEDULE_A") + by_type("DPR_MAIN") + all_pdfs)

    tcs_sched = [s for d in by_type("TCS_SCHEDULE") for s in parse_tcs_segments(d)]
    tcs_schb = [s for d in by_type("SCHEDULE_B") for s in parse_tcs_segments(d)]
    structs_b = [s for d in by_type("SCHEDULE_B") for s in parse_structures(d)]
    structs_dpr = [s for d in by_type("DPR_MAIN") for s in parse_structures(d)]
    stretches = [s for d in by_type("SCHEDULE_B") for s in parse_stretches(d)]
    counts = [c for t in ("SCHEDULE_B", "DPR_MAIN") for d in by_type(t) for c in parse_counts(d)]
    params = [p for d in all_pdfs for p in parse_parameters(d)]

    # detailed-list counts from Schedule B (reliable categories only)
    list_counts = {}
    if structs_b:
        cnt = Counter(s.kind for s in structs_b)
        first = {}
        for s in structs_b:
            first.setdefault(s.kind, s.ev)
        for k in ("VUP", "LVUP", "PUP", "FLYOVER", "FOB", "PIPE_CULVERT"):
            if cnt.get(k):
                list_counts[k] = (cnt[k], Evidence(doc=first[k].doc, page=first[k].page, location=f"Detailed list of {k}",
                                                   value=f"{cnt[k]} rows"))
        box = cnt.get("BOX_CULVERT", 0) + cnt.get("CULVERT_RECON", 0)
        if box:
            ev = first.get("BOX_CULVERT") or first.get("CULVERT_RECON")
            list_counts["BOX_CULVERT"] = (box, Evidence(doc=ev.doc, page=ev.page, location="Detailed lists: new box culverts + reconstruction",
                                                        value=f"{box} rows"))

    dwg_sheets = [sh for d in by_type("TCS_DRAWINGS") for sh in parse_tcs_drawings(d)]
    tcs_drawn = set()
    for d in by_type("TCS_DRAWINGS"):
        for t in d.pages_text:
            tcs_drawn |= {norm_tcs(x) for x in re.findall(r"TCS\s*-\s*\d+\s?[A-Z]?\b", t)}
    tcs_used = {s.tcs for s in (tcs_sched or tcs_schb)}

    lanes_hint = None
    for d in by_type("SCHEDULE_B") + by_type("DPR_MAIN"):
        head = " ".join(d.pages_text[:3])
        if re.search(r"2[\s-]*lane\s+to\s+4[\s-]*lane|four[\s-]*lan(e|ing)", head, re.I):
            lanes_hint = "4"
            break

    say("Running validation checks", 80)
    ob = C.ObsBuilder()
    lab_sched = "TCS Schedule"
    lab_b = "Schedule B"
    C.check_tcs_internal(ob, tcs_sched, lab_sched, limits)
    C.check_tcs_internal(ob, tcs_schb, f"{lab_b} Cl. 2.10", limits)
    C.check_tcs_cross(ob, tcs_sched, lab_sched, tcs_schb, f"{lab_b} Cl. 2.10")
    governing = tcs_schb or tcs_sched
    C.check_stretches(ob, stretches, tcs_sched or tcs_schb, lab_sched if tcs_sched else lab_b)
    C.check_structures_cross(ob, structs_b, lab_b, structs_dpr, "DPR Main Report")
    C.check_structure_location(ob, structs_b, governing, lab_b if tcs_schb else lab_sched)
    C.check_structure_codes(ob, structs_b or structs_dpr)
    C.check_pup_widths(ob, structs_b)
    C.check_counts(ob, counts, list_counts)
    C.check_parameters(ob, params, limits, wbs)
    for wa in wbs:
        C.check_workbook(ob, wa)
        C.check_workbook_tcs(ob, wa, limits, lanes_hint)
    C.check_tcs_drawings(ob, dwg_sheets, tcs_sched or tcs_schb, lab_sched if tcs_sched else f"{lab_b} Cl. 2.10")
    dpr = by_type("DPR_MAIN")
    C.check_completeness(ob, doc_types, dpr[0].full_text() if dpr else None, dpr[0].name if dpr else None,
                         tcs_used, tcs_drawn, (doc_types.get("TCS_DRAWINGS") or [None])[0])
    for f in failed:
        ob.add(title=f"Document could not be read: {f['name']}", severity="Major", area=C.AREA_EXTRACT,
               check="C00-READ", description="The file was uploaded but could not be opened, so none of its content was checked. "
               "Every check that needs this document is incomplete.",
               evidence=[Evidence(doc=f["name"], value="unreadable", snippet=f["error"][:200])],
               requirement="Every document in the DPR package must be readable for the review.",
               action="Ask the consultant for an undamaged copy, upload it as a new version and run the analysis again.", confidence=1.0)
    obs = ob.finalise()
    for o in obs:                       # chapter / section reference for every PDF evidence item
        for e in o.evidence:
            if e.doc in docs and e.page and not e.chapter:
                e.chapter = docs[e.doc][0].chapter(e.page)
    say("Preparing report", 95)

    sev = Counter(o.severity for o in obs)
    extracted = {
        "project_limits": f"{fmt_ch(limits[0])} to {fmt_ch(limits[1])}" if limits else None,
        "tcs_segments": {"TCS Schedule": len(tcs_sched), "Schedule B": len(tcs_schb)},
        "structures_schedule_b": dict(Counter(s.kind for s in structs_b)),
        "structures_dpr": dict(Counter(s.kind for s in structs_dpr)),
        "service_slip_roads": len(stretches),
        "count_statements": len(counts),
        "parameters": len(params),
        "workbook_rows_checked": sum(w.rows_checked for w in wbs),
        "drawing_sheets": len(dwg_sheets),
        "workbook_error_cells": sum(len(e.cells) for w in wbs for e in w.errors),
    }
    tables = {
        "tcs": [{"from": fmt_ch(s.start), "to": fmt_ch(s.end), "length": s.length, "tcs": s.tcs, "desc": s.desc,
                 "doc": s.ev.doc, "page": s.ev.page} for s in (tcs_sched or tcs_schb)],
        "structures": [{"kind": s.kind, "chainage": fmt_ch(s.chainage),
                        "spans": " + ".join(f"{n}x{L:g}" for n, L in s.spans), "clearance": s.vertical_clearance,
                        "skew": s.skew, "skew_text": s.skew_text, "width": s.width, "doc": s.ev.doc, "page": s.ev.page}
                       for s in structs_b + structs_dpr],
        "tcs_schedule_b": [{"from": fmt_ch(s.start), "to": fmt_ch(s.end), "length": s.length, "tcs": s.tcs, "desc": s.desc,
                            "doc": s.ev.doc, "page": s.ev.page} for s in (tcs_schb if tcs_sched else [])],
        "stretches": [{"kind": s.kind, "from": fmt_ch(s.start), "to": fmt_ch(s.end), "lhs": s.lhs, "rhs": s.rhs,
                       "width": s.width_text, "total": s.total, "tcs": s.tcs, "page": s.ev.page, "doc": s.ev.doc}
                      for s in stretches],
        "counts": [{"item": c.item, "count": c.count, "doc": c.ev.doc, "page": c.ev.page, "location": c.ev.location,
                    "snippet": (c.ev.snippet or "")[:200]} for c in counts],
        "parameters": [{"name": p.name, "value": p.value, "unit": p.unit, "text": p.ev.value, "doc": p.ev.doc, "page": p.ev.page,
                        "location": p.ev.location, "snippet": (p.ev.snippet or "")[:200]} for p in params],
        "workbooks": [{"doc": w.name, "sheets": len(w.sheets), "rows_checked": w.rows_checked,
                       "error_cells": sum(len(e.cells) for e in w.errors)} for w in wbs],
        "drawings": [{"tcs": d["tcs"], "page": d["page"], "title": d["title"],
                      "roads": ", ".join(_ft(r) for r in d["roads"]) or "–",
                      "carriageway": "7.0 m ✔" if d["carriageway_7m"] else "not found",
                      "paved_shoulder": " / ".join(f"{x / 1000:g} m" for x in d["paved_shoulder_mm"]) or "–",
                      "camber": ", ".join(f"{c:g}%" for c in d["cambers"]) or "–", "doc": d["doc"]} for d in dwg_sheets],
    }
    pages_total = sum(r["pages"] for r in doc_rows if r.get("unit") != "sheets")
    return {
        "documents": doc_rows,
        "skipped": skipped,
        "failed": failed,
        "extracted": extracted,
        "tables": tables,
        "observations": [o.to_dict() for o in obs],
        "_pages": {n: {"text": d.pages_text, "toc": d.toc} for n, (d, _) in docs.items()},
        "summary": {"total": len(obs), "by_severity": {k: sev.get(k, 0) for k in ("Critical", "Major", "Minor", "Advisory")},
                    "pages_read": pages_total, "seconds": round(time.time() - t0, 1)},
    }
