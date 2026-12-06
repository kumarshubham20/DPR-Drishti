"""Paths and limits. Everything lives under dpr_drishti/data, so the app stays portable (unzip and run)."""
from __future__ import annotations

import os

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ROOT = os.path.abspath(os.path.join(BACKEND, ".."))
DATA_ROOT = os.environ.get("DD_DATA_DIR") or os.path.join(ROOT, "data")
RUNS_DIR = os.path.join(DATA_ROOT, "runs")
PROJECTS_DIR = os.path.join(DATA_ROOT, "projects")
REFS_DIR = os.path.join(DATA_ROOT, "references")
BACKUP_DIR = os.path.join(DATA_ROOT, "backups")
DB_PATH = os.path.join(DATA_ROOT, "drishti.db")
FRONT = os.path.join(ROOT, "frontend")
SAMPLE = os.environ.get("DD_SAMPLE_DIR") or os.path.abspath(os.path.join(ROOT, "..", "sample_data"))
RULEBOOK = os.path.join(BACKEND, "engine", "rulebook.json")

for _d in (RUNS_DIR, PROJECTS_DIR, REFS_DIR, BACKUP_DIR):
    os.makedirs(_d, exist_ok=True)

VERSION = "3.2"
SESSION_HOURS = 12
MAX_ZIP_MEMBERS = 500
MAX_EXTRACT_BYTES = 4 * 1024 ** 3        # per upload batch: guards against zip bombs
MAX_FILE_BYTES = 1024 ** 3               # 1 GB per single file
MAX_REF_FILE_BYTES = 200 * 1024 ** 2     # reference documents

ANALYSABLE = (".pdf", ".xlsx", ".xlsm")
# stored in the project collection but not analysed (shown as "stored – format not analysed")
STORE_ONLY = (".docx", ".doc", ".pptx", ".ppt", ".xls", ".csv", ".txt", ".dwg", ".dxf", ".jpg", ".jpeg", ".png", ".tif", ".tiff")

ROLES = ("admin", "engineer", "reviewer")
PROJECT_STATUSES = ("Draft", "Active", "Under Review", "Completed", "On Hold")
PROJECT_CATEGORIES = ("Widening / upgradation", "Greenfield", "Bypass", "Bridge / structure", "Expressway", "Other")
DOC_CATEGORIES = ("DPR Report", "Technical Schedule", "GAD", "Engineering Drawing", "BOQ", "Cost Estimate",
                  "Survey Report", "Investigation Report", "Supporting Document")
REF_CATEGORIES = ("IRC Code", "MoRTH Specification", "NHAI Circular", "Ministry Circular", "Other verified document")
REVIEW_STATUSES = ("Pending officer review", "Accepted", "Modified", "Rejected", "Resolved", "Uncertain")

# ----------------------------------------------------------------------------- GIS basemap (v3.1)
# Road map: OpenStreetMap's standard tiles by default (attribution required; light use only, see
# https://operations.osmfoundation.org/policies/tiles/). Set DD_MAP_TILES=off to work fully offline, or to another
# https://…/{z}/{x}/{y}.png service you are licensed to use. Satellite imagery is shown only when DD_SATELLITE_TILES
# (and its attribution) is configured: no imagery provider is assumed.
import re as _re  # noqa: E402
from urllib.parse import urlparse as _urlparse  # noqa: E402

_OSM = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


def _tile_url(v: str) -> str:
    v = (v or "").strip()
    if not v or v.lower() == "off":
        return ""
    if not (v.startswith("https://") and all(t in v for t in ("{z}", "{x}", "{y}"))) or _re.search(r"[\s\"'<>]", v):
        return ""
    return v


def map_config() -> dict:
    road = _tile_url(os.environ.get("DD_MAP_TILES", _OSM))
    sat = _tile_url(os.environ.get("DD_SATELLITE_TILES", ""))
    sat_attr = os.environ.get("DD_SATELLITE_ATTRIBUTION", "").strip()[:200]
    return {
        "road": {"url": road, "attribution": os.environ.get("DD_MAP_ATTRIBUTION", "© OpenStreetMap contributors").strip()[:200],
                 "attribution_url": "https://www.openstreetmap.org/copyright" if road == _OSM else "", "max_zoom": 19} if road else None,
        "satellite": {"url": sat, "attribution": sat_attr or "Imagery provider (set DD_SATELLITE_ATTRIBUTION)", "max_zoom": 19} if sat else None,
        "note": "Map tiles are fetched from the tile service named in the attribution; only the map area being viewed is requested. "
                "Documents and coordinates are never sent.",
    }


def tile_origins() -> list[str]:
    out = []
    for v in (os.environ.get("DD_MAP_TILES", _OSM), os.environ.get("DD_SATELLITE_TILES", "")):
        u = _tile_url(v)
        if u:
            p = _urlparse(u.replace("{s}", "a"))
            host = p.netloc.replace("{s}.", "*.")
            out.append(f"https://{host}")
    return out
