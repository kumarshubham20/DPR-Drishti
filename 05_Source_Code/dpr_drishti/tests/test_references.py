"""Engineering reference library (v2.1): creation, upload and extraction, editing, permissions, review
and verification, version history, import, audit trail, migration of existing records, and the link
to the technical validation engine (only approved clauses of verified, active, in-force references
set limits)."""
import io
import json
import sqlite3

import pytest

import routers.references as refs_router
from conftest import H, make_user
from core.db import SCHEMA, _migrate, db
from core.config import RULEBOOK
from core.storage import load_json
from services.refbasis import effective_rules
from services.validation import NC, PASS, technical_validation


@pytest.fixture(scope="module", autouse=True)
def _sync_extraction():
    refs_router.WAIT_EXTRACTION = True          # extraction finishes inside the request in tests
    yield
    refs_router.WAIT_EXTRACTION = False


@pytest.fixture(scope="module")
def people(admin):
    eng, eng_u = make_user(admin, "ref_eng", "engineer", name="Ref Engineer")
    eng2, _ = make_user(admin, "ref_eng2", "engineer", name="Other Engineer")
    rev, rev_u = make_user(admin, "ref_rev", "reviewer", name="Ref Reviewer")
    return {"admin": admin, "eng": eng, "eng_u": eng_u, "eng2": eng2, "rev": rev, "rev_u": rev_u}


def ref_pdf():
    """A small code-like PDF: a contents line, a clause heading, a dimension line and a table caption."""
    import fitz
    doc = fitz.open()
    p1 = doc.new_page()
    for i, t in enumerate(["CONTENTS", "2.10 Clearances ........ 37"]):
        p1.insert_text((72, 72 + 18 * i), t)
    p2 = doc.new_page()
    lines = ["2.10.2 Vertical clearance at underpasses", "The vertical clearance at vehicular underpasses shall be 5.5 m.",
             "2.5 m wide footpath on both sides", "Table 2.1 Design speed", "Plain terrain ruling 100 km/h"]
    for i, t in enumerate(lines):
        p2.insert_text((72, 72 + 18 * i), t)
    data = doc.tobytes()
    doc.close()
    return data


def create(client, files=None, **fields):
    data = {"category": "IRC Code", "title": "Test reference", **{k: (json.dumps(v) if k == "clauses_json" else v) for k, v in fields.items()}}
    return client.post("/api/references", data=data, files=files or {}, headers=H)


def detail(client, rid):
    r = client.get(f"/api/references/{rid}")
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ creation, upload, extraction
def test_engineer_proposes_reference_with_pdf_and_extraction(people):
    eng = people["eng"]
    r = create(eng, ref_no="IRC:T-1", version="2024", source="Indian Roads Congress", pub_date="2024-03-01", effective_date="2024-04-01",
               notes="Technical note", clauses_json=[{"clause": "Cl. 9.9", "title": "Manual row", "requirement": "as printed"}],
               files={"file": ("code.pdf", ref_pdf(), "application/pdf")})
    assert r.status_code == 200, r.text
    ref = r.json()
    assert ref["review_state"] == "pending_review" and ref["status"] == "current" and ref["has_file"] and not ref["verified"]
    d = detail(eng, ref["id"])
    assert d["extract_status"] == "done" and d["extracted_pages"] == 2
    by = {c["clause"]: c for c in d["clause_list"]}
    # the engineer's own clause row is a proposal, not an approved requirement
    assert by["Cl. 9.9"]["state"] == "proposed" and by["Cl. 9.9"]["origin"] == "manual"
    # extracted candidates: only headings printed in the PDF, with their page; contents line and dimension skipped
    assert by["Cl. 2.10.2"]["state"] == "proposed" and by["Cl. 2.10.2"]["origin"] == "extracted" and by["Cl. 2.10.2"]["page"] == 2
    assert "5.5 m" in by["Cl. 2.10.2"]["excerpt"] and by["Cl. 2.10.2"]["requirement"] == "" and by["Cl. 2.10.2"]["params"] == {}
    assert by["Table 2.1"]["page"] == 2
    assert "Cl. 2.10" not in by and "Cl. 2.5" not in by
    # page text is stored and the original PDF is preserved with its checksum
    assert "Vertical clearance" in eng.get(f"/api/references/{ref['id']}/pages/2").json()["text"]
    f = d["files"][0]
    assert f["kind"] == "primary" and f["pages"] == 2 and len(f["sha256"]) == 64
    assert eng.get(f"/api/references/files/{f['id']}").content[:4] == b"%PDF"
    assert eng.get(f"/api/references/{ref['id']}/file").status_code == 200


