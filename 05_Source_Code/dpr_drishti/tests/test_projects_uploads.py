"""Project management and document uploads: validation, duplicates, safe zip handling, revisions, delete."""
import io
import zipfile

from conftest import H, make_project, make_user, pdf_bytes, upload, xlsx_bytes


def test_project_validation(admin):
    bad = [{"code": "x", "name": "n"}, {"code": "OK-1", "name": "  "}, {"code": "OK-2", "name": "n", "length_km": -3},
           {"code": "OK-3", "name": "n", "status": "Nope"}, {"code": "OK-4", "name": "n", "nh_number": "NH<script>"}]
    for b in bad:
        assert admin.post("/api/projects", json=b, headers=H).status_code == 400, b
    make_project(admin, "DUP-1")
    assert admin.post("/api/projects", json={"code": "dup-1", "name": "again"}, headers=H).status_code == 409


def test_project_edit_search_archive(admin):
    p = make_project(admin, "SRCH-1", name="Bypass at Dediapada", state="Gujarat", nh_number="NH-753B")
    assert admin.patch(f"/api/projects/{p['id']}", json={"status": "Under Review"}, headers=H).json()["status"] == "Under Review"
    found = admin.get("/api/projects?q=dediapada").json()["projects"]
    assert any(x["id"] == p["id"] for x in found)
    assert any(x["id"] == p["id"] for x in admin.get("/api/projects?state=Gujarat&status=Under Review").json()["projects"])
    assert admin.post(f"/api/projects/{p['id']}/archive?archived=true", headers=H).status_code == 200
    assert not any(x["id"] == p["id"] for x in admin.get("/api/projects").json()["projects"])
    assert any(x["id"] == p["id"] for x in admin.get("/api/projects?archived=1").json()["projects"])
    r = upload(admin, p["id"], [("a.pdf", pdf_bytes(), "application/pdf")])
    assert r.status_code == 409          # archived projects are read-only


def test_upload_categorise_and_duplicates(admin):
    p = make_project(admin, "UP-1")
    pdf = pdf_bytes("Schedule B of the concession agreement")
    r = upload(admin, p["id"], [("Schedule B.pdf", pdf, "application/pdf"),
                                ("Cost Estimate.xlsx", xlsx_bytes([["Item", "Qty", "Rate", "Amount"]]), "application/octet-stream"),
                                ("notes.docx", b"PK\x03\x04minimal", "application/octet-stream")])
    assert r.status_code == 200, r.text
    body = r.json()
    names = {a["name"]: a for a in body["added"]}
    assert names["Schedule B.pdf"]["category"] == "Technical Schedule"
    assert names["Cost Estimate.xlsx"]["category"] == "Cost Estimate"
    assert names["notes.docx"]["analysable"] is False
    # identical content under another name is a duplicate, not a second copy
    r2 = upload(admin, p["id"], [("copy of schedule.pdf", pdf, "application/pdf")]).json()
    assert r2["added"] == [] and r2["duplicates"][0]["duplicate_of"] == "Schedule B.pdf"


def test_upload_rejects_with_reasons(admin):
    p = make_project(admin, "UP-2")
    r = upload(admin, p["id"], [("tool.exe", b"MZ\x90\x00", "application/octet-stream")])
    assert r.status_code == 400 and "tool.exe" in r.json()["detail"]
    r = upload(admin, p["id"], [("fake.pdf", b"MZ this is not a pdf", "application/pdf"), ("good.pdf", pdf_bytes(), "application/pdf")])
    body = r.json()
    assert [a["name"] for a in body["added"]] == ["good.pdf"]
    assert body["rejected"][0]["name"] == "fake.pdf" and "extension" in body["rejected"][0]["reason"]
    r = upload(admin, p["id"], [("empty.pdf", b"", "application/pdf")])
    assert r.status_code == 400 and "empty" in r.json()["detail"]


def test_zip_is_unpacked_safely(admin):
    p = make_project(admin, "ZIP-1")
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("deep/Nested Report.pdf", pdf_bytes("nested"))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("../../evil.pdf", pdf_bytes("traversal attempt"))
        z.writestr("package/TCS Schedule.pdf", pdf_bytes("tcs"))
        z.writestr("package/virus.exe", b"MZ")
        z.writestr("__MACOSX/._junk.pdf", b"x")
        z.writestr("inner.zip", inner.getvalue())
    r = upload(admin, p["id"], [("DPR package.zip", buf.getvalue(), "application/zip")])
    assert r.status_code == 200, r.text
    body = r.json()
    added = sorted(a["name"] for a in body["added"])
    assert added == ["Nested Report.pdf", "TCS Schedule.pdf", "evil.pdf"]
    assert any(x["name"] == "virus.exe" for x in body["rejected"])
    # every stored file sits inside the project folder (no path traversal)
    import os
    from core.config import PROJECTS_DIR
    for root, _d, files in os.walk(os.path.dirname(PROJECTS_DIR)):
        for f in files:
            if f == "evil.pdf":
                assert os.path.abspath(root).startswith(os.path.abspath(PROJECTS_DIR))


def test_revision_supersedes_and_delete_restores(admin):
    p = make_project(admin, "REV-1")
    upload(admin, p["id"], [("Schedule B R1.pdf", pdf_bytes("Schedule B rev 1"), "application/pdf")])
    r = upload(admin, p["id"], [("Schedule B R2.pdf", pdf_bytes("Schedule B rev 2"), "application/pdf")], revision=True).json()
    assert r["superseded"] and r["superseded"][0]["name"] == "Schedule B R1.pdf"
    docs = admin.get(f"/api/projects/{p['id']}/documents").json()
    states = {d["name"]: d["state"] for d in docs}
    assert states == {"Schedule B R1.pdf": "superseded", "Schedule B R2.pdf": "active"}
    new = next(d for d in docs if d["name"] == "Schedule B R2.pdf")
    assert admin.delete(f"/api/documents/{new['id']}", headers=H).status_code == 200
    docs = admin.get(f"/api/projects/{p['id']}/documents").json()
    assert {d["name"]: d["state"] for d in docs} == {"Schedule B R1.pdf": "active"}


def test_document_preview_download_and_access(admin):
    p = make_project(admin, "PRV-1")
    r = upload(admin, p["id"], [("Report.pdf", pdf_bytes(pages=2), "application/pdf")]).json()
    did = r["added"][0]["id"]
    assert admin.get(f"/api/documents/{did}/preview?page=2").headers["content-type"] == "image/png"
    assert admin.get(f"/api/documents/{did}/preview?page=9").status_code == 404
    assert admin.get(f"/api/documents/{did}/file").content.startswith(b"%PDF")
    outsider, _ = make_user(admin, "eng_out", "engineer")
    assert outsider.get(f"/api/documents/{did}/file").status_code == 403
    assert outsider.delete(f"/api/documents/{did}", headers=H).status_code == 403


def test_analysis_needs_documents(admin):
    p = make_project(admin, "EMPTY-1")
    r = admin.post(f"/api/projects/{p['id']}/analyses", headers=H)
    assert r.status_code == 400
