"""BOQ and cost auditor: item extraction and arithmetic checks on cost-estimate workbooks.

Reads cached cell values (what Excel last calculated) and re-does the arithmetic:
  * every abstract (BOQ) sheet: item no., quantity, units, reference, description, rate, amount;
    Amount = Quantity x Rate; block totals; missing values; unit consistency; duplicate item numbers;
    possible duplicate descriptions (same sheet, same rate and unit – reported for verification only:
    repeated items are often legitimate for different locations);
  * the recapitulation sheet: sum of sub-estimates vs the stated total, each sub-estimate vs the total
    of its abstract sheet, "x @ p% on (A)" lines and "(ii+iii+iv)" sums;
  * cells showing Excel errors (#REF!, #DIV/0! ...).
Nothing is compared with market rates: no verified rate basis is available, so rates are never judged.
"""
from __future__ import annotations

import os
import re

import openpyxl
from openpyxl.utils import get_column_letter

from core.storage import load_json, save_json

CACHE_VERSION = "bv3"
ERR_VALUES = ("#REF!", "#DIV/0!", "#VALUE!", "#N/A", "#NAME?", "#NUM!", "#NULL!")
UNIT_ALIASES = {"sqm": "sqm", "sqmt": "sqm", "sq.m": "sqm", "sq.m.": "sqm", "sq m": "sqm", "m2": "sqm", "sqmtr": "sqm",
                "cum": "cum", "cu.m": "cum", "cu.m.": "cum", "cu m": "cum", "m3": "cum", "cmt": "cum",
                "rm": "m", "r.m": "m", "rmt": "m", "m": "m", "mtr": "m", "metre": "m", "meter": "m", "running metre": "m", "lm": "m",
                "no": "nos", "no.": "nos", "nos": "nos", "nos.": "nos", "number": "nos", "each": "nos", "ea": "nos",
                "kg": "kg", "kgs": "kg", "mt": "t", "tonne": "t", "ton": "t", "t": "t", "ha": "ha", "hectare": "ha", "hect": "ha",
                "km": "km", "ls": "ls", "l.s": "ls", "lump sum": "ls", "lumpsum": "ls", "job": "ls"}


def _n(v):
    if isinstance(v, bool):
        return None
    return float(v) if isinstance(v, (int, float)) else None


def _unit(u):
    if u is None:
        return ""
    s = str(u).strip().lower().rstrip(":")
    if s in ("0", "0.0"):
        return "0"
    return UNIT_ALIASES.get(s, UNIT_ALIASES.get(s.rstrip("."), s))


def _tol(x: float) -> float:
    return max(1.0, 0.005 * abs(x))       # Rs 1 or 0.5 %, whichever is larger (absorbs rounding of displayed rates)


def _header(rows):
    for i, row in enumerate(rows[:15]):
        lab = [str(c).strip().lower() if c is not None else "" for c in row]
        q = next((j for j, l in enumerate(lab) if l in ("qty", "qty.", "quantity")), None)
        r = next((j for j, l in enumerate(lab) if l.startswith("rate")), None)
        a = next((j for j, l in enumerate(lab) if l.startswith("amount")), None)
        if q is None or r is None or a is None:
            continue
        no = next((j for j, l in enumerate(lab) if re.match(r"^(sr|s|item)\.?\s*no", l)), None)
        d = next((j for j, l in enumerate(lab) if l.startswith("description") or l == "item"), None)
        ref = next((j for j, l in enumerate(lab) if l.startswith("reference") or l.startswith("ref")), None)
        qu = next((j for j in range(q + 1, len(lab)) if lab[j].startswith("unit")), None)
        ru = next((j for j in range(r + 1, len(lab)) if lab[j].startswith(("unit", "per"))), None)
        return i, {"no": no, "q": q, "qu": qu, "ref": ref, "d": d, "r": r, "ru": ru, "a": a}
    return None


def _cell(row, j):
    return row[j] if j is not None and j < len(row) else None


def _subestimate(rows, upto):
    for row in rows[:upto]:
        for c in row:
            if isinstance(c, str):
                m = re.search(r"sub\s*estimate\s*no\.?\s*([0-9]+[A-Z]?)\s*[:\-]?\s*(.*)", c, re.I)
                if m:
                    return m.group(1).upper(), m.group(2).strip()[:120]
    return None, ""