def test_upload_and_form_validation(people):
    eng, admin = people["eng"], people["admin"]
    assert create(eng, ref_no="V-1", files={"file": ("a.docx", b"PK\x03\x04", "application/octet-stream")}).status_code == 400
    assert create(eng, ref_no="V-1", files={"file": ("fake.pdf", b"not a pdf", "application/pdf")}).status_code == 400
    assert create(eng, ref_no="V-1", files={"file": ("empty.pdf", b"", "application/pdf")}).status_code == 400
    assert create(eng, ref_no="", title="x").status_code == 400
    assert create(eng, ref_no="V-1", pub_date="March 2024").status_code == 400
    assert create(eng, ref_no="V-1", category="Blog").status_code == 400
    assert create(eng, ref_no="V-1", review_state="verified").status_code == 403          # engineer cannot verify
    assert create(eng, ref_no="V-1", review_state="under_review").status_code == 403      # engineers propose only
    ok = create(eng, ref_no="V-1", version="2020", category="MoRTH")                      # short category names accepted
    assert ok.status_code == 200 and ok.json()["category"] == "MoRTH Specification"
    assert create(admin, ref_no="v-1", version="2020", category="MoRTH").status_code == 409  # duplicate number + version
    assert create(eng, ref_no="V-2", clauses_json=[{"clause": " "}]).status_code == 400


# ------------------------------------------------------------------ permissions, review and verification
def test_permission_matrix_and_review_flow(people):
    admin, eng, eng2, rev = people["admin"], people["eng"], people["eng2"], people["rev"]
    rid = create(eng, ref_no="P-1", version="1").json()["id"]
    assert eng.patch(f"/api/references/{rid}", json={"title": "Edited by owner"}, headers=H).status_code == 200
    assert eng2.patch(f"/api/references/{rid}", json={"title": "Not mine"}, headers=H).status_code == 403
    assert rev.patch(f"/api/references/{rid}", json={"source": "MoRTH"}, headers=H).status_code == 200
    assert eng.patch(f"/api/references/{rid}", json={"status": "withdrawn"}, headers=H).status_code == 403
    review = lambda c, a, comment="": c.post(f"/api/references/{rid}/review", json={"action": a, "comment": comment}, headers=H)  # noqa: E731
    assert review(eng, "under_review").status_code == 403
    assert review(rev, "under_review").json()["review_state"] == "under_review"
    assert review(rev, "verify").status_code == 403                       # reviewer not authorised to verify
    assert review(admin, "reject").status_code == 400                     # a reason is required
    # the administrator authorises the reviewer to verify references
    r = admin.patch(f"/api/users/{people['rev_u']['id']}", json={"can_verify_refs": True}, headers=H)
    assert r.status_code == 200 and r.json()["can_verify_refs"] == 1
    v = review(rev, "verify", "checked against the printed code")
    assert v.status_code == 200 and v.json()["review_state"] == "verified"
    d = detail(admin, rid)
    assert d["verified_by_name"] == "Ref Reviewer" and d["verified_at"]
    # once verified: the owner engineer can no longer edit it, the document cannot be replaced
    assert eng.patch(f"/api/references/{rid}", json={"title": "Changed"}, headers=H).status_code == 403
    assert eng.post(f"/api/references/{rid}/files", data={"kind": "primary"}, files={"file": ("x.pdf", ref_pdf(), "application/pdf")},
                    headers=H).status_code in (403, 409)
    assert review(rev, "reopen", "new circular to check").json()["review_state"] == "pending_review"
    admin.patch(f"/api/users/{people['rev_u']['id']}", json={"can_verify_refs": False}, headers=H)
    assert review(rev, "verify").status_code == 403


