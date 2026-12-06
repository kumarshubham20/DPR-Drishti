# DPR Drishti – Rule catalogue

Generated from `backend/engine/catalogue.py` (the same data the application shows on the Rule library tab).
Verification status: **Verified clause** = an approved clause of a verified reference governs the rule; **Cited, not verified** = the rule book cites a clause that has not been verified against the standard text in DPR Drishti; **No external standard** = internal consistency / arithmetic. A fresh installation has no verified references, so no rule is shown as verified here.

## C00-READ – Document readability

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Every uploaded PDF / Excel file
- **Method:** Open the file; PDFs need at least one page, workbooks must open.
- **Raises a finding when:** File cannot be opened or parsed
- **Result:** Major
- **Evidence recorded:** File name and the reader's error
- **Suggested action:** Supply an undamaged copy of the file.

## C01-TCS-LENGTH – TCS stretch length

- **Standard / clause:** Schedule B, Cl. 2.10 / IRC:SP:84-2019 Cl. 2.17 – TCS shall be specified for the full project length — *Cited, not verified* (As cited in the rule book – not verified against the standard text)
- **Inputs:** TCS schedule rows (from, to, length)
- **Method:** Length recomputed as to − from and compared with the stated length.
- **Raises a finding when:** Difference above the tolerance (rule book: 1 m)
- **Result:** Major
- **Evidence recorded:** Document, page, row values
- **Suggested action:** Correct the chainages or the stated length.

## C01-TCS-GAP – TCS coverage

- **Standard / clause:** Schedule B, Cl. 2.10 / IRC:SP:84-2019 Cl. 2.17 – TCS shall be specified for the full project length — *Cited, not verified* (As cited in the rule book – not verified against the standard text)
- **Inputs:** TCS schedule rows sorted by chainage
- **Method:** End of each stretch compared with the start of the next.
- **Raises a finding when:** Next stretch starts after the previous one ends
- **Result:** Critical
- **Evidence recorded:** Both rows with page
- **Suggested action:** Specify the cross-section for the uncovered stretch.

## C01-TCS-OVERLAP – TCS coverage

- **Standard / clause:** Schedule B, Cl. 2.10 / IRC:SP:84-2019 Cl. 2.17 – TCS shall be specified for the full project length — *Cited, not verified* (As cited in the rule book – not verified against the standard text)
- **Inputs:** TCS schedule rows sorted by chainage
- **Method:** Overlap between consecutive stretches.
- **Raises a finding when:** Next stretch starts before the previous one ends
- **Result:** Major
- **Evidence recorded:** Both rows with page
- **Suggested action:** Remove the overlap.

## C01-TCS-LIMITS – TCS coverage of the project length

- **Standard / clause:** Schedule B, Cl. 2.10 / IRC:SP:84-2019 Cl. 2.17 – TCS shall be specified for the full project length — *Cited, not verified* (As cited in the rule book – not verified against the standard text)
- **Inputs:** First / last TCS chainage; project limits from Schedule A/B or the DPR
- **Method:** Compare the covered range with the project limits.
- **Raises a finding when:** Schedule starts after or ends before the project limits
- **Result:** Major
- **Evidence recorded:** First and last row, limits statement
- **Suggested action:** Extend the TCS schedule to the full length.

## C02-TCS-XDOC – TCS type per stretch

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** TCS schedule and Schedule B TCS table
- **Method:** Stretches matched by from–to chainage (tolerance window), TCS codes compared.
- **Raises a finding when:** Stretch missing on one side or TCS code differs
- **Result:** Major
- **Evidence recorded:** Rows on both documents
- **Suggested action:** Make the two schedules identical.

## C02-TCS-WORKBOOK – Project identity of the TCS sheet in the cost estimate

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** TCS sheet of the cost workbook vs project TCS schedule
- **Method:** Chainage range and TCS codes compared.
- **Raises a finding when:** Workbook TCS sheet does not match this project
- **Result:** Critical
- **Evidence recorded:** Workbook sheet and schedule pages
- **Suggested action:** Replace the sheet with this project's TCS quantities.

## C03-STRETCH-LENGTH / TOTAL – Service / slip road lengths

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Schedule B service-road table
- **Method:** Lengths recomputed from chainages; LHS + RHS compared with the total.
- **Raises a finding when:** Recomputed value differs from the stated one
- **Result:** Major / Minor
- **Evidence recorded:** Row with page
- **Suggested action:** Correct the table.

