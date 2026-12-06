# Sample discrepancy outputs (Deliverable 3)

## Real_NHAI_sample_NH-753B/ – REAL DATA

Produced by DPR Drishti 3.2 from the NHAI hackathon sample package for NH-753B (all 10 documents: DPR main report, Schedules A–D,
TCS schedule, TCS drawings, pavement and traffic reports, cost-estimate workbook). Analysis 372a8d9f2bff, 6 December 2026, 7.5 s.
All findings are **machine results pending officer review**. They are not official NHAI findings.

| File | Content |
|---|---|
| DPR_Drishti_consolidated_report_NH753B.pdf / .html | Full report: summary, documents, method, validation, cross-document, BOQ, reconciliation, register, details, limits |
| DPR_Drishti_technical_report_NH753B.html | Technical validation (134 rows: 128 Pass, 1 Potential Non-Compliance, 5 Manual review) with basis per rule |
| DPR_Drishti_discrepancy_report_NH753B.html | Discrepancy register (27 findings: 2 Critical, 17 Major, 5 Minor, 3 Advisory) |
| DPR_Drishti_boq_report_NH753B.html | BOQ and cost-estimate audit |
| DPR_Drishti_intelligence_report_NH753B.html | Drawings, BOQ, DPR ↔ BOQ reconciliation, GIS |
| DPR_Drishti_Observation_Register_NH753B.xlsx | Excel register of every finding with evidence |
| DPR_BOQ_reconciliation_NH753B.xlsx / .json | 17 sub-estimates: 14 match, 3 differ (No. 8, 14, 17). Item-level reconciliation: not available – the DPR text layer has no item quantity table |
| RECONCILIATION_INDEPENDENT_VERIFICATION.md | The 3 differences re-derived by a separate script from DPR p. 51 and the workbook cells and formulas: calculations, source references, the Bus Bay breakdown, and the check that they explain the gap between the totals |
| OCR_image_only_pages_NH753B.json | OCR of the 6 image-only pages (RapidOCR): text per line with confidence, readability verdict and flags. The drawing page 133 is flagged "low confidence", with one officer review recorded as "uncertain" and its reason. For verification only. |

The NHAI sample documents themselves are **not** included (hackathon data restriction).

## Synthetic_fixture_examples/ – SYNTHETIC, NOT NHAI DATA

| File | Content |
|---|---|
| SYNTHETIC_change_impact_ScheduleB_R2.xlsx / .json | Change impact between the real Schedule B and a synthetic revision "R2" made for testing (3 planted changes: span 1x20 → 1x25 and width 22.5 → 24.5 m at VUP 131+300, chainage 137+585 → 137+640). All 3 were detected and nothing else was flagged. |
| SYNTHETIC_item_reconciliation_example.xlsx | Item-level DPR ↔ BOQ matching on test fixtures: reference-code match, 11.11 % quantity difference, a tie sent to review, a unit conflict sent to review, a DPR item with no BOQ match |

Synthetic results demonstrate that the method works. They are not evidence of accuracy on real DPRs, and the accuracy page excludes them.
