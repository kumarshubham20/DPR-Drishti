"""Engine-level checks: chainage handling, entity matching, BOQ arithmetic, technical validation,
version comparison and report generation. Synthetic inputs, so they run without the NHAI sample."""
import json
import os

import conftest  # noqa: F401  (sets the temporary data folder and import path)
from compare import _norm_title, compare, match_observations
from core.config import RULEBOOK
from engine.excel_audit import audit_workbook
from engine.parsers import ch_to_km, find_chainages, fmt_ch
from report import REPORT_KINDS, build_review_report
from services.crossdoc import cross_document, km, structures_section, tcs_section
from services.validation import MANUAL, NC, PASS, UNABLE, technical_validation

RULES = json.load(open(RULEBOOK, encoding="utf-8"))


# ------------------------------------------------------------------ chainages
def test_chainage_parsing_and_formatting():
    assert ch_to_km("136", "310") == 136.31
    assert fmt_ch(136.31) == "136+310" and fmt_ch(0.005) == "0+005" and fmt_ch(None) == "-"
    assert find_chainages("from 116+670 to 172 + 900, VUP at 125+322") == [116.67, 172.9, 125.322]
    assert km("Ch. 128+035") == 128.035 and km("no chainage") is None


def _s(kind, ch, doc, **kw):
    return {"kind": kind, "chainage": ch, "doc": doc, "page": 3, "spans": kw.get("spans", "1x20"), "skew": kw.get("skew", 0),
            "width": kw.get("width"), "clearance": kw.get("clearance", 5.5)}


def test_structures_matched_by_chainage_not_position():
    A, B = "Schedule B (NH-753B).pdf", "DPR Main Report.pdf"
    t = {"structures": [
        _s("VUP", "130+000", A), _s("VUP", "140+000", A, skew=10), _s("PUP", "150+000", A),
        # DPR lists them in another order, one chainage off by 40 m, one skew differs, the PUP is missing, an extra LVUP
        _s("VUP", "140+040", B, skew=10), _s("VUP", "130+000", B, skew=25), _s("LVUP", "160+000", B)]}
    sec = structures_section(t, RULES)
    by = {(r["kind"], (r["a"] or r["b"])["chainage"]): r for r in sec["rows"]}
    assert by[("VUP", "130+000")]["status"] == "Different" and by[("VUP", "130+000")]["diffs"][0]["field"] == "Skew (°)"
    assert by[("VUP", "140+000")]["status"] == "Chainage differs"
    assert by[("PUP", "150+000")]["status"] == "Missing in B"
    assert by[("LVUP", "160+000")]["status"] == "Missing in A"


def test_structures_outside_window_not_matched():
    A, B = "Schedule B.pdf", "DPR.pdf"
    sec = structures_section({"structures": [_s("VUP", "130+000", A), _s("VUP", "130+500", B)]}, RULES)
    assert sorted(r["status"] for r in sec["rows"]) == ["Missing in A", "Missing in B"]


def test_tcs_stretches_compared_by_from_to():
    a = [{"from": "116+670", "to": "117+000", "tcs": "TCS-1", "length": 330}, {"from": "117+000", "to": "118+000", "tcs": "TCS-2", "length": 1000}]
    b = [{"from": "116+670", "to": "117+000", "tcs": "TCS-1", "length": 330}, {"from": "117+000", "to": "118+000", "tcs": "TCS-3", "length": 1000},
         {"from": "118+000", "to": "119+000", "tcs": "TCS-1", "length": 1000}]
    sec = tcs_section({"tcs": a, "tcs_schedule_b": b})
    assert [r["status"] for r in sec["rows"]] == ["Match", "Different", "Missing in A"]
    assert sec["rows"][1]["diffs"] == [{"field": "TCS type", "a": "TCS-2", "b": "TCS-3"}]


def test_crossdoc_sections_report_unavailable_inputs():
    out = cross_document({"tables": {}, "observations": [], "extracted": {}, "documents": []}, RULES)
    keys = {s["key"]: s for s in out["sections"]}
    assert not keys["structures"]["available"] and keys["structures"]["reason"]
    assert keys["completeness"]["available"]
    assert all(r["status"] == "Not found" for r in keys["completeness"]["rows"])


