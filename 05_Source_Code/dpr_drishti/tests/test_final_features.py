"""Tests for the final-round features: OCR separation (Part A) and DPR ↔ BOQ reconciliation (Parts C/E).

All documents here are SYNTHETIC TEST FIXTURES generated in the test. They are not NHAI data and the
numbers in them have no engineering meaning.
"""
import io
import json
import os
import tempfile
import time

import fitz
from conftest import H, make_project, make_user

from engine import ocr
from engine.analyzer import analyze
from engine.pdf_extract import Line, PdfDoc
from services import recon


def _pdf(pages: list[str]) -> bytes:
    doc = fitz.open()
    for t in pages:
        pg = doc.new_page()
        if t:
            pg.insert_text((50, 60), t, fontsize=9)
    data = doc.tobytes()
    doc.close()
    return data


def _wait(c, rid):
    for _ in range(150):
        st = c.get(f"/api/runs/{rid}").json().get("status")
        if st != "running":
            return st
        time.sleep(0.2)
    return "timeout"


# ----------------------------------------------------------------------------- OCR (Part A)
TEXT_PAGE = "SYNTHETIC FIXTURE. Schedule B Technical Schedule. Design speed 100 kmph. " * 3


def test_low_text_pages_detected():
    assert ocr.low_text_pages([TEXT_PAGE, "", "  12 ", TEXT_PAGE]) == [2, 3]


def test_without_engine_scanned_pages_go_to_manual_entry():
    ocr.set_engine(None)
    d = tempfile.mkdtemp()
    p = os.path.join(d, "scan.pdf")
    open(p, "wb").write(_pdf(["", ""]))
    out = ocr.ocr_pages(p, [1, 2])
    assert out["status"] == "engine_unavailable" and out["not_processed"] == [1, 2] and out["pages"] == []
    assert "manually" in out["message"]


def test_ocr_output_is_separate_low_confidence_flagged_and_unverified():
    calls = []

    def fake(png):
        calls.append(len(png))
        return [("Design", 0.95), ("speed", 0.91), ("60", 0.42), ("kmph", 0.88)]
    ocr.set_engine(fake, "fake test engine")
    try:
        d = tempfile.mkdtemp()
        p = os.path.join(d, "Schedule B.pdf")
        open(p, "wb").write(_pdf([TEXT_PAGE, TEXT_PAGE, ""]))       # page 3 has no text layer
        res = analyze([p])
        row = res["documents"][0]
        assert row["low_text_pages"] == [3]
        o = row["ocr"]
        assert o["status"] == "done" and o["engine"] == "fake test engine" and o["source"] == "ocr"
        assert o["verification"] == "needs human verification"
        pg = o["pages"][0]
        assert pg["page"] == 3 and pg["text"] == "Design speed 60 kmph" and pg["verified"] is False
        assert pg["confidence"] == round((0.95 + 0.91 + 0.42 + 0.88) / 4, 3) and pg["low_confidence_words"] == 1
        assert len(calls) == 1                                       # only the image-only page was rendered
        # OCR text never feeds the automated checks: "60" appears nowhere outside the OCR block
        rest = json.dumps({k: v for k, v in res.items() if k != "documents"})
        assert "60 km/h" not in rest and "Design speed 60" not in rest
    finally:
        ocr.set_engine(None)


def test_ocr_readability_flags_unreliable_pages():
    assert ocr.assess_page([])["readability"] == "not readable"
    good = ocr.assess_page([("TYPICAL CROSS SECTION", 0.99), ("SCALE N.T.S.", 0.95)])
    assert good["readability"] == "readable – verify before use" and good["flags"] == []
    # a CJK character produced for a drawing symbol is a misread, even at high engine confidence
    sus = ocr.assess_page([("3700", 0.96), ("丰", 0.97), ("SEALANT", 0.98), ("BACK-UP ROD", 0.95)])
    assert sus["readability"].startswith("low confidence") and any("do not belong" in f for f in sus["flags"])
    low = ocr.assess_page([("Des1gn", 0.62), ("spccd", 0.70)])
    assert low["readability"].startswith("low confidence")
    assert ocr.assess_page([("x", 0.30), ("y", 0.40)])["readability"] == "not readable"
    assert not ocr._suspect("32 Ø-DOWEL BAR @ 300 mm C/C ±5 °C")