def audit_workbook(path: str, name: str) -> dict:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    sheets, findings, errors = [], [], []
    recap_rows = None
    try:
        for sname in wb.sheetnames:
            ws = wb[sname]
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            errs = [f"{get_column_letter(j + 1)}{i + 1}" for i, r in enumerate(rows) for j, c in enumerate(r)
                    if isinstance(c, str) and c.strip() in ERR_VALUES]
            if errs:
                errors.append({"sheet": sname, "count": len(errs), "cells": errs[:12]})
            if sname.lower().startswith("recap") and "epc" in sname.lower():
                recap_rows = (sname, rows)
            elif sname.lower().startswith("recap") and recap_rows is None:
                recap_rows = (sname, rows)
            hdr = _header(rows)
            if hdr:
                sheets.append(_audit_abstract(sname, rows, hdr, findings))
    finally:
        wb.close()
    recap = _audit_recap(recap_rows, sheets, findings) if recap_rows else None
    boq_sheets = {s["sheet"] for s in sheets} | ({recap["sheet"]} if recap else set())
    for e in errors:
        in_boq = e["sheet"] in boq_sheets
        # an error in a BOQ / recap sheet can change an amount; one in a supporting calculation sheet may or may not feed it
        findings.append(_f("excel_error", "Potential Error" if in_boq else "Manual Review Required", e["sheet"], None, None,
                           f"{e['count']} cell(s) show an Excel error value" + ("" if in_boq else " (supporting sheet)"),
                           original=", ".join(e["cells"][:6]) + ("…" if e["count"] > 6 else ""),
                           method="cell value is an Excel error code (#REF!, #DIV/0! …)",
                           action=("Repair the broken formulas; amounts depending on these cells cannot be trusted." if in_boq else
                                   "Check whether these cells feed any BOQ quantity or amount; repair the formulas if they do.")))
    for i, f in enumerate(findings, start=1):
        f["id"] = f"BOQ-{i:03d}"
    items = [it for s in sheets for it in s.pop("items_full")]
    return {"workbook": name, "sheets": sheets, "items": items, "findings": findings, "recap": recap, "error_sheets": errors,
            "totals": {"sheets": len(sheets), "items": len(items),
                       "items_checked": sum(1 for it in items if it["checked"]),
                       "amount": round(sum(it["amount"] or 0 for it in items), 2)}}


def _f(kind, severity, sheet, row, item, title, **kw):
    return {"kind": kind, "severity": severity, "sheet": sheet, "row": row, "item_no": (item or {}).get("no"),
            "description": (item or {}).get("description", ""), "title": title, "unit": (item or {}).get("unit", ""),
            "key": f"{sheet}!{row or 0}:{kind}", **kw}


