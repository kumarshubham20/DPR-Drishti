"""Drawing intelligence: what each drawing sheet says, and whether the schedules agree.

What this module does and does NOT do (shown to users as well):
  * it reads the drawing's TEXT LAYER – title-block fields and labelled annotations such as
    "SPAN ARRANGEMENT 3 x 30.0 m" or "Ch. 136+310". This is text extraction, not geometric
    interpretation: dimension lines and drawn geometry are not measured.
  * a sheet without a text layer (scanned) or an image file is reported as such and routed to
    manual entry – no OCR engine is installed, so nothing is guessed from pixels.
  * every value keeps its document, page and the exact text it was read from; a reviewer can
    confirm, correct or reject it, and corrected values are used in the comparisons.

Extraction is cached per run (drawings.json). Reviewer decisions live in the database
(drawing_field_reviews) and are applied when the result is read.
"""
from __future__ import annotations

import os
import re

import pymupdf

from core.storage import load_json, save_json

CACHE_VERSION = "dv1"
MAX_SHEETS = 300
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".tif", ".tiff")
DRAWING_TYPES = ("TCS_DRAWINGS", "PLAN_PROFILE", "GAD", "DRAWING")
DRAWING_NAME = re.compile(r"\b(gad|general\s*arrangement|drawing|drg|dwg|plan\s*(and|&)\s*profile|tcs)\b", re.I)
NOT_DRAWING = re.compile(r"schedule|report", re.I)

FIELDS = {  # field -> (label, unit)
    "title": ("Drawing title", ""), "drawing_no": ("Drawing number", ""), "revision": ("Revision", ""), "scale": ("Scale", ""),
    "structure": ("Structure type / identifier", ""), "chainage": ("Chainage", "km"), "span_arrangement": ("Span arrangement", ""),
    "total_length": ("Total length", "m"), "width": ("Overall width", "m"), "tcs": ("TCS type", ""),
    "carriageway": ("Carriageway width (per direction)", "m"), "camber": ("Camber", "%"),
}
MANUAL_FIELDS = ("title", "drawing_no", "revision", "structure", "chainage", "span_arrangement", "total_length", "width")

KIND_WORDS = [  # drawing wording -> Schedule B kinds it may correspond to
    (r"MAJOR\s+BRIDGE|\bMJB\b", ("MAJOR_BRIDGE", "BRIDGE_RECON")),
    (r"MINOR\s+BRIDGE|\bMNB\b", ("MINOR_BRIDGE", "BRIDGE_RECON")),
    (r"\bLVUP\b", ("LVUP",)), (r"\bSVUP\b", ("SVUP",)), (r"\bVUP\b", ("VUP",)), (r"\bPUP\b", ("PUP",)),
    (r"\bFLYOVER\b", ("FLYOVER",)), (r"\bFOB\b|FOOT\s*OVER\s*BRIDGE", ("FOB",)),
    (r"BOX\s+CULVERT", ("BOX_CULVERT", "CULVERT_RECON")), (r"PIPE\s+CULVERT", ("PIPE_CULVERT", "CULVERT_RECON")),
    (r"\bCULVERT\b", ("BOX_CULVERT", "PIPE_CULVERT", "CULVERT_RECON")), (r"\bBRIDGE\b", ("MAJOR_BRIDGE", "MINOR_BRIDGE", "BRIDGE_RECON")),
]
CH_RE = re.compile(r"(?:\bCH(?:AINAGE)?\.?\s*(?:KM\.?)?\s*[:\-]?\s*)?\b(\d{1,3})\s*\+\s*(\d{3})(?:\.\d+)?\b", re.I)
SPAN_RE = re.compile(r"(?:SPAN(?:\s+ARRANGEMENT)?\s*[:\-=]?\s*)(\d{1,2})\s*[xX×]\s*(\d{1,3}(?:\.\d{1,3})?)\s*(m|M)?\b"
                     r"|\b(\d{1,2})\s*[xX×]\s*(\d{1,3}(?:\.\d{1,3})?)\s*(m|M)\b")