def test_clause_management_permissions(people):
    admin, eng, rev = people["admin"], people["eng"], people["rev"]
    rid = create(admin, ref_no="C-1", version="1").json()["id"]
    c = eng.post(f"/api/references/{rid}/clauses", json={"clause": "Cl. 1.1", "title": "Scope", "requirement": "text"}, headers=H).json()
    assert c["state"] == "proposed"
    assert eng.post(f"/api/references/{rid}/clauses", json={"clause": "Cl. 1.2", "approve": True}, headers=H).status_code == 403
    assert eng.post(f"/api/references/{rid}/clauses", json={"clause": "cl. 1.1"}, headers=H).status_code == 409   # already recorded
    assert eng.post(f"/api/clauses/{c['id']}/approve", json={}, headers=H).status_code == 403
    # approval needs the requirement as stated; limits need a rule link and valid numbers
    bare = admin.post(f"/api/references/{rid}/clauses", json={"clause": "Cl. 1.3"}, headers=H).json()
    assert admin.post(f"/api/clauses/{bare['id']}/approve", json={}, headers=H).status_code == 400
    assert admin.post(f"/api/clauses/{bare['id']}/approve", json={"requirement": "r", "params": {"underpass_clearance.VUP.min_vertical_m": 6}},
                      headers=H).status_code == 400
    assert admin.post(f"/api/clauses/{bare['id']}/approve", json={"requirement": "r", "rule_key": "underpass_clearance",
                                                                    "params": {"underpass_clearance.VUP.min_vertical_m": -1}}, headers=H).status_code == 400
    assert admin.post(f"/api/clauses/{bare['id']}/approve", json={"requirement": "r", "rule_key": "underpass_clearance",
                                                                    "params": {"design_speed_kmph.plain_rolling_min": 80}}, headers=H).status_code == 400
    ok = admin.post(f"/api/clauses/{c['id']}/approve", json={}, headers=H)
    assert ok.status_code == 200 and ok.json()["state"] == "approved" and ok.json()["approved_by"]
    # approved clauses: only a verifier edits them, only an administrator removes them
    assert rev.patch(f"/api/clauses/{c['id']}", json={"clause": "Cl. 1.1", "requirement": "changed"}, headers=H).status_code == 403
    assert rev.delete(f"/api/clauses/{c['id']}", headers=H).status_code == 403
    assert rev.delete(f"/api/clauses/{bare['id']}", headers=H).status_code == 200      # proposed: reviewer may discard
    assert admin.delete(f"/api/clauses/{c['id']}", headers=H).status_code == 200