def _audit_abstract(sname, rows, hdr, findings) -> dict:
    hi, c = hdr
    se_no, se_title = _subestimate(rows, hi + 1)
    items, running, block_start, totals = [], 0.0, hi + 2, []
    for i in range(hi + 1, len(rows)):
        row = rows[i]
        r1 = i + 1
        desc = _cell(row, c["d"])
        desc = desc.strip() if isinstance(desc, str) else ""
        before = [str(x).strip().lower() for x in row[:c["a"]] if isinstance(x, str)]
        sub = next((x for x in row if isinstance(x, str) and re.search(r"sub\s*estimate\s*no", x, re.I)), None)
        if sub:                               # a new block inside the same sheet
            m = re.search(r"sub\s*estimate\s*no\.?\s*([0-9]+(?:\.[0-9]+)?[A-Z]?)\s*[:\-]?\s*(.*)", sub, re.I)
            se_no, se_title = (m.group(1).upper(), m.group(2).strip()[:120]) if m else (se_no, se_title)
            running, block_start = 0.0, r1 + 1
            continue
        if any(x.startswith("say") for x in before):
            continue
        if any(re.match(r"^total\b", x) for x in before):
            vals = [_cell(row, j) for j in (c["a"], c["a"] - 1)]
            stated = next((_n(v) for v in vals if _n(v) is not None), None)
            err = next((v.strip() for v in vals if isinstance(v, str) and v.strip() in ERR_VALUES), None)
            if stated is None and not err:
                continue
            if running == 0 and not err and totals:
                continue                      # a second line restating the previous total (e.g. "Total Area")
            ok = (not err) and abs(stated - running) <= _tol(running)
            totals.append({"row": r1, "sub_estimate": se_no, "stated": stated, "recalculated": round(running, 2), "ok": ok, "error": err})
            if err:
                findings.append(_f("total_error", "Potential Error", sname, r1, None, "Block total shows an Excel error", original=err,
                                   recalculated=round(running, 2), method=f"sum of Amount, rows {block_start}–{r1 - 1}",
                                   action="Repair the items with errors and the total formula; the block total is unknown."))
            elif not ok:
                findings.append(_f("total", "Potential Error", sname, r1, None, "Block total does not equal the sum of item amounts",
                                   original=stated, recalculated=round(running, 2), difference=round(stated - running, 2),
                                   method=f"sum of Amount, rows {block_start}–{r1 - 1}",
                                   action="Check the SUM range of the total – an item may be excluded or counted twice."))
            running, block_start = 0.0, r1 + 1
            continue
        if desc and re.match(r"^(item\s*no\.?|as\s+per\s+rate\s+analysis|morth|clause|cpwd|market\s+price|ra\s+of)", desc, re.I) and not any(
                _n(_cell(row, j)) for j in (c["q"], c["r"], c["a"])):
            if items and not items[-1]["reference"]:
                items[-1]["reference"] = desc[:60]
            continue
        q, rate, amt = _n(_cell(row, c["q"])), _n(_cell(row, c["r"])), _n(_cell(row, c["a"]))
        raw_amt = _cell(row, c["a"])
        is_err = isinstance(raw_amt, str) and raw_amt.strip() in ERR_VALUES
        if len(desc) < 5 or (q is None and rate is None and amt is None and not is_err):
            continue
        if q is not None and rate is not None and amt is not None and 0 < min(q, rate, amt) and max(q, rate, amt) < 50 and all(float(x).is_integer() for x in (q, rate, amt)):
            continue                          # column-number rows "1 2 3 …"
        no = _cell(row, c["no"])
        no = (str(int(no)) if isinstance(no, float) and no.is_integer() else str(no).strip()) if no not in (None, "") else ""
        qu, ru = _unit(_cell(row, c["qu"])), _unit(_cell(row, c["ru"]))
        it = {"sheet": sname, "row": r1, "no": no, "description": desc[:300], "reference": str(_cell(row, c["ref"]) or "").strip()[:60],
              "qty": q, "qty_unit": str(_cell(row, c["qu"]) or "").strip(), "rate": rate, "rate_unit": str(_cell(row, c["ru"]) or "").strip(),
              "amount": amt, "unit": str(_cell(row, c["qu"]) or _cell(row, c["ru"]) or "").strip(), "checked": False,
              "sub_estimate": se_no, "recalculated": None, "difference": None, "issues": []}
        if amt is not None:
            running += amt
        if is_err:
            it["issues"].append("amount_error")
        elif q is not None and rate is not None and amt is not None:
            it["checked"] = True
            exp = q * rate
            it["recalculated"], it["difference"] = round(exp, 2), round(amt - exp, 2)
            if abs(exp - amt) > _tol(exp):
                it["issues"].append("arithmetic")
                findings.append(_f("arithmetic", "Potential Error", sname, r1, it, "Amount is not Quantity × Rate", original=amt,
                                   recalculated=round(exp, 2), difference=round(amt - exp, 2), method=f"{q:g} × {rate:g}",
                                   action="Correct the amount or confirm the quantity and rate used."))
        if rate is not None and (q is None or q == 0) and not amt:
            it["issues"].append("no_quantity")
        elif (q or 0) > 0 and rate is None and not is_err:
            it["issues"].append("no_rate")
            findings.append(_f("no_rate", "Potential Error", sname, r1, it, "Quantity given but no rate", original="blank",
                               method="rate cell empty", action="Add the rate (with its source) or remove the item."))
        if qu == "0" or ru == "0":
            it["issues"].append("unit_missing")
            findings.append(_f("unit_missing", "Potential Discrepancy", sname, r1, it, "Unit cell shows 0 (formula with no unit)",
                               original=f"{it['qty_unit'] or '–'} / {it['rate_unit'] or '–'}", method="unit cells read as text",
                               action="Enter the unit of measurement for this item."))
        elif qu and ru and qu != ru:
            it["issues"].append("unit_mismatch")
            findings.append(_f("unit_mismatch", "Potential Discrepancy", sname, r1, it, "Quantity unit differs from rate unit",
                               original=f"{it['qty_unit']} vs {it['rate_unit']}", method="units compared after normalising (sqm = sqmt = sq.m …)",
                               action="Quantity and rate must use the same unit, or the amount is wrong by the conversion factor."))
        items.append(it)
    bad = [it for it in items if "amount_error" in it["issues"]]
    if bad:
        findings.append(_f("amount_error", "Potential Error", sname, bad[0]["row"], None, f"{len(bad)} item amount(s) show an Excel error",
                           original=", ".join(f"row {x['row']}" for x in bad[:15]) + ("…" if len(bad) > 15 else ""),
                           method="amount cell holds #REF!, #DIV/0! or similar", rows=[x["row"] for x in bad],
                           action="Repair the amount formulas (and the rates they depend on); these items are missing from every total."))
    noq = [it for it in items if "no_quantity" in it["issues"]]
    if noq:
        findings.append(_f("no_quantity", "Manual Review Required", sname, noq[0]["row"], None,
                           f"{len(noq)} priced item(s) have no quantity (amount 0)",
                           original=", ".join(f"row {x['row']}" for x in noq[:15]) + ("…" if len(noq) > 15 else ""),
                           method="quantity cell empty or zero while a rate is given",
                           action="Confirm these items are not required in this estimate, or fill in the quantities.", rows=[x["row"] for x in noq]))
    by_no, by_desc = {}, {}
    for it in items:
        if it["no"]:
            by_no.setdefault((it["sub_estimate"], it["no"]), []).append(it)
        if it["rate"] is not None and it["qty"]:
            by_desc.setdefault((re.sub(r"\W+", " ", it["description"].lower()).strip()[:90], round(it["rate"], 2), _unit(it["unit"])), []).append(it)
    dups = {no: its for (se, no), its in by_no.items() if len(its) > 1}
    if dups:
        first = min(its[1]["row"] for its in dups.values())
        findings.append(_f("duplicate_no", "Manual Review Required", sname, first, None,
                           f"{len(dups)} item number(s) used more than once in the same block",
                           original="; ".join(f"No. {no}: rows {', '.join(str(x['row']) for x in its)}" for no, its in list(dups.items())[:8]),
                           method="item numbers compared within each sub-estimate block",
                           action="Renumber so each item is unique; check whether a section was pasted twice."))
    for (_d, rate, _u), its in by_desc.items():
        if len(its) > 1:
            findings.append(_f("possible_duplicate", "Manual Review Required", sname, its[1]["row"], its[1],
                               f"Same description, rate and unit appear {len(its)} times",
                               original=", ".join(f"row {x['row']} qty {x['qty']:g}" for x in its), method="description, rate and unit identical within the sheet",
                               action="Verify: legitimate if the items are for different locations or packages; otherwise remove the repeat."))
    good = [t for t in totals if t["stated"] is not None]
    return {"sheet": sname, "sub_estimate": se_no, "sub_estimate_title": se_title, "items": len(items),
            "checked": sum(1 for x in items if x["checked"]), "amount": round(sum(x["amount"] or 0 for x in items), 2),
            "totals": totals, "stated_total": good[-1]["stated"] if good else None, "items_full": items}


