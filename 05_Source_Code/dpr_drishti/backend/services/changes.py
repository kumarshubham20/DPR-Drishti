"""Engineering change impact: what changed between two analyses of a project, and what it may affect.

A change is never treated as an error by itself. Each change gets a machine classification:
  * "Confirmed inconsistency" – after the revision, the documents of the newer analysis disagree with
    each other about this item (e.g. Schedule B was revised but the DPR table still shows the old value);
  * "Potential downstream impact" – the item changed and a dependent document was NOT revised
    (same file content in both analyses), so it may now be out of date;
  * "Requires manual verification" – the item changed and its dependants were revised too.
"Expected revision" is only ever set by a reviewer. Earlier documents and observations are never
modified or marked resolved.
"""
from __future__ import annotations

import re

WINDOW_KM = 0.06

# what depends on what (engineering dependency map used to list potentially affected items)
DEPENDENCIES = {
    "structure": {"documents": ["DPR_MAIN", "TCS_DRAWINGS", "COST_ESTIMATE"],
                  "labels": ["DPR main report – structures table", "General arrangement drawing of the structure",
                             "Cost estimate – bridge / culvert / grade-separator sub-estimates"],
                  "validation": {"VUP": "underpass_clearance", "LVUP": "underpass_clearance", "SVUP": "underpass_clearance", "PUP": "underpass_clearance"}},
    "tcs": {"documents": ["TCS_DRAWINGS", "COST_ESTIMATE", "SCHEDULE_B"],
            "labels": ["TCS drawing sheet for the type", "Cost estimate – road-work quantities (MCW, service roads)", "Schedule B – TCS table"],
            "validation": {"*": "tcs_drawings"}},
    "parameter": {"documents": ["DPR_MAIN", "PAVEMENT_REPORT", "COST_ESTIMATE"],
                  "labels": ["DPR main report chapter citing the value", "Pavement design report", "Cost estimate quantities derived from it"],
                  "validation": {"design_speed": "design_speed_kmph"}},
    "boq": {"documents": ["COST_ESTIMATE", "DPR_MAIN"],
            "labels": ["Recapitulation sheet total", "DPR main report – cost estimate chapter"], "validation": {}},
    "stretch": {"documents": ["TCS_DRAWINGS", "COST_ESTIMATE"],
                "labels": ["TCS drawings for service / slip roads", "Cost estimate – service road quantities"],
                "validation": {"*": "service_road_width_m"}},
}
TYPE_LABEL = {"DPR_MAIN": "DPR main report", "TCS_DRAWINGS": "TCS drawings", "COST_ESTIMATE": "Cost estimate", "SCHEDULE_B": "Schedule B",
              "PAVEMENT_REPORT": "Pavement design report", "TCS_SCHEDULE": "TCS schedule"}


def _km(s):
    m = re.match(r"\s*(\d{1,3})\+(\d{1,3})", str(s or ""))
    return int(m.group(1)) + int(m.group(2)) / 1000 if m else None


def _ref(r):
    return {"doc": r.get("doc"), "page": r.get("page")} if r else None