# ------------------------------------------------------------------ editions and history
def test_new_edition_never_overwrites_history(people):
    admin, eng = people["admin"], people["eng"]
    old = create(admin, ref_no="E-1", version="2015", review_state="verified",
                 clauses_json=[{"clause": "Cl. 3.1", "title": "Width", "requirement": "7.0 m"}],
                 files={"file": ("e2015.pdf", ref_pdf(), "application/pdf")}).json()
    assert old["review_state"] == "verified"
    before = detail(admin, old["id"])
    # an engineer proposes the new edition: the 2015 edition stays active (and governing) until it is verified
    new = create(eng, ref_no="E-1", version="2021", supersedes_id=str(old["id"]),
                 files={"file": ("e2021.pdf", ref_pdf(), "application/pdf")}).json()
    assert new["review_state"] == "pending_review" and detail(admin, old["id"])["status"] == "current"
    nd = detail(admin, new["id"])
    assert [c["clause"] for c in nd["clause_list"] if c["origin"] == "carried"] == ["Cl. 3.1"]
    assert nd["older_versions"][0]["id"] == old["id"]
    # supporting documents may still be attached to the verified edition; its main document cannot be replaced
    assert eng.post(f"/api/references/{old['id']}/files", data={"kind": "supporting"},
                    files={"file": ("errata.pdf", ref_pdf(), "application/pdf")}, headers=H).status_code == 200
    assert admin.post(f"/api/references/{old['id']}/files", data={"kind": "primary"},
                      files={"file": ("x.pdf", ref_pdf(), "application/pdf")}, headers=H).status_code == 409
    # verification of the new edition supersedes the old one, which is then kept unchanged
    assert admin.post(f"/api/references/{new['id']}/review", json={"action": "verify"}, headers=H).status_code == 200
    od = detail(admin, old["id"])
    assert od["status"] == "superseded" and od["title"] == before["title"] and od["version"] == "2015"
    assert [c["clause"] for c in od["clause_list"]] == [c["clause"] for c in before["clause_list"]]
    assert {f["name"] for f in od["files"]} == {"e2015.pdf", "errata.pdf"}
    assert admin.patch(f"/api/references/{old['id']}", json={"title": "rewrite history"}, headers=H).status_code == 409
    assert admin.post(f"/api/references/{old['id']}/clauses", json={"clause": "Cl. 9"}, headers=H).status_code == 409
    assert admin.get(f"/api/references/files/{od['files'][-1]['id']}").status_code == 200
    assert detail(admin, new["id"])["older_versions"][0]["status"] == "superseded"


def test_replacing_unverified_document_keeps_the_old_file(people):
    eng = people["eng"]
    rid = create(eng, ref_no="F-1", files={"file": ("v1.pdf", ref_pdf(), "application/pdf")}).json()["id"]
    assert eng.post(f"/api/references/{rid}/files", data={"kind": "primary"}, files={"file": ("v2.pdf", ref_pdf(), "application/pdf")},
                    headers=H).status_code == 200
    kinds = {f["name"]: f["kind"] for f in detail(eng, rid)["files"]}
    assert kinds == {"v1.pdf": "replaced", "v2.pdf": "primary"}


# ------------------------------------------------------------------ search, import, audit
def test_search_by_number_title_authority_version_and_text(people):
    admin = people["admin"]
    create(admin, ref_no="S-77", title="Searchable bridge loading code", version="7th revision", source="Ministry of Road Transport")
    items = lambda **q: [r["ref_no"] for r in admin.get("/api/references", params=q).json()["items"]]  # noqa: E731
    assert "S-77" in items(q="S-77") and "S-77" in items(q="bridge loading") and "S-77" in items(q="Ministry of Road")
    assert "S-77" in items(q="7th revision")
    assert "IRC:T-1" in items(q="vehicular underpasses shall", text=1)     # found in the extracted page text
    assert "IRC:T-1" not in items(q="vehicular underpasses shall")
    out = admin.get("/api/references", params={"review_state": "pending_review"}).json()
    assert out["items"] and all(r["review_state"] == "pending_review" for r in out["items"]) and out["stats"]["total"] >= len(out["items"])


