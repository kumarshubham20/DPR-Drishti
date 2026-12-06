# DPR Drishti 3.2 – Clause-verification register

Generated on 6 December 2026 from the application's own rule catalogue (`backend/engine/catalogue.py`) and rule book (`backend/engine/rulebook.json`), so it lists exactly what the software checks.

**DPR Drishti does not certify compliance with any engineering standard.** Each of the 9 rows marked **CITED – NOT VERIFIED** cites a clause that no qualified highway engineer has yet confirmed against the text of the standard. Until an engineer signs it off, findings from these checks are shown in the app as 'Cited, not verified' and must be read as **prompts for engineering review**, not as non-compliance decisions.

| Status | Checks |
|---|---:|
| Verified clause (confirmed by an engineer and recorded in the reference library) | 0 |
| **Cited, not verified – highway engineer's confirmation required** | **9** |
| No external standard (internal consistency or arithmetic; no clause claimed) | 16 |
| **Total** | **25** |

## A. The 9 checks that need a highway engineer's confirmation

What the engineer confirms for each row: 1. The clause / table number exists in the stated edition and says what is cited. 2. The limit values used by DPR Drishti (column 'Limits used') match the clause. 3. The clause applies to this project (terrain, structure type, lane configuration). 4. No later IRC edition, MoRTH circular or project-specific approval supersedes it.

| No. | Check ID | Parameter | Clause as cited (NOT VERIFIED) | Limits used by DPR Drishti | Verified by (name, designation) | Date | Result (Confirmed / Corrected / Not applicable) | Remarks |
|---|---|---|---|---|---|---|---|---|
| CV-01 | C01-TCS-LENGTH | TCS stretch length | **CITED – NOT VERIFIED:** Schedule B, Cl. 2.10 / IRC:SP:84-2019 Cl. 2.17 – TCS shall be specified for the full project length | Stated length must equal to − from within 1 m; no gap or overlap; covers project limits. (The 1 m tolerance is a DPR Drishti setting, not taken from a standard.) |  |  |  |  |
| CV-02 | C01-TCS-GAP | TCS coverage | **CITED – NOT VERIFIED:** Schedule B, Cl. 2.10 / IRC:SP:84-2019 Cl. 2.17 – TCS shall be specified for the full project length | Stated length must equal to − from within 1 m; no gap or overlap; covers project limits. (The 1 m tolerance is a DPR Drishti setting, not taken from a standard.) |  |  |  |  |
| CV-03 | C01-TCS-OVERLAP | TCS coverage | **CITED – NOT VERIFIED:** Schedule B, Cl. 2.10 / IRC:SP:84-2019 Cl. 2.17 – TCS shall be specified for the full project length | Stated length must equal to − from within 1 m; no gap or overlap; covers project limits. (The 1 m tolerance is a DPR Drishti setting, not taken from a standard.) |  |  |  |  |
| CV-04 | C01-TCS-LIMITS | TCS coverage of the project length | **CITED – NOT VERIFIED:** Schedule B, Cl. 2.10 / IRC:SP:84-2019 Cl. 2.17 – TCS shall be specified for the full project length | Stated length must equal to − from within 1 m; no gap or overlap; covers project limits. (The 1 m tolerance is a DPR Drishti setting, not taken from a standard.) |  |  |  |  |
| CV-05 | C03-STRETCH-WIDTH | Service / slip road width | **CITED – NOT VERIFIED:** IRC:SP:84-2019, Cl. 2.15 – Service/slip road carriageway width (5.5 m / 7.0 m with shyness; up to 10.0 m where existing road is utilised) | Service / slip road width 5.5 m to 10.0 m. |  |  |  |  |
| CV-06 | C06-CLEARANCE-V | Underpass vertical clearance | **CITED – NOT VERIFIED:** IRC:SP:84-2019, Cl. 2.10.2 (reproduced in Schedule B, Cl. 2.6.2) | Minimum vertical clearance: VUP 5.5 m, LVUP 4.0 m, SVUP 4.0 m, PUP 3.0 m. |  |  |  |  |
| CV-07 | C06-CLEARANCE-H | Underpass horizontal clearance | **CITED – NOT VERIFIED:** IRC:SP:84-2019, Cl. 2.10.2 (reproduced in Schedule B, Cl. 2.6.2) | Minimum horizontal clearance (largest span): VUP 20.0 m, LVUP 12.0 m, SVUP 7.0 m, PUP 7.0 m. |  |  |  |  |
| CV-08 | C08-PARAM | Key design parameters (design speed, lanes …) | **CITED – NOT VERIFIED:** IRC:SP:84-2019, Table 2.1 – Design speed, plain & rolling terrain | Plain / rolling terrain: ruling 100 km/h, minimum 80 km/h. |  |  |  |  |
| CV-09 | C11-DWG-TCS / CW / CAMBER | TCS drawings | **CITED – NOT VERIFIED:** IRC:SP:84-2019, Cl. 2.17 (Typical cross-sections) and Cl. 2.9 (cross-fall): 4-lane = 2 x 7.0 m carriageway; Schedule B Cl. 2.10 – every TCS listed must be shown on a TCS drawing | Carriageway 7000 mm per direction (4-lane); camber / cross-fall one of 2.0 %, 2.5 %, 3.0 %; every TCS in the schedule shown on a drawing. |  |  |  |  |