def test_ocr_page_has_lines_flags_and_original_page_numbers():
    ocr.set_engine(lambda png: [("SCHEDULE B", 0.97), ("丰", 0.93), ("6O", 0.41)], "fake test engine")
    try:
        d = tempfile.mkdtemp()
        p = os.path.join(d, "scan.pdf")
        open(p, "wb").write(_pdf([TEXT_PAGE, "", TEXT_PAGE, ""]))
        out = ocr.ocr_pages(p, [2, 4])
        assert [pg["page"] for pg in out["pages"]] == [2, 4]            # original page numbers kept
        pg = out["pages"][0]
        assert [ln["flag"] for ln in pg["lines"]] == ["", "suspect characters", "low confidence"]
        assert pg["low_confidence_words"] == 2 and pg["readability"].startswith("low confidence")
        assert out["known_limits"] and out["verification"] == "needs human verification"
    finally:
        ocr.set_engine(None)


def test_real_ocr_engine_on_synthetic_image_page():
    """Runs only where an OCR engine is installed. SYNTHETIC page: text drawn as an image, no text layer."""
    import pytest
    ocr.reset_engine()
    try:
        if not ocr.engine_name():
            pytest.skip("no OCR engine installed on this machine")
        src = fitz.open()
        pg = src.new_page(width=600, height=200)
        pg.insert_text((40, 90), "SYNTHETIC TEST PAGE", fontsize=28)
        pg.insert_text((40, 140), "DESIGN SPEED 100 KMPH", fontsize=28)
        png = pg.get_pixmap(dpi=150).tobytes("png")
        img = fitz.open()
        ipg = img.new_page(width=600, height=200)
        ipg.insert_image(ipg.rect, stream=png)                       # image only – no text layer
        d = tempfile.mkdtemp()
        p = os.path.join(d, "synthetic_scan.pdf")
        img.save(p)
        assert ocr.low_text_pages([ipg.get_text()]) == [1]
        out = ocr.ocr_pages(p, [1])
        page = out["pages"][0]
        text = page["text"].upper().replace(" ", "")
        assert out["status"] == "done" and page["page"] == 1 and page["verified"] is False
        assert "SYNTHETICTESTPAGE" in text and "100KMPH" in text
        assert page["confidence"] is not None and page["confidence"] > 0.8
    finally:
        ocr.set_engine(None)


def test_ocr_review_needs_reason_for_reject(admin):
    ocr.set_engine(lambda png: [("SYNTHETIC", 0.9)], "fake test engine")
    try:
        eng, _ = make_user(admin, "fin.ocr.eng", "engineer")
        p = make_project(eng, "FIN-OCR")
        r = eng.post(f"/api/projects/{p['id']}/documents", files=[("files", ("Schedule B.pdf", _pdf([TEXT_PAGE, ""])))], headers=H)
        assert r.status_code == 200, r.text
        rid = eng.post(f"/api/projects/{p['id']}/analyses", headers=H).json()["id"]
        assert _wait(eng, rid) == "done"
    finally:
        ocr.set_engine(None)
    o = eng.get(f"/api/runs/{rid}/ocr").json()
    assert o["documents"][0]["pages"][0]["text"] == "SYNTHETIC" and o["documents"][0]["pages"][0]["review"] is None
    key = "Schedule B.pdf|2"
    r = eng.post(f"/api/runs/{rid}/items/review", json={"module": "ocr", "key": key, "action": "rejected"}, headers=H)
    assert r.status_code == 400
    r = eng.post(f"/api/runs/{rid}/items/review", json={"module": "ocr", "key": "Schedule B.pdf|9", "action": "confirmed"}, headers=H)
    assert r.status_code == 404
    r = eng.post(f"/api/runs/{rid}/items/review", json={"module": "ocr", "key": key, "action": "confirmed", "note": "matches page"}, headers=H)
    assert r.status_code == 200
    assert eng.get(f"/api/runs/{rid}/ocr").json()["documents"][0]["pages"][0]["review"]["action"] == "confirmed"


# ----------------------------------------------------------------------------- reconciliation (Parts C / E)
def _doc(pages_text, lines=()):
    return PdfDoc(path="x.pdf", name="Synthetic DPR.pdf", page_count=len(pages_text), pages_text=pages_text, lines=list(lines))


def test_dpr_cost_summary_parsed_across_lines():
    d = _doc(["Table 10-1 Summary of the Project Cost\n1\nSub Estimate No. 1 : Road Work - Main\nCarriageway\nRs. 2,35,65,25,539\n"
              "2\nSub Estimate No. 9A : Major Bridges\nRs. 54,22,01,717\n"])
    se = recon.dpr_subestimates(d)
    assert [(s["no"], s["amount"], s["page"]) for s in se] == [("1", 2356525539.0, 1), ("9A", 542201717.0, 1)]
    assert "Carriageway" in se[0]["title"]


