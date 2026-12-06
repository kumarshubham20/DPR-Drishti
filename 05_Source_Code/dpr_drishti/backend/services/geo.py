"""GIS highway intelligence: locations stated in the project documents, and whether they are consistent.

Rules (shown to users as well):
  * only coordinates written in the documents are placed on the map; nothing is derived from chainage;
  * the road alignment is not available, so no road line is drawn – a straight dashed reference line joins
    the documented start and end points and is labelled as such;
  * structures without coordinates are listed as "unlocated" with their chainage and source page;
  * consistency checks compare the order of located points along the start→end direction with the order of
    their chainages. This is approximate (a real road curves), so results are "Check", never "Error".
"""
from __future__ import annotations

import math
import re

LAT_RANGE, LON_RANGE = (6.0, 37.5), (68.0, 97.5)       # India bounding box
PAIR_NE = re.compile(r"(\d{1,2}\.\d{3,})\s*°?\s*([NS])\s*[,;]?\s*(?:and\s+)?(\d{2,3}\.\d{3,})\s*°?\s*([EW])")
PAIR_DMS = re.compile(r"(\d{1,2})\s*°\s*(\d{1,2})\s*['’′]\s*([\d.]+)\s*[\"”″]?\s*([NS])\s*[,;]?\s*(\d{2,3})\s*°\s*(\d{1,2})\s*['’′]\s*([\d.]+)\s*[\"”″]?\s*([EW])")
PAIR_TABLE = re.compile(r"(?<![\d.])(\d{1,2}\.\d{4,})\s+(\d{2,3}\.\d{4,})(?![\d.])")
CH = re.compile(r"\b(\d{1,3})\+(\d{3})\b")


def _ok(lat, lon):
    return LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]


def _km(s):
    m = CH.search(str(s or ""))
    return int(m.group(1)) + int(m.group(2)) / 1000 if m else None


def _fmt(k):
    return f"{int(k)}+{round((k - int(k)) * 1000):03d}" if k is not None else ""