LEN_RE = re.compile(r"(?:TOTAL|OVERALL)\s+(?:BRIDGE\s+|STRUCTURE\s+)?LENGTH\s*(?:OF\s+BRIDGE\s*)?[:\-=]?\s*(\d{1,4}(?:\.\d{1,3})?)\s*(mm|m)\b", re.I)
WID_RE = re.compile(r"(?:OVERALL|TOTAL|DECK)\s+WIDTH\s*[:\-=]?\s*(\d{1,3}(?:\.\d{1,3})?)\s*(mm|m)\b", re.I)
REV_RE = re.compile(r"\bREV(?:ISION)?\.?\s*(?:NO\.?)?\s*[:\-]?\s*(R\s?\d{1,2}|[A-Z]\d?|\d{1,2})\b", re.I)
DATE_RE = re.compile(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}")
CODE_RE = re.compile(r"[A-Z0-9]{2,}(?:[/\-][A-Z0-9.\-]+){2,}/?\s*\d*", re.I)


# ----------------------------------------------------------------------------- extraction
def _num(x: str) -> float:
    return float(x)


def _field(field, value, raw, page, method, confidence, **extra):
    return {"field": field, "label": FIELDS[field][0], "unit": FIELDS[field][1], "value": value, "raw": (raw or "")[:240],
            "page": page, "method": method, "confidence": confidence, **extra}


def _blocks(page):
    out = []
    for b in page.get_text("blocks"):
        t = re.sub(r"\s+", " ", b[4]).strip()
        if t:
            out.append(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, t))
    return out


def _label_value(blocks, label_re: str, value_ok, max_dist=140):
    """A title-block value: text after the label in the same block, else the nearest block that looks like a value."""
    lab = re.compile(label_re, re.I)
    for cx, cy, t in blocks:
        m = lab.search(t)
        if not m:
            continue
        rest = t[m.end():].strip(" :|-")
        rest = re.split(r"\s\|\s|(?:DESIGNED|CHECKED|APPROVED|DRAWN|SCALE|DATE|REV)\b", rest, maxsplit=1, flags=re.I)[0].strip(" :|")
        if rest and value_ok(rest):
            return rest, t, "title-block field (same text box as the label)"
        best = None
        for bx, by, bt in blocks:
            if (bx, by) == (cx, cy) or lab.search(bt) or not value_ok(bt):
                continue
            d = ((bx - cx) ** 2 + (by - cy) ** 2) ** 0.5
            # title blocks are tables: a value sits on the same line as its label (either axis, sheets may be rotated)
            score = (min(abs(bx - cx), abs(by - cy)) > 4, d)
            if d <= max_dist and (best is None or score < best[0]):
                best = (score, bt)
        if best:
            return best[1].strip(" |"), f"{t} … {best[1]}", "title-block field (text box aligned with the label)"
    return None


def _looks_code(t):
    t = t.strip(" |")
    return bool(CODE_RE.fullmatch(t)) and len(t) <= 80 and bool(re.search(r"[A-Z]", t, re.I)) and not DATE_RE.fullmatch(t)


def _looks_title(t):
    return len(re.findall(r"[A-Za-z]", t)) >= 10 and len(t) <= 220 and not re.search(r"DRAWING NO|DESIGNED|CHECKED|DRAWN|CLIENT|PROJECT\s*:|CONSULTANT|ESTATE|AUTHORITY|ADDRESS", t, re.I)


