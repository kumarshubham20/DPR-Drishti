"""Technical validation: every extracted design parameter against the rule library, item by item.

Unlike the observation list (which only reports problems), this produces a row for each checked
item with one of four statuses, so an officer can also see what passed and what could not be checked:

  Pass · Potential Non-Compliance · Unable to Verify · Manual Engineering Review Required

Limits come from rulebook.json, replaced by the limits of an approved clause of a verified, active,
in-force reference where one is linked to the rule (services/refbasis.py builds both the rules and the
"citations" basis). Each group names the exact reference version and clause, and says whether its
limits came from that clause or from the built-in rule book.
"""
from __future__ import annotations

import re

PASS, NC, UNABLE, MANUAL = "Pass", "Potential Non-Compliance", "Unable to Verify", "Manual Engineering Review Required"
STATUSES = (PASS, NC, UNABLE, MANUAL)
M_TABLE = "Table reconstruction from the PDF text layer"
M_DWG = "Drawing text layer (title block and dimension labels)"
M_TEXT = "Pattern match in report text"


def _num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"\d+(?:\.\d+)?", str(v))
    return float(m.group()) if m else None


def _row(element, parameter, value, requirement, status, doc="", page=None, method=M_TABLE, note=""):
    return {"element": element, "parameter": parameter, "value": value, "requirement": requirement, "status": status,
            "doc": doc, "page": page, "method": method, "note": note}


