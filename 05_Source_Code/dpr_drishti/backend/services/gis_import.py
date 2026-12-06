"""Import of verified GIS data (GeoJSON) for the GIS highway intelligence view.

What is accepted
  * GeoJSON (RFC 7946): a FeatureCollection, a single Feature or a bare geometry, in WGS84 longitude/latitude degrees.
    A "crs" member naming anything other than WGS84 / CRS84 / EPSG:4326 is refused: nothing is re-projected.
  * LineString / MultiLineString features are the highway alignment.
  * Point features are structures, survey locations, chainage markers (km posts) or project start / end,
    according to their "type" (or "kind" / "category") property.

What is never done
  * No coordinate is invented, repaired, snapped or re-ordered. A feature with any invalid position is refused as
    a whole and listed with the reason; the file itself is stored unchanged.
  * No chainage is turned into a position and no position into a chainage: chainage is taken only from a
    property of the feature.
  * A structure type taken from the file stays "as stated in the imported file" until an engineer confirms it.
"""
from __future__ import annotations

import json
import math
import re

from .geo import CH, _ok

MAX_BYTES = 5 * 1024 ** 2
MAX_FEATURES = 5000
MAX_VERTICES = 200_000
WGS84 = re.compile(r"(CRS84|EPSG:+4326|WGS\s*84)", re.I)
GAP_KM = 5.0                    # consecutive alignment vertices further apart than this are reported

CATEGORIES = ("project_limit", "bridge", "culvert", "survey", "structure", "chainage", "location")
CATEGORY_LABEL = {"project_limit": "Project start / end", "bridge": "Bridge", "culvert": "Culvert", "survey": "Survey location",
                  "structure": "Other engineering structure", "chainage": "Chainage marker", "location": "Location"}


def category(type_text: str) -> str:
    t = (type_text or "").strip()
    if not t:
        return "location"
    if re.search(r"\b(project\s*)?(start|end)\b|project\s*limit|\bbegin", t, re.I):
        return "project_limit"
    if re.search(r"km\s*-?\s*(post|stone)|chainage|milestone|kilomet(re|er)\s*stone", t, re.I):
        return "chainage"
    if re.search(r"culvert|\bbox\b|\bpipe\b|\bhpc\b|syphon|siphon", t, re.I):
        return "culvert"
    if re.search(r"bridge|\bROB\b|\bRUB\b|viaduct", t, re.I):
        return "bridge"
    if re.search(r"survey|\bTMC\b|\bTVC\b|\bATCC\b|\bOD\b|bench\s*mark|\bBM\b|\bGCP\b|traffic\s*count|control\s*point", t, re.I):
        return "survey"
    return "structure"


def schedule_family(kind: str) -> str:
    """Schedule B structure kind (e.g. MINOR_BRIDGE, BOX_CULVERT) → marker family."""
    k = (kind or "").upper()
    if "CULVERT" in k or "SYPHON" in k:
        return "culvert"
    if "BRIDGE" in k or k in ("ROB", "RUB"):
        return "bridge"
    return "structure"


def parse_chainage(v) -> tuple[float | None, str]:
    """Chainage from a property: '123+450' or a number of km. Returns (km, problem)."""
    if v is None or v == "":
        return None, ""
    if isinstance(v, bool):
        return None, "chainage is not a number or km+m value"
    if isinstance(v, (int, float)):
        return (float(v), "") if math.isfinite(v) and 0 <= v < 10000 else (None, "chainage out of range")
    s = str(v).strip()
    m = CH.search(s)
    if m:
        return int(m.group(1)) + int(m.group(2)) / 1000, ""
    try:
        f = float(s)
        return (f, "") if 0 <= f < 10000 else (None, "chainage out of range")
    except ValueError:
        return None, f"chainage '{s[:20]}' is not in km+m form"


def _pos_problem(c) -> str:
    if not isinstance(c, (list, tuple)) or len(c) < 2:
        return "position is not a [longitude, latitude] pair"
    lon, lat = c[0], c[1]
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in (lon, lat)):
        return "coordinates are not numbers"
    if not (math.isfinite(lon) and math.isfinite(lat)):
        return "coordinates are not finite numbers"
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return "not valid WGS84 degrees (projected coordinates such as UTM metres are not accepted)"
    if not _ok(lat, lon):
        if _ok(lon, lat):
            return "longitude and latitude look swapped (GeoJSON order is longitude, latitude)"
        return "outside India"
    return ""


def _km_between(a, b) -> float:
    (lon1, lat1), (lon2, lat2) = a[:2], b[:2]
    kx = 111.32 * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot((lon2 - lon1) * kx, (lat2 - lat1) * 110.57)


def _text(props: dict, *names, limit=120) -> str:
    for n in names:
        for k, v in props.items():
            if k.lower() == n and v not in (None, ""):
                return str(v).strip()[:limit]
    return ""


