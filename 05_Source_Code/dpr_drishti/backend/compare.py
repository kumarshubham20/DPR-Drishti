"""Compare two checks of the same DPR: an earlier submission (A) and a revised one (B).

Answers the question NHAI asks after every resubmission: which observations were
closed, which are still open, which are new, and which key values changed.
Findings are matched by their rule (check id) plus their location (chainages, TCS
ids, item names), not by observation number, because numbering changes between runs.
"""
from __future__ import annotations

import io
import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from report import DISCLAIMER, SEV_FILL, _ev_text

SEV_ORDER = {"Critical": 0, "Major": 1, "Minor": 2, "Advisory": 3}
CH = re.compile(r"(\d{1,3})\s?\+\s?(\d{3})")
NUM = re.compile(r"\d+(?:[.,]\d+)?")
NUM_RUN = re.compile(r"#(?:\s*[,/–\-]\s*#)+")


def _norm_title(title: str, keep_chainage: bool) -> str:
    """Title with the numbers that change between revisions taken out.

    '1321 formula error cells in 36 sheets'      -> '# formula error cells in # sheets'
    'Box Culverts: number differs (92, 94, 95)'  -> 'box culverts: number differs (#)'
    'width '285' at 161+145–161+430'             -> 'width '#' at 161+145–161+430'
    """
    t = title.lower()
    chs = []

    def hold(m):
        # placeholder made of letters only, so the number stripping below cannot touch it
        chs.append(f"{int(m.group(1))}+{m.group(2)}")
        return "\x00" + "q" * len(chs) + "\x00"

    def back(m):
        return chs[len(m.group(1)) - 1] if keep_chainage else "@"

    t = CH.sub(hold, t)
    t = re.sub(r"\btcs[\s-]*(\d+[a-z]?)\b", lambda m: "tcs-" + m.group(1).upper(), t)
    t = re.sub(r"(?<![A-Za-z0-9-])" + NUM.pattern, "#", t)   # keeps TCS-13B, removes 1321 / 56.228
    t = NUM_RUN.sub("#", t)
    t = re.sub(r"\x00(q+)\x00", back, t)
    return re.sub(r"\s+", " ", t).strip()


def _kms(title: str) -> list[float]:
    return [int(a) + int(b) / 1000 for a, b in CH.findall(title)]


def _brief(o: dict, side: str) -> dict:
    ev = next((e for e in o.get("evidence", []) if e.get("page")), (o.get("evidence") or [{}])[0])
    return {"id": o["id"], "title": o["title"], "severity": o["severity"], "check": o["check"], "area": o.get("area", ""),
            "status": o.get("status", ""), "note": o.get("officer_note", ""), "side": side,
            "doc": ev.get("doc", ""), "page": ev.get("page")}


def match_observations(a_obs: list[dict], b_obs: list[dict]):
    """Return (pairs, only_a, only_b). Three passes, strictest first."""
    left, right = list(a_obs), list(b_obs)
    pairs = []

    def take(keyfn, extra=None):
        nonlocal left, right
        used_b = set()
        for a in list(left):
            ka = keyfn(a)
            for j, b in enumerate(right):
                if j in used_b or keyfn(b) != ka:
                    continue
                if extra and not extra(a, b):
                    continue
                pairs.append((a, b))
                used_b.add(j)
                left.remove(a)
                break
        right = [b for j, b in enumerate(right) if j not in used_b]

    # 1. same rule + same location + same wording (numbers aside)
    take(lambda o: (o["check"], _norm_title(o["title"], True)))
    # 2. same rule and wording, chainage moved by up to 200 m (limits corrected but still wrong)
    take(lambda o: (o["check"], _norm_title(o["title"], False)),
         lambda a, b: (not _kms(a["title"]) and not _kms(b["title"]))
         or (_kms(a["title"]) and _kms(b["title"]) and min(abs(x - y) for x in _kms(a["title"]) for y in _kms(b["title"])) <= 0.2))
    # 3. a rule that produced exactly one finding on each side (e.g. a re-worded total)
    for chk in {o["check"] for o in left}:
        la = [o for o in left if o["check"] == chk]
        rb = [o for o in right if o["check"] == chk]
        if len(la) == 1 and len(rb) == 1 and not _kms(la[0]["title"]) and not _kms(rb[0]["title"]):
            pairs.append((la[0], rb[0]))
            left.remove(la[0])
            right.remove(rb[0])
    return pairs, left, right


def _dict_changes(label: str, a: dict, b: dict, names: dict | None = None) -> list[dict]:
    out = []
    for k in sorted(set(a) | set(b)):
        va, vb = a.get(k, 0), b.get(k, 0)
        if va != vb:
            out.append({"what": f"{label}: {(names or {}).get(k, k.replace('_', ' ').title())}", "a": va, "b": vb})
    return out


