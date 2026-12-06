"""End-to-end workflow on the NHAI sample DPR (skipped when the sample folder is not present):
project → documents → analysis → findings → validation → cross-document → review → reports →
references → dashboard / register → version comparison."""
import io
import time

import pytest
from openpyxl import load_workbook

from conftest import SAMPLE_AVAILABLE, H, make_user

pytestmark = pytest.mark.skipif(not SAMPLE_AVAILABLE, reason="NHAI sample_data folder not found")


def _wait(client, rid, timeout=240):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = client.get(f"/api/runs/{rid}").json()
        if r["status"] != "running":
            return r
        time.sleep(1)
    raise AssertionError("analysis did not finish")


@pytest.fixture(scope="module")
def sample(admin):
    d = admin.post("/api/demo", headers=H).json()
    r = _wait(admin, d["id"])
    assert r["status"] == "done", r
    return {"pid": d["project_id"], "rid": d["id"], "res": r["result"]}


def test_extraction_with_evidence(sample):
    res = sample["res"]
    assert res["summary"]["pages_read"] > 400 and len(res["documents"]) >= 10
    # the analysis records which reference version governed each rule; unverified clauses never set limits
    basis = {b["rule_key"]: b for b in res["reference_basis"]}
    assert basis["underpass_clearance"]["text"]
    assert all(b["limits_source"] == "rulebook" for b in basis.values() if not b["verified"])
    t = res["tables"]
    for k in ("tcs", "structures", "tcs_schedule_b", "stretches", "counts", "parameters", "workbooks", "drawings"):
        assert t[k], k
    # every extracted value keeps its source document and page
    for k in ("tcs", "structures", "counts", "parameters"):
        assert all(row.get("doc") and row.get("page") for row in t[k]), k
    for o in res["observations"]:
        assert o["severity"] in ("Critical", "Major", "Minor", "Advisory")
        assert o["status"] == "Pending officer review"
        assert o["evidence"] and o["requirement"] and o["action"]


def test_documents_marked_processed(admin, sample):
    docs = admin.get(f"/api/projects/{sample['pid']}/documents").json()
    assert docs and all(d["processing"] == "Processed" for d in docs if d["analysable"])


def test_validation_and_crossdoc(admin, sample):
    v = admin.get(f"/api/runs/{sample['rid']}/validation").json()
    assert set(v["summary"]) == {"Pass", "Potential Non-Compliance", "Unable to Verify", "Manual Engineering Review Required"}
    assert v["summary"]["Pass"] > 0 and v["summary"]["Potential Non-Compliance"] >= 1
    assert all(g["reference"]["text"] for g in v["groups"])
    x = admin.get(f"/api/runs/{sample['rid']}/crossdoc").json()
    secs = {s["key"]: s for s in x["sections"]}
    assert secs["structures"]["available"] and secs["structures"]["summary"].get("Different", 0) >= 1
    assert secs["tcs"]["available"] and secs["drawings"]["available"] and secs["counts"]["available"]


def test_review_flow_and_register(admin, sample):
    rid = sample["rid"]
    assert admin.patch(f"/api/runs/{rid}/observations/OBS-001", json={"status": "Accepted", "note": "verified on GAD"}, headers=H).status_code == 200
    assert admin.patch(f"/api/runs/{rid}/observations/OBS-002", json={"status": "Bogus"}, headers=H).status_code == 400
    assert admin.patch(f"/api/runs/{rid}/observations/OBS-999", json={"status": "Accepted"}, headers=H).status_code == 404
    reg = admin.get(f"/api/observations?project_id={sample['pid']}&origin=confirmed").json()["items"]
    assert [o["id"] for o in reg] == ["OBS-001"] and reg[0]["officer_note"] == "verified on GAD"
    ai = admin.get(f"/api/observations?project_id={sample['pid']}&origin=ai").json()["items"]
    assert "OBS-001" not in [o["id"] for o in ai]
    sev = admin.get(f"/api/observations?project_id={sample['pid']}&severity=Critical").json()["items"]
    assert sev and all(o["severity"] == "Critical" for o in sev)


def test_reviewer_on_sample_can_review_not_run(admin, sample):
    rev, _ = make_user(admin, "rev_sample", "reviewer")
    assert rev.get(f"/api/runs/{sample['rid']}").status_code == 200        # sample project is visible to all
    assert rev.patch(f"/api/runs/{sample['rid']}/observations/OBS-003", json={"status": "Rejected", "note": "n/a"}, headers=H).status_code == 200
    assert rev.post(f"/api/projects/{sample['pid']}/analyses", headers=H).status_code == 403


def test_reports_and_exports(admin, sample):
    rid = sample["rid"]
    for kind in ("summary", "consistency", "technical", "boq", "discrepancy", "consolidated"):
        r = admin.get(f"/api/runs/{rid}/report.html?kind={kind}")
        assert r.status_code == 200 and "Officer review and sign-off" in r.text, kind
    assert admin.get(f"/api/runs/{rid}/report.html?kind=nope").status_code == 400
    x = admin.get(f"/api/runs/{rid}/report.xlsx")
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames[:3] == ["Observations", "Documents", "Summary"]
    acc = load_workbook(io.BytesIO(admin.get(f"/api/runs/{rid}/report.xlsx?only=Accepted").content))
    assert acc["Observations"].max_row == 2                                 # header + OBS-001
    letter = admin.get(f"/api/runs/{rid}/letter.html").text
    assert "Test Admin, GM" in letter