def extract_points(pages: dict, issues: dict | None = None) -> list[dict]:
    """pages: {doc: {"text": [page text, ...]}} as stored with every analysis.

    issues (optional) collects coordinate-like text that was not placed: "invalid" (outside India / impossible
    degrees, from explicit N/E or DMS notation) and "repeated" (the same coordinates stated again elsewhere)."""
    pts, seen = [], set()
    for doc, d in pages.items():
        for pno, raw in enumerate(d.get("text", []), start=1):
            text = re.sub(r"[ \t]+", " ", raw or "")
            flat = re.sub(r"\s+", " ", text)
            found = []
            for m in PAIR_NE.finditer(flat):
                lat, lon = float(m.group(1)) * (-1 if m.group(2) == "S" else 1), float(m.group(3)) * (-1 if m.group(4) == "W" else 1)
                found.append((m.start(), m.end(), lat, lon, "decimal degrees with N/E"))
            for m in PAIR_DMS.finditer(flat):
                if max(int(m.group(2)), int(m.group(6))) >= 60 or max(float(m.group(3)), float(m.group(7))) >= 60:
                    if issues is not None:
                        issues.setdefault("invalid", []).append({"doc": doc, "page": pno, "text": m.group(0), "method": "degrees-minutes-seconds",
                                                                 "reason": "minutes or seconds of 60 or more"})
                    continue
                lat = int(m.group(1)) + int(m.group(2)) / 60 + float(m.group(3)) / 3600
                lon = int(m.group(5)) + int(m.group(6)) / 60 + float(m.group(7)) / 3600
                found.append((m.start(), m.end(), lat, lon, "degrees-minutes-seconds"))
            if re.search(r"latitude", flat, re.I) and re.search(r"longitude", flat, re.I):
                for m in PAIR_TABLE.finditer(flat):
                    if any(a <= m.start() < b for a, b, *_ in found):
                        continue
                    found.append((m.start(), m.end(), float(m.group(1)), float(m.group(2)), "latitude / longitude table columns"))
            for start, end, lat, lon, method in found:
                frag = flat[start:end]
                if not _ok(lat, lon):
                    if issues is not None and method != "latitude / longitude table columns":
                        issues.setdefault("invalid", []).append({
                            "doc": doc, "page": pno, "text": frag, "method": method,
                            "reason": "outside India / not valid degrees" + (" – latitude and longitude look swapped" if _ok(lon, lat) else "")})
                    continue
                k = (round(lat, 5), round(lon, 5))
                if k in seen:
                    if issues is not None:
                        issues.setdefault("repeated", []).append({"lat": round(lat, 6), "lon": round(lon, 6), "doc": doc, "page": pno,
                                                                   "text": frag, "first_key_coords": f"{k[0]:.5f},{k[1]:.5f}"})
                    continue
                seen.add(k)
                before, after = flat[max(0, start - 220):start], flat[end:end + 160]
                pt = {"lat": round(lat, 6), "lon": round(lon, 6), "doc": doc, "page": pno, "method": method,
                      "snippet": (before[-90:] + " ⟨" + flat[start:end] + "⟩ " + after[:90]).strip()}
                if method.startswith("latitude"):
                    idm = re.search(r"([A-Z]{2,5}-?\d{0,3})\s*$", before.strip())
                    nm = re.match(r"\s*([A-Za-z][A-Za-z .,&()/-]{2,60}?)\s+(\d{1,3}\+\d{3})", after)
                    pt["name"] = " ".join(x for x in ((idm.group(1) if idm else ""), (nm.group(1).strip() if nm else "")) if x) or "Location"
                    pt["chainage"] = _km(nm.group(2)) if nm else None
                    pt["kind"] = "survey" if re.search(r"survey|TMC|TVC|ATCC|\bOD\b", before + (pt["name"] or ""), re.I) else "location"
                    pt["chainage_source"] = "same table row" if nm else ""
                else:
                    pt["name"], pt["chainage"], pt["kind"], pt["chainage_source"] = "Location", None, "location", ""
                pts.append(pt)
            # "... start and end of the project is A and B respectively"
            se = [p for p in pts if p["doc"] == doc and p["page"] == pno and p["method"] != "latitude / longitude table columns"]
            if len(se) >= 2 and re.search(r"\bstar\w*\b.{0,40}\bend\b.{0,160}respectively", flat, re.I | re.S):
                se[-2].update(name="Project start", kind="project_limit")
                se[-1].update(name="Project end", kind="project_limit")
    for i, p in enumerate(pts, start=1):
        p["key"] = f"P{i:02d}:{p['lat']:.5f},{p['lon']:.5f}"
    return pts


def _xy(lat, lon, lat0):
    return (lon * 111.32 * math.cos(math.radians(lat0)), lat * 110.57)     # km, equirectangular


