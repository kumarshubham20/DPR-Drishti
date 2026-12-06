"""v3.1 GIS highway intelligence: coordinate validation, GeoJSON import, alignment checks, linked records, API rules.

Fixtures are small synthetic files built here (clearly labelled test data, not NHAI data). Coordinates near NH-753B
are used only so that they fall inside India; the "alignment" below is a test polyline, not a real road."""
import json
import time

import pymupdf
import pytest

from conftest import H, make_project, make_user, new_client, upload

from core import config
from services import geo, gis_import

START, END = (21.533542, 73.833283), (21.638367, 73.367392)
LINE = [[73.833283, 21.533542], [73.70, 21.57], [73.60, 21.60], [73.45, 21.61], [73.367392, 21.638367]]   # lon, lat (test only)


def fc(*features):
    return json.dumps({"type": "FeatureCollection", "features": list(features)}).encode()


def feat(geom_type, coords, **props):
    return {"type": "Feature", "properties": props, "geometry": {"type": geom_type, "coordinates": coords} if coords is not None else None}


# ----------------------------------------------------------------------------- GeoJSON validation
def test_import_accepts_valid_and_refuses_invalid_features_individually():
    out = gis_import.parse(fc(
        feat("LineString", LINE, name="Test alignment", chainage_from="116+670", chainage_to="172+900"),
        feat("Point", [73.70, 21.57], type="Minor bridge", structure_id="BR-1", chainage="130+600"),
        feat("Point", [21.57, 73.70], type="Bridge", name="swapped"),
        feat("Point", [-0.12, 51.5], type="Bridge", name="London"),
        feat("Point", [500000, 2380000], type="Culvert", name="UTM metres"),
        feat("Point", None, type="Culvert", name="no geometry"),
        feat("Polygon", [[[73.7, 21.5], [73.8, 21.5], [73.8, 21.6], [73.7, 21.5]]], name="area"),
        feat("LineString", [[73.7, 21.5], [21.5, 73.7]], name="half-bad line"),
    ))
    assert out["counts"] == {"features": 8, "lines": 1, "points": 1, "rejected": 6}
    reasons = " | ".join(r["reason"] for r in out["rejected"])
    for words in ("swapped", "outside India", "not valid WGS84", "missing coordinates", "Point and LineString only", "whole line was refused"):
        assert words in reasons, words
    p = out["points"][0]
    assert p["category"] == "bridge" and p["chainage"] == pytest.approx(130.6) and p["structure_id"] == "BR-1"
    ln = out["lines"][0]
    assert ln["parts"][0][0] == [21.533542, 73.833283]                  # stored lat, lon – exactly the file's values
    assert ln["chainage_from"] == pytest.approx(116.67)


def test_import_refuses_unusable_files():
    for raw in (b"not json", b"[]", json.dumps({"type": "FeatureCollection"}).encode(),
                json.dumps({"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:32643"}}, "features": []}).encode(),
                fc(feat("Point", [0, 0])), b"x" * (gis_import.MAX_BYTES + 1)):
        with pytest.raises(ValueError):
            gis_import.parse(raw)
    ok = json.dumps({"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
                     "features": [feat("Point", [73.7, 21.57])]}).encode()
    assert gis_import.parse(ok)["counts"]["points"] == 1


def test_import_warnings_gaps_duplicate_ids_and_bad_chainage():
    out = gis_import.parse(fc(feat("LineString", [[73.0, 21.5], [73.5, 21.5]]),
                              feat("Point", [73.1, 21.5], type="culvert", structure_id="C1", chainage="12-300"),
                              feat("Point", [73.2, 21.5], type="culvert", structure_id="c1")))
    w = " | ".join(out["warnings"])
    assert "km between vertices 1 and 2" in w and "appears more than once" in w and "km+m form" in w
    assert out["points"][0]["chainage"] is None                          # never guessed


def test_category_never_turns_survey_into_structure():
    assert gis_import.category("TMC survey station") == "survey"
    assert gis_import.category("Box culvert") == "culvert" and gis_import.category("Minor bridge") == "bridge"
    assert gis_import.category("VUP") == "structure" and gis_import.category("km post") == "chainage"
    assert gis_import.category("") == "location"