def test_subestimate_match_difference_and_one_side_only():
    dpr = [{"no": "1", "title": "Road", "amount": 1000.0, "doc": "D", "page": 5},
           {"no": "2", "title": "Drain", "amount": 500.0, "doc": "D", "page": 5},
           {"no": "3", "title": "Lighting", "amount": 70.0, "doc": "D", "page": 5}]
    recap = [{"no": "1", "amount": 1000.4, "row": 4, "sheet": "RECAP", "description": "SE 1"},
             {"no": "2", "amount": 650.0, "row": 5, "sheet": "RECAP", "description": "SE 2"},
             {"no": "4", "amount": 10.0, "row": 6, "sheet": "RECAP", "description": "SE 4"}]
    rows = {r["item"]: r for r in recon.match_subestimates(dpr, recap, [])}
    assert rows["Sub-estimate 1"]["status"] == "Match"
    assert rows["Sub-estimate 2"]["status"] == "Amount differs" and rows["Sub-estimate 2"]["difference"] == 150.0 and rows["Sub-estimate 2"]["pct"] == 30.0
    assert rows["Sub-estimate 3"]["status"].startswith("DPR only")
    assert rows["Sub-estimate 4"]["status"].startswith("Workbook only")
    assert all(r["review_needed"] for k, r in rows.items() if k != "Sub-estimate 1")


BOQ = [
    {"sheet": "Abs-Road", "row": 10, "no": "1", "reference": "Item No. 3.16", "unit": "Cum", "qty": 1000.0,
     "description": "Embankment construction with material obtained from borrow pits, compacted to table 300-2"},
    {"sheet": "Abs-Road", "row": 11, "no": "2", "reference": "Item No. 5.1", "unit": "Sqm", "qty": 2000.0,
     "description": "Prime coat over granular base with bitumen emulsion"},
    {"sheet": "Abs-Road", "row": 12, "no": "3", "reference": "", "unit": "Cum", "qty": 300.0,
     "description": "Granular sub-base close graded material grading I"},
    {"sheet": "Abs-Road", "row": 13, "no": "4", "reference": "", "unit": "Cum", "qty": 310.0,
     "description": "Granular sub-base close graded material grading II"},
]


def test_item_matching_rules():
    dpr = [
        {"code": "3.16", "description": "Embankment from borrow pits", "unit": "cum", "unit_text": "Cum", "qty": 1000.0, "doc": "D", "page": 9},
        {"code": None, "description": "Prime coat over granular base with bitumen emulsion", "unit": "sqm", "unit_text": "Sqm", "qty": 1800.0, "doc": "D", "page": 9},
        {"code": None, "description": "Granular sub-base close graded material", "unit": "cum", "unit_text": "Cum", "qty": 300.0, "doc": "D", "page": 9},
        {"code": None, "description": "Prime coat over granular base with bitumen emulsion", "unit": "cum", "unit_text": "Cum", "qty": 2000.0, "doc": "D", "page": 9},
        {"code": None, "description": "Thermoplastic road marking paint", "unit": "sqm", "unit_text": "Sqm", "qty": 50.0, "doc": "D", "page": 9},
    ]
    for d in dpr:
        d["unit"] = recon._unit(d["unit_text"])
    r = recon.match_items(dpr, BOQ)
    assert r[0]["status"] == "Match" and r[0]["matched_by"] == "reference code 3.16" and r[0]["boq_source"] == "Abs-Road row 10"
    assert r[1]["status"] == "Quantity differs" and r[1]["difference"] == 200.0 and r[1]["pct"] == 11.11 and r[1]["confidence"] >= recon.AUTO_MATCH
    assert r[2]["status"] == "Needs human review" and "almost the same" in r[2]["reason"] and len(r[2]["candidates"]) >= 2   # tie GSB I / II
    assert r[3]["status"] == "Needs human review" and "unit differs" in r[3]["reason"]
    assert r[4]["status"].startswith("DPR only") and r[4]["boq_qty"] is None
    assert all({"item", "description", "unit", "dpr_qty", "boq_qty", "difference", "pct", "dpr_source", "confidence", "status"} <= set(x) for x in r)


