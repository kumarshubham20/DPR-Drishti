"""Which reference governs each technical rule, and the limits it sets.

The rule engine's built-in limits (engine/rulebook.json) are the fallback. A clause in the reference
library replaces them only when ALL of these hold:

  * the reference is active (status 'current'), verified (review_state 'verified') and in force
    (no effective date, or an effective date on or before today);
  * the clause is approved (extracted or proposed clauses never count);
  * the clause is linked to the rule (rule_key) and an authorised user entered the numeric limits
    (params) – limits are never read automatically out of a PDF.

Every rule therefore carries a "basis" naming the exact reference version, clause and page used, or
saying plainly that the built-in rule book was used and why.
"""
from __future__ import annotations

import copy
import json
from datetime import date

# rule_key -> [(path in rulebook, label, unit, kind)]; kind "num" or "list" (comma-separated numbers)
PARAMS: dict[str, list[tuple[str, str, str, str]]] = {
    "underpass_clearance": [
        (f"underpass_clearance.{k}.{f}", f"{k} – minimum {lab} clearance", "m", "num")
        for k in ("VUP", "LVUP", "SVUP", "PUP") for f, lab in (("min_vertical_m", "vertical"), ("min_horizontal_m", "horizontal"))],
    "service_road_width_m": [("service_road_width_m.min", "Service / slip road – minimum paved width", "m", "num"),
                             ("service_road_width_m.max", "Service / slip road – maximum paved width", "m", "num")],
    "design_speed_kmph": [("design_speed_kmph.plain_rolling_ruling", "Ruling design speed, plain / rolling terrain", "km/h", "num"),
                          ("design_speed_kmph.plain_rolling_min", "Minimum design speed, plain / rolling terrain", "km/h", "num")],
    "tcs_drawings": [("tcs_drawings.carriageway_mm", "Main carriageway width per direction", "mm", "num")],
    "camber": [("tcs_drawings.allowed_camber_pct", "Permitted camber / cross-fall values", "%", "list")],
    "tcs_continuity": [("tcs_continuity.tolerance_m", "Tolerance between stated and computed stretch length", "m", "num")],
}
# where the rule's citation text lives in rulebook.json (used by the findings engine)
REF_PATHS = {"underpass_clearance": [f"underpass_clearance.{k}.ref" for k in ("VUP", "LVUP", "SVUP", "PUP")],
             "service_road_width_m": ["service_road_width_m.ref"], "design_speed_kmph": ["design_speed_kmph.ref"],
             "tcs_drawings": ["tcs_drawings.ref"], "camber": [], "tcs_continuity": ["tcs_continuity.ref"]}


def param_meta(base: dict | None = None) -> dict:
    """Limits a clause may set per rule, with the built-in rule-book value shown as the default."""
    return {k: [{"path": p, "label": lab, "unit": u, "kind": kind, "default": _get(base or {}, p)} for p, lab, u, kind in v]
            for k, v in PARAMS.items()}


def _get(d: dict, path: str):
    for part in path.split("."):
        if not isinstance(d, dict) or part not in d:
            return None
        d = d[part]
    return d


def _set(d: dict, path: str, value):
    parts = path.split(".")
    for part in parts[:-1]:
        d = d.setdefault(part, {})
    d[parts[-1]] = value


def clean_params(rule_key: str, raw) -> dict:
    """Validate limits typed by a user for a clause. Raises ValueError with a readable message."""
    if not raw:
        return {}
    if isinstance(raw, str):
        raw = json.loads(raw or "{}")
    if not isinstance(raw, dict):
        raise ValueError("Limits must be given as name/value pairs")
    if raw and not rule_key:
        raise ValueError("Link the clause to a validation rule before entering limits")
    allowed = {p: kind for p, _l, _u, kind in PARAMS.get(rule_key, [])}
    out = {}
    for path, v in raw.items():
        if v in (None, "", []):
            continue
        if path not in allowed:
            raise ValueError(f"'{path}' is not a limit of this rule")
        try:
            if allowed[path] == "list":
                vals = v if isinstance(v, list) else [x for x in str(v).replace(";", ",").split(",") if x.strip()]
                vals = [float(x) for x in vals]
                if not vals or any(not (0 < x < 100) for x in vals):
                    raise ValueError
                out[path] = vals
            else:
                x = float(v)
                if not (0 < x < 100000):
                    raise ValueError
                out[path] = x
        except (TypeError, ValueError):
            raise ValueError(f"Enter a positive number for {path.split('.', 1)[1]}") from None
    return out


