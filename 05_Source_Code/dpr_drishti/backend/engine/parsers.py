"""Domain parsers: turn reconstructed PDF lines into highway entities.

Everything here is deterministic and traceable: each entity keeps the file,
page and verbatim row it came from, so every downstream observation can cite
its evidence.
"""
from __future__ import annotations

import re

from .models import CountStatement, Evidence, Parameter, Stretch, Structure, TcsSegment
from .pdf_extract import PdfDoc

# --------------------------------------------------------------------------
# Chainage helpers
# --------------------------------------------------------------------------
CH = r"(\d{1,3})\s?\+\s?(\d{3})"
CH_RE = re.compile(r"(?<![\d.])" + CH + r"(?![\d])")


def ch_to_km(km: str, m: str) -> float:
    return int(km) + int(m) / 1000.0


def fmt_ch(km: float | None) -> str:
    if km is None:
        return "-"
    whole = int(round(km * 1000))
    return f"{whole // 1000}+{whole % 1000:03d}"


def find_chainages(text: str) -> list[float]:
    return [ch_to_km(a, b) for a, b in CH_RE.findall(text)]


# --------------------------------------------------------------------------
# Document classification
# --------------------------------------------------------------------------
DOC_TYPES = {
    "SCHEDULE_A": "Schedule A – Site of the Project",
    "SCHEDULE_B": "Schedule B – Development of the Project Highway",
    "SCHEDULE_C": "Schedule C – Project Facilities",
    "SCHEDULE_D": "Schedule D – Specifications & Standards",
    "TCS_SCHEDULE": "TCS Schedule",
    "TCS_DRAWINGS": "Typical Cross Section Drawings",
    "DPR_MAIN": "DPR Main Report",
    "PAVEMENT_REPORT": "Pavement Design Report",
    "TRAFFIC_REPORT": "Traffic Survey Report",
    "COST_ESTIMATE": "Cost Estimate / BOQ Workbook",
    "PRESENTATION": "Presentation",
    "PLAN_PROFILE": "Plan & Profile Drawings",
    "OTHER": "Other document",
}


def classify(name: str, head_text: str) -> str:
    n = name.lower()
    h = head_text.lower()[:6000]
    if n.endswith((".xlsx", ".xlsm", ".xls")):
        return "COST_ESTIMATE" if ("cost" in n or "boq" in n or "estimate" in n or "recap" in h) else "OTHER"
    if n.endswith((".pptx", ".ppt")):
        return "PRESENTATION"
    for key, pat in (("SCHEDULE_A", r"schedule[\s_-]*a\b"), ("SCHEDULE_B", r"schedule[\s_-]*b\b"),
                     ("SCHEDULE_C", r"schedule[\s_-]*c\b"), ("SCHEDULE_D", r"schedule[\s_-]*d\b")):
        if re.search(pat, n):
            return key
    if "tcs schedule" in n or ("tcs schedule" in h and "description" in h and len(h) < 20000 and "drawing" not in n):
        return "TCS_SCHEDULE"
    if "tcs" in n or "cross section" in n:
        return "TCS_DRAWINGS"
    if "pavement" in n:
        return "PAVEMENT_REPORT"
    if "traffic" in n:
        return "TRAFFIC_REPORT"
    if "main report" in n or "dpr" in n:
        return "DPR_MAIN"
    if "plan" in n and "profile" in n:
        return "PLAN_PROFILE"
    # content based fall-backs
    if "schedule - b" in h or "schedule-b" in h:
        return "SCHEDULE_B"
    if "detailed project report" in h:
        return "DPR_MAIN"
    return "OTHER"


# --------------------------------------------------------------------------
# TCS segments
# --------------------------------------------------------------------------
TCS_ROW = re.compile(r"^(\d{1,3})\s+" + CH + r"\s+" + CH + r"\s+(\d{1,5})\s+(TCS\s?-\s?\d+\s?[A-Z]?)\b\s*(.*)$")


