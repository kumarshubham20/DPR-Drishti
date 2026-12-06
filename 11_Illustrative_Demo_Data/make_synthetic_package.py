"""Builds a fictitious DPR package for public demonstrations of DPR Drishti.

Everything in it is invented: the highway "NH-000X", the place names, chainages, structures, quantities
and costs. It contains no NHAI sample content. Every page and sheet is stamped
"ILLUSTRATIVE DEMONSTRATION DATA". Some inconsistencies are planted on purpose so that the real engine has
something to find (they are listed in PLANTED_ISSUES.md, written next to the package).

Usage:  python make_synthetic_package.py <output_folder>
"""
import os
import sys

import pymupdf
from openpyxl import Workbook

STAMP = "ILLUSTRATIVE DEMONSTRATION DATA - fictitious project, not an NHAI document"
OUT = sys.argv[1] if len(sys.argv) > 1 else "synthetic_package"
R2 = "--r2" in sys.argv   # revised package "R2": three planted changes in Schedule B
os.makedirs(OUT, exist_ok=True)


def pdf(name, pages, landscape=False):
    doc = pymupdf.open()
    w, h = (842, 595) if landscape else (595, 842)
    for lines in pages:
        pg = doc.new_page(width=w, height=h)
        pg.insert_text((40, 28), STAMP, fontsize=8, color=(0.7, 0.1, 0.1))
        y = 60
        for ln in lines:
            if ln == "":
                y += 8
                continue
            pg.insert_text((40, y), ln, fontsize=9.5)
            y += 15
        pg.insert_text((40, h - 24), STAMP, fontsize=8, color=(0.7, 0.1, 0.1))
    doc.save(os.path.join(OUT, name))
    doc.close()


TITLE = "Design Ch. 10+000 to Design Ch. 32+500"
PROJECT = "Four-laning of NH-000X Ashoknagar - Devgarh section (fictitious demonstration corridor)"

# ---------------------------------------------------------------- Schedule B
pdf("Schedule B - NH-000X Demo.pdf", [
    ["SCHEDULE - B", "Development of the Project Highway", PROJECT, TITLE, "",
     "1. Widening of the existing highway to four lanes with paved shoulders.",
     "2. Structures", "",
     "2.1 Vehicular Underpasses (VUP)",
     "Sr. No. Design Chainage Width (m) Span (No. x m) Vertical clearance (m) Skew",
     "1 12+350 25.50 1 x 20 5.5 -",
     "2 18+400 25.50 1 x 20 " + ("5.5" if R2 else "4.5") + " 10o",
     "3 27+900 25.50 1 x 25 5.5 -",
     *(["4 30+600 25.50 1 x 20 5.5 -"] if R2 else []),
     "",
     "2.2 Pedestrian / Cattle Underpass (PUP)",
     "Sr. No. Design Chainage Width (m) Span (No. x m) Vertical clearance (m) Skew",
     "1 14+120 25.50 1 x 7 3.0 -",
     "2 " + ("23+700" if R2 else "23+640") + " 25.50 1 x 7 3.0 -",
     "",
     "2.3 Minor Bridges",
     "Sr. No. Design Chainage Span (No. x m) Skew Remarks",
     "1 16+780 3 x 15 - New",
     "2 29+310 2 x 12 15o New",
     "",
     "2.4 Box Culverts",
     "Sr. No. Design Chainage Span (No. x m) Skew",
     "1 11+240 1 x 3 -",
     "2 19+860 2 x 3 -",
     "3 24+410 1 x 4 -",
     "4 31+050 1 x 3 -",
     ],
    ["SCHEDULE - B (continued)", TITLE, "",
     "2.8 Service roads shall be constructed at the following locations",
     "Sr. No. From To LHS (m) RHS (m) Width (m) Total (m) TCS Type",
     "1 11+900 12+800 900 900 7.00 1800 TCS-3",
     "2 17+950 18+850 900 900 7.00 1800 TCS-3",
     "3 27+400 28+400 1000 - 7.00 1000 TCS-4",
     "",
     "3. Typical cross section schedule",
     "Sr. No. From To Length (m) TCS Type Description",
     "1 10+000 11+900 1900 TCS-1 Four-lane divided carriageway with paved shoulders",
     "2 11+900 12+800 900 TCS-3 Four-lane with service roads both sides",
     "3 12+800 17+950 5150 TCS-1 Four-lane divided carriageway with paved shoulders",
     "4 17+950 18+850 900 TCS-3 Four-lane with service roads both sides",
     "5 18+850 27+300 8450 TCS-1 Four-lane divided carriageway with paved shoulders",
     "6 27+400 28+400 1000 TCS-4 Four-lane with service road on LHS",
     "7 28+400 32+500 4100 TCS-1 Four-lane divided carriageway with paved shoulders",
     ],
])