Several rows share one citation: C01 ×4 share Schedule B Cl. 2.10 / IRC:SP:84-2019 Cl. 2.17, and C06 ×2 share Cl. 2.10.2. Confirming that citation once, with its limits, settles all the rows that use it.

### After confirmation
An administrator records each confirmed clause in **Reference library** in the app. That means the reference, its edition, status 'verified / in force', and the clause with its approved limits. The app then shows those checks as 'Verified clause' and uses the approved limits. Corrected limits are entered the same way. Nothing becomes 'verified' automatically.

## B. The 16 checks that rely on no external standard

| Check ID | Parameter | Status |
|---|---|---|
| C00-READ | Document readability | No external standard – internal consistency / arithmetic only |
| C02-TCS-XDOC | TCS type per stretch | No external standard – internal consistency / arithmetic only |
| C02-TCS-WORKBOOK | Project identity of the TCS sheet in the cost estimate | No external standard – internal consistency / arithmetic only |
| C03-STRETCH-LENGTH / TOTAL | Service / slip road lengths | No external standard – internal consistency / arithmetic only |
| C03-STRETCH-TCS | TCS referenced by a service road | No external standard – internal consistency / arithmetic only |
| C04-STRUCT-MISSING / XDOC | Structure list and particulars | No external standard – internal consistency / arithmetic only |
| C05-STRUCT-TCS | Approach cross-section at a grade-separated structure | No external standard – internal consistency / arithmetic only |
| C06-SPAN-SUM / OUTLIER | Structure arithmetic and plausibility | No external standard – internal consistency / arithmetic only |
| C07-COUNT | Number of structures of each type | No external standard – internal consistency / arithmetic only |
| C08-LENGTH | Project length | No external standard – internal consistency / arithmetic only |
| C08-COST | Total civil cost | No external standard – internal consistency / arithmetic only |
| C09-* (FORMULA-ERR, RECAP-SEQ, RECAP-SUM, RECAP-MODES, ARITH, ABS-TOTAL, UNTOTALLED, DUP) | Cost workbook arithmetic and integrity | No external standard – internal consistency / arithmetic only |
| C10-DOC-MISSING / CHAPTERS / TCS-DRAWING | Completeness of the submission | No external standard – internal consistency / arithmetic only |
| RECON-SE | Sub-estimate amount: report vs workbook | No external standard – internal consistency / arithmetic only |
| RECON-ITEM | Item quantity: report vs BOQ | No external standard – internal consistency / arithmetic only |
| OCR-PAGE | Text of pages without a text layer | No external standard – internal consistency / arithmetic only |