# ------------------------------------------------------------------ BOQ arithmetic
def test_boq_arithmetic_duplicates_and_totals(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Abs-Road"
    ws.append(["S.No", "Description of item", "Unit", "Qty", "Rate", "Amount"])
    ws.append([1, "Earthwork in embankment with approved material", "cum", 1000, 250.5, 250500])        # correct
    ws.append([2, "Granular sub-base grading III as per MoRTH 401", "cum", 400, 1800, 760000])          # wrong: 720000
    ws.append([3, "Earthwork in embankment with approved material", "cum", 200, 250.5, 50100])          # duplicate item
    ws.append(["Total", None, None, None, None, 999999])                                                 # wrong total
    ws["F7"] = "#REF!"
    p = tmp_path / "Cost Estimate.xlsx"
    wb.save(p)
    wa = audit_workbook(str(p), p.name)
    assert wa.rows_checked == 3
    assert len(wa.arithmetic) == 1 and wa.arithmetic[0].row == 3 and wa.arithmetic[0].expected == 720000
    assert wa.duplicates and wa.duplicates[0][2] == [2, 4]
    assert wa.total_issues and wa.total_issues[0][2] == 999999
    assert wa.errors and "F7" in wa.errors[0].cells


# ------------------------------------------------------------------ technical validation
def test_validation_statuses():
    res = {"tables": {
        "structures": [
            {"kind": "VUP", "chainage": "130+000", "doc": "Schedule B.pdf", "page": 4, "spans": "1x20", "clearance": 5.5},   # pass
            {"kind": "VUP", "chainage": "131+000", "doc": "Schedule B.pdf", "page": 4, "spans": "1x12", "clearance": 4.5},   # both fail
            {"kind": "LVUP", "chainage": "132+000", "doc": "Schedule B.pdf", "page": 4, "spans": "", "clearance": None}],    # unable
        "parameters": [{"name": "design speed", "value": 90, "unit": "km/h", "doc": "DPR.pdf", "page": 7, "location": "Ch. 3"},
                       {"name": "design speed", "value": 100, "unit": "km/h", "doc": "DPR.pdf", "page": 8, "location": "Ch. 4"}],
        "stretches": [{"kind": "SERVICE_ROAD", "from": "130+000", "to": "131+000", "width": 285, "page": 9}]}, "observations": []}
    v = technical_validation(res, RULES, {})
    g = {x["key"]: x for x in v["groups"]}
    uc = [(r["element"], r["parameter"], r["status"]) for r in g["underpass_clearance"]["rows"]]
    assert ("VUP at 130+000", "Vertical clearance", PASS) in uc and ("VUP at 130+000", "Horizontal clearance", PASS) in uc
    assert ("VUP at 131+000", "Vertical clearance", NC) in uc and ("VUP at 131+000", "Horizontal clearance", NC) in uc
    assert ("LVUP at 132+000", "Vertical clearance", UNABLE) in uc and ("LVUP at 132+000", "Horizontal clearance", UNABLE) in uc
    assert [r["status"] for r in g["design_speed_kmph"]["rows"]] == [MANUAL, PASS]
    assert g["service_road_width_m"]["rows"][0]["status"] == NC
    # with no library entry, the rule-book text is shown and flagged as not in the library – never an invented clause
    assert g["underpass_clearance"]["reference"]["in_library"] is False
    assert sum(v["summary"].values()) == sum(len(x["rows"]) for x in v["groups"])


def test_validation_cites_library_clause():
    cit = {"underpass_clearance": {"rule_key": "underpass_clearance", "clause": "Cl. 2.10.2", "title": "Clearances", "ref_no": "IRC:SP:84",
                                   "version": "2019", "ref_id": 1, "verified": 1}}
    v = technical_validation({"tables": {}, "observations": []}, RULES, cit)
    ref = next(g for g in v["groups"] if g["key"] == "underpass_clearance")["reference"]
    assert ref["in_library"] and ref["verified"] and "Cl. 2.10.2" in ref["text"]


# ------------------------------------------------------------------ version comparison
def _o(i, check, title, sev="Major", doc="Schedule B.pdf"):
    return {"id": f"OBS-{i:03d}", "check": check, "title": title, "severity": sev, "evidence": [{"doc": doc, "page": 1}]}


def test_title_normalisation_keeps_chainage_and_tcs():
    assert _norm_title("1321 formula error cells in 36 sheets", True) == "# formula error cells in # sheets"
    assert "161+145" in _norm_title("width '285' at 161+145–161+430", True)
    assert "tcs-13B" in _norm_title("TCS 13B drawing missing", True)


def test_matching_fixed_open_new_and_moved():
    a = [_o(1, "C03", "Width 285 at 161+145"), _o(2, "C04", "VUP skew differs at 130+000"), _o(3, "C01", "Gap at 140+000")]
    b = [_o(1, "C03", "Width 290 at 161+145"),                 # same finding, number changed -> still open
         _o(2, "C04", "VUP skew differs at 130+150"),          # moved 150 m -> still open
         _o(3, "C09", "New BOQ error", doc="Cost.xlsx")]       # new
    pairs, only_a, only_b = match_observations(a, b)
    assert len(pairs) == 2 and [o["check"] for o in only_a] == ["C01"] and [o["check"] for o in only_b] == ["C09"]


def test_compare_not_rechecked_when_document_missing():
    meta = {"meta": {"id": "x", "project": "P", "created": ""}, "extracted": {}}
    a = {**meta, "observations": [_o(1, "C09", "Formula errors", doc="Cost.xlsx"), _o(2, "C01", "Gap at 140+000")],
         "documents": [{"name": "Cost.xlsx", "type": "COST_ESTIMATE", "type_label": "Cost Estimate"},
                       {"name": "Schedule B.pdf", "type": "SCHEDULE_B", "type_label": "Schedule B"}]}
    b = {**meta, "observations": [], "documents": [{"name": "Schedule B.pdf", "type": "SCHEDULE_B", "type_label": "Schedule B"}]}
    c = compare(a, b)
    assert c["counts"]["fixed"] == 1 and c["counts"]["not_rechecked"] == 1
    assert c["not_rechecked"][0]["check"] == "C09"


# ------------------------------------------------------------------ reports
def _result():
    obs = [{"id": "OBS-001", "title": "<script>alert(1)</script> width differs", "severity": "Critical", "area": "iv. Completeness & consistency",
            "check": "C07-COUNT", "description": "d", "requirement": "r", "action": "a", "confidence": 0.9, "status": "Accepted",
            "officer_note": "checked", "history": [{"by": "Officer", "at": "2026-12-06T10:00:00"}],
            "evidence": [{"doc": "Schedule B.pdf", "page": 3, "value": "285"}]},
           {"id": "OBS-002", "title": "BOQ total", "severity": "Minor", "area": "iv. Quantities & cost estimate", "check": "C09-TOTAL",
            "description": "d", "requirement": "r", "action": "a", "confidence": 0.7, "status": "Pending officer review", "evidence": []},
           {"id": "OBS-003", "title": "Rejected one", "severity": "Major", "area": "iii. Technical schedule validation", "check": "C03-X",
            "description": "d", "requirement": "r", "action": "a", "confidence": 0.5, "status": "Rejected", "evidence": []}]
    return {"observations": obs, "documents": [{"name": "Schedule B.pdf", "type_label": "Schedule B", "pages": 10, "type": "SCHEDULE_B"}],
            "summary": {"pages_read": 10, "seconds": 1.0, "total": 3, "by_severity": {"Critical": 1, "Major": 1, "Minor": 1, "Advisory": 0}},
            "meta": {"project": "P"}, "run": {"id": "abc", "created_at": "2026-12-06T10:00:00"},
            "project": {"code": "P-1", "name": "Test project", "length_km": 12.5}, "tables": {}, "extracted": {}}


def test_all_report_kinds_build_and_escape():
    res = _result()
    val = technical_validation(res, RULES, {})
    xd = cross_document(res, RULES)
    user = {"full_name": "R. Sharma", "designation": "DGM"}
    for kind in REPORT_KINDS:
        html = build_review_report(res, kind, val, xd, user)
        assert "<script>alert(1)</script>" not in html, kind          # finding text is escaped
        assert "Officer review and sign-off" in html, kind
    full = build_review_report(res, "consolidated", val, xd, user)
    for sec in ("Project details", "Executive summary", "Documents examined", "Review methodology", "Findings by severity",
                "Technical validation", "Cross-document consistency", "Detailed observations", "Clauses and references relied upon",
                "Compliance actions required", "Limitations"):
        assert sec in full, sec
    assert "Confirmed by officer" in full and "awaiting officer review" in full
    assert "OBS-003" in full and "rejected by the officer are not listed" in full
    boq = build_review_report(res, "boq", val, xd, user)
    assert "OBS-002" in boq and "OBS-001" not in boq.split("Detailed observations")[1]


# ------------------------------------------------------------------ structure-table parsing (regressions found on the NHAI sample)
def _doc(rows):
    from engine.pdf_extract import Line, PdfDoc
    lines = [Line(page=1, y=0, text="2.9.2 Vehicle Underpasses (VUP)", cells=[])]
    lines += [Line(page=1, y=i + 1, text=t, cells=[]) for i, t in enumerate(rows)]
    return PdfDoc(path="x.pdf", name="x.pdf", page_count=1, lines=lines)


def test_structure_row_skew_is_not_read_as_clearance():
    from engine.parsers import parse_structures
    s = {round(x.chainage, 3): x for x in parse_structures(_doc([
        "3. 134+560 1 x 20 12° 4-Lane + PS New Construction",          # DPR layout: no clearance column
        "1. 130+250 22.50 Yes 1 x 20 5.5 - New Construction",          # Schedule B layout: clearance, dash skew
        "4. 137+585 1 x 20 4-Lane + PS New Construction"]))}           # skew not printed at all
    assert s[134.56].vertical_clearance is None and s[134.56].skew == 12 and s[134.56].skew_text == "12°"
    assert s[130.25].vertical_clearance == 5.5 and s[130.25].skew == 0 and s[130.25].skew_text == "-"
    assert s[137.585].skew is None and s[137.585].skew_text == ""


def test_crossdoc_shows_dash_skew_as_printed():
    a = _s("PUP", "125+322", "Schedule B.pdf", skew=45)
    b = _s("PUP", "125+322", "DPR.pdf", skew=0)
    b["skew_text"] = "-"
    row = structures_section({"structures": [a, b]}, RULES)["rows"][0]
    assert row["status"] == "Different"
    assert row["diffs"] == [{"field": "Skew (°)", "a": 45, "b": "– (dash, read as 0°)"}]