def consistency(points: list[dict], limits: tuple[float, float] | None) -> list[dict]:
    checks = []
    start = next((p for p in points if p["name"] == "Project start"), None)
    end = next((p for p in points if p["name"] == "Project end"), None)
    if limits:
        for p in points:
            if p.get("chainage") is not None and not (limits[0] - 0.001 <= p["chainage"] <= limits[1] + 0.001):
                checks.append({"key": p["key"], "point": p["name"], "status": "Check", "check": "Chainage within project limits",
                               "detail": f"{_fmt(p['chainage'])} is outside the project limits {_fmt(limits[0])}–{_fmt(limits[1])}",
                               "action": "Confirm whether this location is meant to be outside the project stretch."})
    if not (start and end and limits):
        checks.append({"key": None, "point": "–", "status": "Unable to Verify", "check": "Order of locations along the road",
                       "detail": "Needs the documented start and end coordinates and the project chainage limits.", "action": ""})
        return checks
    lat0 = (start["lat"] + end["lat"]) / 2
    sx, sy = _xy(start["lat"], start["lon"], lat0)
    ex, ey = _xy(end["lat"], end["lon"], lat0)
    L2 = (ex - sx) ** 2 + (ey - sy) ** 2
    span = limits[1] - limits[0]
    straight = math.sqrt(L2)
    pts = [p for p in points if p.get("chainage") is not None and p["kind"] != "project_limit"]
    for p in pts:
        px, py = _xy(p["lat"], p["lon"], lat0)
        t = ((px - sx) * (ex - sx) + (py - sy) * (ey - sy)) / L2
        p["along_fraction"] = round(t, 3)
        p["offset_km"] = round(abs((ex - sx) * (sy - py) - (sx - px) * (ey - sy)) / straight, 2)
        if p["offset_km"] > max(10.0, 0.25 * straight):
            checks.append({"key": p["key"], "point": p["name"], "status": "Check", "check": "Distance from the project corridor",
                           "detail": f"{p['offset_km']} km from the straight start–end line (corridor approx. {straight:.1f} km long)",
                           "action": "Check the coordinates – they may belong to another place or have swapped digits."})
    order = sorted(pts, key=lambda p: p["chainage"])
    for a, b in zip(order, order[1:]):
        if b["chainage"] - a["chainage"] < 0.5:
            continue
        if b["along_fraction"] < a["along_fraction"] - 0.02:
            gap = (a["along_fraction"] - b["along_fraction"]) * straight
            checks.append({"key": b["key"], "point": f"{a['name']} / {b['name']}", "status": "Check", "check": "Order of locations along the road",
                           "detail": f"{b['name']} ({_fmt(b['chainage'])}) has a higher chainage than {a['name']} ({_fmt(a['chainage'])}) "
                                     f"but lies about {gap:.1f} km nearer the start point.",
                           "action": "Check the chainage or the coordinates of one of the two locations."})
    if not any(c["check"] == "Order of locations along the road" for c in checks):
        checks.append({"key": None, "point": f"{len(order)} located points", "status": "Match", "check": "Order of locations along the road",
                       "detail": "Chainage order agrees with position along the start→end direction.", "action": ""})
    return checks


# ----------------------------------------------------------------------------- v3.1: alignment, imported GIS, validation
WINDOW_KM = 0.06          # structure matched to Schedule B by type family and chainage within 60 m (as elsewhere in the tool)
CORRIDOR_KM = 1.5         # a point further than this from a known alignment is flagged for checking
NEAR_DUP_KM = 0.025       # two different records closer than 25 m are flagged as possible duplicates
DOC_CATEGORY = {"project_limit": "project_limit", "survey": "survey", "location": "location"}


def _seg_km(p, a, b, lat0):
    """Distance in km from point p to segment a–b; all (lat, lon); equirectangular near lat0."""
    px, py = _xy(p[0], p[1], lat0)
    ax, ay = _xy(a[0], a[1], lat0)
    bx, by = _xy(b[0], b[1], lat0)
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def distance_to_alignment(lat: float, lon: float, lines: list[dict]) -> float | None:
    best = None
    for ln in lines:
        for part in ln["parts"]:
            for a, b in zip(part, part[1:]):
                d = _seg_km((lat, lon), a, b, lat)
                best = d if best is None or d < best else best
    return best


def along_km(lat: float, lon: float, lines: list[dict]) -> tuple[float, float] | None:
    """(distance along the alignment to the nearest point on it, offset from it) in km. Parts are taken in file order."""
    best, run = None, 0.0
    for ln in lines:
        for part in ln["parts"]:
            for a, b in zip(part, part[1:]):
                ax, ay = _xy(a[0], a[1], lat)
                bx, by = _xy(b[0], b[1], lat)
                px, py = _xy(lat, lon, lat)
                dx, dy = bx - ax, by - ay
                L2 = dx * dx + dy * dy
                t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
                off = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
                if best is None or off < best[1]:
                    best = (run + t * math.sqrt(L2), off)
                run += math.sqrt(L2)
    return best