# ----------------------------------------------------------------------------- document coordinates
def test_invalid_and_repeated_document_coordinates_are_reported_not_placed():
    pages = {"a.pdf": {"text": ["Start of project 21.533542° N 73.833283° E and end 51.638367° N 73.367392° E respectively.",
                                "Again: 21.533542° N 73.833283° E", "Bad DMS 21° 75' 10\" N 73° 20' 05\" E"]}}
    issues = {}
    pts = geo.extract_points(pages, issues)
    assert len(pts) == 1 and pts[0]["lat"] == START[0]
    assert {i["reason"].split(" –")[0] for i in issues["invalid"]} == {"outside India / not valid degrees", "minutes or seconds of 60 or more"}
    assert issues["repeated"][0]["page"] == 2


def _layer(i, parsed, state="active"):
    return {"id": i, "name": f"test{i}.geojson", "source_note": "synthetic test", "state": state, "parsed": parsed}


def _res(structs=()):
    return {"extracted": {"project_limits": "116+670 to 172+900"},
            "tables": {"structures": [{"kind": k, "chainage": c, "doc": "Schedule B test.pdf", "page": 3, "spans": "1x20"} for k, c in structs]}}


PAGES = {"s.pdf": {"text": ["Latitude and longitude of start and end of the project is 21.533542° N 73.833283° E and "
                            "21.638367° N 73.367392° E respectively.",
                            "Survey Latitude Longitude TMC-1 21.600000 73.600000 Fulvadi Chokdi 150+000 "
                            "TMC-2 21.610000 73.450000 Netrang Road 160+000 TMC-3 21.900000 73.600000 Far Place 155+000"]}}


def test_without_alignment_nothing_is_joined_and_structures_stay_unlocated():
    g = geo.build(PAGES, _res([("MINOR_BRIDGE", "130+600"), ("BOX_CULVERT", "140+000")]))
    assert g["alignment"]["available"] is False and g["alignment"]["lines"] == []
    assert "unavailable" in g["alignment"]["message"]
    assert len(g["unlocated_structures"]) == 2                          # chainage only → never placed
    assert all(p["source"] == "document" for p in g["points"])
    assert {p["coord_status"] for p in g["points"]} == {"Extracted from document"}
    sv = next(p for p in g["points"] if p["name"].startswith("TMC-1"))
    assert sv["category"] == "survey" and sv["type_verified"] is False and "not a structure" in sv["type_basis"]


def test_alignment_corridor_order_schedule_match_and_statuses():
    parsed = gis_import.parse(fc(feat("LineString", LINE, name="Test alignment"),
                                 feat("Point", [73.70, 21.57], type="Minor bridge", structure_id="BR-1", chainage="130+600"),
                                 feat("Point", [73.65, 21.585], type="Box culvert", structure_id="CV-9", chainage="145+000"),
                                 feat("Point", [73.600100, 21.600100], type="VUP", structure_id="V-1", chainage="150+020")))
    rv = {"L1:F1": {"action": "confirmed", "history": []}, "L1:alignment": {"action": "confirmed", "history": []}}
    g = geo.build(PAGES, _res([("MINOR_BRIDGE", "130+575"), ("BOX_CULVERT", "140+000")]), [_layer(1, parsed)], rv)
    assert g["alignment"]["available"] is True and g["alignment"]["lines"][0]["status"] == "Engineer-verified alignment"
    by = {p.get("structure_id") or p["name"]: p for p in g["points"]}
    assert by["BR-1"]["schedule_b"]["chainage"] == "130+575" and by["BR-1"]["coord_status"] == "Engineer-verified" and by["BR-1"]["type_verified"]
    assert by["CV-9"]["schedule_b"] is None and by["CV-9"]["type_verified"] is False and by["CV-9"]["needs_verification"]
    assert [u["chainage"] for u in g["unlocated_structures"]] == ["140+000"]   # the matched bridge is now located
    checks = {(c["check"], c["point"].split(" ")[0]) for c in g["checks"] if c["status"] == "Check"}
    assert ("Distance from the alignment", "TMC-3") in checks                   # 30 km off the line
    assert ("Imported structure in Schedule B", "CV-9") in checks
    assert any(c[0] == "Possible duplicate location" for c in checks)          # V-1 is ~15 m from TMC-1
    assert not any(c["check"] == "Order of locations along the road" for c in g["checks"])   # straight-line check replaced
    assert any(c["check"] == "Order of locations along the alignment" for c in g["checks"])


def test_rejected_alignment_is_not_used_and_withdrawn_layer_is_ignored():
    parsed = gis_import.parse(fc(feat("LineString", LINE)))
    g = geo.build(PAGES, _res(), [_layer(1, parsed)], {"L1:alignment": {"action": "rejected", "history": []}})
    assert g["alignment"]["available"] is False and g["alignment"]["lines"][0]["status"] == "Rejected by engineer"
    g2 = geo.build(PAGES, _res(), [_layer(2, parsed, state="withdrawn")])
    assert g2["alignment"]["lines"] == [] and g2["layers"][0]["state"] == "withdrawn"