def extract_sheet(page, pno: int, tcs_info: dict | None = None) -> dict:
    words = page.get_text("words")
    text = re.sub(r"\s+", " ", page.get_text("text"))
    w, h = page.rect.width, page.rect.height
    sheet = {"page": pno, "size_mm": [round(w / 72 * 25.4), round(h / 72 * 25.4)], "words": len(words), "fields": [], "notes": []}
    if len(words) < 5:
        sheet["status"] = "no_text"
        sheet["notes"].append("No text layer on this sheet (scanned or drawn as vector outlines). OCR is not installed, "
                              "so nothing was extracted: enter the values manually after checking the drawing.")
        return sheet
    sheet["status"] = "text"
    blocks = _blocks(page)
    hi, med = "High – labelled title-block field", "Medium – pattern found in drawing text"
    for field, lab, ok in (("drawing_no", r"DRAWING\s*NO\.?|DRG\.?\s*NO\.?", _looks_code),
                           ("title", r"(?<!TCS )TITLE\s*:", _looks_title),
                           ("scale", r"\bSCALE\b", lambda t: bool(re.fullmatch(r"(N\.?T\.?S\.?|1\s*:\s*\d+(?:\s*\(.*\))?)", t.strip(" |"), re.I)))):
        got = _label_value(blocks, lab, ok)
        if got:
            conf = hi
            if field == "drawing_no" and got[0].rstrip()[-1:] in "/-":
                conf = "Low – the number looks incomplete (ends with a separator); the sheet number may be drawn, not typed"
            sheet["fields"].append(_field(field, got[0], got[1], pno, got[2], conf))
    m = REV_RE.search(text)
    if m:
        sheet["fields"].append(_field("revision", m.group(1).replace(" ", "").upper(), text[max(0, m.start() - 10):m.end() + 10], pno,
                                      "title-block field 'REV'", hi))
    for pat, kinds in ([] if tcs_info else KIND_WORDS):   # a cross-section sheet is not a structure drawing
        km = re.search(pat, text, re.I)
        if km:
            idm = re.search(pat + r"\s*(?:NO\.?|NUMBER)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/.]{0,15})", text, re.I)
            val = km.group(0).upper() + (f" No. {idm.group(1)}" if idm else "")
            sheet["fields"].append(_field("structure", val, text[max(0, km.start() - 30):km.end() + 40], pno, "structure wording in drawing text",
                                          med, kinds=list(kinds)))
            break
    chs = []
    for cm in CH_RE.finditer(text):
        k = int(cm.group(1)) + int(cm.group(2)) / 1000
        if 0 < k < 2000 and k not in chs:
            chs.append(k)
    if chs:
        labelled = [cm for cm in CH_RE.finditer(text) if re.match(r"CH", cm.group(0), re.I)]
        conf = med if labelled or len(chs) == 1 else "Low – several chainages on the sheet; check which one the drawing refers to"
        sheet["fields"].append(_field("chainage", [round(c, 3) for c in chs[:12]], ", ".join(f"{int(c)}+{round(c % 1 * 1000):03d}" for c in chs[:12]),
                                      pno, "chainage pattern (km+m) in drawing text", conf))
    spans = []
    for sm in SPAN_RE.finditer(text):
        n, l = (sm.group(1), sm.group(2)) if sm.group(1) else (sm.group(4), sm.group(5))
        if n and l and 0 < int(n) <= 60 and 0 < float(l) <= 300:
            spans.append((int(n), float(l), sm.group(0)))
    if spans:
        uniq = sorted({(n, l) for n, l, _ in spans})
        conf = med if len(uniq) == 1 else "Low – more than one span arrangement written on the sheet"
        sheet["fields"].append(_field("span_arrangement", " + ".join(f"{n}x{l:g}" for n, l in uniq), "; ".join(s[2] for s in spans[:4]), pno,
                                      "labelled span arrangement (n x length) in drawing text", conf,
                                      spans=[{"n": n, "length_m": l} for n, l in uniq]))
    for field, rx in (("total_length", LEN_RE), ("width", WID_RE)):
        mm = rx.search(text)
        if mm:
            v = _num(mm.group(1)) / (1000 if mm.group(2).lower() == "mm" else 1)
            sheet["fields"].append(_field(field, round(v, 3), mm.group(0), pno, "labelled dimension in drawing text", med))
    if tcs_info:
        sheet["fields"].append(_field("tcs", tcs_info["tcs"], tcs_info.get("title", ""), pno, "TCS code on the sheet", hi))
        if tcs_info.get("carriageway_7m"):
            sheet["fields"].append(_field("carriageway", 7.0, "dimension 7000 (mm) printed on the section", pno,
                                          "dimension figure 7000 mm present in drawing text (not measured from geometry)",
                                          "Medium – figure present; association with the carriageway is by convention"))
        if tcs_info.get("cambers"):
            sheet["fields"].append(_field("camber", ", ".join(f"{c:g}" for c in tcs_info["cambers"]), "CAMBER … %", pno,
                                          "'CAMBER x %' annotation in drawing text", med))
    if not any(f["field"] in ("structure", "span_arrangement", "tcs", "chainage") for f in sheet["fields"]):
        sheet["notes"].append("Title block read, but no structure, chainage or span annotation was found in the text layer.")
    return sheet