def test_dpr_item_rows_only_on_quantity_pages():
    lines = [Line(page=1, y=10, text="3.16 Embankment from borrow pits Cum 1,000.00", cells=[]),
             Line(page=2, y=10, text="5.1 Prime coat over granular base Sqm 1800", cells=[])]
    d = _doc(["Quantities of major items\n...", "Traffic survey chapter"], lines)
    it = recon.dpr_items(d)
    assert [(x["code"], x["unit"], x["qty"], x["page"]) for x in it] == [("3.16", "cum", 1000.0, 1)]


def test_reconciliation_api_end_to_end(admin):
    """Synthetic DPR (cost summary + quantity table) and synthetic BOQ workbook, uploaded and analysed."""
    from openpyxl import Workbook
    eng, _ = make_user(admin, "fin.rc.eng", "engineer")
    p = make_project(eng, "FIN-RECON")
    dpr = _pdf(["SYNTHETIC FIXTURE – Detailed Project Report\nTable 10-1 Summary of the Project Cost\nSub Estimate No. 1 : Road Work\nRs. 3,500.00\n"
                "Sub Estimate No. 2 : Drain\nRs. 9,990.00\n",
                "Quantities of major items\n3.16 Embankment from borrow pits Cum 1000.00\n5.1 Prime coat over granular base with bitumen emulsion Sqm 1800.00\n"])
    wb = Workbook()
    ws = wb.active
    ws.title = "Abs-Road"
    ws.append(["Sub Estimate No. 1 : Road Work"])
    ws.append(["Sr. No", "Description", "Reference", "Qty", "Unit", "Rate", "Unit", "Amount"])
    ws.append(["1", BOQ[0]["description"], "Item No. 3.16", 1000, "Cum", 2, "Cum", 2000])
    ws.append(["2", BOQ[1]["description"], "Item No. 5.1", 2000, "Sqm", 0.75, "Sqm", 1500])
    ws.append([None, "Total", None, None, None, None, None, 3500])
    rc = wb.create_sheet("RECAP (EPC)")
    rc.append(["Sr", "Description", "Amount"])
    rc.append(["1", "Sub Estimate No. 1 : Road Work", 3500])
    rc.append(["2", "Sub Estimate No. 2 : Drain", 10000])
    buf = io.BytesIO()
    wb.save(buf)
    r = eng.post(f"/api/projects/{p['id']}/documents", files=[("files", ("Synthetic DPR Main Report.pdf", dpr)),
                                                              ("files", ("Synthetic Cost Estimate.xlsx", buf.getvalue()))], headers=H)
    assert r.status_code == 200, r.text
    rid = eng.post(f"/api/projects/{p['id']}/analyses", headers=H).json()["id"]
    assert _wait(eng, rid) == "done"
    out = eng.get(f"/api/runs/{rid}/reconciliation").json()
    rows = {r["item"]: r for r in out["rows"]}
    assert rows["Sub-estimate 1"]["status"] == "Match"
    assert rows["Sub-estimate 2"]["status"] == "Amount differs" and rows["Sub-estimate 2"]["difference"] == 10.0
    assert rows["3.16"]["status"] == "Match" and rows["3.16"]["dpr_source"].endswith("p.2")
    assert rows["5.1"]["status"] == "Quantity differs" and rows["5.1"]["difference"] == 200.0
    assert out["available"]["dpr_quantity_table"] and not out["not_available"]
    k = rows["5.1"]["key"]
    assert eng.post(f"/api/runs/{rid}/items/review", json={"module": "recon", "key": k, "action": "uncertain"}, headers=H).status_code == 400
    assert eng.post(f"/api/runs/{rid}/items/review", json={"module": "recon", "key": k, "action": "confirmed", "note": "real difference"}, headers=H).status_code == 200
    again = {r["key"]: r for r in eng.get(f"/api/runs/{rid}/reconciliation").json()["rows"]}
    assert again[k]["review"]["action"] == "confirmed"
    # outsiders cannot read it
    other, _ = make_user(admin, "fin.rc.out", "engineer")
    assert other.get(f"/api/runs/{rid}/reconciliation").status_code in (403, 404)
    # the consolidated report carries the reconciliation, including the officer's decision
    rep = eng.get(f"/api/runs/{rid}/report.html?kind=consolidated").text
    assert "DPR report ↔ BOQ workbook reconciliation" in rep and "Quantity differs" in rep and "confirmed" in rep


# ----------------------------------------------------------------------------- trust engine (Part H)
from services import trust  # noqa: E402