def norm_tcs(code: str) -> str:
    return re.sub(r"\s+", "", code.upper())


def parse_tcs_segments(doc: PdfDoc) -> list[TcsSegment]:
    segs = []
    for ln in doc.lines:
        m = TCS_ROW.match(ln.text)
        if not m:
            continue
        sr, a1, a2, b1, b2, length, code, desc = m.groups()
        segs.append(TcsSegment(
            start=ch_to_km(a1, a2), end=ch_to_km(b1, b2), length=float(length), tcs=norm_tcs(code),
            desc=desc.strip(),
            ev=Evidence(doc=doc.name, page=ln.page, location=f"TCS table, Sr. {sr}",
                        value=f"{a1}+{a2} to {b1}+{b2}, {length} m, {norm_tcs(code)}", snippet=ln.text)))
    return segs


# --------------------------------------------------------------------------
# Structures (context-driven by section headings)
# --------------------------------------------------------------------------
HEADING = re.compile(r"^(\(?[ivx]+\)|\([a-h]\)|\d+(\.\d+)+\.?|[A-Z]\.|Table\s*\d+\s*[-.]\s*\d+)\s+\S", re.I)
SECTION_RULES = [
    (re.compile(r"vehicle\s+overpass|\bVOP\b", re.I), "VOP"),
    (re.compile(r"light\s+vehic\w*\s+underpass|\bLVUP\b", re.I), "LVUP"),
    (re.compile(r"small\w*\s+vehic\w*\s+underpass|\bSVUP\b", re.I), "SVUP"),
    (re.compile(r"(cattle|pedestrian)\s*/?\s*\w*\s*underpass|\bPUP\b|\bCUP\b", re.I), "PUP"),
    (re.compile(r"vehic\w*\s+underpass|\bVUP\b", re.I), "VUP"),
    (re.compile(r"flyover", re.I), "FLYOVER"),
    (re.compile(r"\bFOB\b|skywalk|foot\s*over", re.I), "FOB"),
    (re.compile(r"interchange", re.I), "IC"),
    (re.compile(r"major\s+bridge", re.I), "MAJOR_BRIDGE"),
    (re.compile(r"minor\s+bridge", re.I), "MINOR_BRIDGE"),
    (re.compile(r"narrow\s+bridge|bridges?\s+proposed\s+for\s+reconstruction|existing\s+bridges\s+to\s+be", re.I), "BRIDGE_RECON"),
    (re.compile(r"canal\s+syphon", re.I), "SYPHON"),
    (re.compile(r"box\s+culvert", re.I), "BOX_CULVERT"),
    (re.compile(r"widening\s+of\s+existing\s+box", re.I), "BOX_CULVERT_WIDEN"),
    (re.compile(r"pipe\s+culvert", re.I), "PIPE_CULVERT"),
    (re.compile(r"reconstruction\s+of\s+existing\s+culvert", re.I), "CULVERT_RECON"),
    (re.compile(r"culverts?\s+on\s+crossroad", re.I), "CROSSROAD_CULVERT"),
    (re.compile(r"service\s+roads?\s+shall\s+be\s+constructed", re.I), "SERVICE_ROAD"),
    (re.compile(r"slip\s+roads?\s+shall\s+be\s+constructed|^\S+\s+\(a\)\s+slip\s+road", re.I), "SLIP_ROAD"),
    (re.compile(r"connecting\s+road", re.I), "CONNECTING_ROAD"),
    (re.compile(r"typical\s+cross\s+section", re.I), "TCS"),
]
# headings that clearly end a structure table
STOP_RULES = re.compile(r"junction|bus\s*bay|truck|toll|pavement|drain|lighting|safety|tree|separator|ramps|summary|clearance|"
                        r"rehabilitation|railings|marine|deck\s+level|length\s+of\s+all|inspection|note", re.I)