def drawing_documents(res: dict, doc_categories: dict) -> list[str]:
    out = []
    for d in res.get("documents", []):
        n = d["name"]
        if d.get("type") in DRAWING_TYPES or doc_categories.get(n) in ("GAD", "Engineering Drawing") or \
                (n.lower().endswith(".pdf") and DRAWING_NAME.search(n) and not NOT_DRAWING.search(n) and d.get("type") == "OTHER"):
            out.append(n)
    return out


def extract_run(rid: str, run_dir: str, res: dict, doc_categories: dict, image_docs: list[tuple[str, str]], path_of) -> dict:
    """Extraction for every drawing document of a run (cached)."""
    cache = os.path.join(run_dir, "drawings.json")
    names = drawing_documents(res, doc_categories)
    key = [CACHE_VERSION, sorted(names), sorted(n for n, _ in image_docs)]
    got = load_json(cache)
    if got and got.get("key") == key:
        return got
    tcs_by_page = {}
    for d in res.get("tables", {}).get("drawings", []):
        tcs_by_page[(d["doc"], d["page"])] = {"tcs": d["tcs"], "title": d.get("title", ""), "carriageway_7m": "7.0" in str(d.get("carriageway", "")),
                                              "cambers": [float(x) for x in re.findall(r"[\d.]+", str(d.get("camber", "")))]}
    docs = []
    for n in names:
        try:
            path = path_of(n)
        except Exception:
            docs.append({"doc": n, "status": "missing", "message": "Source file no longer available", "sheets": []})
            continue
        try:
            with pymupdf.open(path) as pdf:
                sheets = [extract_sheet(pdf[i], i + 1, tcs_by_page.get((n, i + 1))) for i in range(min(len(pdf), MAX_SHEETS))]
                pages = len(pdf)
        except Exception as e:  # damaged PDF: report, never crash the page
            docs.append({"doc": n, "status": "error", "message": f"Could not read the PDF: {str(e)[:120]}", "sheets": []})
            continue
        docs.append({"doc": n, "status": "ok", "pages": pages, "truncated": pages > MAX_SHEETS, "sheets": sheets,
                     "message": f"Only the first {MAX_SHEETS} sheets were read" if pages > MAX_SHEETS else ""})
    for n, _path in image_docs:
        docs.append({"doc": n, "status": "image", "message": "Image file: OCR is not installed, so no text was read. Enter values manually.",
                     "sheets": [{"page": 1, "status": "image", "words": 0, "fields": [], "notes": ["Image drawing – manual entry only."]}]})
    out = {"key": key, "documents": docs}
    save_json(cache, out)
    return out


# ----------------------------------------------------------------------------- reviews and comparison
def apply_reviews(ext: dict, reviews: list[dict]) -> None:
    """Latest reviewer decision per (doc, page, field) is applied in place."""
    latest = {}
    for r in reviews:                       # ordered oldest first
        latest[(r["doc"], r["page"], r["field"])] = r
    for d in ext["documents"]:
        for s in d["sheets"]:
            seen = set()
            for f in s["fields"]:
                rv = latest.get((d["doc"], s["page"], f["field"]))
                seen.add(f["field"])
                if rv:
                    f["review"] = {k: rv[k] for k in ("action", "value", "note", "by_name", "at")}
                    if rv["action"] == "corrected":
                        f["extracted_value"], f["value"] = f["value"], _parse_manual(f["field"], rv["value"])
            for (doc, page, field), rv in latest.items():
                if doc == d["doc"] and page == s["page"] and field not in seen and rv["action"] in ("entered", "corrected"):
                    s["fields"].append(_field(field, _parse_manual(field, rv["value"]), rv["value"], page, "entered manually by a reviewer",
                                              "Reviewer entry", review={k: rv[k] for k in ("action", "value", "note", "by_name", "at")}))


def _parse_manual(field: str, v: str):
    v = (v or "").strip()
    if field == "chainage":
        return [round(int(a) + int(b) / 1000, 3) for a, b in re.findall(r"(\d{1,3})\s*\+\s*(\d{3})", v)] or v
    if field in ("total_length", "width", "carriageway"):
        try:
            return float(v)
        except ValueError:
            return v
    return v