def test_page_evidence_and_search(admin, sample):
    rid, res = sample["rid"], sample["res"]
    ev = next(e for o in res["observations"] for e in o["evidence"] if e.get("page") and e["doc"].lower().endswith(".pdf"))
    r = admin.get(f"/api/runs/{rid}/page", params={"doc": ev["doc"], "page": ev["page"], "q": ev.get("value") or ""})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert admin.get(f"/api/runs/{rid}/page", params={"doc": "../../secret.pdf", "page": 1}).status_code == 404
    s = admin.get(f"/api/runs/{rid}/search", params={"q": "box culvert"}).json()
    assert s["matches"] > 0 and s["hits"][0]["page"] >= 1


def test_dashboard_and_global_search(admin, sample):
    d = admin.get("/api/dashboard").json()
    assert d["observations"]["total"] > 0 and d["observations"]["confirmed"] >= 1
    s = admin.get("/api/search?q=NH-753B").json()
    assert any(p["id"] == sample["pid"] for p in s["projects"])


def test_version_comparison_same_project_only(admin, sample):
    rid = sample["rid"]
    assert admin.get(f"/api/compare?a={rid}&b={rid}").status_code == 400
    d2 = admin.post("/api/demo", headers=H).json()
    assert _wait(admin, d2["id"])["status"] == "done"
    c = admin.get(f"/api/compare?a={rid}&b={d2['id']}").json()
    assert c["counts"]["fixed"] == 0 and c["counts"]["new"] == 0 and c["counts"]["still_open"] == len(sample["res"]["observations"])
    assert c["project_id"] == sample["pid"]
    xl = admin.get(f"/api/compare.xlsx?a={rid}&b={d2['id']}")
    assert xl.status_code == 200 and xl.content[:2] == b"PK"


def test_reference_versioning_changes_citation(admin, sample):
    refs = admin.get("/api/references").json()["items"]
    base = next(r for r in refs if r["ref_no"] == "IRC:SP:84-2019" and r["status"] == "current")
    r = admin.post("/api/references", data={"category": "IRC Code", "ref_no": "IRC:SP:84-2019", "title": "Manual (amended)", "version": "2019 Amd 1",
                                            "verified": "true", "supersedes_id": str(base["id"])}, headers=H)
    assert r.status_code == 200
    new = r.json()
    detail = admin.get(f"/api/references/{new['id']}").json()
    assert detail["older_versions"][0]["status"] == "superseded" and len(detail["clause_list"]) == 5
    v = admin.get(f"/api/runs/{sample['rid']}/validation").json()
    ref = next(g for g in v["groups"] if g["key"] == "underpass_clearance")["reference"]
    assert "2019 Amd 1" in ref["text"] and ref["verified"]
    bad = admin.post("/api/references", data={"category": "IRC Code", "ref_no": "X", "title": "Y"},
                     files={"file": ("fake.pdf", b"not a pdf", "application/pdf")}, headers=H)
    assert bad.status_code == 400


def test_backup(admin, sample):
    b = admin.post("/api/admin/backups", headers=H).json()
    assert b["bytes"] > 0
    assert admin.get(f"/api/admin/backups/{b['name']}").status_code == 200
    assert admin.get("/api/admin/backups/..%2Fdrishti.db").status_code in (400, 404)


def test_reject_and_uncertain_need_a_remark(admin, sample):
    """AUD-005: a finding could be rejected with no reason, unlike BOQ / drawing items."""
    url = f"/api/runs/{sample['rid']}/observations/OBS-004"
    for st in ("Rejected", "Uncertain"):
        r = admin.patch(url, json={"status": st, "note": "  "}, headers=H)
        assert r.status_code == 400 and "remark" in r.text
    assert admin.patch(url, json={"status": "Uncertain", "note": "Need GAD sheet"}, headers=H).status_code == 200
    assert admin.patch(url, json={"status": "Pending officer review", "note": ""}, headers=H).status_code == 200


def test_dashboard_kpi_matches_its_drilldown(admin, sample):
    """AUD-010: the Critical KPI left rejected findings out, but its link listed them."""
    r = admin.patch(f"/api/runs/{sample['rid']}/observations/OBS-001", json={"status": "Rejected", "note": "audit test"}, headers=H)
    assert r.status_code == 200
    d = admin.get("/api/dashboard").json()["observations"]["by_severity"]
    for sev, n in d.items():
        rows = admin.get(f"/api/observations?severity={sev}&origin=open").json()["items"]
        assert len(rows) == n, (sev, n, len(rows))
    admin.patch(f"/api/runs/{sample['rid']}/observations/OBS-001", json={"status": "Pending officer review", "note": ""}, headers=H)