SPAN_RE = re.compile(r"(\d{1,2})\s*[xX×]\s*(\d{1,3}(?:\.\d+)?)")
SKEW_RE = re.compile(r"(?<![\d.])(\d{1,2})\s?[o°º](?![a-z])")
DASH_CELL = re.compile(r"(?<!\S)[-–—](?!\S)")
ROW_START = re.compile(r"^(\d{1,3})\.?\s+" + CH)


def section_of(line_text: str, current: str | None) -> str | None:
    t = line_text.strip()
    if len(t) > 150 or not HEADING.match(t) or re.search(r"\((LHS|RHS)\)", t):
        return current
    if re.match(r"^(\(?[ivx]+\)|[ivx]+\.)\s", t, re.I) and not re.search(r"bridge|syphon|culvert", t, re.I):
        return current  # notes like "(i) Above length ..." keep context
    for rx, kind in SECTION_RULES:
        if rx.search(t):
            return kind
    if STOP_RULES.search(t) or re.match(r"^\d+(\.\d+)+", t):
        return None
    return current


def _floats(s: str) -> list[float]:
    return [float(x) for x in re.findall(r"(?<![\d+])(\d{1,3}\.\d{1,3})(?![\d+])", s)]


def parse_structures(doc: PdfDoc) -> list[Structure]:
    out: list[Structure] = []
    section: str | None = None
    section_title = ""
    for ln in doc.lines:
        new = section_of(ln.text, section)
        if new != section:
            section = new
            section_title = ln.text[:90]
        if not section or section in ("SERVICE_ROAD", "SLIP_ROAD", "CONNECTING_ROAD", "TCS", "IC"):
            continue
        m = ROW_START.match(ln.text)
        if not m:
            continue
        sr = m.group(1)
        rest = ln.text[m.end():]
        chs = find_chainages(ln.text)
        st = Structure(kind=section, chainage=chs[0])
        st.spans = [(int(a), float(b)) for a, b in SPAN_RE.findall(rest)]
        sk = SKEW_RE.search(rest)
        if sk:
            st.skew, st.skew_text = float(sk.group(1)), f"{sk.group(1)}°"
        elif DASH_CELL.search(rest):
            st.skew, st.skew_text = 0.0, "-"      # a dash in the skew column conventionally means a square crossing
        if section in ("VUP", "LVUP", "SVUP", "PUP", "VOP"):
            # pattern "... 1 x 20 5.5 12o" : clearance follows span arrangement; a number followed by a degree
            # sign is the skew, not the clearance
            mm = re.search(r"\d{1,2}\s*[xX×]\s*\d{1,3}(?:\.\d+)?\s+(\d{1,2}(?:\.\d+)?)(?![\d.]|\s?[o°º])", rest)
            if mm:
                st.vertical_clearance = float(mm.group(1))
            w = re.match(r"\s*(\d{1,2}\.\d{1,2})", rest)
            if w:
                st.width = float(w.group(1))
        if section == "FLYOVER":
            mm = re.search(r"(\d{2,4})\s+TCS", rest) or re.search(r"\)\s*(\d{2,4})\b", rest)
            if mm:
                st.total_length = float(mm.group(1))
            ws = _floats(rest)
            if ws:
                st.width = ws[0]
        st.remarks = section_title
        st.ev = Evidence(doc=doc.name, page=ln.page, location=f"{section_title} – Sr. {sr}",
                         value=fmt_ch(st.chainage), snippet=ln.text)
        out.append(st)
    return out


# --------------------------------------------------------------------------
# Service / slip road stretches (Schedule B 2.8)
# --------------------------------------------------------------------------
STRETCH_ROW = re.compile(r"^(\d{1,3})\s+" + CH + r"\s+" + CH + r"\s+(.*?)\s*(TCS\s?-\s?\d+\s?[A-Z]?)\s*$")


def _num(tok: str) -> float | None:
    try:
        return float(tok)
    except ValueError:
        return None


