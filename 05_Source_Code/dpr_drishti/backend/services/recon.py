"""DPR ↔ BOQ reconciliation (read-only; source files are never modified).

Two levels, both from text layers / saved Excel values only:

1. Sub-estimate amounts – the cost summary table in the DPR report ("Sub Estimate No. N : … Rs. x")
   against the workbook's recapitulation lines (or, when there is no recap, the abstract block totals).
2. Item quantities – item rows in a DPR quantity table ("<code> <description> <unit> <quantity>")
   against BOQ abstract items. Matching is deliberately conservative:
     * a match needs the same unit (after normalising Cum / cu.m / m3 …);
     * the score is the reference-code match (when both sides carry one) or the description word overlap;
     * a weak score, a near-tie between two BOQ rows, or a unit conflict is never auto-matched – it goes
       to an officer as "Needs human review" together with the candidate rows.
   A DPR without a readable quantity table yields an explicit "not available" result, not an empty pass.
"""
from __future__ import annotations

import os
import re

from core.storage import load_json, save_json
from engine.pdf_extract import load_pdf
from services.boq import _unit

CACHE_VERSION = "rc1"
AUTO_MATCH = 0.85          # at or above: matched without review (still reviewable)
CANDIDATE = 0.35           # below: no usable BOQ candidate
TIE_MARGIN = 0.08          # best and second-best closer than this → ambiguous
QTY_TOL_PCT = 0.5          # |difference| within 0.5 % is a match (rounding in reports)

_UNITS = r"cum|cu\.?\s?m|m3|sqm|sq\.?\s?m|sqmt|m2|rmt|rm|r\.m|nos|no|each|mt|tonnes?|km|hectare|ha|kg|ltr|litre|ls|lump\s*sum|metre|m"
ITEM_RE = re.compile(rf"^(?:(?P<code>\d{{1,3}}(?:\.\d{{1,3}}){{0,3}}[A-Z]?)\s+)?(?P<desc>[A-Za-z(][^\n]{{4,}}?)\s+"
                     rf"(?P<unit>{_UNITS})\.?\s+(?P<qty>\d[\d,]*(?:\.\d+)?)\s*$", re.I)
SE_RE = re.compile(r"sub[\s-]*estimate\s*no\.?\s*([0-9]+[A-Z]?)\s*:?\s*(.*)", re.I)
RS_RE = re.compile(r"Rs\.?\s*([\d,]+(?:\.\d+)?)")
QTY_PAGE_RE = re.compile(r"(?i)quantit|\bBOQ\b|bill of quantities")
STOP = {"the", "and", "with", "for", "including", "from", "all", "upto", "up", "to", "of", "in", "on", "as", "per", "by", "at", "or",
        "construction", "providing", "laying", "supplying", "complete", "work", "works", "item", "required", "approved", "material",
        "materials", "site", "as", "specification", "specifications", "conforming", "etc"}


def _num(s: str) -> float | None:
    try:
        return float(s.replace(",", ""))
    except (TypeError, ValueError):
        return None


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", (s or "").lower()) if w not in STOP}


def _code(s: str) -> str | None:
    m = re.search(r"(\d{1,3}(?:\.\d{1,3}){1,3})", s or "")
    return m.group(1) if m else None


def similarity(a: str, b: str) -> float:
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return 0.0
    # overlap relative to the shorter text: DPR tables abbreviate BOQ descriptions
    return len(wa & wb) / min(len(wa), len(wb)) * (0.75 + 0.25 * len(wa & wb) / len(wa | wb))


# ----------------------------------------------------------------------------- DPR side
def dpr_subestimates(doc) -> list[dict]:
    """Cost-summary lines 'Sub Estimate No. N : title' followed (same or next lines) by 'Rs. amount'."""
    out, seen = [], set()
    for pg, text in enumerate(doc.pages_text, start=1):
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        for i, l in enumerate(lines):
            m = SE_RE.search(l)
            if not m:
                continue
            title, amt = m.group(2), None
            for nxt in lines[i:i + 4]:
                r = RS_RE.search(nxt)
                if r:
                    amt = _num(r.group(1))
                    break
                if nxt is not l and SE_RE.search(nxt):
                    break
                if nxt is not l:
                    title += " " + nxt
            no = m.group(1).upper()
            if amt is None or (no, amt) in seen:
                continue
            seen.add((no, amt))
            out.append({"no": no, "title": re.sub(r"\s+", " ", RS_RE.sub("", title)).strip(" :")[:120], "amount": amt,
                        "doc": doc.name, "page": pg})
    return out