## C03-STRETCH-WIDTH – Service / slip road width

- **Standard / clause:** IRC:SP:84-2019, Cl. 2.15 – Service/slip road carriageway width (5.5 m / 7.0 m with shyness; up to 10.0 m where existing road is utilised) — *Cited, not verified* (As cited in the rule book – not verified against the standard text)
- **Inputs:** Width column (m; mm converted)
- **Method:** Width compared with the rule-book range.
- **Raises a finding when:** Width outside min–max (rule book 5.5–10.0 m)
- **Result:** Major (Potential Non-Compliance in Technical validation)
- **Evidence recorded:** Row with page
- **Suggested action:** Confirm the width; correct a data-entry error.

## C03-STRETCH-TCS – TCS referenced by a service road

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Service-road table and TCS schedule
- **Method:** TCS code and limits compared at the same chainage.
- **Raises a finding when:** Different TCS or different limits
- **Result:** Major
- **Evidence recorded:** Rows on both tables
- **Suggested action:** Align the service-road table with the TCS schedule.

## C04-STRUCT-MISSING / XDOC – Structure list and particulars

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Structures in Schedule B and the DPR report
- **Method:** Matched by type and chainage within a window; particulars compared.
- **Raises a finding when:** Structure on one side only, or particulars differ
- **Result:** Critical / Major
- **Evidence recorded:** Both rows with page
- **Suggested action:** Make the report and Schedule B describe the same structures.

## C05-STRUCT-TCS – Approach cross-section at a grade-separated structure

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Structure chainage and approach TCS codes
- **Method:** Structure must fall inside a stretch with an approach TCS.
- **Raises a finding when:** No approach TCS at the structure
- **Result:** Major
- **Evidence recorded:** Structure row and TCS rows
- **Suggested action:** Assign the approach TCS.

## C06-CLEARANCE-V – Underpass vertical clearance

- **Standard / clause:** IRC:SP:84-2019, Cl. 2.10.2 (reproduced in Schedule B, Cl. 2.6.2) — *Cited, not verified* (As cited in the rule book – not verified against the standard text)
- **Inputs:** Clearance column of Schedule B structure list
- **Method:** Value compared with the minimum for the structure type.
- **Raises a finding when:** Clearance below minimum (rule book: VUP 5.5 m, LVUP/SVUP 4.0 m, PUP 3.0 m)
- **Result:** Critical
- **Evidence recorded:** Row with page
- **Suggested action:** Revise the clearance or record the approved deviation.

## C06-CLEARANCE-H – Underpass horizontal clearance

- **Standard / clause:** IRC:SP:84-2019, Cl. 2.10.2 (reproduced in Schedule B, Cl. 2.6.2) — *Cited, not verified* (As cited in the rule book – not verified against the standard text)
- **Inputs:** Span arrangement (largest span)
- **Method:** Largest span compared with the minimum opening.
- **Raises a finding when:** Largest span below minimum (rule book: VUP 20 m, LVUP 12 m, SVUP/PUP 7 m)
- **Result:** Critical
- **Evidence recorded:** Row with page
- **Suggested action:** Revise the span or record the approved deviation.

## C06-SPAN-SUM / OUTLIER – Structure arithmetic and plausibility

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Span arrangement, total length, width
- **Method:** Spans summed and compared with the total; widths compared with the TCS roadway.
- **Raises a finding when:** Sum differs or width implausible
- **Result:** Major / Advisory
- **Evidence recorded:** Row with page
- **Suggested action:** Check the structure particulars.

## C07-COUNT – Number of structures of each type

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Counts in the DPR, summaries and Schedule B lists
- **Method:** Stated counts compared with each other and with the number of list rows.
- **Raises a finding when:** Counts disagree
- **Result:** Major
- **Evidence recorded:** Each statement with page
- **Suggested action:** Reconcile the counts.

## C08-LENGTH – Project length

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Stated length and chainage limits
- **Method:** Stated length compared with end − start chainage.
- **Raises a finding when:** Difference above rounding
- **Result:** Minor
- **Evidence recorded:** Statement and limits
- **Suggested action:** State the length consistently.