def test_f1_and_true_negative_not_fabricated():
    assert trust._f1({"tp": 8, "fp": 2, "fn": 2})["value"] == 0.8
    assert trust._f1({"tp": 0, "fp": 3, "fn": 1})["value"] is None


def test_small_samples_are_never_claims():
    m = {"precision": trust._ratio(3, 4), "recall": trust._ratio(30, 31), "precision_by_module": {}, "rule_accuracy": [], "confidence_distribution": []}
    trust._sample_flags(m)
    assert m["precision"]["sufficient_sample"] is False and "not an accuracy claim" in m["precision"]["warning"]
    assert m["recall"]["sufficient_sample"] is True and "warning" not in m["recall"]


def test_synthetic_detection_and_label_override():
    assert trust.is_synthetic({"project_code": "X"}, {"documents": [{"name": "SYNTHETIC Schedule B.pdf"}]})
    assert not trust.is_synthetic({"project_code": "NH-753B"}, {"documents": [{"name": "Schedule B.pdf"}]})
    assert not trust.is_synthetic({"project_code": "Synthetic"}, {}, label="real")
    assert trust.is_synthetic({"project_code": "NH"}, {}, label="synthetic")


def test_trust_keeps_synthetic_out_of_headline(admin):
    eng, _ = make_user(admin, "fin.tr.eng", "engineer")
    p = make_project(eng, "FIN-TRUST", name="Synthetic fixture project")
    r = eng.post(f"/api/projects/{p['id']}/documents", files=[("files", ("Schedule B.pdf", _pdf([TEXT_PAGE])))], headers=H)
    assert r.status_code == 200
    rid = eng.post(f"/api/projects/{p['id']}/analyses", headers=H).json()["id"]
    assert _wait(eng, rid) == "done"
    obs = eng.get(f"/api/runs/{rid}").json()["result"]["observations"]
    assert obs, "fixture should raise at least one finding"
    assert eng.patch(f"/api/runs/{rid}/observations/{obs[0]['id']}", json={"status": "Accepted"}, headers=H).status_code == 200
    t = eng.get(f"/api/trust?project_id={p['id']}").json()
    assert t["metrics"]["precision"]["n"] == 0 and t["dataset"]["synthetic_analyses_excluded"] == 1
    assert t["synthetic"]["metrics"]["precision"]["n"] == 1 and t["synthetic"]["metrics"]["precision"]["sufficient_sample"] is False
    assert t["metrics"]["confusion"]["tn"] is None and "Not measurable" in t["metrics"]["confusion"]["tn_reason"]
    assert "No accuracy claim" in t["claim_status"]
    assert eng.post(f"/api/runs/{rid}/dataset", json={"kind": "maybe"}, headers=H).status_code == 400
    assert eng.post(f"/api/runs/{rid}/dataset", json={"kind": "real", "note": "test"}, headers=H).status_code == 200
    t = eng.get(f"/api/trust?project_id={p['id']}").json()
    assert t["metrics"]["precision"]["n"] == 1 and "warning" in t["metrics"]["precision"]
    assert any(r["check"] == obs[0]["check"] and r["n"] == 1 for r in t["metrics"]["rule_accuracy"])
    assert sum(b["findings"] for b in t["metrics"]["confidence_distribution"]) >= 1


# ----------------------------------------------------------------------------- rule catalogue and validation edge cases (Part D)
import copy  # noqa: E402

from core.config import RULEBOOK  # noqa: E402
from core.storage import load_json  # noqa: E402
from engine.catalogue import catalogue  # noqa: E402
from services.validation import MANUAL, NC, PASS, UNABLE, technical_validation  # noqa: E402

RB = load_json(RULEBOOK, {})


def _val(structures=(), stretches=(), params=()):
    v = technical_validation({"tables": {"structures": list(structures), "stretches": list(stretches), "parameters": list(params)},
                              "observations": []}, RB, {})
    return {g["key"]: g for g in v["groups"]}


def test_minimum_boundaries_pass_at_limit_fail_below():
    s = lambda ch, cl, sp: {"kind": "VUP", "chainage": ch, "doc": "Schedule B.pdf", "page": 1, "spans": sp, "clearance": cl}
    g = _val(structures=[s("1+000", 5.5, "1x20"), s("2+000", 5.49, "1x19.99")])["underpass_clearance"]["rows"]
    st = [(r["element"], r["parameter"], r["status"]) for r in g]
    assert ("VUP at 1+000", "Vertical clearance", PASS) in st and ("VUP at 1+000", "Horizontal clearance", PASS) in st
    assert ("VUP at 2+000", "Vertical clearance", NC) in st and ("VUP at 2+000", "Horizontal clearance", NC) in st


