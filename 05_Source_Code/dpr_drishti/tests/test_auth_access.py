"""Authentication, sessions, CSRF protection, roles and project-level access control."""
from conftest import ADMIN, H, login, make_project, make_user, new_client


def test_first_run_setup_only_once(admin):
    c = new_client()
    r = c.post("/api/auth/setup", json={"username": "intruder", "full_name": "X", "password": "Pass-word-9"}, headers=H)
    assert r.status_code == 409


def test_passwords_are_hashed_not_stored(admin):
    import sqlite3
    from core.config import DB_PATH
    con = sqlite3.connect(DB_PATH)
    h = con.execute("SELECT pw_hash FROM users WHERE username = ?", (ADMIN[0],)).fetchone()[0]
    con.close()
    assert ADMIN[1] not in h and h.startswith("scrypt$")


def test_login_errors_and_throttle(admin):
    c = new_client()
    assert c.post("/api/auth/login", json={"username": "nobody", "password": "x"}, headers=H).status_code == 401
    for _ in range(5):
        c.post("/api/auth/login", json={"username": "throttled", "password": "wrong"}, headers=H)
    assert c.post("/api/auth/login", json={"username": "throttled", "password": "wrong"}, headers=H).status_code == 429


def test_session_cookie_flags_and_logout(admin):
    c = new_client()
    r = c.post("/api/auth/login", json={"username": ADMIN[0], "password": ADMIN[1]}, headers=H)
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert c.get("/api/dashboard").status_code == 200
    c.post("/api/auth/logout", headers=H)
    assert c.get("/api/dashboard").status_code == 401


def test_api_requires_sign_in():
    c = new_client()
    for url in ("/api/projects", "/api/dashboard", "/api/observations", "/api/references", "/api/runs"):
        assert c.get(url).status_code == 401, url


def test_csrf_header_required_for_changes(admin):
    r = admin.post("/api/projects", json={"code": "CSRF-1", "name": "x"})       # no X-DD header
    assert r.status_code == 403


def test_password_policy(admin):
    for pw in ("short1", "allletters", "12345678"):
        r = admin.post("/api/users", json={"username": f"weak{len(pw)}{pw[:2]}", "full_name": "W", "role": "reviewer", "password": pw}, headers=H)
        assert r.status_code == 400, pw


def test_reviewer_cannot_create_or_administer(admin):
    rev, _ = make_user(admin, "rev_a", "reviewer")
    assert rev.post("/api/projects", json={"code": "REV-1", "name": "x"}, headers=H).status_code == 403
    assert rev.get("/api/users").status_code == 403
    assert rev.get("/api/admin/system").status_code == 403
    # reviewers may add references (v2.1) but cannot verify them unless an administrator authorised the account
    assert rev.post("/api/references", data={"category": "IRC Code", "ref_no": "X", "title": "Y", "review_state": "verified"},
                    headers=H).status_code == 403
    assert rev.post("/api/references", data={"category": "IRC Code", "ref_no": "X", "title": "Y"}, headers=H).status_code == 200


def test_project_isolation_between_users(admin):
    eng1, _ = make_user(admin, "eng_a", "engineer")
    eng2, u2 = make_user(admin, "eng_b", "engineer")
    p = make_project(eng1, "ISO-1")
    assert eng2.get(f"/api/projects/{p['id']}").status_code == 403
    assert p["id"] not in [x["id"] for x in eng2.get("/api/projects").json()["projects"]]
    assert eng2.get(f"/api/projects/{p['id']}/documents").status_code == 403
    # adding eng_b to the team grants access
    r = eng1.patch(f"/api/projects/{p['id']}", json={"member_ids": [u2["id"]]}, headers=H)
    assert r.status_code == 200
    assert eng2.get(f"/api/projects/{p['id']}").status_code == 200
    # the administrator sees every project
    assert admin.get(f"/api/projects/{p['id']}").status_code == 200


def test_cannot_remove_last_admin_or_self(admin):
    me = admin.get("/api/auth/state").json()["user"]
    r = admin.patch(f"/api/users/{me['id']}", json={"role": "reviewer"}, headers=H)
    assert r.status_code == 400


def test_deactivated_user_is_signed_out(admin):
    c, u = make_user(admin, "temp_user", "reviewer")
    assert c.get("/api/dashboard").status_code == 200
    admin.patch(f"/api/users/{u['id']}", json={"active": False}, headers=H)
    assert c.get("/api/dashboard").status_code == 401
    r = new_client().post("/api/auth/login", json={"username": "temp_user", "password": "Pass-word-1"}, headers=H)
    assert r.status_code == 403


def test_audit_log_records_actions(admin):
    make_project(admin, "AUD-1")
    items = admin.get("/api/activity?limit=200").json()["items"]
    assert any(a["action"] == "Project created" and "AUD-1" in (a["project_code"] or "") for a in items)
    assert any(a["action"] == "Signed in" or a["action"] == "Administrator account created" for a in items)