def params_text(params: dict | None) -> str:
    """Readable form of a clause's limits for the change log, e.g. 'VUP – minimum vertical clearance 6 m'."""
    if not params:
        return "–"
    meta = {p: (lab, u) for v in PARAMS.values() for p, lab, u, _k in v}
    out = []
    for path, val in params.items():
        lab, unit = meta.get(path, (path, ""))
        shown = ", ".join(f"{x:g}" for x in val) if isinstance(val, list) else f"{val:g}"
        out.append(f"{lab} {shown} {unit}".strip())
    return "; ".join(out)


def cite_text(c: dict) -> str:
    page = f", p.{c['page']}" if c.get("page") else ""
    ver = f" ({c['version']})" if c.get("version") else ""
    return f"{c['ref_no']}{ver}, {c['clause']}{page} – {c['title']}".rstrip(" –")


def effective_rules(con, base: dict, today: str | None = None) -> tuple[dict, dict]:
    """(rules with verified reference limits applied, basis per rule_key)."""
    today = today or date.today().isoformat()
    rules = copy.deepcopy(base)
    q = """SELECT c.id AS clause_id, c.rule_key, c.clause, c.title, c.page, c.params, r.id AS ref_id, r.ref_no, r.version,
                  r.title AS ref_title, r.effective_date, r.review_state, r.verified_at, u.full_name AS verified_by_name, a.full_name AS approved_by_name
           FROM ref_clauses c JOIN refs r ON r.id = c.ref_id
           LEFT JOIN users u ON u.id = r.verified_by LEFT JOIN users a ON a.id = c.approved_by
           WHERE c.rule_key != '' AND c.state = 'approved' AND r.status = 'current' {extra}
           ORDER BY r.effective_date DESC, r.id DESC, c.id"""
    basis: dict = {}
    for row in con.execute(q.format(extra="AND r.review_state = 'verified' AND (r.effective_date = '' OR r.effective_date <= ?)"), (today,)).fetchall():
        c = dict(row)
        key = c["rule_key"]
        if key in basis:
            continue
        params = json.loads(c["params"] or "{}")
        applied = []
        for path, lab, unit, _kind in PARAMS.get(key, []):
            if path in params:
                old = _get(rules, path)
                _set(rules, path, params[path])
                applied.append({"path": path, "label": lab, "unit": unit, "value": params[path], "rulebook": old})
        text = cite_text(c)
        for rp in REF_PATHS.get(key, []):
            if _get(rules, rp) is not None:
                _set(rules, rp, f"{text} [verified reference]")
        basis[key] = {**{k: c[k] for k in ("clause_id", "ref_id", "ref_no", "version", "clause", "title", "page", "verified_by_name",
                                            "verified_at", "approved_by_name")},
                      "text": text, "verified": True, "in_library": True, "applied": applied,
                      "limits_source": "reference" if applied else "rulebook",
                      "note": "" if applied else "Clause verified, but no numeric limits were entered for it: the built-in rule book limits are used."}
    # rules without a governing reference: show an unverified or not-yet-in-force clause if there is one, clearly flagged
    for row in con.execute(q.format(extra=""), ()).fetchall():
        c = dict(row)
        key = c["rule_key"]
        if key in basis:
            continue
        why = ("reference not yet verified" if c["review_state"] != "verified"
               else f"reference not in force until {c['effective_date']}")
        basis[key] = {**{k: c[k] for k in ("clause_id", "ref_id", "ref_no", "version", "clause", "title", "page")},
                      "text": cite_text(c), "verified": False, "in_library": True, "applied": [], "limits_source": "rulebook",
                      "note": f"Not used for limits ({why}); the built-in rule book limits are used."}
    return rules, basis


def basis_summary(basis: dict) -> list[dict]:
    """Compact snapshot stored with each analysis (which reference version governed which rule)."""
    return [{"rule_key": k, "text": b["text"], "verified": b["verified"], "limits_source": b["limits_source"], "ref_id": b.get("ref_id"),
             "clause_id": b.get("clause_id"), "applied": [{"label": a["label"], "value": a["value"], "unit": a["unit"]} for a in b["applied"]]}
            for k, b in sorted(basis.items())]