STRUCT_NAMES = {"VUP": "Vehicular underpasses (VUP)", "LVUP": "Light vehicular underpasses (LVUP)", "PUP": "Pedestrian underpasses (PUP)",
                "SVUP": "Small vehicular underpasses (SVUP)", "FLYOVER": "Flyovers", "FOB": "Foot over-bridges",
                "MAJOR_BRIDGE": "Major bridges", "MINOR_BRIDGE": "Minor bridges", "BOX_CULVERT": "Box culverts",
                "PIPE_CULVERT": "Pipe culverts"}
SCALARS = [("project_limits", "Project limits"), ("service_slip_roads", "Service / slip road stretches"),
           ("drawing_sheets", "TCS drawing sheets read"), ("workbook_error_cells", "Excel formula error cells"),
           ("workbook_rows_checked", "Cost-estimate rows checked"), ("count_statements", "Count statements found")]
SCALAR_DOC = {"workbook_error_cells": "COST_ESTIMATE", "workbook_rows_checked": "COST_ESTIMATE", "drawing_sheets": "TCS_DRAWINGS"}


def value_changes(a: dict, b: dict) -> list[dict]:
    ea, eb = a.get("extracted", {}), b.get("extracted", {})
    out = []
    def has(res, kind):
        return any(d.get("type") == kind for d in res.get("documents", []))

    for key, label in SCALARS:
        need = SCALAR_DOC.get(key)
        va = ea.get(key, "–") if not need or has(a, need) else "not supplied"
        vb = eb.get(key, "–") if not need or has(b, need) else "not supplied"
        if va != vb:
            out.append({"what": label, "a": va, "b": vb})
    out += _dict_changes("Schedule B", ea.get("structures_schedule_b", {}) or {}, eb.get("structures_schedule_b", {}) or {}, STRUCT_NAMES)
    out += _dict_changes("DPR report", ea.get("structures_dpr", {}) or {}, eb.get("structures_dpr", {}) or {}, STRUCT_NAMES)
    out += _dict_changes("TCS stretches in", ea.get("tcs_segments", {}) or {}, eb.get("tcs_segments", {}) or {}, {})
    return out


def document_changes(a: dict, b: dict) -> dict:
    """Documents by type, so a renamed file ('R1' -> 'R2') counts as revised, not removed + added.

    When the server supplies a content fingerprint (sha1) for each file, an unchanged name with
    changed content is reported as 'revised', and a new name with identical content as 'renamed'.
    """
    def by_type(res):
        m = {}
        for d in res.get("documents", []):
            m.setdefault(d.get("type_label", "Other"), []).append(d)
        return m
    ta, tb = by_type(a), by_type(b)
    rows = []
    for t in sorted(set(ta) | set(tb)):
        da, db = ta.get(t, []), tb.get(t, [])
        na, nb = sorted(d["name"] for d in da), sorted(d["name"] for d in db)
        ha, hb = sorted(d.get("sha1") or "" for d in da), sorted(d.get("sha1") or "" for d in db)
        if not db:
            state = "removed"
        elif not da:
            state = "added"
        elif all(ha) and all(hb):
            state = ("unchanged" if na == nb else "renamed") if ha == hb else "revised"
        else:
            state = "unchanged" if na == nb else "revised"
        rows.append({"type": t, "a": na, "b": nb, "state": state})
    return {"rows": rows, "fingerprinted": all(d.get("sha1") for d in a.get("documents", []) + b.get("documents", []))}


def compare(a: dict, b: dict) -> dict:
    pairs, only_a, only_b = match_observations(a["observations"], b["observations"])
    still = []
    for oa, ob in pairs:
        item = _brief(ob, "b")
        item["was"] = _brief(oa, "a")
        item["changed"] = oa["title"] != ob["title"] or oa["severity"] != ob["severity"]
        item["severity_change"] = (SEV_ORDER.get(ob["severity"], 9) - SEV_ORDER.get(oa["severity"], 9))  # >0 = less severe now
        still.append(item)
    sort = lambda x: (SEV_ORDER.get(x["severity"], 9), x["title"])
    # A finding that disappears only because its document is missing from B is not "fixed".
    type_a = {d["name"]: d.get("type_label", "") for d in a.get("documents", [])}
    types_b = {d.get("type_label", "") for d in b.get("documents", [])}
    names_b = {d["name"] for d in b.get("documents", [])}
    fixed, unchecked = [], []
    for o in only_a:
        docs = {e.get("doc") for e in o.get("evidence", []) if e.get("doc")}
        gone = any(dn not in names_b and type_a.get(dn, "?") not in types_b for dn in docs)
        (unchecked if gone else fixed).append(_brief(o, "a"))
    fixed.sort(key=sort)
    unchecked.sort(key=sort)
    new = sorted((_brief(o, "b") for o in only_b), key=sort)
    still.sort(key=sort)

    def sev_count(obs):
        c = {k: 0 for k in SEV_ORDER}
        for o in obs:
            c[o["severity"]] = c.get(o["severity"], 0) + 1
        return c

    total_a = len(a["observations"])
    return {
        "a": {"id": a["meta"].get("id"), "project": a["meta"].get("project", ""), "created": a["meta"].get("created", ""),
              "by_severity": sev_count(a["observations"]), "total": total_a, "files": len(a.get("documents", []))},
        "b": {"id": b["meta"].get("id"), "project": b["meta"].get("project", ""), "created": b["meta"].get("created", ""),
              "by_severity": sev_count(b["observations"]), "total": len(b["observations"]), "files": len(b.get("documents", []))},
        "fixed": fixed, "still_open": still, "new": new, "not_rechecked": unchecked,
        "counts": {"fixed": len(fixed), "still_open": len(still), "new": len(new), "not_rechecked": len(unchecked),
                   "changed": sum(1 for s in still if s["changed"]),
                   "fixed_pct": round(100 * len(fixed) / total_a) if total_a else 0},
        "values": value_changes(a, b),
        "documents": document_changes(a, b),
    }


