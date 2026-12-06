"""v3 engineering intelligence: drawings, BOQ audit, change impact, GIS and accuracy & trust.

Unit tests use small synthetic fixtures built here (clearly not NHAI data); API tests run a real analysis on a
synthetic project; tests marked `sample` use the NHAI sample DPR and are skipped when it is not present."""
import io
import time

import pymupdf
import pytest
from openpyxl import Workbook

from conftest import H, SAMPLE_AVAILABLE, make_project, make_user, new_client, upload

from services import boq as boq_svc
from services import changes as chg
from services import drawings as dwg
from services import geo
from services import trust


# ----------------------------------------------------------------------------- synthetic fixtures
def boq_workbook(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Abs-Test"
    for r in [
        ["Sub Estimate No. 1 : Road Work"],
        ["Item No.", "Description", "Reference", "Qty", "Unit", "Rate", "Unit", "Amount"],
        [1, "Earthwork in embankment", "MoRTH 305", 100, "Cum", 50, "Cum", 5000],
        [2, "Granular sub base layer", "MoRTH 401", 10, "Cum", 200, "Cum", 2500],      # row 4: 10 x 200 = 2000, not 2500
        [3, "Paver blocks for footpath", "", 20, "Sqmt", 30, "Mtr", 600],              # row 5: unit mismatch
        [4, "Kerb stone supply and fixing", "", 5, "Rm", None, "Rm", None],             # row 6: no rate
        [4, "Road marking with paint", "", 0, "Sqm", 15, "Sqm", 0],                     # row 7: duplicate no. 4, no quantity
        ["", "Total", "", None, None, None, None, 9000],                                # row 8: items sum to 8100
    ]:
        ws.append(r)
    ws2 = wb.create_sheet("Abs-Err")
    for r in [["Sub Estimate No. 2 : Drain"],
              ["Item No.", "Description", "Reference", "Qty", "Unit", "Rate", "Unit", "Amount"],
              [1, "Lined drain construction", "", 10, "Rm", 100, "Rm", "#REF!"],
              ["", "Total", "", None, None, None, None, "#REF!"]]:
        ws2.append(r)
    ws3 = wb.create_sheet("Quantity calc")                                              # supporting sheet with an error cell
    ws3.append(["Length", "#DIV/0!"])
    rc = wb.create_sheet("RECAP (EPC)")
    for r in [["i", "Sub Estimate No. 1 : Road Work", 9000],
              ["", "Total civil cost : ", 9000],
              ["(A)", "Base amount", 9000],
              ["ii", "Contingencies @ 1% on (A)", 90],
              ["iii", "Supervision charges @ 2% on (A)", 200],                         # 2 % of 9000 = 180
              ["iv", "Total Centages (ii+iii)", 290]]:
        rc.append(r)
    wb.save(path)
    return path


def gad_page(lines, size=(1190, 842)):
    doc = pymupdf.open()
    pg = doc.new_page(width=size[0], height=size[1])
    for i, t in enumerate(lines):
        pg.insert_text((60, 80 + 22 * i), t, fontsize=11)
    return doc, pg


GAD_LINES = ["DRAWING NO. GAD/VUP/137/01", "TITLE: GENERAL ARRANGEMENT OF VUP", "SCALE 1:100", "REV: R0",
             "VUP AT CH 137+585", "SPAN ARRANGEMENT 1 x 20 m", "OVERALL WIDTH 22.5 m", "TOTAL LENGTH 20.0 m",
             "SYNTHETIC TEST DRAWING - NOT AN NHAI DOCUMENT"]
SCHED = {"structures": [{"kind": "VUP", "chainage": "137+585", "spans": "1x20", "width": 22.5, "doc": "Schedule B (test).pdf", "page": 3}],
         "tcs": []}


def by_check(cmp):
    return {c["check"]: c for c in cmp}


# ----------------------------------------------------------------------------- BOQ
def test_boq_arithmetic_totals_units_duplicates_errors(tmp_path):
    a = boq_svc.audit_workbook(boq_workbook(str(tmp_path / "Cost Estimate test.xlsx")), "Cost Estimate test.xlsx")
    kinds = {(f["kind"], f["sheet"], f.get("row")) for f in a["findings"]}
    assert ("arithmetic", "Abs-Test", 4) in kinds
    ar = next(f for f in a["findings"] if f["kind"] == "arithmetic")
    assert ar["original"] == 2500 and ar["recalculated"] == 2000 and ar["difference"] == 500 and ar["method"] == "10 × 200"
    assert ("unit_mismatch", "Abs-Test", 5) in kinds
    assert ("no_rate", "Abs-Test", 6) in kinds
    assert any(f["kind"] == "duplicate_no" and f["severity"] == "Manual Review Required" for f in a["findings"])
    assert any(f["kind"] == "no_quantity" for f in a["findings"])
    tot = next(f for f in a["findings"] if f["kind"] == "total")
    assert tot["original"] == 9000 and tot["recalculated"] == 8100
    assert any(f["kind"] == "total_error" and f["sheet"] == "Abs-Err" for f in a["findings"])
    assert any(f["kind"] == "amount_error" and f["sheet"] == "Abs-Err" for f in a["findings"])
    # Excel error cells: Potential Error in a BOQ sheet, Manual Review Required in a supporting sheet
    sev = {f["sheet"]: f["severity"] for f in a["findings"] if f["kind"] == "excel_error"}
    assert sev["Abs-Err"] == "Potential Error" and sev["Quantity calc"] == "Manual Review Required"
    # every finding is explainable and uniquely identified
    assert len({f["id"] for f in a["findings"]}) == len(a["findings"])
    assert all(f.get("method") and f.get("action") for f in a["findings"])


def test_boq_recap_percentages_sums_and_links(tmp_path):
    a = boq_svc.audit_workbook(boq_workbook(str(tmp_path / "ce.xlsx")), "ce.xlsx")
    rc = a["recap"]
    assert rc["sheet"] == "RECAP (EPC)"
    checks = {c["description"][:20]: c for c in rc["checks"]}
    assert checks["Total civil cost = s"]["ok"] is True
    assert checks["Contingencies @ 1% o"]["ok"] is True
    sup = checks["Supervision charges "]
    assert sup["ok"] is False and sup["recalculated"] == 180
    assert any(f["kind"] == "percentage" and f["original"] == 200 for f in a["findings"])
    assert any(c["method"].startswith("sum of rows") and c["ok"] for c in rc["checks"])
    assert rc["links"][0]["status"] == "Match" and rc["links"][0]["sheet"].startswith("Abs-Test")


def test_boq_never_judges_rates(tmp_path):
    a = boq_svc.audit_workbook(boq_workbook(str(tmp_path / "ce.xlsx")), "ce.xlsx")
    text = " ".join(f"{f['title']} {f['method']} {f['action']}" for f in a["findings"]).lower()
    assert "market" not in text and "too high" not in text and "expensive" not in text


# ----------------------------------------------------------------------------- drawings
def test_drawing_title_block_and_annotations():
    doc, pg = gad_page(GAD_LINES)
    sh = dwg.extract_sheet(pg, 1)
    f = {x["field"]: x for x in sh["fields"]}
    assert sh["status"] == "text"
    assert f["drawing_no"]["value"] == "GAD/VUP/137/01" and f["drawing_no"]["confidence"].startswith("High")
    assert f["scale"]["value"] == "1:100"
    assert f["revision"]["value"] == "R0"
    assert "VUP" in f["structure"]["value"] and "VUP" in f["structure"]["kinds"]
    assert f["chainage"]["value"] == [137.585]
    assert f["span_arrangement"]["value"] == "1x20"
    assert f["width"]["value"] == 22.5 and f["total_length"]["value"] == 20.0
    for x in sh["fields"]:                       # every value carries its source text, method and confidence
        assert x["raw"] and x["method"] and x["confidence"] and x["page"] == 1
    doc.close()


def test_drawing_vs_schedule_match_and_discrepancy():
    doc, pg = gad_page(GAD_LINES)
    ext = {"documents": [{"doc": "GAD VUP.pdf", "sheets": [dwg.extract_sheet(pg, 1)]}]}
    ok = by_check(dwg.compare_run(ext, SCHED))
    assert ok["Structure in Schedule B"]["status"] == "Match"
    assert ok["Span arrangement"]["status"] == "Match" and ok["Overall width"]["status"] == "Match"
    assert ok["Total length vs spans (same drawing)"]["status"] == "Match"
    other = {"structures": [dict(SCHED["structures"][0], spans="1x25", width=24.5)], "tcs": []}
    bad = by_check(dwg.compare_run(ext, other))
    assert bad["Span arrangement"]["status"] == "Potential Discrepancy"
    assert bad["Overall width"]["status"] == "Potential Discrepancy"
    assert bad["Span arrangement"]["compared_ref"] == {"doc": "Schedule B (test).pdf", "page": 3}
    far = {"structures": [dict(SCHED["structures"][0], chainage="139+000")], "tcs": []}
    assert by_check(dwg.compare_run(ext, far))["Structure in Schedule B"]["status"] == "Check"
    doc.close()


def test_scanned_drawing_needs_manual_entry():
    doc = pymupdf.open()
    pg = doc.new_page()
    pg.draw_rect(pymupdf.Rect(50, 50, 400, 300))                # geometry only, no text layer
    sh = dwg.extract_sheet(pg, 1)
    assert sh["status"] == "no_text" and not sh["fields"] and "OCR is not installed" in sh["notes"][0]
    cmp = dwg.compare_run({"documents": [{"doc": "scan.pdf", "sheets": [sh]}]}, SCHED)
    assert cmp[0]["check"] == "Readability" and cmp[0]["status"] == "Manual Review Required"
    doc.close()


def test_manual_values_validated_and_applied():
    for field, v in (("chainage", "abc"), ("width", "-3"), ("span_arrangement", "three spans"), ("title", "")):
        with pytest.raises(ValueError):
            dwg.validate_manual(field, v)
    assert dwg.validate_manual("span_arrangement", "1x20 + 2x25")
    doc, pg = gad_page(GAD_LINES)
    ext = {"documents": [{"doc": "GAD VUP.pdf", "sheets": [dwg.extract_sheet(pg, 1)]}]}
    dwg.apply_reviews(ext, [{"doc": "GAD VUP.pdf", "page": 1, "field": "width", "action": "corrected", "value": "24.5", "note": "", "by_name": "T", "at": "x"}])
    w = next(f for f in ext["documents"][0]["sheets"][0]["fields"] if f["field"] == "width")
    assert w["value"] == 24.5 and w["extracted_value"] == 22.5      # the machine value stays visible
    doc.close()


# ----------------------------------------------------------------------------- GIS
PAGES = {"Report.pdf": {"text": [
    "The coordinates of the star and end of the project is 21.533542° N, 73.833283° E and 21.638367° N, 73.367392° E respectively.",
    "Table 4-1 Survey locations\nSr. No. Survey Name Location Name Chainage Latitude Longitude\n"
    "TMC-1 21.60000 73.70000 Village A 130+000\nTMC-2 21.62000 73.50000 Village B 160+000\nTMC-3 21.61000 73.60000 Village C 165+000\n",
    "No coordinates here, only chainage 140+000 and 150+500."]}}


def test_gis_only_documented_coordinates():
    pts = geo.extract_points(PAGES)
    names = [p["name"] for p in pts]
    assert "Project start" in names and "Project end" in names
    assert len(pts) == 5                                         # 2 limits + 3 table rows; chainage-only page adds nothing
    tmc = next(p for p in pts if p["name"].startswith("TMC-1"))
    assert tmc["chainage"] == 130.0 and tmc["doc"] == "Report.pdf" and tmc["page"] == 2 and tmc["kind"] == "survey"
    assert all(p["method"] and p["snippet"] for p in pts)


def test_gis_consistency_checks():
    pts = geo.extract_points(PAGES)
    for p in pts:
        if p["name"] == "Project start":
            p["chainage"] = 116.67
        if p["name"] == "Project end":
            p["chainage"] = 172.9
    checks = geo.consistency(pts, (116.67, 172.9))
    order = [c for c in checks if c["check"] == "Order of locations along the road"]
    assert order and order[0]["status"] == "Check" and "TMC-3" in order[0]["point"]     # 165+000 lies nearer the start than 160+000
    assert all(c["status"] in ("Check", "Match", "Unable to Verify") for c in checks)    # never "Error"
    assert geo.consistency(pts, None)[-1]["status"] == "Unable to Verify"


def test_gis_rejects_out_of_country_values():
    assert geo.extract_points({"x.pdf": {"text": ["Latitude Longitude 51.50000 0.12000 London 100+000"]}}) == []


# ----------------------------------------------------------------------------- change impact
def _res(structs, params=None):
    return {"tables": {"structures": structs, "tcs": [], "parameters": params or [], "stretches": []}, "observations": [], "documents": []}


def test_change_diff_structures():
    a = _res([{"kind": "VUP", "chainage": "137+585", "spans": "1x20", "width": 22.5, "doc": "Schedule B.pdf", "page": 11},
              {"kind": "BOX_CULVERT", "chainage": "140+100", "spans": "1x3", "doc": "Schedule B.pdf", "page": 12}])
    b = _res([{"kind": "VUP", "chainage": "137+640", "spans": "1x25", "width": 22.5, "doc": "Schedule B R2.pdf", "page": 11}])
    ch = chg.diff(a, b, None, None)
    got = {(c["entity"], c["field"]): (c["old"], c["new"]) for c in ch}
    assert got[("Vup at 137+585", "Chainage")] == ("137+585", "137+640")
    assert got[("Vup at 137+585", "Span arrangement")] == ("1x20", "1x25")
    assert got[("Box Culvert at 140+100", "Structure")] == ("listed", "not listed")
    assert all(c["key"].count("|") == 2 for c in ch)
    assert chg.diff(a, a, None, None) == []


def test_document_versions_detected():
    a = [{"id": 1, "name": "Schedule B.pdf", "sha1": "x"}, {"id": 2, "name": "TCS.pdf", "sha1": "t"}]
    b = [{"id": 3, "name": "Schedule B R2.pdf", "sha1": "y", "supersedes_id": 1}, {"id": 2, "name": "TCS.pdf", "sha1": "t"}]
    d = chg.document_changes(a, b)
    assert [x["name"] for x in d["revised"]] == ["Schedule B R2.pdf"] and d["revised"][0]["previous"] == "Schedule B.pdf"
    assert [x["name"] for x in d["unchanged"]] == ["TCS.pdf"] and not d["added"] and not d["removed"]


# ----------------------------------------------------------------------------- trust
def test_wilson_interval_and_no_fabricated_numbers():
    assert trust.wilson(0, 0) is None
    lo, hi = trust.wilson(9, 10)
    assert 0.55 < lo < 0.6 and 0.98 < hi <= 1
    r = trust._ratio(0, 0)
    assert r["value"] is None and r["ci95"] is None


def test_trust_dimensions_are_separate():
    res = {"documents": [{"name": "a.pdf"}, {"name": "b.xlsx"}],
           "observations": [{"id": "OBS-001", "confidence": 0.9, "requirement": "Rule X", "status": "Rejected",
                             "evidence": [{"doc": "a.pdf", "page": 3, "snippet": "s"}, {"doc": "b.xlsx", "location": "A1", "value": "1"}]}]}
    trust.add_trust(res)
    dims = {d["dim"]: d for d in res["observations"][0]["trust"]}
    assert set(dims) >= {"Source document quality", "Extraction", "Document matching", "Validation basis", "Human verification", "Rule-engine score"}
    assert dims["Human verification"]["level"] == "rejected"
    assert dims["Rule-engine score"]["level"] == "heuristic" and "not a measured accuracy" in dims["Rule-engine score"]["basis"]


# ----------------------------------------------------------------------------- API (synthetic project, real analysis)
def _wait(client, rid, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = client.get(f"/api/runs/{rid}").json()
        if r["status"] != "running":
            return r
        time.sleep(0.5)
    raise AssertionError("analysis did not finish")


@pytest.fixture(scope="module")
def synth(admin, tmp_path_factory):
    eng, _ = make_user(admin, "eng_v3", "engineer")
    rev, rev_user = make_user(admin, "rev_v3", "reviewer")
    out_c, _ = make_user(admin, "out_v3", "engineer")                # not a member of the project
    rev_id = rev_user["id"]
    pid = make_project(eng, "V3-TEST", member_ids=[rev_id])["id"]
    xl = boq_workbook(str(tmp_path_factory.mktemp("v3") / "Cost Estimate test.xlsx"))
    doc, _pg = gad_page(GAD_LINES)
    gad = doc.tobytes()
    doc.close()
    up = upload(eng, pid, [("GAD VUP 137+585.pdf", gad, "application/pdf"),
                           ("Cost Estimate test.xlsx", open(xl, "rb").read(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")])
    assert up.status_code == 200, up.text
    ids = {d["name"]: d["id"] for d in up.json()["added"]}
    assert eng.patch(f"/api/documents/{ids['GAD VUP 137+585.pdf']}", json={"category": "Engineering Drawing"}, headers=H).status_code == 200
    run = eng.post(f"/api/projects/{pid}/analyses", headers=H)
    assert run.status_code == 200, run.text
    rid = run.json()["id"]
    res = _wait(eng, rid)
    assert res["status"] == "done", res
    return {"pid": pid, "rid": rid, "eng": eng, "rev": rev, "rev_id": rev_id, "out": out_c}


def test_api_drawings_and_review(synth):
    eng, rid = synth["eng"], synth["rid"]
    d = eng.get(f"/api/runs/{rid}/drawings").json()
    assert d["summary"]["sheets"] == 1 and d["can_review"] is True
    sheet = d["documents"][0]["sheets"][0]
    assert any(f["field"] == "span_arrangement" and f["value"] == "1x20" for f in sheet["fields"])
    body = {"doc": d["documents"][0]["doc"], "page": 1, "field": "width", "action": "corrected", "value": "24.5", "note": "checked on sheet"}
    assert eng.post(f"/api/runs/{rid}/drawings/review", json=body, headers=H).status_code == 200
    d2 = eng.get(f"/api/runs/{rid}/drawings").json()
    w = next(f for f in d2["documents"][0]["sheets"][0]["fields"] if f["field"] == "width")
    assert w["value"] == 24.5 and w["extracted_value"] == 22.5 and w["review"]["action"] == "corrected"      # persisted
    for bad in ({**body, "action": "delete"}, {**body, "value": "wide"}, {**body, "field": "colour"}, {**body, "page": 99},
                {**body, "action": "rejected", "note": ""}):
        assert eng.post(f"/api/runs/{rid}/drawings/review", json=bad, headers=H).status_code in (400, 404, 422), bad


def test_api_boq_review_and_audit_log(synth, admin):
    eng, rid = synth["eng"], synth["rid"]
    b = eng.get(f"/api/runs/{rid}/boq").json()
    wb = b["workbooks"][0]
    ar = next(f for f in wb["findings"] if f["kind"] == "arithmetic")
    key = f"{wb['workbook']}|{ar['key']}"
    assert eng.post(f"/api/runs/{rid}/items/review", json={"module": "boq", "key": key, "action": "confirmed", "note": "real"}, headers=H).status_code == 200
    assert eng.post(f"/api/runs/{rid}/items/review", json={"module": "boq", "key": key, "action": "uncertain", "note": ""}, headers=H).status_code == 400
    assert eng.post(f"/api/runs/{rid}/items/review", json={"module": "boq", "key": "nope|x", "action": "confirmed"}, headers=H).status_code in (400, 404)
    assert eng.post(f"/api/runs/{rid}/items/review", json={"module": "boq", "key": key, "action": "assigned", "assigned_to": 999999}, headers=H).status_code == 400
    again = next(f for f in eng.get(f"/api/runs/{rid}/boq").json()["workbooks"][0]["findings"] if f["key"] == ar["key"])
    assert again["review"]["action"] == "confirmed"
    acts = admin.get("/api/activity?limit=50").json()
    items = acts["items"] if isinstance(acts, dict) else acts
    assert any(a["action"] == "Finding reviewed" and a.get("entity") == "boq" for a in items), [a["action"] for a in items[:10]]


def test_api_permissions_and_csrf(synth):
    rid, out = synth["rid"], synth["out"]
    for path in ("drawings", "boq", "gis", "missed"):
        assert out.get(f"/api/runs/{rid}/{path}").status_code in (403, 404), path
    assert new_client().get(f"/api/runs/{rid}/boq").status_code == 401
    eng = synth["eng"]
    assert eng.post(f"/api/runs/{rid}/items/review", json={"module": "boq", "key": "x", "action": "confirmed"}).status_code == 403   # no X-DD
    rev = synth["rev"]                                                # project member with the reviewer role: may review, may not analyse
    b = rev.get(f"/api/runs/{rid}/boq").json()
    assert b["can_review"] is True
    f = b["workbooks"][0]["findings"][0]
    r = rev.post(f"/api/runs/{rid}/items/review", json={"module": "boq", "key": f"{b['workbooks'][0]['workbook']}|{f['key']}",
                                                         "action": "assigned", "assigned_to": synth["rev_id"]}, headers=H)
    assert r.status_code == 200
    assert rev.post(f"/api/projects/{synth['pid']}/analyses", headers=H).status_code == 403


def test_api_gis_without_coordinates(synth):
    g = synth["eng"].get(f"/api/runs/{synth['rid']}/gis").json()
    assert g["points"] == [] and g["bbox"] is None
    assert any("None are calculated from chainage" in n for n in g["notes"])


def test_api_trust_and_benchmark(synth):
    eng, rid, pid = synth["eng"], synth["rid"], synth["pid"]
    t = eng.get(f"/api/trust?project_id={pid}").json()
    assert t["metrics"]["recall"]["value"] is None                    # no complete benchmark yet
    assert t["metrics"]["precision_by_module"]["boq"]["n"] >= 1          # the confirmed BOQ finding counts
    assert t["metrics"]["extraction_accuracy"]["n"] >= 1                # the corrected drawing value counts
    assert eng.post(f"/api/runs/{rid}/missed", json={"module": "boq", "description": "x"}, headers=H).status_code == 422   # too short
    assert eng.post(f"/api/runs/{rid}/missed", json={"module": "boq", "description": "Missed a wrong total on Abs-Test"}, headers=H).status_code == 200
    m = eng.get(f"/api/runs/{rid}/missed").json()
    assert len(m["items"]) == 1
    r = eng.post(f"/api/runs/{rid}/benchmark", json={"complete": True}, headers=H)
    obs = eng.get(f"/api/runs/{rid}").json()["result"]["observations"]
    if obs:
        assert r.status_code == 409                                   # findings still pending
    else:
        assert r.status_code == 200


def test_api_changes_rules(synth, admin):
    eng, rid = synth["eng"], synth["rid"]
    assert eng.get(f"/api/changes?a={rid}&b={rid}").status_code == 400
    other = make_project(eng, "V3-OTHER")
    assert other["id"] != synth["pid"]
    assert eng.get(f"/api/changes?a={rid}&b=000000000000").status_code in (400, 404)


def test_api_intelligence_report(synth):
    r = synth["eng"].get(f"/api/runs/{synth['rid']}/report.html?kind=intelligence")
    assert r.status_code == 200
    assert "Engineering intelligence" in r.text and "Abs-Test" in r.text and "Not available" not in r.text


# ----------------------------------------------------------------------------- NHAI sample (skipped when absent)
@pytest.fixture(scope="module")
def sample_run(admin):
    if not SAMPLE_AVAILABLE:
        pytest.skip("NHAI sample_data folder not found")
    d = admin.post("/api/demo", headers=H).json()
    r = _wait(admin, d["id"], timeout=300)
    assert r["status"] == "done"
    return d["id"]


def test_sample_intelligence(admin, sample_run):
    d = admin.get(f"/api/runs/{sample_run}/drawings").json()
    assert d["summary"]["sheets"] == 20 and d["summary"]["no_text_sheets"] == 1
    assert d["summary"]["comparisons"].get("Match", 0) >= 19
    b = admin.get(f"/api/runs/{sample_run}/boq").json()["workbooks"][0]
    assert b["totals"]["items"] >= 200 and not [f for f in b["findings"] if f["kind"] == "arithmetic"]
    g = admin.get(f"/api/runs/{sample_run}/gis").json()
    assert {"Project start", "Project end"} <= {p["name"] for p in g["points"]}
    assert all(p["doc"] and p["page"] for p in g["points"])
