"""PDF text extraction with layout-aware line reconstruction.

Tables in DPR PDFs come out of naive text extraction one cell per line. We
rebuild visual rows by clustering words on their vertical position, so that a
table row like "3 | 134+560 | 22.50 | Yes | 1 x 20 | 5.5 | 12o" becomes one
line we can parse with simple patterns, while keeping the page number for
evidence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import fitz  # PyMuPDF


@dataclass
class Line:
    page: int          # 1-based page number
    y: float           # vertical position (for ordering)
    text: str          # words joined with single spaces
    cells: list[str]   # words grouped into cells by horizontal gaps


@dataclass
class PdfDoc:
    path: str
    name: str
    page_count: int
    pages_text: list[str] = field(default_factory=list)   # raw text per page
    lines: list[Line] = field(default_factory=list)       # reconstructed rows
    toc: list = field(default_factory=list)               # [level, title, page] from the PDF outline

    def chapter(self, page: int | None) -> str:
        """Nearest outline heading at or before `page` (e.g. '6.4. Pavement Design')."""
        if not page or not self.toc:
            return ""
        best, best_pg = "", 0
        for _lvl, title, pg in self.toc:
            if pg and best_pg <= pg <= page:
                best, best_pg = title, pg
        best = _WS.sub(" ", best or "").strip()
        if len(best) > 60:  # some outlines carry a whole sentence; keep the heading part
            best = best[:60].rsplit(" ", 1)[0] + "…"
        return best

    def page_lines(self, page: int) -> list[Line]:
        return [l for l in self.lines if l.page == page]

    def full_text(self) -> str:
        return "\n".join(self.pages_text)


_WS = re.compile(r"\s+")


def _cluster_rows(words, y_tol=3.0):
    """Group words (x0,y0,x1,y1,text,...) into rows by vertical centre."""
    items = sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    rows: list[list] = []
    centres: list[float] = []
    for w in items:
        c = (w[1] + w[3]) / 2
        if rows and abs(c - centres[-1]) <= y_tol:
            rows[-1].append(w)
            # running average keeps long rows stable
            centres[-1] = (centres[-1] * (len(rows[-1]) - 1) + c) / len(rows[-1])
        else:
            rows.append([w])
            centres.append(c)
    return rows, centres


def _row_to_cells(row, gap=7.0):
    row = sorted(row, key=lambda w: w[0])
    cells, cur, last_x1 = [], [], None
    for w in row:
        if last_x1 is not None and w[0] - last_x1 > gap:
            cells.append(" ".join(cur))
            cur = []
        cur.append(w[4])
        last_x1 = w[2]
    if cur:
        cells.append(" ".join(cur))
    return cells


def load_pdf(path: str, name: str | None = None, max_pages: int | None = None) -> PdfDoc:
    doc = fitz.open(path)
    out = PdfDoc(path=path, name=name or path.split("\\")[-1].split("/")[-1], page_count=len(doc))
    try:
        out.toc = [t[:3] for t in doc.get_toc(simple=True)]
    except Exception:  # damaged outline: chapter references are optional
        out.toc = []
    for i, page in enumerate(doc):
        if max_pages and i >= max_pages:
            out.pages_text.append("")
            continue
        out.pages_text.append(page.get_text())
        words = page.get_text("words")
        # Very dense vector drawings produce thousands of tiny labels; keep them
        # but use a tighter tolerance so rows do not merge.
        tol = 2.0 if len(words) > 4000 else 3.0
        rows, centres = _cluster_rows(words, y_tol=tol)
        for row, c in zip(rows, centres):
            cells = _row_to_cells(row)
            text = _WS.sub(" ", " ".join(cells)).strip()
            if text:
                out.lines.append(Line(page=i + 1, y=c, text=text, cells=cells))
    doc.close()
    return out