def test_range_boundaries_and_units():
    w = lambda x: {"kind": "SERVICE_ROAD", "from": "1+000", "to": "2+000", "width": x, "page": 1}
    rows = _val(stretches=[w(5.5), w(10.0), w(10.01), w(5.49), w("7.0 m"), w("5500 mm"), w(None)])["service_road_width_m"]["rows"]
    assert [r["status"] for r in rows] == [PASS, PASS, NC, NC, PASS, PASS, UNABLE]
    assert rows[5]["value"] == "5.5 m"                     # millimetres converted, not read as 5500 m


def test_design_speed_thresholds():
    p = lambda v: {"name": "design speed", "value": v, "unit": "km/h", "doc": "DPR.pdf", "page": 1}
    rows = _val(params=[p(100), p(80), p(79.9)])["design_speed_kmph"]["rows"]
    assert [r["status"] for r in rows] == [PASS, MANUAL, NC]
    assert _val()["design_speed_kmph"]["rows"][0]["status"] == UNABLE          # missing data is never a pass


def test_unverifiable_standard_is_marked_not_verified():
    rows = {r["id"]: r for r in catalogue(RB, {})}
    assert rows["C06-CLEARANCE-V"]["verification"] == "Cited, not verified" and "not verified" in rows["C06-CLEARANCE-V"]["clause"]
    assert rows["C09-* (FORMULA-ERR, RECAP-SEQ, RECAP-SUM, RECAP-MODES, ARITH, ABS-TOTAL, UNTOTALLED, DUP)"]["verification"] == "No external standard"
    basis = {"underpass_clearance": {"verified": True, "text": "IRC:SP:84 (2019), Cl. X – test", "clause": "Cl. X", "limits_source": "reference"}}
    v = {r["id"]: r for r in catalogue(RB, basis)}["C06-CLEARANCE-V"]
    assert v["verification"] == "Verified clause" and v["clause"] == "Cl. X"
    for r in catalogue(RB, {}):
        assert all(r.get(f) for f in ("id", "parameter", "standard", "clause", "inputs", "method", "condition", "result", "evidence", "verification", "action"))


def test_catalogue_endpoint(admin):
    r = admin.get("/api/rules/catalogue").json()
    assert len(r["rules"]) >= 20 and sum(r["summary"].values()) == len(r["rules"])


# ----------------------------------------------------------------------------- change impact: removed, renamed, cross-project (Part F)
from services import changes as chg  # noqa: E402


def test_document_removed_renamed_added():
    a = [{"id": 1, "name": "Schedule B.pdf", "sha1": "s1"}, {"id": 2, "name": "TCS.pdf", "sha1": "t1"}, {"id": 3, "name": "Schedule C.pdf", "sha1": "c1"}]
    b = [{"id": 4, "name": "Schedule B (final).pdf", "sha1": "s1"},          # renamed, same bytes
         {"id": 2, "name": "TCS.pdf", "sha1": "t1"},                          # unchanged
         {"id": 5, "name": "Schedule D.pdf", "sha1": "d1"}]                   # new
    d = chg.document_changes(a, b)
    assert [(x["name"], x["previous"]) for x in d["renamed"]] == [("Schedule B (final).pdf", "Schedule B.pdf")]
    assert [x["name"] for x in d["unchanged"]] == ["TCS.pdf"]
    assert [x["name"] for x in d["added"]] == ["Schedule D.pdf"]
    assert [x["name"] for x in d["removed"]] == ["Schedule C.pdf"]                # removed is reported, never treated as fixed
    assert not d["revised"]


def test_change_impact_refuses_cross_project(admin):
    eng, _ = make_user(admin, "fin.ch.eng", "engineer")
    rids = []
    for code in ("FIN-CH-A", "FIN-CH-B"):
        p = make_project(eng, code)
        assert eng.post(f"/api/projects/{p['id']}/documents", files=[("files", ("Schedule B.pdf", _pdf([TEXT_PAGE])))], headers=H).status_code == 200
        rid = eng.post(f"/api/projects/{p['id']}/analyses", headers=H).json()["id"]
        assert _wait(eng, rid) == "done"
        rids.append(rid)
    r = eng.get(f"/api/changes?a={rids[0]}&b={rids[1]}")
    assert r.status_code == 400 and "same project" in r.text
