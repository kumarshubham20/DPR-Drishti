"""Cost estimate / BOQ workbook audit.

Reads the workbook twice (cached values and formulas) and extracts:
  * formula errors (#REF!, #DIV/0!, ...) with cell addresses
  * the recapitulation (sub-estimates, total civil cost)
  * abstract sheets: Qty x Rate = Amount arithmetic, duplicated items
  * a TCS schedule sheet if present (to compare with the PDF schedule)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import openpyxl
from openpyxl.utils import get_column_letter

ERR_VALUES = ("#REF!", "#DIV/0!", "#VALUE!", "#N/A", "#NAME?", "#NUM!", "#NULL!")


@dataclass
class SheetErrors:
    sheet: str
    cells: list[str] = field(default_factory=list)     # addresses with error values
    samples: list[str] = field(default_factory=list)   # "A1: =+'X'!#REF!"
    broken_formulas: int = 0


@dataclass
class RecapLine:
    sheet: str
    row: int
    number: int | None
    description: str
    amount: float | None


@dataclass
class ArithIssue:
    sheet: str
    row: int
    description: str
    qty: float
    rate: float
    amount: float
    expected: float


@dataclass
class WorkbookAudit:
    name: str
    sheets: list[str] = field(default_factory=list)
    errors: list[SheetErrors] = field(default_factory=list)
    recaps: dict[str, list[RecapLine]] = field(default_factory=dict)
    recap_totals: dict[str, tuple[float, int]] = field(default_factory=dict)  # sheet -> (value, row)
    arithmetic: list[ArithIssue] = field(default_factory=list)
    duplicates: list[tuple[str, str, list[int]]] = field(default_factory=list)
    total_issues: list[tuple[str, int, float, float]] = field(default_factory=list)
    untotalled: list[tuple[str, int, int, float, int]] = field(default_factory=list)  # sheet, from, to, sum, error items
    tcs_rows: list[dict] = field(default_factory=list)
    tcs_sheet: str | None = None
    rows_checked: int = 0


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


def audit_workbook(path: str, name: str) -> WorkbookAudit:
    wa = WorkbookAudit(name=name)
    wb_v = openpyxl.load_workbook(path, data_only=True, read_only=True)
    wb_f = openpyxl.load_workbook(path, data_only=False, read_only=True)
    wa.sheets = list(wb_v.sheetnames)

    for sname in wb_v.sheetnames:
        ws_v, ws_f = wb_v[sname], wb_f[sname]
        se = SheetErrors(sheet=sname)
        rows_v = list(ws_v.iter_rows(values_only=True))
        rows_f = list(ws_f.iter_rows(values_only=True))
        for r, (rv, rf) in enumerate(zip(rows_v, rows_f), start=1):
            for c, (v, f) in enumerate(zip(rv, rf), start=1):
                if isinstance(v, str) and v.strip() in ERR_VALUES:
                    addr = f"{get_column_letter(c)}{r}"
                    se.cells.append(addr)
                    if len(se.samples) < 6:
                        se.samples.append(f"{addr}: value {v.strip()}" + (f", formula {str(f)[:70]}" if isinstance(f, str) and f.startswith("=") else ""))
                if isinstance(f, str) and f.startswith("=") and "#REF!" in f:
                    se.broken_formulas += 1
        if se.cells or se.broken_formulas:
            wa.errors.append(se)

        low = sname.lower()
        if low.startswith("recap"):
            _read_recap(wa, sname, rows_v)
        if low.startswith("abs"):
            _check_abstract(wa, sname, rows_v)
        if "tcs" in low and "old" not in low and wa.tcs_sheet is None:
            _read_tcs(wa, sname, rows_v)
    wb_v.close()
    wb_f.close()
    return wa


def _read_recap(wa: WorkbookAudit, sname: str, rows):
    lines = []
    for r, row in enumerate(rows, start=1):
        cells = [c for c in row if c is not None]
        texts = [c for c in cells if isinstance(c, str)]
        desc = next((t for t in texts if "sub estimate" in t.lower()), None)
        if desc:
            m = re.search(r"sub\s*estimate\s*no\.?\s*(\d+)", desc, re.I)
            nums = [_num(c) for c in row[2:4] if _num(c) is not None]
            lines.append(RecapLine(sname, r, int(m.group(1)) if m else None, desc.strip(), nums[0] if nums else None))
        if any(isinstance(t, str) and t.strip().lower().startswith("total civil cost:") for t in texts):
            vals = [_num(c) for c in row if _num(c) is not None]
            if vals:
                wa.recap_totals[sname] = (vals[0], r)
    wa.recaps[sname] = lines


def _check_abstract(wa: WorkbookAudit, sname: str, rows):
    hdr_row = None
    cols = {}
    for r, row in enumerate(rows[:15]):
        labels = [str(c).strip().lower() if c is not None else "" for c in row]
        q = next((i for i, l in enumerate(labels) if l in ("qty", "qty.", "quantity")), None)
        rt = next((i for i, l in enumerate(labels) if l.startswith("rate")), None)
        am = next((i for i, l in enumerate(labels) if l.startswith("amount")), None)
        if q is not None and rt is not None and am is not None:
            hdr_row, cols = r, {"q": q, "r": rt, "a": am}
            break
    if hdr_row is None:
        return
    seen: dict[tuple, list[int]] = {}
    running = 0.0
    block_start, block_err = hdr_row + 2, 0
    for r in range(hdr_row + 1, len(rows)):
        row = rows[r]
        if max(cols.values()) >= len(row):
            continue
        if any(isinstance(c, str) and re.search(r"sub\s*estimate", c, re.I) for c in row):
            if running or block_err:
                wa.untotalled.append((sname, block_start, r, running, block_err))
            running, block_err, block_start = 0.0, 0, r + 2
            continue
        if isinstance(row[cols["a"]], str) and row[cols["a"]].strip() in ERR_VALUES:
            block_err += 1
        q, rt, am = _num(row[cols["q"]]), _num(row[cols["r"]]), _num(row[cols["a"]])
        strs = [c for c in row if isinstance(c, str)]
        desc = max(strs, key=len) if strs else ""
        if any(isinstance(c, str) and c.strip().lower().startswith("total") for c in row[:3]):
            # totals sit in the amount column or the one just left of it
            near = [_num(row[i]) for i in (cols["a"], cols["a"] - 1) if 0 <= i < len(row)]
            stated = next((v for v in near if v is not None), None)
            if stated is None:
                continue  # stray "Total" label without a figure
            if running and abs(stated - running) > max(10.0, 1e-6 * stated):
                wa.total_issues.append((sname, r + 1, stated, running))
            break
        if am is not None and q is not None:
            running += am
        if len(desc) < 9:
            desc = ""
        if q is None or rt is None or am is None or not desc:
            continue
        if max(q, rt, am) < 50 and all(float(x).is_integer() for x in (q, rt, am)):
            continue  # column-number header rows such as "1 2 3 ... 5 8"
        wa.rows_checked += 1
        exp = q * rt
        if abs(exp - am) > max(1.0, 0.005 * abs(exp)):
            wa.arithmetic.append(ArithIssue(sname, r + 1, desc[:120], q, rt, am, exp))
        if desc and q:
            key = (desc.strip().lower()[:80], round(rt, 2))
            seen.setdefault(key, []).append(r + 1)
    for (d, _), rws in seen.items():
        if len(rws) > 1:
            wa.duplicates.append((sname, d, rws))


def _read_tcs(wa: WorkbookAudit, sname: str, rows):
    out = []
    for r, row in enumerate(rows, start=1):
        if len(row) < 6:
            continue
        a, b = _num(row[1]), _num(row[2])
        if a is None or b is None or a < 1000:  # chainages stored in metres e.g. 136100
            continue
        desc = " ".join(str(c) for c in row[4:6] if isinstance(c, str))
        out.append({"row": r, "from_km": a / 1000.0, "to_km": b / 1000.0, "length": _num(row[3]),
                    "tcs": str(row[4]) if row[4] is not None else "", "desc": desc[:160]})
    if out:
        wa.tcs_rows = out
        wa.tcs_sheet = sname
