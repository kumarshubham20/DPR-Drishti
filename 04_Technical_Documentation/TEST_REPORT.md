# DPR Drishti 3.2 – Test report (final verification, 6 December 2026)

**Environments**
- **A.** System Python 3.11.9 on Windows 11 Pro, no OCR engine (what a judge gets from `START_DPR_DRISHTI.bat`).
- **B.** Isolated virtual environment with the same runtime versions plus the optional RapidOCR 1.4.4.

Runtime versions: fastapi 0.142.4, starlette 1.7.0, uvicorn 0.54.0, python-multipart 0.0.32, pydantic 2.13.5, PyMuPDF 2.2, openpyxl 3.1.5.

## 1. Automated test suite (pytest)

Command: `python -m pytest -q` in `dpr_drishti/`. Each run uses a fresh temporary data folder; the real data folder is never touched.

| Run | Result |
|---|---|
| Working copy, environment A (pytest 8.4.2) | **124 passed, 1 skipped** in 42.3 s. The skipped test needs a real OCR engine. |
| Working copy, environment B (pytest 8.4.2) | **125 passed** in 44.7 s |
| Working copy, environment B with **pytest 9.0.3** (security fix) | **125 passed** in 43.1 s |
| Submission copy `05_Source_Code`, environment A | **110 passed, 15 skipped** in 13.3 s. The 14 sample-dependent tests skip because the copy holds no NHAI documents, plus the OCR-engine test. |
| Submission copy, environment B | **111 passed, 14 skipped** in 15.2 s |

| File | Tests | What it covers |
|---|---:|---|
| test_auth_access.py | 12 | setup, login throttling, sessions, roles, project isolation (outsider 403/404), CSRF header |
| test_projects_uploads.py | 8 | projects, uploads, type and content checks, zips, revisions |
| test_engine_rules.py | 14 | chainage parsing, structure and TCS matching, cross-document sections, BOQ arithmetic, validation statuses, clause citation, version comparison, report escaping |
| test_intel_v3.py | 22 | BOQ recap and percentages, rates never judged, drawings, manual values, GIS (documented coordinates only), change impact, trust basics |
| test_gis_v31.py | 13 | GIS layer import, source declaration, withdrawal, related records |
| test_references.py | 14 | reference-library governance (only verified, approved, in-force clauses set limits), audit trail, migration |
| test_workflow_sample.py | 13 | end-to-end workflow; reject / uncertain need a remark; dashboard KPI = drill-down |
| test_audit_fixes.py | 6 | regression tests for audit defects AUD-001…AUD-009 |
| test_final_features.py | 23 | see below |
| **Total** | **125** | |

test_final_features.py covers:
- OCR: separation from the text layer, readability flags (not readable / low confidence / suspect characters), per-line flags, original page numbers, a **real-engine test on a synthetic image-only page**, and that reject needs a reason.
- DPR ↔ BOQ reconciliation: synthetic fixtures, end-to-end API, report.
- Trust metrics.
- Rule-catalogue status.
- Validation boundaries.
- Change impact for removed and renamed documents, and refusal of cross-project comparison.

## 2. Scripted checks against live instances

| Check | Where | Result |
|---|---|---|
| Full NHAI sample analysis with OCR: 10 documents, 509 pages + 74-sheet workbook | test instance, env. B | done in 22.4 s (7.5 s without OCR); **27 findings, the same as without OCR** |
| End-to-end acceptance: persistence after restart, KPI ↔ register consistency, report and Excel completeness, timings (4–104 ms medians), 20 concurrent reads (0.3 s) | test instance | **14 / 14** |
| Live OCR and reconciliation: engine, 6 pages at original page numbers, drawing page flagged, unverified until reviewed, reject without reason refused, review saved, 27 findings unchanged, reconciliation 17 / 14 / 3 with amounts equal to the independent check | test instance | **11 / 11** |
| Backup → restore in a separate temporary folder (port 8030): projects, analyses, decisions, file SHA-256, reconciliation reviews, BOQ items and users identical; source database unchanged | temporary folder | **11 / 11** |
| Fresh install: submission copy, empty data folder, port 8037. Admin setup, assets v50, unauthenticated access refused, sample-missing guidance, catalogue, trust page | env. A | **16 / 16** |
| Demo instance (port 8020): 3 role logins, permissions, both projects, 6 report types and Excel export per project | env. B | **ALL PASS**. A fresh analysis on the demo shows OCR and reconciliation. |
| Submission copy identical to the verified working code | – | **62 / 62 files identical (SHA-256)** |
| Secrets scan of the whole submission folder: demo and test passwords (4 values), key and token patterns, e-mail addresses, database files, original NHAI documents | – | **no issues** |
| Dependency scan, pip-audit 2.10.1 | – | No known vulnerability in the runtime or OCR packages; see DEPENDENCY_AUDIT.md |

## 3. OCR on the real image-only pages (RapidOCR 1.4.4), checked by eye against the page images

| Document | Page | Engine confidence | Verdict | Check against the page image |
|---|---:|---:|---|---|
| Pavement Design Report | 91 | 95 % | readable – verify before use | Correct: "ANNEXURE I: TRAFFIC SURVEY ANALYSIS" |
| Pavement Design Report | 94 | 88 % | readable – verify before use | Correct: "ANNEXURE II: AXLE LOAD SURVEY ANALYSIS" |
| Pavement Design Report | 112 | 94 % | readable – verify before use | Correct: "ANNEXURE III: GROWTH RATE ANALYSIS" |
| Pavement Design Report | 133 (drawing) | 95 % | **low confidence – check every value** (6 of 141 lines flagged) | Title block correct (title, date 23-06-2026, A3, N.T.S., R1). **Errors:** "32 Ø-DOWEL BAR" read as "32 0-DOWELBAR"; one symbol read as a Chinese character (flagged); small drawing number garbled; rotated text read backwards ("NOISNO"). The flag is justified. |
| Traffic Survey Report | 1 (cover) | 97 % | readable – verify before use | Correct content; words run together ("NATIONALHIGHWAYSAUTHORITYOFINDIA"); the Hindi logo text is not read |
| TCS drawings | 1 | 99 % | readable – verify before use | Correct: "TYPICAL CROSS SECTION" |

The high average engine confidence on page 133 (95 %) shows why confidence alone is not enough. The suspect-character rule and the officer review catch misreads that the engine is confident about.

## 4. Independent check of the reconciliation (real data)

See `03_Sample_Discrepancy_Outputs/Real_NHAI_sample_NH-753B/RECONCILIATION_INDEPENDENT_VERIFICATION.md`. A separate script read DPR page 51 and the workbook's RECAP (HAM) cells and formulas. It confirmed:
- the same 3 differences: −18,48,658.86, −5,923.04 and +11,26,670.00 (+14.29 %, Bus Bay);
- that these explain the full gap between the two totals.

## 5. Not verified

- Browsers other than Chromium (Edge and the Claude browser pane): Firefox and Safari were not tested.
- Accuracy (precision / recall): not measured, because there are fewer than 30 officer decisions on real documents.
- OCR on scanned text-heavy pages (tables, handwritten notes): the sample has none. Only title, cover and drawing pages were tested.
- Excel formula re-evaluation: not implemented (saved values are used).