def technical_validation(res: dict, rules: dict, citations: dict) -> dict:
    t = res.get("tables", {})
    obs = res.get("observations", [])
    groups = []

    def cite(key, fallback):
        """Basis of a rule (services/refbasis.py): the exact reference version and clause, whether it is verified,
        and whether the limits shown came from that clause or from the built-in rule book."""
        c = citations.get(key)
        if c:
            text = c.get("text") or f"{c['ref_no']} ({c['version']}), {c['clause']} – {c['title']}"
            return {"text": text, "ref_id": c.get("ref_id"), "clause_id": c.get("clause_id"), "version": c.get("version"),
                    "clause": c.get("clause"), "page": c.get("page"), "verified": bool(c.get("verified")), "in_library": True,
                    "limits_source": c.get("limits_source", "rulebook"), "applied": c.get("applied", []), "note": c.get("note", ""),
                    "verified_by": c.get("verified_by_name")}
        return {"text": fallback or "No reference recorded", "ref_id": None, "verified": False, "in_library": False,
                "limits_source": "rulebook", "applied": [], "note": "No clause in the reference library is linked to this rule."}

    # 1. underpass clearances (Schedule B structure list)
    uc = rules.get("underpass_clearance", {})
    rows = []
    for s in t.get("structures", []):
        r = uc.get(s["kind"])
        if not r or "Schedule B" not in (s.get("doc") or ""):
            continue
        el = f"{s['kind']} at {s['chainage']}"
        v = s.get("clearance")
        if v is None:
            rows.append(_row(el, "Vertical clearance", "not stated", f"≥ {r['min_vertical_m']:g} m", UNABLE, s["doc"], s["page"],
                             note="Clearance column empty or not read for this row"))
        else:
            rows.append(_row(el, "Vertical clearance", f"{v:g} m", f"≥ {r['min_vertical_m']:g} m",
                             PASS if v >= r["min_vertical_m"] else NC, s["doc"], s["page"]))
        spans = [_num(x.split("x")[-1]) for x in re.split(r"\s*\+\s*", s.get("spans") or "") if "x" in x]
        spans = [x for x in spans if x]
        if not spans:
            rows.append(_row(el, "Horizontal clearance", "span not stated", f"≥ {r['min_horizontal_m']:g} m", UNABLE, s["doc"], s["page"]))
        else:
            mx = max(spans)
            rows.append(_row(el, "Horizontal clearance", f"{mx:g} m (largest span)", f"≥ {r['min_horizontal_m']:g} m",
                             PASS if mx >= r["min_horizontal_m"] else NC, s["doc"], s["page"],
                             note="Largest span taken as the clear opening, as in rule C06"))
    groups.append({"key": "underpass_clearance", "title": "Underpass clearances", "rows": rows,
                   "reference": cite("underpass_clearance", (next(iter(uc.values()), {}) or {}).get("ref"))})

    # 2. service / slip road widths
    sw = rules.get("service_road_width_m", {})
    rows = []
    for s in t.get("stretches", []):
        el = f"{s['kind'].replace('_', ' ').title()} {s['from']}–{s['to']}"
        w = _num(s.get("width"))
        if w is not None and re.search(r"\d\s*mm(?![a-z])", str(s.get("width"))):
            w = w / 1000.0                                   # "5500 mm" is 5.5 m, not 5500 m
        req = f"{sw.get('min', 5.5):g}–{sw.get('max', 10):g} m"
        if w is None:
            rows.append(_row(el, "Paved carriageway width", s.get("width") or "not stated", req, UNABLE, s.get("doc", "Schedule B"), s["page"]))
        else:
            ok = sw.get("min", 5.5) <= w <= sw.get("max", 10.0)
            rows.append(_row(el, "Paved carriageway width", f"{w:g} m", req, PASS if ok else NC, s.get("doc", "Schedule B"), s["page"],
                             note="" if ok else "Outside the expected range – may be a data-entry error"))
    groups.append({"key": "service_road_width_m", "title": "Service / slip road width", "rows": rows,
                   "reference": cite("service_road_width_m", sw.get("ref"))})

    # 3. design speed (every statement found in the documents)
    ds = rules.get("design_speed_kmph", {})
    rows = []
    for p in t.get("parameters", []):
        if "speed" not in p["name"]:
            continue
        v = p["value"]
        if v >= ds.get("plain_rolling_ruling", 100):
            st, note = PASS, ""
        elif v >= ds.get("plain_rolling_min", 80):
            st, note = MANUAL, "Below the ruling design speed but not below the minimum: the terrain / constraint justification must be checked"
        else:
            st, note = NC, ""
        shown = p.get("text") or f"{v:g} {p['unit']}"          # keeps "80-100 km/h" and "at least 80 km/h" as written
        if "-" in shown and st == MANUAL:
            note = "A range is stated: find the stretches designed below the ruling speed and check their justification"
        rows.append(_row(p.get("location") or "Design speed statement", "Design speed", shown,
                         f"ruling {ds.get('plain_rolling_ruling', 100)} / min. {ds.get('plain_rolling_min', 80)} km/h", st,
                         p["doc"], p["page"], M_TEXT, note))
    if not rows:
        rows.append(_row("Project", "Design speed", "not found", f"ruling {ds.get('plain_rolling_ruling', 100)} km/h", UNABLE,
                         note="No design-speed statement was extracted (re-run the analysis if this check is older than v2.0)"))
    groups.append({"key": "design_speed_kmph", "title": "Design speed", "rows": rows, "reference": cite("design_speed_kmph", ds.get("ref"))})

    # 4. TCS drawings: carriageway and camber
    td = rules.get("tcs_drawings", {})
    allowed = [float(x) for x in td.get("allowed_camber_pct", [])]
    rows_cw, rows_cb = [], []
    for d in t.get("drawings", []):
        el = f"{d['tcs']} drawing (sheet {d['page']})"
        if "✔" in (d.get("carriageway") or ""):
            rows_cw.append(_row(el, "Main carriageway width", "7.0 m dimensioned", f"{td.get('carriageway_mm', 7000) / 1000:g} m", PASS,
                                d["doc"], d["page"], M_DWG))
        else:
            rows_cw.append(_row(el, "Main carriageway width", "not found", f"{td.get('carriageway_mm', 7000) / 1000:g} m", UNABLE,
                                d["doc"], d["page"], M_DWG, "No 7000 mm dimension label found in the drawing text"))
        cams = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", d.get("camber") or "")]
        if not cams:
            rows_cb.append(_row(el, "Camber / cross-fall", "not found", ", ".join(f"{a:g}%" for a in allowed), UNABLE, d["doc"], d["page"], M_DWG))
        else:
            bad = [c for c in cams if c not in allowed]
            rows_cb.append(_row(el, "Camber / cross-fall", d["camber"], ", ".join(f"{a:g}%" for a in allowed), NC if bad else PASS,
                                d["doc"], d["page"], M_DWG))
    groups.append({"key": "tcs_drawings", "title": "TCS drawings – carriageway width", "rows": rows_cw, "reference": cite("tcs_drawings", td.get("ref"))})
    groups.append({"key": "camber", "title": "TCS drawings – camber", "rows": rows_cb, "reference": cite("camber", td.get("ref"))})

    # 5. TCS specified for the full length (uses the continuity findings C01)
    rows = []
    c01 = [o for o in obs if o["check"].startswith("C01")]
    tcs = t.get("tcs", [])
    if not tcs:
        rows.append(_row("Project", "TCS coverage", "no TCS schedule read", "continuous TCS for the full length", UNABLE))
    elif c01:
        for o in c01:
            e = (o.get("evidence") or [{}])[0]
            rows.append(_row(o["id"], "TCS coverage", o["title"], "no gaps or overlaps", NC, e.get("doc", ""), e.get("page")))
    else:
        rows.append(_row(f"{tcs[0]['from']} to {tcs[-1]['to']}", "TCS coverage", f"{len(tcs)} stretches, no gap or overlap found",
                         "no gaps or overlaps", PASS, tcs[0]["doc"], tcs[0]["page"]))
    groups.append({"key": "tcs_continuity", "title": "Cross-section (TCS) for the full length", "rows": rows,
                   "reference": cite("tcs_continuity", rules.get("tcs_continuity", {}).get("ref"))})

    summary = {s: 0 for s in STATUSES}
    for g in groups:
        g["summary"] = {s: sum(1 for r in g["rows"] if r["status"] == s) for s in STATUSES}
        for s in STATUSES:
            summary[s] += g["summary"][s]
    return {"summary": summary, "groups": groups, "statuses": list(STATUSES)}