def dpr_items(doc) -> list[dict]:
    """Item rows of quantity tables (only on pages that talk about quantities / BOQ)."""
    out = []
    pages = {i + 1 for i, t in enumerate(doc.pages_text) if QTY_PAGE_RE.search(t or "")}
    for ln in doc.lines:
        if ln.page not in pages:
            continue
        m = ITEM_RE.match(ln.text)
        if not m or not _words(m.group("desc")):
            continue
        q = _num(m.group("qty"))
        if q is None:
            continue
        out.append({"code": m.group("code") or _code(m.group("desc")), "description": m.group("desc").strip()[:200],
                    "unit": _unit(m.group("unit")), "unit_text": m.group("unit"), "qty": q, "doc": doc.name, "page": ln.page})
    return out


# ----------------------------------------------------------------------------- matching
def match_items(dpr: list[dict], boq: list[dict]) -> list[dict]:
    rows = []
    usable = [b for b in boq if b.get("qty") is not None and b.get("description")]
    for n, d in enumerate(dpr, start=1):
        scored = []
        for b in usable:
            bcode = _code(b.get("reference") or "") or (b.get("no") if "." in str(b.get("no") or "") else None)
            if d["code"] and bcode and d["code"] == bcode:
                s, how = 0.95, f"reference code {bcode}"
            else:
                s, how = round(similarity(d["description"], b["description"]), 3), "description words"
            scored.append((s, how, b))
        scored.sort(key=lambda x: -x[0])
        best = scored[0] if scored else (0.0, "", None)
        second = scored[1][0] if len(scored) > 1 else 0.0
        cands = [{"sheet": b["sheet"], "row": b["row"], "no": b.get("no"), "description": b["description"][:120], "unit": b.get("unit"),
                  "qty": b.get("qty"), "score": s} for s, _h, b in scored[:3] if s >= CANDIDATE]
        row = {"key": f"item|{d['doc']}|{d['page']}|{n}", "level": "item", "item": d["code"] or f"DPR row {n}",
               "description": d["description"], "unit": d["unit"] or d["unit_text"], "dpr_qty": d["qty"],
               "dpr_source": f"{d['doc']} p.{d['page']}", "candidates": cands}
        s, how, b = best
        reasons = []
        if b is None or s < CANDIDATE:
            row.update(status="DPR only – no BOQ item found", confidence=round(s, 2), boq_qty=None, boq_source="", difference=None,
                       pct=None, review_needed=True, reason="No BOQ item with a similar description or the same reference code.")
            rows.append(row)
            continue
        unit_ok = (_unit(b.get("unit") or "") == d["unit"]) if d["unit"] and b.get("unit") else None
        conf = s
        if second and s - second < TIE_MARGIN and how == "description words":
            conf = min(conf, 0.6)
            reasons.append(f"two BOQ rows score almost the same ({s:.2f} vs {second:.2f})")
        if unit_ok is False:
            conf = min(conf, 0.5)
            reasons.append(f"unit differs (DPR {d['unit']}, BOQ {b.get('unit')})")
        elif unit_ok is None:
            conf = min(conf, 0.7)
            reasons.append("unit missing on one side")
        diff = round(b["qty"] - d["qty"], 3)
        pct = round(diff / d["qty"] * 100, 2) if d["qty"] else None
        if conf < AUTO_MATCH:
            status = "Needs human review"
            reasons.append(f"match confidence {conf:.2f} below {AUTO_MATCH}")
        elif pct is not None and abs(pct) <= QTY_TOL_PCT:
            status = "Match"
        else:
            status = "Quantity differs"
        row.update(status=status, confidence=round(conf, 2), matched_by=how, boq_item=b.get("no"), boq_description=b["description"][:160],
                   boq_unit=b.get("unit"), boq_qty=b["qty"], boq_source=f"{b['sheet']} row {b['row']}", difference=diff, pct=pct,
                   review_needed=status != "Match", reason="; ".join(reasons))
        rows.append(row)
    return rows