## C08-PARAM – Key design parameters (design speed, lanes …)

- **Standard / clause:** IRC:SP:84-2019, Table 2.1 – Design speed, plain & rolling terrain — *Cited, not verified* (As cited in the rule book – not verified against the standard text)
- **Inputs:** Every statement of the parameter in all PDFs
- **Method:** Values compared; ranges and minimums ('80-100', 'at least 80') are compatible with values inside them.
- **Raises a finding when:** Incompatible values
- **Result:** Major / Minor
- **Evidence recorded:** Up to 6 statements with page
- **Suggested action:** Use one value in all volumes.

## C08-COST – Total civil cost

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Civil cost stated in the report and the workbook recap
- **Method:** Amounts compared (crore).
- **Raises a finding when:** Values differ
- **Result:** Critical
- **Evidence recorded:** Report page and workbook sheet
- **Suggested action:** Update the report or the estimate.

## C09-* (FORMULA-ERR, RECAP-SEQ, RECAP-SUM, RECAP-MODES, ARITH, ABS-TOTAL, UNTOTALLED, DUP) – Cost workbook arithmetic and integrity

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Saved cell values of every BOQ / abstract / recap sheet
- **Method:** Qty × Rate recomputed; block, sheet and recap totals re-added; percentage lines recomputed on their base; error cells and repeated items listed.
- **Raises a finding when:** Recomputed value differs beyond rounding tolerance, or an error value / gap is present
- **Result:** Critical / Major / Minor
- **Evidence recorded:** Sheet and row
- **Suggested action:** Correct the cell, formula or total.

## C10-DOC-MISSING / CHAPTERS / TCS-DRAWING – Completeness of the submission

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Recognised document types, DPR table of contents, TCS codes used vs drawn
- **Method:** Compared with the expected list in the rule book.
- **Raises a finding when:** Expected document, chapter or drawing not found
- **Result:** Critical / Major / Advisory
- **Evidence recorded:** List of what was found
- **Suggested action:** Supply the missing part or confirm it is not applicable.

## C11-DWG-TCS / CW / CAMBER – TCS drawings

- **Standard / clause:** IRC:SP:84-2019, Cl. 2.17 (Typical cross-sections) and Cl. 2.9 (cross-fall): 4-lane = 2 x 7.0 m carriageway; Schedule B Cl. 2.10 – every TCS listed must be shown on a TCS drawing — *Cited, not verified* (As cited in the rule book – not verified against the standard text)
- **Inputs:** Drawing text layer: title, dimension labels, cross-fall labels
- **Method:** Each TCS code matched to a drawing; 7000 mm carriageway and camber values read.
- **Raises a finding when:** No drawing, no 7.0 m dimension, or a camber outside the allowed list
- **Result:** Major / Minor
- **Evidence recorded:** Drawing sheet
- **Suggested action:** Verify the drawing.

## RECON-SE – Sub-estimate amount: report vs workbook

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Report cost-summary table; workbook recap lines
- **Method:** Matched by sub-estimate number.
- **Raises a finding when:** Difference above Rs. 1 (or 0.0001 %), or a sub-estimate on one side only
- **Result:** Amount differs / one side only – officer review
- **Evidence recorded:** Report page and workbook sheet/row
- **Suggested action:** Bring the report in line with the estimate.

## RECON-ITEM – Item quantity: report vs BOQ

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Report quantity table rows; BOQ abstract items
- **Method:** Same unit required; reference-code or description-overlap score; ties and low scores go to an officer.
- **Raises a finding when:** Quantity differs by more than 0.5 %, or match uncertain
- **Result:** Quantity differs / Needs human review
- **Evidence recorded:** Report page and BOQ sheet/row, candidate rows
- **Suggested action:** Confirm the match and correct the quantity.

## OCR-PAGE – Text of pages without a text layer

- **Standard / clause:** None – internal consistency / arithmetic between the DPR's own documents — *No external standard*
- **Inputs:** Rendered page image (only if an OCR engine is installed)
- **Method:** OCR with per-word confidence; stored apart from the text layer and never used by the checks.
- **Raises a finding when:** Every OCR page
- **Result:** Needs human verification
- **Evidence recorded:** Page number, engine, confidence
- **Suggested action:** Verify or enter values manually.
