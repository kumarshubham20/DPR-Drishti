"""Optional OCR for scanned PDF pages.

Design rules (hackathon brief, Part A):
  * OCR text is never mixed into the text layer. Automated checks run only on the PDF text layer
    and Excel cells; OCR output is stored separately, per page, with the engine's confidence.
  * Every OCR result is marked "needs human verification" until an officer confirms it.
  * No engine is bundled. If Tesseract (pytesseract + the tesseract binary) or RapidOCR is installed
    it is used; otherwise scanned pages are reported with status "engine_unavailable" and routed to
    manual entry. Nothing is guessed from pixels.

An engine is any callable  engine(png_bytes) -> list[(text, confidence_0_to_1)].
Tests inject a fake engine with set_engine().
"""
from __future__ import annotations

import shutil

import fitz  # PyMuPDF

MIN_CHARS_PER_PAGE = 40      # below this a page is treated as having no usable text layer
LOW_CONFIDENCE = 0.80        # OCR lines below this are flagged for close checking
MAX_OCR_PAGES = 60           # bound the work per document; the rest are listed as not processed
LOW_SHARE_LIMIT = 0.15       # a page with this share of low-confidence lines is "low confidence"
MAX_LINES_KEPT = 400         # per page, for the officer's line-by-line check
# Characters expected in English engineering documents. Anything else (for example CJK characters that a
# multilingual model produces for a drawing symbol) marks the line as suspect.
_ALLOWED_EXTRA = set("ØøΦφ°±×÷µ²³½¼¾–—‘’“”•…₹√≤≥∞Δδ€£")
KNOWN_LIMITS = [
    "Symbols such as Ø (bar diameter), ° and ± may be read as 0, o or + – check every dimension against the page.",
    "Very small text (drawing numbers, dimension labels) may be dropped or garbled.",
    "Words may run together where the page has tight spacing.",
]


def _suspect(text: str) -> bool:
    """True when the text contains characters that should not occur in an English DPR (likely a misread)."""
    return any(ord(ch) > 0x2FF and ch not in _ALLOWED_EXTRA for ch in text)


def assess_page(items: list) -> dict:
    """Readability verdict for one OCR'd page. items = [(text, confidence)]. Never upgrades a page to 'verified'."""
    if not items:
        return {"readability": "not readable", "flags": ["The engine found no text on this page. Read the page yourself."]}
    n = len(items)
    low = sum(1 for t, c in items if c < LOW_CONFIDENCE or _suspect(t))
    sus = sum(1 for t, _ in items if _suspect(t))
    mean = sum(c for _, c in items) / n
    flags = []
    if mean < LOW_CONFIDENCE:
        flags.append(f"Average engine confidence {round(mean * 100)} % is below {round(LOW_CONFIDENCE * 100)} %.")
    if low / n >= LOW_SHARE_LIMIT:
        flags.append(f"{low} of {n} lines are low-confidence or suspect.")
    if sus:
        flags.append(f"{sus} line(s) contain characters that do not belong in an English document – likely misread symbols.")
    if mean < 0.5:
        return {"readability": "not readable", "flags": flags or ["Engine confidence is very low."]}
    if flags:
        return {"readability": "low confidence – check every value", "flags": flags}
    return {"readability": "readable – verify before use", "flags": []}
_ENGINE = {"fn": None, "name": None, "probed": False}


def set_engine(fn, name: str = "test engine"):
    """Install an OCR engine (or None to disable). Used by tests and by deployments with their own engine."""
    _ENGINE.update(fn=fn, name=name if fn else None, probed=True)


def reset_engine():
    """Forget any installed or injected engine so the next call probes the server again."""
    _ENGINE.update(fn=None, name=None, probed=False)


def _probe():
    if _ENGINE["probed"]:
        return
    _ENGINE["probed"] = True
    try:                                   # Tesseract via pytesseract
        import io

        import pytesseract
        from PIL import Image
        if shutil.which("tesseract") or getattr(pytesseract.pytesseract, "tesseract_cmd", "") not in ("", "tesseract"):
            def _tess(png):
                d = pytesseract.image_to_data(Image.open(io.BytesIO(png)), output_type=pytesseract.Output.DICT)
                out = []
                for t, c in zip(d["text"], d["conf"]):
                    if t.strip() and float(c) >= 0:
                        out.append((t.strip(), float(c) / 100.0))
                return out
            _ENGINE.update(fn=_tess, name="Tesseract")
            return
    except Exception:
        pass
    try:                                   # RapidOCR (ONNX models)
        from rapidocr_onnxruntime import RapidOCR
        _r = RapidOCR()

        def _rapid(png):
            res, _ = _r(png)
            return [(t, float(c)) for _box, t, c in (res or [])]
        _ENGINE.update(fn=_rapid, name="RapidOCR")
    except Exception:
        pass


def engine_name() -> str | None:
    _probe()
    return _ENGINE["name"]


def low_text_pages(pages_text: list[str]) -> list[int]:
    """1-based numbers of pages whose text layer is too thin to read (scanned or image-only)."""
    return [i + 1 for i, t in enumerate(pages_text) if len((t or "").strip()) < MIN_CHARS_PER_PAGE]


def ocr_pages(path: str, pages: list[int], dpi: int = 200) -> dict:
    """OCR the given 1-based pages. Returns a result kept apart from the text layer."""
    _probe()
    out = {"engine": _ENGINE["name"], "source": "ocr", "pages": [], "not_processed": [],
           "verification": "needs human verification", "known_limits": KNOWN_LIMITS}
    if not pages:
        out["status"] = "not_needed"
        return out
    if not _ENGINE["fn"]:
        out["status"] = "engine_unavailable"
        out["not_processed"] = list(pages)
        out["message"] = ("No OCR engine is installed on this server, so the text on these pages was not read. "
                          "Enter the values you need manually, or install Tesseract and re-run the analysis.")
        return out
    todo, rest = pages[:MAX_OCR_PAGES], pages[MAX_OCR_PAGES:]
    doc = fitz.open(path)
    try:
        for pg in todo:
            try:
                png = doc[pg - 1].get_pixmap(dpi=dpi).tobytes("png")
                items = [(str(t), max(0.0, min(1.0, float(c)))) for t, c in (_ENGINE["fn"](png) or []) if str(t).strip()]
            except Exception as e:          # one bad page must not stop the rest
                out["pages"].append({"page": pg, "text": "", "confidence": None, "low_confidence_words": 0,
                                     "error": str(e)[:160], "verified": False, "readability": "not readable",
                                     "flags": ["The engine failed on this page. Read the page yourself."], "lines": []})
                continue
            conf = round(sum(c for _, c in items) / len(items), 3) if items else None
            out["pages"].append({"page": pg, "text": " ".join(t for t, _ in items), "confidence": conf,
                                 "low_confidence_words": sum(1 for t, c in items if c < LOW_CONFIDENCE or _suspect(t)),
                                 "words": len(items), "verified": False, **assess_page(items),
                                 "lines": [{"text": t, "confidence": round(c, 3),
                                            "flag": "suspect characters" if _suspect(t) else "low confidence" if c < LOW_CONFIDENCE else ""}
                                           for t, c in items[:MAX_LINES_KEPT]]})
    finally:
        doc.close()
    out["not_processed"] = rest
    out["status"] = "done"
    if rest:
        out["message"] = f"{len(rest)} further page(s) were not processed (limit {MAX_OCR_PAGES} per document)."
    return out