def validate_manual(field: str, v: str) -> str:
    v = (v or "").strip()
    if not v:
        raise ValueError("Enter a value")
    if len(v) > 200:
        raise ValueError("Value is too long")
    if field == "chainage" and not re.search(r"\d{1,3}\s*\+\s*\d{3}", v):
        raise ValueError("Enter the chainage as km+m, e.g. 136+310")
    if field in ("total_length", "width", "carriageway"):
        try:
            x = float(v)
        except ValueError:
            raise ValueError("Enter a number in metres") from None
        if not 0 < x < 5000:
            raise ValueError("Enter a positive number in metres")
    if field == "span_arrangement" and not re.fullmatch(r"\s*\d{1,2}\s*[xX×]\s*\d{1,3}(\.\d+)?(\s*\+\s*\d{1,2}\s*[xX×]\s*\d{1,3}(\.\d+)?)*\s*", v):
        raise ValueError("Enter the span arrangement as n x length, e.g. 3x30 or 1x20 + 2x25")
    return v


def _spans_of(v) -> list[tuple[int, float]]:
    return [(int(a), float(b)) for a, b in re.findall(r"(\d{1,2})\s*[xX×]\s*(\d{1,3}(?:\.\d+)?)", str(v or ""))]


def _ch(s) -> float | None:
    m = re.match(r"\s*(\d{1,3})\+(\d{1,3})", str(s or ""))
    return int(m.group(1)) + int(m.group(2)) / 1000 if m else None


