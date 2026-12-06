"""Regression tests for defects found in the end-to-end audit (AUD-xxx in AUDIT_REPORT.md)."""
import io
import os
import tempfile
import zipfile

from conftest import H, make_project, make_user, pdf_bytes, xlsx_bytes

from engine.analyzer import analyze
from engine.checks import _speeds_compatible
from engine.models import Evidence, Parameter
from engine.parsers import PdfDoc, parse_parameters


# AUD-001: one damaged file stopped the whole analysis
def test_analysis_continues_when_one_file_cannot_be_read():
    d = tempfile.mkdtemp()
    good = os.path.join(d, "Schedule B.pdf")
    bad = os.path.join(d, "Damaged.pdf")
    open(good, "wb").write(pdf_bytes("Schedule B Technical Schedule", pages=2))
    open(bad, "wb").write(b"%PDF-1.4\n%%EOF")
    res = analyze([good, bad])
    rows = {r["name"]: r for r in res["documents"]}
    assert rows["Damaged.pdf"]["failed"] is True and "Could not be read" in rows["Damaged.pdf"]["error"]
    assert not rows["Schedule B.pdf"].get("failed")
    assert [f["name"] for f in res["failed"]] == ["Damaged.pdf"]
    o = [o for o in res["observations"] if o["check"] == "C00-READ"]
    assert len(o) == 1 and o[0]["evidence"][0]["doc"] == "Damaged.pdf"


def test_analysis_fails_clearly_when_no_file_can_be_read():
    d = tempfile.mkdtemp()
    bad = os.path.join(d, "Damaged.pdf")
    open(bad, "wb").write(b"%PDF-1.4\n%%EOF")
    try:
        analyze([bad])
    except ValueError as e:
        assert "None of the documents could be read" in str(e)
    else:
        raise AssertionError("expected a clear failure")


# AUD-002: a PDF with a valid header but no readable content (or a broken workbook) was accepted at upload
def test_upload_rejects_damaged_pdf_and_workbook(admin):
    eng, _ = make_user(admin, "aud.fix.eng", "engineer")
    p = make_project(eng, "AUD-FIX-1")
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w") as z:
        z.writestr("hello.txt", "not a workbook")
    for name, data in (("Damaged.pdf", b"%PDF-1.4\n%%EOF"), ("Broken.xlsx", zb.getvalue()), ("Cut.xlsx", xlsx_bytes([["a"]])[:200])):
        r = eng.post(f"/api/projects/{p['id']}/documents", files=[("files", (name, data))], headers=H)
        assert r.status_code == 400 and "damaged" in r.text, (name, r.text)
    r = eng.post(f"/api/projects/{p['id']}/documents", files=[("files", ("Ok.pdf", pdf_bytes()))], headers=H)
    assert r.status_code == 200 and r.json()["added"]


# AUD-003: "80-100 kmph", "100 kmph" and "at least 80 kmph" were reported as inconsistent design speeds
def _p(txt):
    return Parameter(name="design_speed_kmph", value=float(txt.split("-")[0].replace("at least ", "")), unit="km/h",
                     ev=Evidence(doc="x.pdf", page=1, value=f"{txt} km/h"))


def test_design_speed_ranges_and_minimums():
    assert _speeds_compatible([_p("80-100"), _p("100"), _p("at least 80")])
    assert _speeds_compatible([_p("100"), _p("at least 80")])
    assert not _speeds_compatible([_p("100"), _p("80")])
    assert not _speeds_compatible([_p("60-80"), _p("100")])
    assert not _speeds_compatible([_p("80"), _p("at least 100")])


def test_design_speed_parser_keeps_range_and_minimum():
    doc = PdfDoc(path="x.pdf", name="x.pdf", page_count=1, pages_text=["Design Speed 80-100 kmph. Designed for design speed of at least 80 kmph. A design speed of 100 kmph."], toc=[])
    vals = sorted(p.ev.value for p in parse_parameters(doc) if p.name == "design_speed_kmph")
    assert vals == ["100 km/h", "80-100 km/h", "at least 80 km/h"]


# AUD-009: findings could be assigned to a user who cannot open the project
def test_assignment_only_to_people_on_the_project(admin):
    from conftest import new_client
    eng, _ = make_user(admin, "aud.as.eng", "engineer")
    rev_on, rev_on_u = make_user(admin, "aud.as.rev", "reviewer")
    _, rev_off_u = make_user(admin, "aud.as.off", "reviewer")
    p = make_project(eng, "AUD-ASSIGN", assigned_officer_id=rev_on_u["id"])
    d = eng.get(f"/api/users/directory?project_id={p['id']}").json()
    names = {u["id"] for u in d}
    assert rev_on_u["id"] in names and rev_off_u["id"] not in names
    out = new_client()
    assert out.get(f"/api/users/directory?project_id={p['id']}").status_code == 401
    off_client, _ = make_user(admin, "aud.as.out", "engineer")
    assert off_client.get(f"/api/users/directory?project_id={p['id']}").status_code == 403
    r = eng.post(f"/api/projects/{p['id']}/documents", files=[("files", ("Schedule B.pdf", pdf_bytes("Schedule B Technical Schedule", 2)))], headers=H)
    assert r.status_code == 200
    rid = eng.post(f"/api/projects/{p['id']}/analyses", headers=H).json()["id"]
    import time
    for _ in range(100):
        if eng.get(f"/api/runs/{rid}").json().get("status") != "running":
            break
        time.sleep(0.2)
    obs = eng.get(f"/api/runs/{rid}").json()["result"]["observations"]
    oid = obs[0]["id"]
    r = eng.patch(f"/api/runs/{rid}/observations/{oid}", json={"status": "Pending officer review", "assigned_to": rev_off_u["id"]}, headers=H)
    assert r.status_code == 400 and "not assigned to this project" in r.text
    r = eng.patch(f"/api/runs/{rid}/observations/{oid}", json={"status": "Pending officer review", "assigned_to": rev_on_u["id"]}, headers=H)
    assert r.status_code == 200