def _eq(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-6 * max(1, abs(a), abs(b))
    return (a or "") == (b or "")


def _structs(t):
    return [s for s in t.get("structures", []) if "Schedule B" in (s.get("doc") or "")]


def document_changes(docs_a: list[dict], docs_b: list[dict]) -> dict:
    """docs: {name, type, sha1, id, supersedes_id}. Revised = same name or a supersedes link, different content.
    Renamed = a different name but byte-identical content (same SHA-1) to a file of the earlier set that is otherwise unmatched."""
    by_id_a = {d["id"]: d for d in docs_a if d.get("id")}
    out = {"unchanged": [], "revised": [], "renamed": [], "added": [], "removed": []}
    matched_a, pending = set(), []
    for b in docs_b:
        a = next((x for x in docs_a if x["name"] == b["name"]), None) or by_id_a.get(b.get("supersedes_id"))
        if a is None:
            pending.append(b)
            continue
        matched_a.add(a["name"])
        (out["unchanged"] if a.get("sha1") and a.get("sha1") == b.get("sha1") else out["revised"]).append({**b, "previous": a["name"]})
    for b in pending:                      # same content under a new name
        a = next((x for x in docs_a if x["name"] not in matched_a and x.get("sha1") and x.get("sha1") == b.get("sha1")), None)
        if a is None:
            out["added"].append(b)
        else:
            matched_a.add(a["name"])
            out["renamed"].append({**b, "previous": a["name"]})
    out["removed"] = [a for a in docs_a if a["name"] not in matched_a]
    return out


def diff(res_a: dict, res_b: dict, boq_a: dict | None, boq_b: dict | None) -> list[dict]:
    ta, tb = res_a.get("tables", {}), res_b.get("tables", {})
    out = []

    # structures (Schedule B): matched by kind and chainage
    sa, sb = _structs(ta), _structs(tb)
    used = set()
    for a in sa:
        ka = _km(a["chainage"])
        best = None
        for j, b in enumerate(sb):
            kb = _km(b["chainage"])
            if j in used or b["kind"] != a["kind"] or ka is None or kb is None or abs(ka - kb) > WINDOW_KM:
                continue
            if best is None or abs(ka - kb) < best[0]:
                best = (abs(ka - kb), j)
        ent = f"{a['kind'].replace('_', ' ').title()} at {a['chainage']}"
        if best is None:
            out.append(_chg("structure", a["kind"], ent, "Structure", "listed", "not listed", _ref(a), None, a["chainage"]))
            continue
        used.add(best[1])
        b = sb[best[1]]
        for f, lab in (("chainage", "Chainage"), ("spans", "Span arrangement"), ("width", "Width (m)"), ("clearance", "Vertical clearance (m)"),
                       ("skew", "Skew (°)")):
            if not _eq(a.get(f), b.get(f)) and not (a.get(f) in (None, "") and b.get(f) in (None, "")):
                out.append(_chg("structure", a["kind"], ent, lab, a.get(f), b.get(f), _ref(a), _ref(b), a["chainage"]))
    for j, b in enumerate(sb):
        if j not in used:
            out.append(_chg("structure", b["kind"], f"{b['kind'].replace('_', ' ').title()} at {b['chainage']}", "Structure", "not listed", "listed",
                            None, _ref(b), b["chainage"]))

    # TCS segments: matched by start chainage
    ga = {r["from"]: r for r in ta.get("tcs", [])}
    gb = {r["from"]: r for r in tb.get("tcs", [])}
    for k in sorted(set(ga) | set(gb), key=lambda x: _km(x) or 0):
        a, b = ga.get(k), gb.get(k)
        ent = f"TCS segment from {k}"
        if a and b:
            for f, lab in (("to", "End chainage"), ("tcs", "TCS type")):
                if not _eq(a.get(f), b.get(f)):
                    out.append(_chg("tcs", b.get("tcs"), ent, lab, a.get(f), b.get(f), _ref(a), _ref(b), k))
        elif a or b:
            out.append(_chg("tcs", (a or b).get("tcs"), ent, "Segment", f"{a['tcs']} to {a['to']}" if a else "not listed",
                            f"{b['tcs']} to {b['to']}" if b else "not listed", _ref(a), _ref(b), k))

    # scalar parameters
    pa = {p["name"]: p for p in ta.get("parameters", [])}
    pb = {p["name"]: p for p in tb.get("parameters", [])}
    for k in sorted(set(pa) | set(pb)):
        a, b = pa.get(k), pb.get(k)
        if a and b and _eq(a["value"], b["value"]):
            continue
        lab = (a or b).get("location") or k
        out.append(_chg("parameter", k, lab, f"Value ({(a or b).get('unit', '')})".replace(" ()", ""), a["value"] if a else "not stated",
                        b["value"] if b else "not stated", _ref(a), _ref(b), None))

    # service / slip roads
    xa = {(r["kind"], r["from"]): r for r in ta.get("stretches", [])}
    xb = {(r["kind"], r["from"]): r for r in tb.get("stretches", [])}
    for k in sorted(set(xa) | set(xb), key=lambda x: (_km(x[1]) or 0, x[0])):
        a, b = xa.get(k), xb.get(k)
        ent = f"{k[0].replace('_', ' ').title()} from {k[1]}"
        if a and b:
            for f, lab in (("to", "End chainage"), ("width", "Width (m)"), ("total", "Length (m)")):
                if not _eq(a.get(f), b.get(f)):
                    out.append(_chg("stretch", k[0], ent, lab, a.get(f), b.get(f), _ref(a), _ref(b), k[1]))
        else:
            out.append(_chg("stretch", k[0], ent, "Stretch", "listed" if a else "not listed", "listed" if b else "not listed", _ref(a), _ref(b), k[1]))

    # BOQ: items by (sheet, description, unit); recap lines by sub-estimate number
    if boq_a and boq_b:
        def items(bq):
            d = {}
            for wb in bq.get("workbooks", []):
                for it in wb.get("items", []):
                    d.setdefault((it["sheet"], it["description"][:80].lower(), it["unit"].lower()), it)
            return d
        ia, ib = items(boq_a), items(boq_b)
        for k in sorted(set(ia) | set(ib)):
            a, b = ia.get(k), ib.get(k)
            ent = f"{k[0]} – {(a or b)['description'][:70]}"
            ref_a = {"doc": "cost estimate", "page": None, "cell": f"{a['sheet']} row {a['row']}"} if a else None
            ref_b = {"doc": "cost estimate", "page": None, "cell": f"{b['sheet']} row {b['row']}"} if b else None
            if a and b:
                for f, lab in (("qty", "Quantity"), ("rate", "Rate"), ("amount", "Amount")):
                    if not _eq(a.get(f), b.get(f)):
                        out.append(_chg("boq", k[0], ent, lab, a.get(f), b.get(f), ref_a, ref_b, None))
            else:
                out.append(_chg("boq", k[0], ent, "Item", "present" if a else "not present", "present" if b else "not present", ref_a, ref_b, None))
        ra = {ln["no"]: ln for wb in boq_a.get("workbooks", []) for ln in ((wb.get("recap") or {}).get("lines") or [])}
        rb = {ln["no"]: ln for wb in boq_b.get("workbooks", []) for ln in ((wb.get("recap") or {}).get("lines") or [])}
        for k in sorted(set(ra) | set(rb)):
            a, b = ra.get(k), rb.get(k)
            if a and b and _eq(a["amount"], b["amount"]):
                continue
            out.append(_chg("boq", "recap", f"Recap – sub-estimate {k}", "Amount (Rs.)", a["amount"] if a else "not listed",
                            b["amount"] if b else "not listed", None, None, None))
    return out


def _chg(area, sub, entity, field, old, new, ref_a, ref_b, chainage):
    return {"key": f"{area}|{entity}|{field}", "area": area, "sub": sub, "label": f"{entity} – {field}", "entity": entity, "field": field,
            "old": old, "new": new, "old_ref": ref_a, "new_ref": ref_b, "chainage": chainage}


def impacts(changes: list[dict], res_a: dict, res_b: dict, doc_types_b: dict, docs: dict, xdoc_b: dict | None) -> None:
    """Adds affected items, revalidation needs and the machine classification to each change (in place)."""
    revised_types = {doc_types_b.get(d["name"]) for d in docs["revised"] + docs["added"]}
    unchanged_types = {doc_types_b.get(d["name"]) for d in docs["unchanged"] + docs.get("renamed", [])}
    obs_a = res_a.get("observations", [])
    # items the newer analysis itself reports as inconsistent between documents
    inconsistent = set()
    for sec in (xdoc_b or {}).get("sections", []):
        for r in sec.get("rows", []):
            if r.get("status") not in ("Match", None):
                row = r.get("a") or r.get("b") or {}
                if row.get("chainage"):
                    inconsistent.add((sec.get("key"), row.get("kind"), row.get("chainage")))
    for c in changes:
        dep = DEPENDENCIES.get(c["area"], {})
        affected = []
        for t, lab in zip(dep.get("documents", []), dep.get("labels", [])):
            state = "revised in the newer set" if t in revised_types else ("not revised – may be out of date" if t in unchanged_types else "not in the analysis")
            affected.append({"type": t, "label": lab, "state": state})
        val = dep.get("validation", {})
        rule = val.get(c["sub"]) or val.get("*") or next((v for k, v in val.items() if k in str(c["sub"])), None)
        related_obs = []
        if c.get("chainage"):
            pat = re.escape(str(c["chainage"]))
            related_obs = [{"id": o["id"], "title": o["title"], "severity": o["severity"]} for o in obs_a
                           if re.search(pat, o.get("title", "") + " " + o.get("description", ""))][:6]
        c["affected"] = affected
        c["revalidate"] = ([f"Technical validation rule: {rule}"] if rule else []) + (["Cross-document comparison"] if c["area"] in ("structure", "tcs") else []) + \
                          (["BOQ recap and totals"] if c["area"] == "boq" else [])
        c["related_observations"] = related_obs
        if c["area"] == "structure" and c["new_ref"] and any(k[0] == "structures" and k[2] == c.get("chainage") for k in inconsistent):
            c["classification"] = "Confirmed inconsistency"
            c["why"] = "In the newer analysis, Schedule B and the DPR main report disagree about this structure."
        elif any(a["state"].startswith("not revised") for a in affected):
            c["classification"] = "Potential downstream impact"
            c["why"] = "Changed, but " + ", ".join(a["label"] for a in affected if a["state"].startswith("not revised")) + " was not revised."
        else:
            c["classification"] = "Requires manual verification"
            c["why"] = "Changed; the dependent documents were revised too – confirm they agree."
