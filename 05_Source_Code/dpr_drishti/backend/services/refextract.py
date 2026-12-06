"""Text, table and clause-heading extraction from an uploaded reference PDF.

What it does:   stores the text of every page and the tables PyMuPDF can detect, and proposes clause
                candidates from headings that appear literally in the text ("2.10.2 Vertical clearance",
                "Table 2.1 Design speed"), each with its page and the text that follows it.
What it never does: approve anything, enter a numeric limit, or create a clause number that is not
                printed in the document. Every candidate is stored as 'proposed' for an authorised
                user to review. Scanned PDFs without a text layer are reported, not guessed (no OCR).
"""
from __future__ import annotations

import json
import re
import threading

import pymupdf

from core.db import db, log, now

CLAUSE_RE = re.compile(r"^\s*((?:Cl(?:ause)?\.?\s*)?\d{1,2}(?:\.\d{1,3}){1,4})\.?\s+([A-Z(][^\n]{2,160})$")
TABLE_RE = re.compile(r"^\s*(Table\s+\d{1,2}(?:\.\d{1,3}){0,3}[A-Z]?)\s*[:.\-–]?\s*([^\n]{0,160})$", re.I)
TOC_LINE = re.compile(r"(\.{4,}|…{2,}|\s{3,})\s*\d{1,4}\s*$")       # "2.10 Clearances ........ 37"
UNIT_START = re.compile(r"^(m|mm|cm|km|kmph|km/h|%|t|kn|mpa|no\.?|nos\.?)\b", re.I)
MAX_CANDIDATES = 500
MAX_TABLE_PAGES = 400
EXCERPT_CHARS = 1200


def _norm_clause(no: str) -> str:
    n = re.sub(r"^Cl(?:ause)?\.?\s*", "", no, flags=re.I).strip()
    return n if n.lower().startswith("table") else f"Cl. {n}"


def extract_document(path: str) -> dict:
    """Pure function (no database): pages, tables and clause candidates of one PDF."""
    doc = pymupdf.open(path)
    pages, cands, seen = [], [], set()
    try:
        for i, pg in enumerate(doc, start=1):
            text = pg.get_text("text") or ""
            tables = []
            if i <= MAX_TABLE_PAGES and hasattr(pg, "find_tables"):
                try:
                    for tb in pg.find_tables().tables[:6]:
                        data = tb.extract() or []
                        rows = [[(c or "").strip()[:120] for c in r] for r in data[:40]]
                        if rows and any(any(c for c in r) for r in rows):
                            tables.append(rows)
                except Exception:  # table detection is best effort; the text is always kept
                    pass
            pages.append({"page": i, "text": text, "tables": tables})
            lines = text.splitlines()
            for j, ln in enumerate(lines):
                if len(cands) >= MAX_CANDIDATES:
                    break
                m = CLAUSE_RE.match(ln) or TABLE_RE.match(ln)
                if not m or TOC_LINE.search(ln):
                    continue
                title = m.group(2).strip()
                if m.re is CLAUSE_RE and (UNIT_START.match(title) or not re.search(r"[A-Za-z]{3,}", title)):
                    continue                                   # "2.5 m wide" is a dimension, not a heading
                no = _norm_clause(m.group(1))
                if no in seen:
                    continue
                body = []
                for nxt in lines[j + 1:]:
                    if CLAUSE_RE.match(nxt) or TABLE_RE.match(nxt):
                        break
                    body.append(nxt.strip())
                    if sum(len(b) for b in body) > EXCERPT_CHARS:
                        break
                seen.add(no)
                cands.append({"clause": no, "title": title[:200], "page": i,
                              "excerpt": (ln.strip() + "\n" + " ".join(b for b in body if b)).strip()[:EXCERPT_CHARS]})
    finally:
        doc.close()
    chars = sum(len(p["text"].strip()) for p in pages)
    return {"pages": pages, "candidates": cands, "page_count": len(pages), "has_text": chars >= 40 * max(1, len(pages)) * 0.25}


def run_extraction(ref_id: int, file_id: int, path: str, user_id: int | None):
    """Background job: replaces earlier page text and earlier *proposed extracted* candidates of this
    reference; approved, manual and carried clauses are never touched."""
    try:
        out = extract_document(path)
        with db() as con:
            con.execute("DELETE FROM ref_pages WHERE ref_id = ?", (ref_id,))
            con.executemany("INSERT INTO ref_pages (ref_id, file_id, page, text, tables) VALUES (?,?,?,?,?)",
                            [(ref_id, file_id, p["page"], p["text"], json.dumps(p["tables"], ensure_ascii=False)) for p in out["pages"]])
            con.execute("UPDATE ref_files SET pages = ? WHERE id = ?", (out["page_count"], file_id))
            con.execute("DELETE FROM ref_clauses WHERE ref_id = ? AND origin = 'extracted' AND state = 'proposed'", (ref_id,))
            have = {r[0] for r in con.execute("SELECT clause FROM ref_clauses WHERE ref_id = ?", (ref_id,)).fetchall()}
            new = [c for c in out["candidates"] if c["clause"] not in have]
            con.executemany("""INSERT INTO ref_clauses (ref_id, clause, title, requirement, rule_key, state, origin, page, excerpt, created_by, created_at)
                               VALUES (?,?,?,'','','proposed','extracted',?,?,?,?)""",
                            [(ref_id, c["clause"], c["title"], c["page"], c["excerpt"], user_id, now()) for c in new])
            ntab = sum(len(p["tables"]) for p in out["pages"])
            if not out["has_text"]:
                status, msg = "no_text", (f"{out['page_count']} pages, but almost no text layer (scanned document). Clauses must be entered "
                                          "manually; no text was guessed.")
            else:
                status, msg = "done", (f"{out['page_count']} pages read, {ntab} tables detected, {len(new)} clause headings proposed for review "
                                       f"({len(out['candidates']) - len(new)} already recorded).")
            con.execute("UPDATE refs SET extract_status = ?, extract_message = ? WHERE id = ?", (status, msg, ref_id))
            log(con, user_id, "Reference text extracted", entity="reference", entity_id=ref_id, details=msg)
    except Exception as e:  # keep the reference; report the failure
        with db() as con:
            con.execute("UPDATE refs SET extract_status = 'failed', extract_message = ? WHERE id = ?", (f"Extraction failed: {e}"[:300], ref_id))


def start_extraction(ref_id: int, file_id: int, path: str, user_id: int | None, wait: bool = False):
    with db() as con:
        con.execute("UPDATE refs SET extract_status = 'running', extract_message = 'Reading the document…' WHERE id = ?", (ref_id,))
    t = threading.Thread(target=run_extraction, args=(ref_id, file_id, path, user_id), daemon=True)
    t.start()
    if wait:
        t.join()