# ---------------------------------------------------------------- TCS schedule (stand-alone)
pdf("TCS Schedule - NH-000X Demo.pdf", [
    ["TCS SCHEDULE", PROJECT, TITLE, "",
     "Sr. No. From To Length (m) TCS Type Description",
     "1 10+000 11+900 1900 TCS-1 Four-lane divided carriageway with paved shoulders",
     "2 11+900 12+800 900 TCS-3 Four-lane with service roads both sides",
     "3 12+800 17+950 5150 TCS-1 Four-lane divided carriageway with paved shoulders",
     "4 17+950 18+850 900 TCS-3 Four-lane with service roads both sides",
     "5 18+850 27+400 8550 TCS-1 Four-lane divided carriageway with paved shoulders",
     "6 27+400 28+400 1000 TCS-2 Four-lane with service road on LHS",
     "7 28+400 32+500 4100 TCS-1 Four-lane divided carriageway with paved shoulders",
     ],
])

# ---------------------------------------------------------------- TCS drawings (one sheet per type; TCS-4 missing)
def tcs_sheet(code, title, extra):
    return [f"TYPICAL CROSS SECTION {code}", f"TCS LOCATION: {code} {title}",
            "1) All dimensions are in millimetres.", TITLE, "",
            "CARRIAGEWAY 7000  PAVED SHOULDER 1500  EARTHEN SHOULDER 2000  MEDIAN 5000",
            "CAMBER 2.5 %", *extra]

pdf("TCS Drawings - NH-000X Demo.pdf", [
    tcs_sheet("TCS-1", "FOUR LANE DIVIDED CARRIAGEWAY WITHOUT SERVICE ROAD", []),
    tcs_sheet("TCS-2", "FOUR LANE WITH 7.0 M WIDE SERVICE ROAD ON LHS", ["SERVICE ROAD 7000"]),
    tcs_sheet("TCS-3", "FOUR LANE WITH 7.0 M WIDE SERVICE ROADS ON BOTH SIDES", ["SERVICE ROAD 7000"]),
], landscape=True)

# ---------------------------------------------------------------- DPR main report
pdf("DPR Main Report - NH-000X Demo.pdf", [
    ["DETAILED PROJECT REPORT", "Volume I - Main Report", PROJECT, TITLE, "",
     "Prepared for demonstration of DPR Drishti. All names and figures are fictitious."],
    ["1. Project features", "",
     "The design length of the proposed highway alignment is 22.80 km.",
     "The project highway is designed for a design speed of 100 km/h on plain terrain.",
     "The pavement is designed for a design traffic of 60 MSA over the design period.",
     "",
     "Table 1-1 Key features of the project",
     "Vehicular Underpasses (VUP) 4 Nos.",
     "Pedestrian/Cattle Underpasses (PUP) 2 Nos.",
     "Minor Bridges 2 Nos.",
     "Box Culverts 5 Nos.",
     ],
    ["10. Cost estimate", "",
     "Table 10-1 Summary of the Project Cost",
     "Sub Estimate No. 1 : Road Work",
     "Rs. 1,85,40,000.00",
     "Sub Estimate No. 2 : Structures",
     "Rs. 96,30,000.00",
     "Sub Estimate No. 3 : Road Safety and Furniture",
     "Rs. 12,75,000.00",
     "",
     "Civil construction cost (excl. taxes) Rs. 2.95 Cr",
     ],
])

# ---------------------------------------------------------------- Schedule D (specifications)
pdf("Schedule D - NH-000X Demo.pdf", [
    ["SCHEDULE - D", "Specifications and Standards", PROJECT, TITLE, "",
     "The project highway shall be designed for a design speed of 80 km/h.",
     "Vertical clearance at vehicular underpasses shall be as per the applicable IRC provisions.",
     ],
])