def test_map_config_and_offline_switch(monkeypatch):
    c = config.map_config()
    assert c["road"]["url"].startswith("https://tile.openstreetmap.org/") and "OpenStreetMap" in c["road"]["attribution"]
    assert c["satellite"] is None                                        # no imagery provider assumed
    monkeypatch.setenv("DD_MAP_TILES", "off")
    assert config.map_config()["road"] is None and config.tile_origins() == []
    monkeypatch.setenv("DD_MAP_TILES", "javascript:alert(1)/{z}/{x}/{y}")
    assert config.map_config()["road"] is None
    monkeypatch.setenv("DD_SATELLITE_TILES", "https://imagery.example/{z}/{y}/{x}.jpg")
    assert config.map_config()["satellite"]["url"].startswith("https://imagery.example/")


# ----------------------------------------------------------------------------- API
def _wait(client, rid, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = client.get(f"/api/runs/{rid}").json()
        if r["status"] != "running":
            return r
        time.sleep(0.5)
    raise AssertionError("analysis did not finish")


def _coord_pdf():
    doc = pymupdf.open()
    pg = doc.new_page()
    y = 72
    for line in ("Schedule A test document (synthetic)",
                 "Latitude and longitude of start and end of the project is 21.533542 N 73.833283 E and",
                 "21.638367 N 73.367392 E respectively.",
                 "Survey Location Chainage Latitude Longitude",
                 "TMC-1 21.600000 73.600000 Test Chokdi 150+000"):
        pg.insert_text((50, y), line)
        y += 16
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture(scope="module")
def gis(admin):
    eng, _ = make_user(admin, "eng_gis", "engineer")
    rev, rev_user = make_user(admin, "rev_gis", "reviewer")
    out_c, _ = make_user(admin, "out_gis", "engineer")
    pid = make_project(eng, "GIS-TEST", member_ids=[rev_user["id"]])["id"]
    assert upload(eng, pid, [("Schedule A test.pdf", _coord_pdf(), "application/pdf")]).status_code == 200
    rid = eng.post(f"/api/projects/{pid}/analyses", headers=H).json()["id"]
    assert _wait(eng, rid)["status"] == "done"
    return {"pid": pid, "rid": rid, "eng": eng, "rev": rev, "out": out_c}


def _imp(client, rid, raw, note="Synthetic test alignment for automated tests", decl="yes", name="test.geojson", headers=H):
    return client.post(f"/api/runs/{rid}/gis/layers", files={"file": (name, raw, "application/geo+json")},
                       data={"source_note": note, "declaration": decl}, headers=headers)


def test_api_gis_document_points_and_config(gis):
    g = gis["eng"].get(f"/api/runs/{gis['rid']}/gis").json()
    names = {p["name"] for p in g["points"]}
    assert {"Project start", "Project end"} <= names and g["alignment"]["available"] is False
    assert g["can_import"] is True and g["map"]["road"]["url"].startswith("https://")
    assert gis["rev"].get(f"/api/runs/{gis['rid']}/gis").json()["can_import"] is False
    page = new_client().get("/")
    assert "https://tile.openstreetmap.org" in page.headers["content-security-policy"]


def test_api_import_rules_and_permissions(gis):
    rid, eng = gis["rid"], gis["eng"]
    good = fc(feat("LineString", LINE, name="Test alignment"), feat("Point", [73.70, 21.57], type="Minor bridge", structure_id="BR-1", chainage="130+600"),
              feat("Point", [21.57, 73.70], type="Bridge"))
    assert _imp(gis["rev"], rid, good).status_code == 403                      # reviewers verify, they do not import
    assert _imp(gis["out"], rid, good).status_code in (403, 404)               # not a project member
    assert _imp(eng, rid, good, headers={}).status_code == 403                 # CSRF header missing
    assert _imp(eng, rid, good, decl="").status_code == 400
    assert _imp(eng, rid, good, note="short").status_code == 400
    assert _imp(eng, rid, good, name="test.kml").status_code == 400
    assert _imp(eng, rid, b"{bad").status_code == 400
    r = _imp(eng, rid, good)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["counts"] == {"features": 3, "lines": 1, "points": 1, "rejected": 1} and "swapped" in body["rejected"][0]["reason"]
    assert _imp(eng, rid, good).status_code == 409                             # same file twice
    g = eng.get(f"/api/runs/{rid}/gis").json()
    assert g["alignment"]["available"] and g["alignment"]["lines"][0]["status"] == "Imported alignment – not yet verified"
    br = next(p for p in g["points"] if p.get("structure_id") == "BR-1")
    assert br["coord_status"] == "Imported GIS" and br["type_verified"] is False
    assert g["issues"]["rejected_features"][0]["reason"].startswith("longitude and latitude look swapped")
    lid = g["layers"][0]["id"]
    dl = eng.get(f"/api/runs/{rid}/gis/layers/{lid}/file")
    assert dl.status_code == 200 and json.loads(dl.content) == json.loads(good)   # stored unchanged
    assert gis["out"].get(f"/api/runs/{rid}/gis/layers/{lid}/file").status_code in (403, 404)


def test_api_review_replace_and_withdraw(gis, admin):
    rid, eng, rev = gis["rid"], gis["eng"], gis["rev"]
    g = eng.get(f"/api/runs/{rid}/gis").json()
    akey = g["alignment"]["lines"][0]["key"]
    assert rev.post(f"/api/runs/{rid}/items/review", json={"module": "geo", "key": akey, "action": "confirmed"}, headers=H).status_code == 200
    br = next(p for p in g["points"] if p.get("structure_id") == "BR-1")
    assert rev.post(f"/api/runs/{rid}/items/review", json={"module": "geo", "key": br["key"], "action": "confirmed"}, headers=H).status_code == 200
    assert rev.post(f"/api/runs/{rid}/items/review", json={"module": "geo", "key": "L999:alignment", "action": "confirmed"}, headers=H).status_code == 404
    g = eng.get(f"/api/runs/{rid}/gis").json()
    assert g["alignment"]["lines"][0]["status"] == "Engineer-verified alignment"
    assert next(p for p in g["points"] if p.get("structure_id") == "BR-1")["coord_status"] == "Engineer-verified"
    # a newer alignment replaces the old one (kept, marked replaced)
    newer = fc(feat("LineString", LINE[:3], name="Revised test alignment"))
    r = _imp(eng, rid, newer)
    assert r.status_code == 200 and r.json()["replaced"] == [g["layers"][0]["id"]]
    g = eng.get(f"/api/runs/{rid}/gis").json()
    assert [l["state"] for l in g["layers"]] == ["replaced", "active"]
    lid = g["layers"][1]["id"]
    assert rev.post(f"/api/runs/{rid}/gis/layers/{lid}/withdraw", json={"reason": "wrong file"}, headers=H).status_code == 403
    assert eng.post(f"/api/runs/{rid}/gis/layers/{lid}/withdraw", json={"reason": "x"}, headers=H).status_code == 422
    assert eng.post(f"/api/runs/{rid}/gis/layers/{lid}/withdraw", json={"reason": "Uploaded the wrong file"}, headers=H).status_code == 200
    assert eng.post(f"/api/runs/{rid}/gis/layers/{lid}/withdraw", json={"reason": "Uploaded the wrong file"}, headers=H).status_code == 409
    g = eng.get(f"/api/runs/{rid}/gis").json()
    assert g["alignment"]["available"] is False and len(g["layers"]) == 2      # nothing deleted
    acts = admin.get("/api/activity?limit=50").json()
    items = acts["items"] if isinstance(acts, dict) else acts
    assert {"GIS data imported", "GIS data withdrawn"} <= {a["action"] for a in items}


def test_api_related_records(gis):
    rid, eng = gis["rid"], gis["eng"]
    g = eng.get(f"/api/runs/{rid}/gis").json()
    tmc = next(p for p in g["points"] if p["name"].startswith("TMC-1"))
    r = eng.get(f"/api/runs/{rid}/gis/related", params={"key": tmc["key"]})
    assert r.status_code == 200
    rel = r.json()
    assert rel["chainage"] == pytest.approx(150.0) and rel["source"]["doc"] == "Schedule A test.pdf" and rel["source"]["page"] == 1
    for k in ("schedule_b", "observations", "drawings", "comparison", "validation", "boq", "changes"):
        assert k in rel or f"{k}_error" in rel, k
    assert eng.get(f"/api/runs/{rid}/gis/related", params={"key": "nope"}).status_code == 404
    assert gis["out"].get(f"/api/runs/{rid}/gis/related", params={"key": tmc["key"]}).status_code in (403, 404)