def _audit_recap(recap, sheets, findings) -> dict:
    sname, rows = recap
    lines, stated_total, by_label, out_checks = [], None, {}, []
    gst = next((float(m.group(1)) for row in rows for c in row if isinstance(c, str)
                for m in [re.search(r"\bGST\s*@\s*([\d.]+)\s*%", c, re.I)] if m), None)
    for i, row in enumerate(rows):
        r1 = i + 1
        texts = [c for c in row if isinstance(c, str)]
        desc = next((t for t in texts if len(t) > 3), "")
        lab = str(row[0]).strip() if row and row[0] is not None else ""
        amt = _n(row[2]) if len(row) > 2 else None
        if lab:
            by_label.setdefault(lab.lower(), []).append((r1, amt, desc))
        m = re.search(r"sub\s*estimate\s*no\.?\s*([0-9]+[A-Z]?)", desc, re.I)
        if m and amt is not None:
            lines.append({"row": r1, "no": m.group(1).upper(), "description": desc.strip()[:120], "amount": amt})
        if stated_total is None and re.match(r"\s*total\s+civil\s+cost\s*:", desc, re.I) and amt is not None:
            stated_total = (r1, amt)
        pm = re.search(r"@\s*([\d.]+)\s*%.*?\b(?:on|of)\s*\(([A-Z])\)", desc, re.I)
        if pm and amt is not None:
            base = [x for x in by_label.get(f"({pm.group(2).lower()})", []) if x[0] < r1 and x[1] is not None]
            if base:
                b = base[-1]
                exp = float(pm.group(1)) / 100 * b[1]
                how = f"{pm.group(1)}% × row {b[0]} ({b[1]:,.2f})"
                if re.search(r"with\s+gst", desc, re.I) and gst:
                    exp *= 1 + gst / 100
                    how += f" × (1 + {gst:g}% GST)"
                if re.search(r"p\.?\s*a\.?\b|per\s+annum", desc, re.I):
                    years = amt / exp if exp else 0
                    out_checks.append({"row": r1, "description": desc.strip()[:120], "stated": amt, "recalculated": round(exp, 2), "ok": None,
                                       "method": how + f" per year – stated amount equals {years:.2f} years; the period is not stated on the sheet",
                                       "status": "Unable to Verify"})
                    continue
                ok = abs(exp - amt) <= _tol(exp)
                out_checks.append({"row": r1, "description": desc.strip()[:120], "stated": amt, "recalculated": round(exp, 2), "ok": ok,
                                   "method": how})
                if not ok:
                    findings.append(_f("percentage", "Potential Error", sname, r1, {"description": desc.strip()[:120]},
                                       "Percentage line does not match its base", original=amt, recalculated=round(exp, 2),
                                       difference=round(amt - exp, 2), method=f"{pm.group(1)}% of row {b[0]}",
                                       action="Recompute the percentage on the stated base."))
        sm = re.search(r"\(((?:[ivx]+\s*\+\s*)+[ivx]+)\)", desc, re.I)
        if sm and amt is not None:
            parts = [p.strip().lower() for p in sm.group(1).split("+")]
            vals = []
            for p in parts:
                cand = [x for x in by_label.get(p, []) if x[0] < r1 and x[1] is not None]
                vals.append(cand[-1] if cand else None)
            if all(vals):
                exp = sum(v[1] for v in vals)
                ok = abs(exp - amt) <= _tol(exp)
                out_checks.append({"row": r1, "description": desc.strip()[:120], "stated": amt, "recalculated": round(exp, 2), "ok": ok,
                                   "method": "sum of rows " + ", ".join(str(v[0]) for v in vals)})
                if not ok:
                    findings.append(_f("centage_sum", "Potential Error", sname, r1, {"description": desc.strip()[:120]},
                                       "Sum line does not equal its parts", original=amt, recalculated=round(exp, 2), difference=round(amt - exp, 2),
                                       method="sum of the listed lines", action="Correct the sum range."))
    checks = list(out_checks)
    if lines and stated_total:
        s = sum(x["amount"] for x in lines)
        ok = abs(s - stated_total[1]) <= _tol(s)
        checks.insert(0, {"row": stated_total[0], "description": "Total civil cost = sum of sub-estimates", "stated": stated_total[1],
                          "recalculated": round(s, 2), "ok": ok, "method": f"sum of {len(lines)} sub-estimate lines"})
        if not ok:
            findings.append(_f("recap_total", "Potential Error", sname, stated_total[0], {"description": "Total civil cost"},
                               "Recap total does not equal the sum of sub-estimates", original=stated_total[1], recalculated=round(s, 2),
                               difference=round(stated_total[1] - s, 2), method=f"sum of {len(lines)} lines", action="Correct the recap total."))
    links = []
    blocks = [{"sheet": sh["sheet"], **t} for sh in sheets for t in sh["totals"] if t["stated"] is not None]
    for ln in lines:
        same = [b for b in blocks if b["sub_estimate"] == ln["no"]]
        hit = next((b for b in same if abs(b["stated"] - ln["amount"]) <= max(_tol(b["stated"]), 1.0)), None)
        if hit is None and len(same) > 1 and abs(sum(b["stated"] for b in same) - ln["amount"]) <= _tol(ln["amount"]):
            links.append({**ln, "sheet": ", ".join(b["sheet"] for b in same), "sheet_total": round(sum(b["stated"] for b in same), 2),
                          "status": "Match", "note": "sum of the blocks labelled with this sub-estimate"})
            continue
        if hit:
            others = [b["sheet"] for b in same if b is not hit]
            links.append({**ln, "sheet": f"{hit['sheet']} (row {hit['row']})", "sheet_total": round(hit["stated"], 2), "status": "Match",
                          "note": f"Also labelled sub-estimate {ln['no']}: {', '.join(others)} – check its header" if others else ""})
            continue
        by_amt = next((b for b in blocks if abs(b["stated"] - ln["amount"]) <= max(_tol(b["stated"]), 1.0)), None)
        if by_amt:
            links.append({**ln, "sheet": f"{by_amt['sheet']} (row {by_amt['row']})", "sheet_total": round(by_amt["stated"], 2), "status": "Check",
                          "note": f"Amount matches this sheet, but its header says sub-estimate {by_amt['sub_estimate']}"})
            findings.append(_f("header_label", "Manual Review Required", by_amt["sheet"], by_amt["row"], {"description": ln["description"]},
                               f"Sheet header says sub-estimate {by_amt['sub_estimate']}, but its total is recap line {ln['no']}",
                               original=f"header: {by_amt['sub_estimate']}", recalculated=f"recap: {ln['no']}",
                               method="block total matched to the recap amount", action="Correct the sub-estimate number in the sheet header."))
            continue
        if same:
            st = same[0]
            links.append({**ln, "sheet": f"{st['sheet']} (row {st['row']})", "sheet_total": round(st["stated"], 2), "status": "Potential Error",
                          "note": f"Differs by {ln['amount'] - st['stated']:,.2f}"})
            findings.append(_f("recap_link", "Potential Error", sname, ln["row"], {"description": ln["description"]},
                               f"Recap amount for sub-estimate {ln['no']} differs from its abstract sheet", original=ln["amount"],
                               recalculated=round(st["stated"], 2), difference=round(ln["amount"] - st["stated"], 2),
                               method=f"total of {st['sheet']} row {st['row']}", action="Make the recap pick up the abstract sheet total."))
            continue
        links.append({**ln, "sheet": None, "sheet_total": None, "status": "Unable to Verify",
                      "note": "No abstract block with a readable total was found for this sub-estimate (its sheet may use another layout or show #REF!)."})
    return {"sheet": sname, "lines": lines, "checks": checks, "links": links}


def audit_run(run_dir: str, workbooks: list[tuple[str, str]]) -> dict:
    cache = os.path.join(run_dir, "boq.json")
    key = [CACHE_VERSION, sorted(n for n, _ in workbooks)]
    got = load_json(cache)
    if got and got.get("key") == key:
        return got
    out = {"key": key, "workbooks": []}
    for name, path in workbooks:
        try:
            out["workbooks"].append(audit_workbook(path, name))
        except Exception as e:      # damaged workbook: report it, keep the rest working
            out["workbooks"].append({"workbook": name, "error": f"Could not read the workbook: {str(e)[:160]}", "sheets": [], "items": [],
                                     "findings": [], "recap": None, "error_sheets": [], "totals": {}})
    save_json(cache, out)
    return out
