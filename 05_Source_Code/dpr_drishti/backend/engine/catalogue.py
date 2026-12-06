"""Rule catalogue: every automated check, what it reads, how it decides, and on what basis.

Verification status of the standard is computed, never assumed:
  * "Verified clause"   – an approved clause of a verified, active, in-force reference in the library is linked
                          to the rule (services/refbasis.py); its reference, version and clause are shown.
  * "Cited, not verified" – the built-in rule book cites a clause, but nobody has verified that citation against
                          the standard's text inside DPR Drishti. The clause text is shown as cited, marked unverified.
  * "No external standard" – the check tests internal consistency or arithmetic between the DPR's own documents;
                          no code clause is involved, so none is claimed.
"""
from __future__ import annotations

CONSISTENCY = None  # rule_key placeholder for checks that rely on no external standard

# id, parameter, rule_key (for the reference basis) or None, inputs, method, condition (when a finding is raised),
# result (severity / status), evidence, action
RULES: list[dict] = [
    {"id": "C00-READ", "parameter": "Document readability", "rule_key": None, "inputs": "Every uploaded PDF / Excel file",
     "method": "Open the file; PDFs need at least one page, workbooks must open.", "condition": "File cannot be opened or parsed",
     "result": "Major", "evidence": "File name and the reader's error", "action": "Supply an undamaged copy of the file."},
    {"id": "C01-TCS-LENGTH", "parameter": "TCS stretch length", "rule_key": "tcs_continuity", "inputs": "TCS schedule rows (from, to, length)",
     "method": "Length recomputed as to − from and compared with the stated length.", "condition": "Difference above the tolerance (rule book: 1 m)",
     "result": "Major", "evidence": "Document, page, row values", "action": "Correct the chainages or the stated length."},
    {"id": "C01-TCS-GAP", "parameter": "TCS coverage", "rule_key": "tcs_continuity", "inputs": "TCS schedule rows sorted by chainage",
     "method": "End of each stretch compared with the start of the next.", "condition": "Next stretch starts after the previous one ends",
     "result": "Critical", "evidence": "Both rows with page", "action": "Specify the cross-section for the uncovered stretch."},
    {"id": "C01-TCS-OVERLAP", "parameter": "TCS coverage", "rule_key": "tcs_continuity", "inputs": "TCS schedule rows sorted by chainage",
     "method": "Overlap between consecutive stretches.", "condition": "Next stretch starts before the previous one ends",
     "result": "Major", "evidence": "Both rows with page", "action": "Remove the overlap."},
    {"id": "C01-TCS-LIMITS", "parameter": "TCS coverage of the project length", "rule_key": "tcs_continuity",
     "inputs": "First / last TCS chainage; project limits from Schedule A/B or the DPR", "method": "Compare the covered range with the project limits.",
     "condition": "Schedule starts after or ends before the project limits", "result": "Major", "evidence": "First and last row, limits statement",
     "action": "Extend the TCS schedule to the full length."},
    {"id": "C02-TCS-XDOC", "parameter": "TCS type per stretch", "rule_key": None, "inputs": "TCS schedule and Schedule B TCS table",
     "method": "Stretches matched by from–to chainage (tolerance window), TCS codes compared.", "condition": "Stretch missing on one side or TCS code differs",
     "result": "Major", "evidence": "Rows on both documents", "action": "Make the two schedules identical."},
    {"id": "C02-TCS-WORKBOOK", "parameter": "Project identity of the TCS sheet in the cost estimate", "rule_key": None,
     "inputs": "TCS sheet of the cost workbook vs project TCS schedule", "method": "Chainage range and TCS codes compared.",
     "condition": "Workbook TCS sheet does not match this project", "result": "Critical", "evidence": "Workbook sheet and schedule pages",
     "action": "Replace the sheet with this project's TCS quantities."},
    {"id": "C03-STRETCH-LENGTH / TOTAL", "parameter": "Service / slip road lengths", "rule_key": None, "inputs": "Schedule B service-road table",
     "method": "Lengths recomputed from chainages; LHS + RHS compared with the total.", "condition": "Recomputed value differs from the stated one",
     "result": "Major / Minor", "evidence": "Row with page", "action": "Correct the table."},
    {"id": "C03-STRETCH-WIDTH", "parameter": "Service / slip road width", "rule_key": "service_road_width_m", "inputs": "Width column (m; mm converted)",
     "method": "Width compared with the rule-book range.", "condition": "Width outside min–max (rule book 5.5–10.0 m)",
     "result": "Major (Potential Non-Compliance in Technical validation)", "evidence": "Row with page", "action": "Confirm the width; correct a data-entry error."},
    {"id": "C03-STRETCH-TCS", "parameter": "TCS referenced by a service road", "rule_key": None, "inputs": "Service-road table and TCS schedule",
     "method": "TCS code and limits compared at the same chainage.", "condition": "Different TCS or different limits", "result": "Major",
     "evidence": "Rows on both tables", "action": "Align the service-road table with the TCS schedule."},
    {"id": "C04-STRUCT-MISSING / XDOC", "parameter": "Structure list and particulars", "rule_key": None,
     "inputs": "Structures in Schedule B and the DPR report", "method": "Matched by type and chainage within a window; particulars compared.",
     "condition": "Structure on one side only, or particulars differ", "result": "Critical / Major", "evidence": "Both rows with page",
     "action": "Make the report and Schedule B describe the same structures."},
    {"id": "C05-STRUCT-TCS", "parameter": "Approach cross-section at a grade-separated structure", "rule_key": None,
     "inputs": "Structure chainage and approach TCS codes", "method": "Structure must fall inside a stretch with an approach TCS.",
     "condition": "No approach TCS at the structure", "result": "Major", "evidence": "Structure row and TCS rows", "action": "Assign the approach TCS."},
    {"id": "C06-CLEARANCE-V", "parameter": "Underpass vertical clearance", "rule_key": "underpass_clearance", "inputs": "Clearance column of Schedule B structure list",
     "method": "Value compared with the minimum for the structure type.", "condition": "Clearance below minimum (rule book: VUP 5.5 m, LVUP/SVUP 4.0 m, PUP 3.0 m)",
     "result": "Critical", "evidence": "Row with page", "action": "Revise the clearance or record the approved deviation."},
    {"id": "C06-CLEARANCE-H", "parameter": "Underpass horizontal clearance", "rule_key": "underpass_clearance", "inputs": "Span arrangement (largest span)",
     "method": "Largest span compared with the minimum opening.", "condition": "Largest span below minimum (rule book: VUP 20 m, LVUP 12 m, SVUP/PUP 7 m)",
     "result": "Critical", "evidence": "Row with page", "action": "Revise the span or record the approved deviation."},
    {"id": "C06-SPAN-SUM / OUTLIER", "parameter": "Structure arithmetic and plausibility", "rule_key": None, "inputs": "Span arrangement, total length, width",
     "method": "Spans summed and compared with the total; widths compared with the TCS roadway.", "condition": "Sum differs or width implausible",
     "result": "Major / Advisory", "evidence": "Row with page", "action": "Check the structure particulars."},
    {"id": "C07-COUNT", "parameter": "Number of structures of each type", "rule_key": None, "inputs": "Counts in the DPR, summaries and Schedule B lists",
     "method": "Stated counts compared with each other and with the number of list rows.", "condition": "Counts disagree", "result": "Major",
     "evidence": "Each statement with page", "action": "Reconcile the counts."},
    {"id": "C08-LENGTH", "parameter": "Project length", "rule_key": None, "inputs": "Stated length and chainage limits",
     "method": "Stated length compared with end − start chainage.", "condition": "Difference above rounding", "result": "Minor",
     "evidence": "Statement and limits", "action": "State the length consistently."},
    {"id": "C08-PARAM", "parameter": "Key design parameters (design speed, lanes …)", "rule_key": "design_speed_kmph",
     "inputs": "Every statement of the parameter in all PDFs", "method": "Values compared; ranges and minimums ('80-100', 'at least 80') are compatible with values inside them.",
     "condition": "Incompatible values", "result": "Major / Minor", "evidence": "Up to 6 statements with page", "action": "Use one value in all volumes."},
    {"id": "C08-COST", "parameter": "Total civil cost", "rule_key": None, "inputs": "Civil cost stated in the report and the workbook recap",
     "method": "Amounts compared (crore).", "condition": "Values differ", "result": "Critical", "evidence": "Report page and workbook sheet",
     "action": "Update the report or the estimate."},
    {"id": "C09-* (FORMULA-ERR, RECAP-SEQ, RECAP-SUM, RECAP-MODES, ARITH, ABS-TOTAL, UNTOTALLED, DUP)", "parameter": "Cost workbook arithmetic and integrity",
     "rule_key": None, "inputs": "Saved cell values of every BOQ / abstract / recap sheet",
     "method": "Qty × Rate recomputed; block, sheet and recap totals re-added; percentage lines recomputed on their base; error cells and repeated items listed.",
     "condition": "Recomputed value differs beyond rounding tolerance, or an error value / gap is present", "result": "Critical / Major / Minor",
     "evidence": "Sheet and row", "action": "Correct the cell, formula or total."},
    {"id": "C10-DOC-MISSING / CHAPTERS / TCS-DRAWING", "parameter": "Completeness of the submission", "rule_key": None,
     "inputs": "Recognised document types, DPR table of contents, TCS codes used vs drawn", "method": "Compared with the expected list in the rule book.",
     "condition": "Expected document, chapter or drawing not found", "result": "Critical / Major / Advisory", "evidence": "List of what was found",
     "action": "Supply the missing part or confirm it is not applicable."},
    {"id": "C11-DWG-TCS / CW / CAMBER", "parameter": "TCS drawings", "rule_key": "tcs_drawings", "inputs": "Drawing text layer: title, dimension labels, cross-fall labels",
     "method": "Each TCS code matched to a drawing; 7000 mm carriageway and camber values read.", "condition": "No drawing, no 7.0 m dimension, or a camber outside the allowed list",
     "result": "Major / Minor", "evidence": "Drawing sheet", "action": "Verify the drawing."},
    {"id": "RECON-SE", "parameter": "Sub-estimate amount: report vs workbook", "rule_key": None, "inputs": "Report cost-summary table; workbook recap lines",
     "method": "Matched by sub-estimate number.", "condition": "Difference above Rs. 1 (or 0.0001 %), or a sub-estimate on one side only",
     "result": "Amount differs / one side only – officer review", "evidence": "Report page and workbook sheet/row", "action": "Bring the report in line with the estimate."},
    {"id": "RECON-ITEM", "parameter": "Item quantity: report vs BOQ", "rule_key": None, "inputs": "Report quantity table rows; BOQ abstract items",
     "method": "Same unit required; reference-code or description-overlap score; ties and low scores go to an officer.",
     "condition": "Quantity differs by more than 0.5 %, or match uncertain", "result": "Quantity differs / Needs human review",
     "evidence": "Report page and BOQ sheet/row, candidate rows", "action": "Confirm the match and correct the quantity."},
    {"id": "OCR-PAGE", "parameter": "Text of pages without a text layer", "rule_key": None, "inputs": "Rendered page image (only if an OCR engine is installed)",
     "method": "OCR with per-word confidence; stored apart from the text layer and never used by the checks.",
     "condition": "Every OCR page", "result": "Needs human verification", "evidence": "Page number, engine, confidence", "action": "Verify or enter values manually."},
]


def catalogue(rules: dict, basis: dict) -> list[dict]:
    """Catalogue rows with the verification status of their standard (basis from refbasis.effective_rules)."""
    out = []
    for r in RULES:
        row = dict(r)
        k = r["rule_key"]
        if not k:
            row.update(standard="None – internal consistency / arithmetic between the DPR's own documents", clause="Not applicable",
                       verification="No external standard")
        else:
            b = basis.get(k) or {}
            cited = b.get("text") or _cited(rules, k)
            if b.get("verified"):
                row.update(standard=cited, clause=b.get("clause") or cited, verification="Verified clause",
                           limits_source=b.get("limits_source", "rulebook"))
            else:
                row.update(standard=cited or "No reference recorded", clause="As cited in the rule book – not verified against the standard text",
                           verification="Cited, not verified", limits_source="rulebook")
        out.append(row)
    return out


def _cited(rules: dict, key: str) -> str:
    v = rules.get(key)
    if key == "underpass_clearance" and isinstance(v, dict):
        return (next(iter(v.values()), {}) or {}).get("ref", "")
    if key == "camber":
        return (rules.get("tcs_drawings") or {}).get("ref", "")
    return (v or {}).get("ref", "") if isinstance(v, dict) else ""