# ---------------------------------------------------------------- Cost estimate workbook
wb = Workbook()
ws = wb.active
ws.title = "Abs-Road"
for r in [[STAMP],
          ["Sub Estimate No. 1 : Road Work"],
          ["Item No.", "Description", "Reference", "Qty", "Unit", "Rate", "Unit", "Amount"],
          [1, "Earthwork in embankment with approved material", "MoRTH 305", 42000, "Cum", 180, "Cum", 7560000],
          [2, "Granular sub base layer", "MoRTH 401", 9500, "Cum", 1200, "Cum", 11400000],
          [3, "Dense bituminous macadam", "MoRTH 507", 300, "Cum", 1600, "Cum", 480000],
          ["", "Total", "", None, None, None, None, 18540000]]:
    ws.append(r)
ws2 = wb.create_sheet("Abs-Structures")
for r in [[STAMP],
          ["Sub Estimate No. 2 : Structures"],
          ["Item No.", "Description", "Reference", "Qty", "Unit", "Rate", "Unit", "Amount"],
          [1, "RCC box culvert 1 x 3 m complete", "MoRTH 2500", 4, "Nos", 1400000, "Nos", 5600000],
          [2, "Pedestrian underpass 1 x 7 m complete", "MoRTH 2500", 2, "Nos", 3700000, "Nos", 7400000],
          [3, "Minor bridge superstructure", "MoRTH 1600", 1, "Nos", 1600000, "Nos", 1600000],
          ["", "Total", "", None, None, None, None, 14600000]]:
    ws2.append(r)
ws3 = wb.create_sheet("Abs-Safety")
for r in [[STAMP],
          ["Sub Estimate No. 3 : Road Safety and Furniture"],
          ["Item No.", "Description", "Reference", "Qty", "Unit", "Rate", "Unit", "Amount"],
          [1, "Metal beam crash barrier", "MoRTH 810", 1500, "Rm", 550, "Rm", 825000],
          [2, "Road marking with hot applied thermoplastic paint", "MoRTH 803", 3000, "Sqm", 150, "Sqm", 450000],
          ["", "Total", "", None, None, None, None, 1275000]]:
    ws3.append(r)
rc = wb.create_sheet("RECAP (EPC)")
for r in [[STAMP],
          ["i", "Sub Estimate No. 1 : Road Work", 18540000],
          ["ii", "Sub Estimate No. 2 : Structures", 14600000],
          ["iii", "Sub Estimate No. 3 : Road Safety and Furniture", 1275000],
          ["", "Total civil cost : ", 34415000]]:
    rc.append(r)
wb.save(os.path.join(OUT, "Cost Estimate BOQ - NH-000X Demo.xlsx"))

with open(os.path.join(OUT, "PLANTED_ISSUES.md"), "w", encoding="utf-8") as f:
    f.write("""# Planted inconsistencies (illustrative demonstration data)

All documents in this folder are fictitious. These differences were put in on purpose:

1. DPR Table 1-1 states 4 VUPs; Schedule B lists 3. It states 5 box culverts; Schedule B lists 4.
2. VUP at 18+400 in Schedule B has a vertical clearance of 4.5 m (the other VUPs have 5.5 m).
3. Design length: DPR states 22.80 km; the title block limits 10+000 to 32+500 give 22.50 km.
4. Design speed: DPR states 100 km/h; Schedule D states 80 km/h.
5. TCS: Schedule B's TCS table leaves 27+300 to 27+400 uncovered and types 27+400-28+400 as TCS-4;
   the stand-alone TCS schedule types the same stretch TCS-2. There is no TCS-4 drawing.
6. Cost: DPR Sub Estimate No. 2 is Rs 96,30,000; the workbook RECAP and abstract give Rs 1,46,00,000.
7. BOQ arithmetic: the Abs-Road items add up to Rs 1,94,40,000, but the sheet total (and the RECAP line)
   state Rs 1,85,40,000.
8. Missing documents: Schedules A and C, the pavement and traffic reports and plan & profile drawings are
   not part of the package. The DPR main report has only two chapters.
9. Revised package R2 (pkg_r2): VUP 18+400 clearance corrected to 5.5 m, a fourth VUP added at 30+600,
   PUP moved from 23+640 to 23+700.
""")
print("written to", OUT)