def match_subestimates(dpr: list[dict], recap: list[dict], blocks: list[dict]) -> list[dict]:
    rows = []
    src = {r["no"]: r for r in recap}
    src_label = "recap"
    if not src:                                   # no recap: use abstract block totals by sub-estimate number
        src_label = "abstract"
        for b in blocks:
            if b.get("stated") is not None:
                src.setdefault(str(b["sub_estimate"]).upper(), {"no": b["sub_estimate"], "amount": b["stated"], "row": b["row"],
                                                                  "sheet": b["sheet"], "description": b.get("title", "")})
    seen = set()
    for d in dpr:
        if d["no"] in seen:
            continue
        seen.add(d["no"])
        b = src.get(d["no"])
        row = {"key": f"se|{d['no']}", "level": "sub-estimate", "item": f"Sub-estimate {d['no']}", "description": d["title"], "unit": "Rs.",
               "dpr_qty": d["amount"], "dpr_source": f"{d['doc']} p.{d['page']}", "confidence": 0.95, "matched_by": "sub-estimate number"}
        if not b:
            row.update(status="DPR only – not in workbook", boq_qty=None, boq_source="", difference=None, pct=None, review_needed=True,
                       reason="The report lists this sub-estimate but the uploaded workbook has no line for it (it may be in another workbook).")
        else:
            diff = round(b["amount"] - d["amount"], 2)
            tol = max(1.0, abs(d["amount"]) * 1e-6)
            row.update(boq_qty=b["amount"], boq_source=f"{b.get('sheet', '')} row {b['row']}".strip(), boq_description=b.get("description", "")[:120],
                       difference=diff, pct=round(diff / d["amount"] * 100, 3) if d["amount"] else None,
                       status="Match" if abs(diff) <= tol else "Amount differs", review_needed=abs(diff) > tol,
                       reason="" if abs(diff) <= tol else f"Workbook {src_label} differs from the report by Rs. {diff:+,.2f}.")
        rows.append(row)
    for no, b in src.items():
        if no not in seen and dpr:
            rows.append({"key": f"se|{no}", "level": "sub-estimate", "item": f"Sub-estimate {no}", "description": b.get("description", "")[:120],
                         "unit": "Rs.", "dpr_qty": None, "dpr_source": "", "boq_qty": b["amount"],
                         "boq_source": f"{b.get('sheet', '')} row {b['row']}".strip(), "difference": None, "pct": None, "confidence": 0.95,
                         "matched_by": "sub-estimate number", "status": "Workbook only – not in report", "review_needed": True,
                         "reason": "The workbook lists this sub-estimate but the report's cost summary does not."})
    return rows


# ----------------------------------------------------------------------------- run level
def reconcile(run_dir: str, pdfs: list[tuple[str, str]], boq_out: dict) -> dict:
    cache = os.path.join(run_dir, "recon.json")
    key = [CACHE_VERSION, sorted(n for n, _ in pdfs), sorted(w["workbook"] for w in boq_out.get("workbooks", []))]
    got = load_json(cache)
    if got and got.get("key") == key:
        return got
    dpr_se, dpr_it, read_errors = [], [], []
    for name, path in pdfs:
        try:
            d = load_pdf(path, name=name)
        except Exception as e:
            read_errors.append(f"{name}: {str(e)[:120]}")
            continue
        dpr_se += dpr_subestimates(d)
        dpr_it += dpr_items(d)
    recap, blocks, items = [], [], []
    for wb in boq_out.get("workbooks", []):
        if wb.get("recap"):
            recap += [dict(l, sheet=wb["recap"]["sheet"]) for l in wb["recap"]["lines"]]
        for s in wb.get("sheets", []):
            for t in s.get("totals", []):
                blocks.append({"sheet": s["sheet"], "sub_estimate": t["sub_estimate"], "stated": t["stated"], "row": t["row"],
                               "title": s.get("sub_estimate_title", "")})
        items += wb.get("items", [])
    se_rows = match_subestimates(dpr_se, recap, blocks)
    it_rows = match_items(dpr_it, items)
    rows = se_rows + it_rows
    count = lambda st: sum(1 for r in rows if r["status"] == st)
    out = {"key": key, "rows": rows,
           "summary": {"subestimates": len(se_rows), "items": len(it_rows), "match": count("Match"),
                       "differs": count("Amount differs") + count("Quantity differs"), "needs_review": count("Needs human review"),
                       "one_side_only": sum(1 for r in rows if "only" in r["status"])},
           "available": {"dpr_cost_summary": bool(dpr_se), "dpr_quantity_table": bool(dpr_it), "boq_items": bool(items),
                         "workbook_recap": bool(recap)},
           "not_available": [m for m, ok in (
               ("No sub-estimate cost summary was found in the report text layer.", dpr_se),
               ("No item quantity table (code / description / unit / quantity) was found in the report text layer, so item-by-item "
                "quantity reconciliation could not run on these documents.", dpr_it),
               ("No BOQ workbook items were read.", items)) if not ok],
           "read_errors": read_errors,
           "method": [f"Sub-estimates are matched by number; amounts within Rs. 1 (or 0.0001 %) are a match.",
                      f"Items need the same unit; score = reference-code match (0.95) or description word overlap. "
                      f"Auto-match at ≥ {AUTO_MATCH}; below that, or when two BOQ rows tie within {TIE_MARGIN}, an officer decides.",
                      f"Quantities within ±{QTY_TOL_PCT} % are a match. Difference = BOQ − DPR; % is relative to the DPR quantity.",
                      "Only the PDF text layer and the values Excel last saved are used. Source files are read-only."]}
    save_json(cache, out)
    return out
