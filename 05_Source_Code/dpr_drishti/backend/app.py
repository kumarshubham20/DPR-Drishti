"""DPR Drishti – local web server (FastAPI).

Run:  python app.py              (opens http://127.0.0.1:8000)
      python app.py --no-browser
"""
from __future__ import annotations

import os
import sys
import threading
import time
import webbrowser

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core.config import FRONT, VERSION, tile_origins  # noqa: E402
from core.db import init_db  # noqa: E402
from routers import admin, auth, dashboard, intel, projects, references, runs  # noqa: E402
from services.analysis import import_legacy_runs  # noqa: E402

app = FastAPI(title="DPR Drishti", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None)
MUTATING = {"POST", "PUT", "PATCH", "DELETE"}
TILE_SRC = " ".join(tile_origins())          # map tile hosts (GIS basemap) – images only


@app.middleware("http")
async def guard(request: Request, call_next):
    # CSRF: a cross-site form cannot set custom headers, so state-changing API calls must carry X-DD.
    if request.method in MUTATING and request.url.path.startswith("/api/") and request.headers.get("x-dd") != "1":
        return JSONResponse({"detail": "Request blocked (missing X-DD header)"}, status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    path = request.url.path
    if path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    elif path == "/" or path.endswith(".html"):
        # the page names versioned scripts (?v=N); revalidate it so an upgrade is picked up at once
        resp.headers.setdefault("Cache-Control", "no-cache")
    # Content-Security-Policy: defence in depth against injected script. The application never uses
    # inline scripts; the printable reports only need an inline "Print" button.
    if not resp.headers.get("content-type", "").startswith("text/html"):
        pass                                   # PDFs, images, JSON, downloads: leave the browser viewers alone
    elif path.startswith("/api/"):
        resp.headers.setdefault("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                                "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
    else:
        resp.headers.setdefault("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                f"img-src 'self' data: blob: {TILE_SRC}; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'")
    return resp


for r in (auth, projects, runs, references, dashboard, admin, intel):
    app.include_router(r.router)


@app.get("/api/health")
def health():
    return {"ok": True, "version": VERSION, "time": time.time()}


init_db()
import_legacy_runs()
app.mount("/", StaticFiles(directory=FRONT, html=True), name="frontend")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
