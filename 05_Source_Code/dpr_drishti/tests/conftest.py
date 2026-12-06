"""Test set-up: every test session runs against a fresh, temporary data folder, never the real one."""
import io
import os
import sys
import tempfile

import pytest

_TMP = tempfile.mkdtemp(prefix="dd_tests_")
os.environ["DD_DATA_DIR"] = _TMP                     # must be set before the app is imported
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, BACKEND)

from fastapi.testclient import TestClient  # noqa: E402

import app as app_module  # noqa: E402
from engine import ocr as _ocr  # noqa: E402

_ocr.set_engine(None)   # deterministic tests: no real OCR engine unless a test installs one

H = {"X-DD": "1"}
ADMIN = ("admin1", "Admin-pass-1")


def new_client():
    return TestClient(app_module.app)


def login(client, username, password):
    r = client.post("/api/auth/login", json={"username": username, "password": password}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()["user"]


@pytest.fixture(scope="session")
def admin():
    """Signed-in administrator (creates the first account once per session)."""
    c = new_client()
    st = c.get("/api/auth/state").json()
    if st["setup_needed"]:
        r = c.post("/api/auth/setup", json={"username": ADMIN[0], "full_name": "Test Admin", "designation": "GM", "password": ADMIN[1]}, headers=H)
        assert r.status_code == 200, r.text
    else:
        login(c, *ADMIN)
    return c


def make_user(admin, username, role, password="Pass-word-1", name=None):
    r = admin.post("/api/users", json={"username": username, "full_name": name or username.title(), "role": role, "password": password}, headers=H)
    assert r.status_code == 200, r.text
    c = new_client()
    login(c, username, password)
    return c, r.json()


def make_project(client, code, **kw):
    body = {"code": code, "name": kw.pop("name", f"Project {code}"), **kw}
    r = client.post("/api/projects", json=body, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def pdf_bytes(text="Schedule B test page", pages=1):
    import fitz
    doc = fitz.open()
    for i in range(pages):
        pg = doc.new_page()
        pg.insert_text((72, 72), f"{text} – page {i + 1}")
    data = doc.tobytes()
    doc.close()
    return data


def xlsx_bytes(rows):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Abstract"
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def upload(client, pid, files, category="auto", revision=False):
    return client.post(f"/api/projects/{pid}/documents", files=[("files", f) for f in files],
                       data={"category": category, "revision": str(revision).lower()}, headers=H)


SAMPLE_AVAILABLE = os.path.isdir(os.environ.get("DD_SAMPLE_DIR") or os.path.join(BACKEND, "..", "..", "sample_data"))