def test_import_csv_preview_then_commit(people):
    eng = people["eng"]
    assert "reference_number" in eng.get("/api/references/import-template.csv").text
    csv_data = ("category,reference_number,title,version,publication_date,effective_date,issuing_authority\n"
                "IRC,IRC:IMP-1,Imported code one,2022,2022-01-01,,Indian Roads Congress\n"
                "NHAI,NHAI/IMP/2,Imported circular,1,2023-05,,NHAI\n"
                "Blog,X-3,Wrong category,,,,\n"
                "IRC,IRC:IMP-4,,2020,,,\n"
                "IRC,IRC:IMP-1,Repeated row,2022,,,\n"
                "MoRTH,MORTH-5,Bad date,5,05/2020,,MoRTH\n")
    f = lambda: {"file": ("refs.csv", io.BytesIO(csv_data.encode()), "text/csv")}  # noqa: E731
    pre = eng.post("/api/references/import", files=f(), data={"commit": "false"}, headers=H).json()
    assert pre["valid"] == 2 and pre["invalid"] == 4 and pre["created"] == []
    errs = {o["row"]: " ".join(o["errors"]) for o in pre["rows"]}
    assert "category" in errs[4] and "title" in errs[5] and "already" in errs[6] and "date" in errs[7]
    done = eng.post("/api/references/import", files=f(), data={"commit": "true"}, headers=H).json()
    assert len(done["created"]) == 2
    states = {detail(eng, i)["review_state"] for i in done["created"]}
    assert states == {"pending_review"}                                    # imports never arrive verified
    assert eng.post("/api/references/import", files={"file": ("x.txt", b"a", "text/plain")}, headers=H).status_code == 400


def test_audit_trail_records_who_and_what(people):
    admin, eng = people["admin"], people["eng"]
    rid = create(eng, ref_no="A-1", version="1", files={"file": ("a.pdf", ref_pdf(), "application/pdf")}).json()["id"]
    eng.patch(f"/api/references/{rid}", json={"version": "1.1"}, headers=H)
    admin.post(f"/api/references/{rid}/review", json={"action": "verify", "comment": "ok"}, headers=H)
    log = detail(admin, rid)["activity"]
    acts = {a["action"]: a for a in log}
    assert acts["Reference added"]["by_name"] == "Ref Engineer"
    assert acts["Reference document uploaded"]["by_name"] == "Ref Engineer" and "sha256" in acts["Reference document uploaded"]["details"]
    assert "version: 1 → 1.1" in acts["Reference updated"]["details"]
    assert acts["Reference verified"]["by_name"] == "Test Admin" and "pending review → verified" in acts["Reference verified"]["details"]
    assert "Reference text extracted" in acts
    # limits are logged in readable form (label, value, unit), not as raw data
    r = admin.post(f"/api/references/{rid}/clauses", headers=H, json={
        "clause": "Cl. 9.1", "title": "Audit", "requirement": "Minimum 6.0 m.", "rule_key": "underpass_clearance",
        "params": {"underpass_clearance.VUP.min_vertical_m": "6.0"}, "approve": True})
    assert r.status_code == 200, r.text
    added = next(a for a in detail(admin, rid)["activity"] if "Cl. 9.1" in a["details"])
    assert "VUP – minimum vertical clearance 6 m" in added["details"] and "{" not in added["details"]
    before = admin.get("/api/references", headers=H).json()["stats"]
    admin.patch(f"/api/references/{rid}", json={"status": "withdrawn"}, headers=H)
    after = admin.get("/api/references", headers=H).json()["stats"]
    # the "verified – may be used by validation" count only includes active references
    assert after["verified"] == before["verified"] - 1 and after["withdrawn"] == before["withdrawn"] + 1


# ------------------------------------------------------------------ technical validation integration
def _res():
    return {"tables": {"structures": [{"kind": "VUP", "chainage": "130+250", "doc": "Schedule B (NH-X).pdf", "page": 11, "spans": "1x20",
                                       "clearance": 5.5, "skew": 0, "width": 22.5}]}, "observations": []}


def _vup(con):
    R, basis = effective_rules(con, load_json(RULEBOOK, {}))
    v = technical_validation(_res(), R, basis)
    g = next(x for x in v["groups"] if x["key"] == "underpass_clearance")
    return next(r for r in g["rows"] if r["parameter"] == "Vertical clearance"), g["reference"], R