def compare_run(ext: dict, tables: dict, window_km: float = 0.06) -> list[dict]:
    """Drawing value vs schedule value, per sheet. Nothing is assumed correct."""
    sched = [s for s in tables.get("structures", []) if "Schedule B" in (s.get("doc") or "")]
    tcs_rows = tables.get("tcs", [])
    out = []
    for d in ext["documents"]:
        for s in d["sheets"]:
            f = {x["field"]: x for x in s["fields"]}
            ev = {"doc": d["doc"], "page": s["page"]}
            if s["status"] in ("no_text", "image") and not f:
                out.append({**ev, "check": "Readability", "status": "Manual Review Required", "drawing_value": "–", "compared_value": "–",
                            "method": "text layer check", "confidence": "–", "action": "Enter the key values from the drawing manually."})
                continue
            if "tcs" in f:
                code = f["tcs"]["value"]
                rows = [r for r in tcs_rows if r["tcs"] == code or re.sub(r"[A-Z]$", "", r["tcs"]) == code]
                out.append({**ev, "check": "TCS type in schedule", "drawing_value": code,
                            "compared_value": (f"{len(rows)} segment(s) in the TCS schedule, e.g. {rows[0].get('from', '')}–{rows[0].get('to', '')}"
                                               if rows else "not used in the TCS schedule"),
                            "compared_ref": {"doc": rows[0]["doc"], "page": rows[0]["page"]} if rows else None,
                            "status": "Match" if rows else "Check", "method": "TCS code matched exactly", "confidence": f["tcs"]["confidence"],
                            "action": "" if rows else "Confirm whether this cross-section type is still used, or remove the sheet."})
            st = f.get("structure")
            chs = (f.get("chainage") or {}).get("value")
            if not st:
                continue
            kinds = st.get("kinds") or [k for p, ks in KIND_WORDS if re.search(p, str(st["value"]), re.I) for k in ks]
            if not isinstance(chs, list) or not chs:
                out.append({**ev, "check": "Structure location", "status": "Unable to Verify", "drawing_value": st["value"], "compared_value": "–",
                            "method": "needs a chainage on the drawing", "confidence": st["confidence"],
                            "action": "No chainage was read from the drawing; enter it manually to match the schedule."})
                continue
            cands = [(abs(_ch(r["chainage"]) - c), r, c) for r in sched for c in chs
                     if r["kind"] in kinds and _ch(r["chainage"]) is not None and abs(_ch(r["chainage"]) - c) <= window_km]
            if not cands:
                out.append({**ev, "check": "Structure in Schedule B", "status": "Check", "drawing_value": f"{st['value']} at {_fmt(chs[0])}",
                            "compared_value": f"no {', '.join(k.lower().replace('_', ' ') for k in kinds[:2])} within {round(window_km * 1000)} m in Schedule B",
                            "method": f"kind + chainage within ±{round(window_km * 1000)} m", "confidence": f["chainage"]["confidence"],
                            "action": "Check the chainage on the drawing and in Schedule B."})
                continue
            dist, r, c = min(cands, key=lambda x: x[0])
            ref = {"doc": r["doc"], "page": r["page"]}
            mconf = "High – same kind, same chainage" if dist < 0.0005 else f"Medium – same kind, chainage {round(dist * 1000)} m apart"
            out.append({**ev, "check": "Structure in Schedule B", "status": "Match" if dist < 0.0005 else "Check",
                        "drawing_value": f"{st['value']} at {_fmt(c)}", "compared_value": f"{r['kind'].replace('_', ' ').title()} at {r['chainage']}",
                        "compared_ref": ref, "method": f"kind + chainage within ±{round(window_km * 1000)} m", "confidence": mconf,
                        "action": "" if dist < 0.0005 else "Chainages differ slightly – confirm which is correct."})
            sp = f.get("span_arrangement")
            if sp and r.get("spans"):
                a, b = sorted(_spans_of(sp["value"])), sorted(_spans_of(r["spans"]))
                out.append({**ev, "check": "Span arrangement", "status": "Match" if a == b else "Potential Discrepancy",
                            "drawing_value": sp["value"], "compared_value": r["spans"], "compared_ref": ref,
                            "method": "n x length compared after normalising", "confidence": sp["confidence"],
                            "action": "" if a == b else "Span arrangement differs between drawing and Schedule B – confirm with the designer."})
            tl = f.get("total_length")
            if sp and tl and isinstance(tl["value"], float):
                tot = sum(n * l for n, l in _spans_of(sp["value"]))
                diff = round(tl["value"] - tot, 3)
                out.append({**ev, "check": "Total length vs spans (same drawing)", "status": "Match" if abs(diff) <= 0.5 else "Check",
                            "drawing_value": f"{tl['value']:g} m", "compared_value": f"{tot:g} m from {sp['value']}",
                            "method": "sum of n x span length", "confidence": tl["confidence"],
                            "action": "" if abs(diff) <= 0.5 else f"Differs by {diff:g} m – may include end details or approach slabs; verify."})
            wd = f.get("width")
            if wd and isinstance(wd["value"], float) and r.get("width"):
                ok = abs(wd["value"] - float(r["width"])) <= 0.05
                out.append({**ev, "check": "Overall width", "status": "Match" if ok else "Potential Discrepancy", "drawing_value": f"{wd['value']:g} m",
                            "compared_value": f"{float(r['width']):g} m", "compared_ref": ref, "method": "number compared (±0.05 m)",
                            "confidence": wd["confidence"], "action": "" if ok else "Widths differ – confirm the deck / structure width."})
    drawn = {f["value"] for d in ext["documents"] for s in d["sheets"] for f in s["fields"] if f["field"] == "tcs"}
    if drawn:
        for code in sorted({r["tcs"] for r in tcs_rows}, key=lambda x: (int(re.sub(r"\D", "", x) or 0), x)):
            if code not in drawn and re.sub(r"[A-Z]$", "", code) not in drawn:
                r = next(x for x in tcs_rows if x["tcs"] == code)
                out.append({"doc": r["doc"], "page": r["page"], "check": "Drawing for each TCS type", "status": "Potential Discrepancy",
                            "drawing_value": "no sheet found", "compared_value": f"{code} used in the TCS schedule ({r['from']}–{r['to']})",
                            "compared_ref": {"doc": r["doc"], "page": r["page"]}, "method": "TCS code searched on every drawing sheet",
                            "confidence": "Medium – a sheet without a text layer could hold it", "action": f"Provide or locate the drawing for {code}."})
    return out


def _fmt(k: float) -> str:
    return f"{int(k)}+{round((k - int(k)) * 1000):03d}"


def summary(ext: dict, comparisons: list[dict]) -> dict:
    sheets = [s for d in ext["documents"] for s in d["sheets"]]
    by = {}
    for c in comparisons:
        by[c["status"]] = by.get(c["status"], 0) + 1
    return {"documents": len(ext["documents"]), "sheets": len(sheets),
            "text_sheets": sum(1 for s in sheets if s["status"] == "text"),
            "no_text_sheets": sum(1 for s in sheets if s["status"] in ("no_text", "image")),
            "fields": sum(len(s["fields"]) for s in sheets),
            "reviewed_fields": sum(1 for s in sheets for f in s["fields"] if f.get("review")),
            "comparisons": by}