def parse_stretches(doc: PdfDoc) -> list[Stretch]:
    out = []
    section = None
    lines = doc.lines
    for i, ln in enumerate(lines):
        section = section_of(ln.text, section)
        if section not in ("SERVICE_ROAD", "SLIP_ROAD", "CONNECTING_ROAD"):
            continue
        m = STRETCH_ROW.match(ln.text)
        if not m:
            continue
        sr, a1, a2, b1, b2, mid, code = m.groups()
        toks = mid.split()
        vals = [None if t in ("-", "–") else _num(t) for t in toks]
        lhs = vals[0] if len(vals) > 0 else None
        rhs = vals[1] if len(vals) > 1 else None
        width = total = None
        width_text = ""
        if len(vals) >= 4:
            width, total = vals[2], vals[3]
            width_text = toks[2]
        elif len(vals) == 3:
            total = vals[2]
            # width printed on wrapped lines above/below (e.g. "10.00 (LHS)/" "7.50 (RHS)")
            near = " ".join(l.text for l in lines[max(0, i - 1):i + 2] if l.page == ln.page and l is not ln)
            ws = re.findall(r"(\d{1,2}\.\d{2})\s*\((LHS|RHS)\)", near)
            width_text = " / ".join(f"{a} ({b})" for a, b in ws)
            width = min(float(a) for a, _ in ws) if ws else None
        out.append(Stretch(kind=section, start=ch_to_km(a1, a2), end=ch_to_km(b1, b2), lhs=lhs, rhs=rhs,
                           width_text=width_text, width=width, total=total, tcs=norm_tcs(code),
                           ev=Evidence(doc=doc.name, page=ln.page,
                                       location=f"{section.replace('_', ' ').title()} table, Sr. {sr}",
                                       value=f"{a1}+{a2} to {b1}+{b2}", snippet=ln.text)))
    return out


# --------------------------------------------------------------------------
# Count statements ("Box Culverts 94 Nos.")
# --------------------------------------------------------------------------
COUNT_ITEMS = [
    ("LVUP", re.compile(r"\bLVUP\b|light\s+vehicular\s+underpass", re.I)),
    ("PUP", re.compile(r"\bPUP\b|pedestrian\s*/\s*cattle\s+underpass|cattle\s*/\s*pedestrian|pedestrian\s+underpass", re.I)),
    ("VUP", re.compile(r"\bVUP\b|(?<!light )(?<!Light )vehicular\s+underpass", re.I)),
    ("FLYOVER", re.compile(r"\bflyovers?\b", re.I)),
    ("MAJOR_BRIDGE", re.compile(r"major\s+bridges?", re.I)),
    ("MINOR_BRIDGE", re.compile(r"minor\s+bridges?", re.I)),
    ("BOX_CULVERT", re.compile(r"box\s+culverts?", re.I)),
    ("PIPE_CULVERT", re.compile(r"pipe\s+culverts?", re.I)),
    ("FOB", re.compile(r"\bFOB\b|foot\s+over\s+bridge", re.I)),
]
ITEM_LABEL = {"VUP": "Vehicular Underpasses (VUP)", "LVUP": "Light Vehicular Underpasses (LVUP)",
              "PUP": "Pedestrian/Cattle Underpasses (PUP)", "FLYOVER": "Flyovers", "MAJOR_BRIDGE": "Major Bridges",
              "MINOR_BRIDGE": "Minor Bridges", "BOX_CULVERT": "Box Culverts", "PIPE_CULVERT": "Pipe Culverts",
              "FOB": "Foot Over Bridges", "SVUP": "Small Vehicular Underpasses (SVUP)"}


COUNT_NOISE = re.compile(r"figure|clause|rs\.|estimate|tcs|\bmm\b|shall|chainage|span|°|existing|no\.\s+of", re.I)