def build_compare_xlsx(cmp: dict) -> bytes:
    wb = Workbook()
    hdr_font, hdr_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A5F")
    head = [("Fixed", "C8E6C9"), ("Still open", "FFE0B2"), ("New", "FFCDD2")]

    s = wb.active
    s.title = "Summary"
    rows = [("Earlier version (A)", cmp["a"]["project"]), ("  checked", cmp["a"]["created"]), ("  observations", cmp["a"]["total"]),
            ("Revised version (B)", cmp["b"]["project"]), ("  checked", cmp["b"]["created"]), ("  observations", cmp["b"]["total"]),
            ("Fixed (in A, not in B)", cmp["counts"]["fixed"]), ("Still open (in both)", cmp["counts"]["still_open"]),
            ("  of which changed wording / values", cmp["counts"]["changed"]), ("New in B", cmp["counts"]["new"]),
            ("Not re-checked (document missing in B)", cmp["counts"]["not_rechecked"]),
            ("Generated", datetime.now().isoformat(timespec="seconds")),
            ("Note", "Matching is by rule and location. 'Fixed' means DPR Drishti no longer finds the issue in the revised "
                     "documents; the officer should confirm on the revised pages."), ("Disclaimer", DISCLAIMER)]
    for r in rows:
        s.append(list(r))
    s.column_dimensions["A"].width = 34
    s.column_dimensions["B"].width = 100
    for row in s.iter_rows():
        row[0].font = Font(bold=True)
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")

    def sheet(name, fill, items, with_was):
        ws = wb.create_sheet(name)
        hdr = ["Severity", "Observation", "Check", "Area", "Document, page"]
        if with_was:
            hdr += ["In earlier version (A)", "Severity in A", "Officer decision in A"]
        else:
            hdr += ["Officer decision"]
        ws.append(hdr)
        for c in ws[1]:
            c.font, c.fill = hdr_font, hdr_fill
        for it in items:
            loc = it["doc"] + (f", p.{it['page']}" if it.get("page") else "")
            row = [it["severity"], it["title"], it["check"], it["area"], loc]
            if with_was:
                w = it["was"]
                row += [w["title"] if it["changed"] else "(same)", w["severity"], w["status"] + (f" – {w['note']}" if w.get("note") else "")]
            else:
                row += [it["status"] + (f" – {it['note']}" if it.get("note") else "")]
            ws.append(row)
            c = ws.cell(row=ws.max_row, column=1)
            c.fill = PatternFill("solid", fgColor=SEV_FILL.get(it["severity"], "777777"))
            c.font = Font(bold=True, color="FFFFFF")
        for i, w in enumerate([10, 60, 18, 26, 40, 60, 12, 30], start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "A2"
        ws.sheet_properties.tabColor = fill

    sheet("Fixed", head[0][1], cmp["fixed"], False)
    sheet("Still open", head[1][1], cmp["still_open"], True)
    sheet("New", head[2][1], cmp["new"], False)
    if cmp["not_rechecked"]:
        sheet("Not re-checked", "CFD8DC", cmp["not_rechecked"], False)

    v = wb.create_sheet("Values changed")
    v.append(["What", "Earlier (A)", "Revised (B)"])
    for c in v[1]:
        c.font, c.fill = hdr_font, hdr_fill
    for r in cmp["values"]:
        v.append([r["what"], str(r["a"]), str(r["b"])])
    for r in cmp["documents"]["rows"]:
        if r["state"] != "unchanged":
            v.append([f"Document – {r['type']} ({r['state']})", ", ".join(r["a"]) or "–", ", ".join(r["b"]) or "–"])
    for i, w in enumerate([50, 50, 50], start=1):
        v.column_dimensions[get_column_letter(i)].width = w

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