def test_validation_uses_only_verified_approved_clauses(people):
    admin, eng = people["admin"], people["eng"]
    with db() as con:
        base_row, base_ref, _ = _vup(con)
    assert base_row["requirement"] == "≥ 5.5 m" and base_row["status"] == PASS
    # a proposed reference with a clause asking for 6.0 m: no effect, whoever entered it
    rid = create(eng, ref_no="IRC:VAL-1", version="2025", effective_date="2025-01-01").json()["id"]
    c = eng.post(f"/api/references/{rid}/clauses", json={"clause": "Cl. 2.10.2", "title": "Clearances", "requirement": "VUP 6.0 m",
                                                          "rule_key": "underpass_clearance", "page": 45,
                                                          "params": {"underpass_clearance.VUP.min_vertical_m": "6.0"}}, headers=H).json()
    with db() as con:
        row, ref, _ = _vup(con)
    assert row["requirement"] == "≥ 5.5 m"
    # clause approved, reference still unverified: still the built-in rule book, and the basis says why
    admin.post(f"/api/clauses/{c['id']}/approve", json={}, headers=H)
    with db() as con:
        row, ref, _ = _vup(con)
    assert row["requirement"] == "≥ 5.5 m" and ref["limits_source"] == "rulebook"
    # verified, active and in force: the clause's limit is applied and cited with version, clause and page
    admin.post(f"/api/references/{rid}/review", json={"action": "verify"}, headers=H)
    with db() as con:
        row, ref, R = _vup(con)
    assert row["requirement"] == "≥ 6 m" and row["status"] == NC
    assert ref["verified"] and ref["limits_source"] == "reference" and ref["ref_id"] == rid
    assert ref["text"].startswith("IRC:VAL-1 (2025), Cl. 2.10.2, p.45")
    assert ref["applied"][0]["value"] == 6.0 and ref["applied"][0]["rulebook"] == 5.5
    assert "IRC:VAL-1 (2025), Cl. 2.10.2" in R["underpass_clearance"]["VUP"]["ref"]       # findings engine cites it too
    # the same through the API: list shows what the reference governs, the detail page lists it
    assert any("IRC:VAL-1" == r["ref_no"] and r["governs"] for r in admin.get("/api/references").json()["items"])
    assert detail(admin, rid)["governs"][0]["rule_key"] == "underpass_clearance"
    # not yet in force: not applied
    admin.patch(f"/api/references/{rid}", json={"effective_date": "2999-01-01"}, headers=H)
    with db() as con:
        row, ref, _ = _vup(con)
    assert row["requirement"] == "≥ 5.5 m" and "not in force" in ref["note"]
    # withdrawn: not applied (and tidy up for the other test modules)
    admin.patch(f"/api/references/{rid}", json={"effective_date": "2025-01-01", "status": "withdrawn"}, headers=H)
    with db() as con:
        row, _, _ = _vup(con)
    assert row["requirement"] == "≥ 5.5 m"


def test_analysis_engine_uses_rules_in_force():
    from engine import checks
    from engine.analyzer import analyze
    custom = load_json(RULEBOOK, {})
    custom["underpass_clearance"]["VUP"]["min_vertical_m"] = 9.9
    seen = {}
    real = checks.R

    def spy():
        seen["vup"] = real()["underpass_clearance"]["VUP"]["min_vertical_m"]
        return real()
    checks.R = spy
    try:
        analyze([], rules=custom)
    finally:
        checks.R = real
    assert seen.get("vup") == 9.9 and checks.R()["underpass_clearance"]["VUP"]["min_vertical_m"] == 5.5