def parse(raw: bytes) -> dict:
    """Validate a GeoJSON file. Raises ValueError for a file that cannot be used at all.

    Returns {"lines": [...], "points": [...], "rejected": [...], "warnings": [...], "counts": {...}}.
    Lines and points keep the file's feature index so every record can be traced back to the file."""
    if len(raw) > MAX_BYTES:
        raise ValueError(f"The file is larger than {MAX_BYTES // 1024 ** 2} MB")
    try:
        obj = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"Not a readable GeoJSON file ({type(e).__name__})") from None
    if not isinstance(obj, dict) or "type" not in obj:
        raise ValueError("Not a GeoJSON object (no \"type\")")
    crs = obj.get("crs")
    if crs:
        name = json.dumps(crs)
        if not WGS84.search(name):
            raise ValueError("The file declares a coordinate system other than WGS84 longitude/latitude. "
                             "Export it in WGS84 (EPSG:4326); nothing is re-projected here.")
    t = obj["type"]
    if t == "FeatureCollection":
        feats = obj.get("features")
        if not isinstance(feats, list):
            raise ValueError("FeatureCollection without a \"features\" list")
    elif t == "Feature":
        feats = [obj]
    elif t in ("Point", "LineString", "MultiLineString", "MultiPoint", "Polygon", "MultiPolygon", "GeometryCollection"):
        feats = [{"type": "Feature", "geometry": obj, "properties": {}}]
    else:
        raise ValueError(f"Unknown GeoJSON type \"{str(t)[:30]}\"")
    if len(feats) > MAX_FEATURES:
        raise ValueError(f"More than {MAX_FEATURES} features")

    lines, points, rejected, warnings = [], [], [], []
    vertices = 0
    for i, f in enumerate(feats):
        if not isinstance(f, dict):
            rejected.append({"index": i, "name": "", "reason": "not a GeoJSON feature"})
            continue
        props = f.get("properties") if isinstance(f.get("properties"), dict) else {}
        name = _text(props, "name", "title", "label")
        sid = _text(props, "structure_id", "id", "ref", "code", limit=40)
        g = f.get("geometry")
        if not isinstance(g, dict):
            rejected.append({"index": i, "name": name or sid, "reason": "no geometry – missing coordinates"})
            continue
        gt = g.get("type")
        coords = g.get("coordinates")
        if gt == "Point":
            prob = _pos_problem(coords)
            if prob:
                rejected.append({"index": i, "name": name or sid, "reason": prob})
                continue
            typ = _text(props, "type", "kind", "category", "structure_type", limit=60)
            ch, chp = parse_chainage(next((props[k] for k in props if k.lower() in ("chainage", "ch", "km")), None))
            if chp:
                warnings.append(f"Feature {i} ({name or sid or 'point'}): {chp} – chainage left empty")
            points.append({"index": i, "lon": round(float(coords[0]), 7), "lat": round(float(coords[1]), 7), "name": name,
                           "structure_id": sid, "type_stated": typ, "category": category(typ or name),
                           "chainage": ch, "description": _text(props, "description", "remarks", "note", limit=300)})
        elif gt in ("LineString", "MultiLineString"):
            parts = [coords] if gt == "LineString" else (coords if isinstance(coords, list) else None)
            if not parts or any(not isinstance(p, list) or len(p) < 2 for p in parts):
                rejected.append({"index": i, "name": name, "reason": "a line needs at least two positions"})
                continue
            bad = next(((j, _pos_problem(c)) for p in parts for j, c in enumerate(p) if _pos_problem(c)), None)
            if bad:
                rejected.append({"index": i, "name": name, "reason": f"vertex {bad[0] + 1}: {bad[1]} – the whole line was refused"})
                continue
            vertices += sum(len(p) for p in parts)
            if vertices > MAX_VERTICES:
                raise ValueError(f"More than {MAX_VERTICES} line vertices")
            for p in parts:
                for j in range(len(p) - 1):
                    d = _km_between(p[j], p[j + 1])
                    if d > GAP_KM:
                        warnings.append(f"Line {i} ({name or 'alignment'}): {d:.1f} km between vertices {j + 1} and {j + 2} – "
                                        "check for a missing section or a wrong vertex")
            ch_from, p1 = parse_chainage(next((props[k] for k in props if k.lower() in ("chainage_from", "from", "start_chainage")), None))
            ch_to, p2 = parse_chainage(next((props[k] for k in props if k.lower() in ("chainage_to", "to", "end_chainage")), None))
            for prob in (p1, p2):
                if prob:
                    warnings.append(f"Line {i} ({name or 'alignment'}): {prob}")
            lines.append({"index": i, "name": name or "Alignment", "parts": [[[round(float(c[1]), 7), round(float(c[0]), 7)] for c in p] for p in parts],
                          "chainage_from": ch_from, "chainage_to": ch_to,
                          "length_km": round(sum(_km_between(p[j], p[j + 1]) for p in parts for j in range(len(p) - 1)), 3)})
        else:
            rejected.append({"index": i, "name": name or sid, "reason": f"geometry type {str(gt)[:20]} is not used (Point and LineString only)"})
    seen = {}
    for p in points:
        if p["structure_id"]:
            if p["structure_id"].lower() in seen:
                warnings.append(f"Structure ID {p['structure_id']} appears more than once (features {seen[p['structure_id'].lower()]} and {p['index']})")
            seen.setdefault(p["structure_id"].lower(), p["index"])
    if not lines and not points:
        raise ValueError("No usable feature in the file" + (f" – {len(rejected)} refused, first: {rejected[0]['reason']}" if rejected else ""))
    return {"lines": lines, "points": points, "rejected": rejected, "warnings": warnings[:200],
            "counts": {"features": len(feats), "lines": len(lines), "points": len(points), "rejected": len(rejected)}}