def parse_counts(doc: PdfDoc) -> list[CountStatement]:
    out = []
    lines = doc.lines
    for i, ln in enumerate(lines):
        t = ln.text
        if CH_RE.search(t) or "=" in t or "....." in t or len(t) > 110 or COUNT_NOISE.search(t):
            continue  # chainage rows, "existing = 21 Nos." lists, TOC lines, prose
        own = [(k, rx) for k, rx in COUNT_ITEMS if rx.search(t)]
        if own:
            key, rx = own[0]
            tail = t[rx.search(t).end():]
            probe = t
        elif re.search(r"\d+\s*Nos", t):
            # wrapped table cell: item name sits on neighbouring lines without figures
            ctx = " ".join(l.text for l in lines[max(0, i - 1):i + 2]
                           if l is not ln and l.page == ln.page and "Nos" not in l.text and not CH_RE.search(l.text))
            hit = [(k, rx) for k, rx in COUNT_ITEMS if rx.search(ctx)]
            if not hit:
                continue
            key, _ = hit[0]
            tail = t
            probe = f"{ctx} | {t}"
        else:
            continue
        nums = re.findall(r"(?<![\d.+])(\d{1,3})(?![\d.+])", tail)
        if not nums:
            continue
        val = int(nums[-1])  # summary tables: last figure is the proposed / total value
        out.append(CountStatement(item=key, count=val, ev=Evidence(
            doc=doc.name, page=ln.page, location="Summary / key-features table", value=f"{val} Nos.", snippet=probe)))
    return out


# --------------------------------------------------------------------------
# Key project parameters stated in prose / tables
# --------------------------------------------------------------------------
PARAM_RULES = [
    ("design_length_km", "Design length of project highway", "km",
     re.compile(r"(?:design\s+length\s+of\s+road\s*=|design\s+length(?:\s+of\s+(?:the\s+)?(?:proposed\s+)?(?:highway\s+alignment|road))?(?:\s+is)?|road\s+length)\s*[:=]?\s*(\d{2,3}\.\d{1,3})\s*km", re.I)),
    ("existing_length_km", "Existing / project corridor length", "km",
     re.compile(r"(?:existing\s+length,?\s*km|total\s+length\s+of\s+the\s+project\s+corridor\s+is\s+approximately|(?<!design )(?<!Design )length\s+of\s+road\s*=|over\s+a\s+length\s+of)\s*(\d{2,3}\.\d{1,3})", re.I)),
    ("design_msa", "Design traffic (MSA)", "MSA",
     re.compile(r"design\s+traffic\s+(?:of|=|:|is\s+considered\s+as)?\s*(\d{1,3}(?:\.\d+)?)\s*MSA(?!\s+for\s+(?:the\s+)?service)", re.I)),
    ("design_speed_kmph", "Design speed", "km/h",
     re.compile(r"design\s+speed\s+(?:of\s+)?(at\s+least\s+)?(\d{2,3})(?:\s*(?:-|–|to)\s*(\d{2,3}))?\s*km\s*p?\s*h", re.I)),
    ("civil_cost_cr", "Civil construction cost (excl. taxes)", "Rs. Cr",
     re.compile(r"civil\s+(?:construction\s+)?cost\s*\(excl\.?\s*taxes\)\s*(?:Rs\.?)?\s*(\d{2,5}\.\d{1,2})", re.I)),
    ("total_project_cost_cr", "Total project cost", "Rs. Cr",
     re.compile(r"total\s+project\s+cost\s*(?:Rs\.?)?\s*(\d{2,5}\.\d{1,2})\s*Cr", re.I)),
]


def parse_parameters(doc: PdfDoc) -> list[Parameter]:
    out = []
    for pno, txt in enumerate(doc.pages_text, start=1):
        flat = re.sub(r"\s+", " ", txt)
        for key, label, unit, rx in PARAM_RULES:
            seen = set()
            for m in rx.finditer(flat):
                if key == "design_speed_kmph":          # "at least 80" = a minimum; "80-100" = a range (not a single value)
                    least, v, hi = m.group(1), m.group(2), m.group(3)
                    txt = f"{v}-{hi}" if hi else (f"at least {v}" if least else v)
                    if txt in seen:
                        continue
                    seen.add(txt)
                    a, b = max(0, m.start() - 60), min(len(flat), m.end() + 40)
                    out.append(Parameter(name=key, value=float(v), unit=unit,
                                         ev=Evidence(doc=doc.name, page=pno, location=label,
                                                     value=f"{txt} {unit}", snippet="…" + flat[a:b].strip() + "…")))
                    continue
                if m.group(1) in seen:
                    continue
                if key == "design_msa" and re.search(r"service|slip", flat[max(0, m.start() - 80):m.start()], re.I):
                    continue
                seen.add(m.group(1))
                a, b = max(0, m.start() - 60), min(len(flat), m.end() + 40)
                out.append(Parameter(name=key, value=float(m.group(1)), unit=unit,
                                     ev=Evidence(doc=doc.name, page=pno, location=label,
                                                 value=f"{m.group(1)} {unit}", snippet="…" + flat[a:b].strip() + "…")))
    return out