def alignment_order_checks(points: list[dict], lines: list[dict], max_offset_km: float) -> list[dict]:
    """Chainage order compared with position along the imported alignment (points near it only)."""
    pts = []
    for p in points:
        if p.get("chainage") is None or p["kind"] == "project_limit":
            continue
        r = along_km(p["lat"], p["lon"], lines)
        if r and r[1] <= max_offset_km:
            p["along_km"] = round(r[0], 3)
            pts.append(p)
    order = sorted(pts, key=lambda p: p["chainage"])
    pairs = [(a, b) for a, b in zip(order, order[1:]) if b["chainage"] - a["chainage"] >= 0.5]
    if len(order) < 2:
        return [{"key": None, "point": "–", "status": "Unable to Verify", "check": "Order of locations along the alignment",
                 "detail": "Fewer than two located points with a chainage lie near the alignment.", "action": ""}]
    direction = 1 if sum(b["along_km"] - a["along_km"] for a, b in pairs) >= 0 else -1
    out = []
    for a, b in pairs:
        if (b["along_km"] - a["along_km"]) * direction < -0.2:
            out.append({"key": b["key"], "point": f"{a['name']} / {b['name']}", "status": "Check", "check": "Order of locations along the alignment",
                        "detail": f"{b['name']} ({_fmt(b['chainage'])}) has a higher chainage than {a['name']} ({_fmt(a['chainage'])}) "
                                  f"but lies {abs(b['along_km'] - a['along_km']):.1f} km earlier along the alignment.",
                        "action": "Check the chainage or the coordinates of one of the two locations."})
    if not out:
        out.append({"key": None, "point": f"{len(order)} points near the alignment", "status": "Match", "check": "Order of locations along the alignment",
                    "detail": "Chainage order agrees with position along the imported alignment.", "action": ""})
    return out


def coord_status(p: dict, flagged: set) -> None:
    a = (p.get("review") or {}).get("action")
    if a == "confirmed":
        p["coord_status"] = "Engineer-verified"
    elif a == "rejected":
        p["coord_status"] = "Rejected by engineer"
    else:
        p["coord_status"] = "Imported GIS" if p["source"] == "imported" else "Extracted from document"
    p["needs_verification"] = a == "uncertain" or (a not in ("confirmed", "rejected") and p["key"] in flagged)
    if p["source"] == "imported":
        p["type_verified"] = a == "confirmed"
        p["type_basis"] = ("confirmed by an engineer" if a == "confirmed" else "as stated in the imported file – not yet verified")
    else:
        p["type_verified"] = p["kind"] == "project_limit"
        p["type_basis"] = {"project_limit": "stated in the document as the project start / end",
                           "survey": "survey station named in the document table (not a structure)"}.get(p["kind"], "type not stated in the document")