# ------------------------------------------------------------------ migration of existing data
def test_migration_keeps_existing_records(tmp_path):
    con = sqlite3.connect(tmp_path / "old.db")
    old_schema = SCHEMA.split("CREATE TABLE IF NOT EXISTS ref_files")[0]
    con.executescript(old_schema)
    con.execute("INSERT INTO users (id, username, full_name, role, pw_hash, created_at) VALUES (1,'a','A','admin','x','2026')")
    pdf = tmp_path / "old.pdf"
    pdf.write_bytes(ref_pdf())
    con.execute("""INSERT INTO refs (id, category, ref_no, title, version, status, verified, file_path, file_name, created_by, created_at)
                   VALUES (1,'IRC Code','IRC:OLD','Old code','1','current',1,?, 'old.pdf',1,'2026')""", (str(pdf),))
    con.execute("INSERT INTO refs (id, category, ref_no, title, status, verified, created_at) VALUES (2,'IRC Code','IRC:OLD2','x','current',0,'2026')")
    con.execute("INSERT INTO ref_clauses (ref_id, clause, title, requirement, rule_key) VALUES (1,'Cl. 1','t','r','camber')")
    con.executescript(SCHEMA)
    _migrate(con)
    _migrate(con)                                                            # idempotent
    st = dict(con.execute("SELECT id, review_state FROM refs").fetchall())
    assert st == {1: "verified", 2: "pending_review"}
    assert con.execute("SELECT state, origin, requirement FROM ref_clauses").fetchone() == ("approved", "manual", "r")
    assert con.execute("SELECT ref_id, kind, name FROM ref_files").fetchall() == [(1, "primary", "old.pdf")]
    assert con.execute("SELECT title, file_path FROM refs WHERE id = 1").fetchone() == ("Old code", str(pdf))
    con.close()


def test_authorised_engineer_reviews_and_approves_with_corrections(people):
    admin = people["admin"]
    veng, u = make_user(admin, "ref_veng", "engineer", name="Verifying Engineer")
    rid = create(people["eng"], ref_no="AP-1", files={"file": ("ap.pdf", ref_pdf(), "application/pdf")}).json()["id"]
    cand = next(c for c in detail(admin, rid)["clause_list"] if c["clause"] == "Cl. 2.10.2")
    body = {"clause": "Cl. 2.10.2", "title": "Vertical clearance", "requirement": "VUP: 5.5 m minimum vertical clearance", "rule_key": "underpass_clearance",
            "page": 2, "notes": "checked on p.2", "params": {"underpass_clearance.VUP.min_vertical_m": "5.5"}}
    assert veng.post(f"/api/clauses/{cand['id']}/approve", json=body, headers=H).status_code == 403      # not yet authorised
    admin.patch(f"/api/users/{u['id']}", json={"can_verify_refs": True}, headers=H)
    ok = veng.post(f"/api/clauses/{cand['id']}/approve", json=body, headers=H)
    assert ok.status_code == 200, ok.text
    c = ok.json()
    assert c["state"] == "approved" and c["notes"] == "checked on p.2" and json.loads(c["params"]) == {"underpass_clearance.VUP.min_vertical_m": 5.5}
    other = next(x for x in detail(admin, rid)["clause_list"] if x["clause"] == "Table 2.1")
    assert veng.post(f"/api/clauses/{other['id']}/approve", json={**body, "params": {}}, headers=H).status_code == 409   # duplicate number
    admin.patch(f"/api/references/{rid}", json={"status": "withdrawn"}, headers=H)                                      # tidy up


def test_report_states_where_limits_came_from(admin):
    from report import build_review_report
    with db() as con:
        R, basis = effective_rules(con, load_json(RULEBOOK, {}))
    val = technical_validation(_res(), R, basis)
    res = {"run": {"id": "x", "project_id": 1, "created_at": "2026-12-06T10:00:00"}, "meta": {}, "summary": {"total": 0, "by_severity": {"Critical": 0, "Major": 0, "Minor": 0, "Advisory": 0}, "pages_read": 1, "seconds": 1},
           "documents": [], "observations": [], "tables": {}, "project": {}}
    html = build_review_report(res, "technical", val, {"sections": []}, {"full_name": "T", "designation": ""})
    assert "Limits: built-in rule book" in html or "Limits applied from this verified clause" in html