def design_limits(docs: list[PdfDoc]) -> tuple[float, float, Evidence] | None:
    """Project design chainage limits from title blocks ("Design Ch. 116+670 to Design Ch. 172+900")."""
    rx = re.compile(r"Design\s+Ch(?:ainage)?\.?\s*(?:km\s*)?" + CH + r"\s+to\s+(?:Design\s+Ch(?:ainage)?\.?\s*)?(?:km\s*)?" + CH, re.I)
    for d in docs:
        for i, txt in enumerate(d.pages_text[:5]):
            flat = re.sub(r"\s+", " ", txt)
            m = rx.search(flat)
            if m:
                a1, a2, b1, b2 = m.groups()
                return (ch_to_km(a1, a2), ch_to_km(b1, b2),
                        Evidence(doc=d.name, page=i + 1, location="Title block",
                                 value=f"{a1}+{a2} to {b1}+{b2}", snippet=m.group(0)))
    return None


# ---------------------------------------------------------------------------
# TCS drawings: title block + dimensions (drawing-level information extraction)
# ---------------------------------------------------------------------------
_ROAD_RE = re.compile(r"(WITHOUT|WITH)?[^.]{0,40}?(\d+(?:\.\d+)?)\s*M\.?\s*(?:WIDE\s+)?(SERVICE|SLIP|CONNECTING)\s+ROADS?"
                      r"|(WITHOUT|WITH)\s+(SERVICE|SLIP|CONNECTING)\s+ROADS?", re.I)


def road_features(text: str) -> list[dict]:
    """'... with 5.5 m service road ...' -> [{'kind': 'service', 'width': 5.5, 'present': True}]"""
    out = []
    for m in _ROAD_RE.finditer(text or ""):
        if m.group(3):
            out.append({"kind": m.group(3).lower(), "width": float(m.group(2)),
                        "present": (m.group(1) or "").upper() != "WITHOUT"})
        else:
            out.append({"kind": m.group(5).lower(), "width": None, "present": m.group(4).upper() == "WITH"})
    return out


def parse_tcs_drawings(doc: PdfDoc) -> list[dict]:
    sheets = []
    for i, raw in enumerate(doc.pages_text, start=1):
        t = re.sub(r"\s+", " ", raw)
        m = re.search(r"TCS\s*-\s*(\d+)\s?([A-Z])?\b", t)
        if not m:
            continue
        tm = re.search(r"TCS LOCATION:\s*\S+\s*(.*?)(?:\s+1\)|$)", t)
        title = (tm.group(1) if tm else "").strip()[:160]
        dims = sorted({int(x) for x in re.findall(r"(?<![\d.])(\d{4,5})(?![\d.%])", t) if 1000 <= int(x) <= 12000})
        cambers = sorted({float(x) for x in re.findall(r"CAMBER\s*([\d.]+)\s*%", t, re.I)})
        sheets.append({"page": i, "tcs": f"TCS-{m.group(1)}", "title": title, "roads": road_features(title),
                       "dims_mm": dims, "cambers": cambers, "doc": doc.name,
                       "carriageway_7m": 7000 in dims,
                       "paved_shoulder_mm": [d for d in (2500, 1500) if d in dims]})
    return sheets