def build(pages: dict, res: dict, layers: list[dict] | None = None, reviews: dict | None = None) -> dict:
    """layers: [{"id", "name", "source_note", "state", "uploaded_by", "uploaded_at", "parsed": gis_import.parse(...)}]
    reviews: latest decision per item key (points "P..", imported features "L{id}:F{n}", alignments "L{id}:alignment")."""
    from .gis_import import CATEGORY_LABEL, schedule_family   # local import: gis_import imports from this module

    reviews = reviews or {}
    issues: dict = {}
    points = extract_points(pages, issues)
    for p in points:
        p["source"], p["category"] = "document", DOC_CATEGORY.get(p["kind"], "location")
    lim = (res.get("extracted") or {}).get("project_limits") or ""
    m = re.findall(r"(\d{1,3})\+(\d{3})", str(lim))
    limits = (int(m[0][0]) + int(m[0][1]) / 1000, int(m[1][0]) + int(m[1][1]) / 1000) if len(m) >= 2 else None
    if limits:
        for p in points:
            if p["name"] == "Project start" and p.get("chainage") is None:
                p["chainage"], p["chainage_source"] = limits[0], "project limits stated in the analysis"
            if p["name"] == "Project end" and p.get("chainage") is None:
                p["chainage"], p["chainage_source"] = limits[1], "project limits stated in the analysis"

    # imported, verified GIS data (never derived from the documents)
    lines, imported, layer_out, rejected_features = [], [], [], []
    for L in layers or []:
        parsed = L["parsed"]
        akey = f"L{L['id']}:alignment"
        layer_out.append({"id": L["id"], "name": L["name"], "source_note": L["source_note"], "state": L["state"], "state_note": L.get("state_note", ""),
                          "uploaded_by": L.get("uploaded_by"), "uploaded_at": L.get("uploaded_at"), "counts": parsed["counts"],
                          "warnings": parsed["warnings"], "rejected": parsed["rejected"], "alignment_key": akey if parsed["lines"] else None,
                          "alignment_review": reviews.get(akey) if parsed["lines"] else None})
        if L["state"] != "active":
            continue
        rejected_features += [{**r, "layer": L["name"]} for r in parsed["rejected"]]
        for ln in parsed["lines"]:
            lines.append({**ln, "layer_id": L["id"], "layer": L["name"], "key": akey, "source_note": L["source_note"]})
        for pt in parsed["points"]:
            cat = pt["category"]
            imported.append({"key": f"L{L['id']}:F{pt['index']}", "lat": pt["lat"], "lon": pt["lon"],
                             "name": pt["name"] or pt["structure_id"] or CATEGORY_LABEL[cat], "structure_id": pt["structure_id"],
                             "type_stated": pt["type_stated"], "kind": cat, "category": cat, "chainage": pt["chainage"],
                             "chainage_source": "property of the imported feature" if pt["chainage"] is not None else "",
                             "source": "imported", "layer_id": L["id"], "layer": L["name"], "feature_index": pt["index"],
                             "doc": None, "page": None, "method": "imported GeoJSON (WGS84)", "snippet": pt["description"],
                             "source_note": L["source_note"]})

    # one alignment is used for checks: the newest active one an engineer has not rejected
    usable = [ln for ln in lines if (reviews.get(ln["key"]) or {}).get("action") != "rejected"]
    if usable:
        newest = max(ln["layer_id"] for ln in usable)
        usable = [ln for ln in usable if ln["layer_id"] == newest]
    for ln in lines:
        a = (reviews.get(ln["key"]) or {}).get("action")
        ln["status"] = {"confirmed": "Engineer-verified alignment", "rejected": "Rejected by engineer"}.get(a, "Imported alignment – not yet verified")
        ln["used_for_checks"] = ln in usable

    # imported structures ↔ Schedule B (type family and chainage)
    sched = [s for s in res.get("tables", {}).get("structures", []) if "Schedule B" in (s.get("doc") or "")]
    matched = set()
    struct_checks = []
    for p in imported:
        if p["category"] not in ("bridge", "culvert", "structure") or p["chainage"] is None:
            continue
        best = None
        for j, s in enumerate(sched):
            k = _km(s.get("chainage"))
            if k is None or schedule_family(s["kind"]) != p["category"] or abs(k - p["chainage"]) > WINDOW_KM:
                continue
            if best is None or abs(k - p["chainage"]) < abs(_km(sched[best]["chainage"]) - p["chainage"]):
                best = j
        if best is None:
            p["schedule_b"] = None
            struct_checks.append({"key": p["key"], "point": p["name"], "status": "Check", "check": "Imported structure in Schedule B",
                                  "detail": f"No {CATEGORY_LABEL[p['category']].lower()} within {round(WINDOW_KM * 1000)} m of {_fmt(p['chainage'])} in Schedule B.",
                                  "action": "Check the type and chainage in the imported file against Schedule B."})
        else:
            matched.add(best)
            p["schedule_b"] = sched[best]

    allp = points + imported
    for p in allp:
        p["review"] = reviews.get(p["key"])
    live = [p for p in allp if (p.get("review") or {}).get("action") != "rejected"]
    checks = consistency(live, limits)
    if usable:
        checks = [c for c in checks if c["check"] not in ("Distance from the project corridor", "Order of locations along the road")]
        checks += alignment_order_checks(live, usable, CORRIDOR_KM)
        for p in live:
            d = distance_to_alignment(p["lat"], p["lon"], usable)
            p["alignment_offset_km"] = round(d, 3) if d is not None else None
            if d is not None and d > CORRIDOR_KM:
                checks.append({"key": p["key"], "point": p["name"], "status": "Check", "check": "Distance from the alignment",
                               "detail": f"{d:.2f} km from the {usable[0]['status'].lower()} ({usable[0]['layer']}); limit {CORRIDOR_KM} km.",
                               "action": "Check the coordinates – they may belong to another place, or the alignment file may be incomplete."})
    checks += struct_checks
    # possible duplicates: different records at (nearly) the same place
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            if a["kind"] == "chainage" or b["kind"] == "chainage":
                continue
            d = math.hypot(*(x - y for x, y in zip(_xy(a["lat"], a["lon"], a["lat"]), _xy(b["lat"], b["lon"], a["lat"]))))
            if d <= NEAR_DUP_KM:
                checks.append({"key": b["key"], "point": f"{a['name']} / {b['name']}", "status": "Check", "check": "Possible duplicate location",
                               "detail": f"{a['name']} and {b['name']} are {round(d * 1000)} m apart.",
                               "action": "Confirm whether these are two records of the same place."})
    flagged = {c["key"] for c in checks if c["status"] == "Check" and c["key"]}
    for p in allp:
        coord_status(p, flagged)

    unlocated = [{"kind": s["kind"], "family": schedule_family(s["kind"]), "chainage": s["chainage"], "doc": s["doc"], "page": s["page"],
                  "spans": s.get("spans")} for j, s in enumerate(sched) if j not in matched]
    lat_all = [p["lat"] for p in allp] + [v[0] for ln in lines for part in ln["parts"] for v in part]
    lon_all = [p["lon"] for p in allp] + [v[1] for ln in lines for part in ln["parts"] for v in part]
    alignment_msg = ("An alignment from imported GIS data is shown." if usable else
                     "Highway alignment unavailable: the documents contain no alignment coordinates and no verified GIS alignment "
                     "has been imported. Survey points are never joined into an assumed road line.")
    return {"points": allp, "checks": checks, "limits": [_fmt(limits[0]), _fmt(limits[1])] if limits else None,
            "alignment": {"available": bool(usable), "lines": lines, "message": alignment_msg},
            "layers": layer_out, "unlocated_structures": unlocated,
            "issues": {"invalid": issues.get("invalid", []), "repeated": issues.get("repeated", []), "rejected_features": rejected_features,
                       "missing_coordinates": len(unlocated)},
            "categories": CATEGORY_LABEL,
            "bbox": [min(lat_all), min(lon_all), max(lat_all), max(lon_all)] if lat_all else None,
            "notes": ["Only coordinates written in the documents or imported from a GIS file are shown. None are calculated from chainage.",
                      alignment_msg if not usable else "The alignment comes from an imported GIS file; its status (imported / engineer-verified) is shown with it.",
                      "Without an alignment, the dashed line joins the documented start and end points and is NOT the road.",
                      f"{len(unlocated)} structures from Schedule B have a chainage but no coordinates – listed as unlocated, not placed on the map.",
                      "A location's type is shown as stated by its source; a survey station is never presented as a bridge or culvert."]}
