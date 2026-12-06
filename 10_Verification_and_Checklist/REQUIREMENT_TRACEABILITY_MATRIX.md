# DPR Drishti 3.2 – requirement traceability matrix

Date: 6 December 2026. Each row gives the requirement, where it is met, how it was verified, and its status.

Statuses: **Complete and verified** · **Implemented, verification pending** · **Partially implemented** · **Not implemented** · **Not applicable**.

"Verified" means checked this session by an automated test, a script run against the real NHAI sample, or a check in the browser. It does not mean certified by NHAI or by a highway engineer.

## 1. Result categories

The app uses four statuses; the brief lists five. They correspond as follows (no code change was made):

| Brief's category | DPR Drishti status | Note |
|---|---|---|
| Pass | Pass | Value within the stated limit |
| Potential non-compliance | Potential non-compliance | Value outside the limit; engineer to confirm |
| Manual review | Manual engineering review required | A rule needs judgement, for example a site-specific relaxation |
| Insufficient evidence | Unable to verify | Value or limit not found in the package |
| Not applicable | *(no separate status)* | The engineer records it by rejecting the row with the reason "not applicable"; the reason is kept in the audit trail |

## 2. The five technical areas

| # | Requirement | Where | Verification | Status |
|---|---|---|---|---|
| T1 | Data extraction from PDF text layer and Excel, with page and cell references | `backend/engine/` extractors; *Extracted data* tab | Tests; real sample run (10 documents, 509 pages, 74 sheets) | Complete and verified |
| T1a | OCR of image-only pages, kept apart from checks, with confidence and flags | `engine/ocr.py`; OCR panel | Tests; 6 / 6 real image-only pages read and checked by eye | Complete and verified (image-only drawing and form pages) |
| T1b | OCR of scanned text-heavy pages | same | The sample has none | Implemented, verification pending |
| T2 | Technical validation against IRC / MoRTH limits | 25 rules; *Technical validation* tab | Tests; 134 rows on the sample | Complete and verified (software) |
| T2a | Cited clauses confirmed by a highway engineer | `CLAUSE_VERIFICATION_REGISTER.xlsx` | 9 clauses await sign-off | Implemented, verification pending (your action) |
| T3 | Schedule validation and cross-document consistency, by chainage | Cross-document engine and tab | Tests; sample run; manual spot-checks of page links | Complete and verified |
| T4 | Completeness checks (documents, sections, drawings per cross-section type) | Completeness rules | Tests; sample run | Complete and verified |
| T5 | Structured observations: severity, evidence, action, engineer's decision, reason for reject or uncertain, audit trail, Excel register | Review module; reports | Tests; live check 11 / 11 for decision rules | Complete and verified |

## 3. Additional modules

| Requirement | Verification | Status |
|---|---|---|
| DPR ↔ BOQ reconciliation, sub-estimate level | 3 differences re-derived by an independent script, matched exactly | Complete and verified |
| DPR ↔ BOQ item-level matching | Synthetic fixtures only; the sample has no item quantity table | Not applicable (to the sample); tested on synthetic data |
| Formula re-evaluation in Excel | Saved values recomputed only | Not implemented |
| Rate check against a verified schedule of rates | No verified SoR available | Not applicable |
| Change impact for resubmissions | Tests; labelled synthetic revision | Complete and verified |
| GIS without invented coordinates | Browser check: alignment shown as "Unavailable" | Complete and verified |
| Trust / accuracy reporting with a 30-decision minimum | Tests; page shows no claim | Complete and verified (no accuracy figure exists) |
| Drawing intelligence on text-layer drawings | Tests on synthetic text sheets | Partially implemented (no GAD-specific fixture) |

## 4. Quality, security and operations

| Requirement | Verification | Status |
|---|---|---|
| Automated tests | 125 tests; 110 pass, 15 skip without the sample and OCR (fresh venv) | Complete and verified |
| Fresh install from the documented commands | New folder and venv: install, tests and server start | Complete and verified |
| Backup and restore | 11 / 11 in a separate folder | Complete and verified |
| Authentication, roles, project access, CSRF header, security headers, parameterised SQL | Code review and tests | Complete and verified |
| Dependency audit | pip-audit: 0 vulnerabilities in runtime and OCR packages | Complete and verified |
| No secrets or NHAI originals in the package | Secrets scan of the extracted ZIP | Complete and verified (see ZIP CHECK file) |
| UI states, light and dark themes, responsive layout | Browser checks of changed screens | Partially implemented: Chromium only; Firefox and Safari not tested |
| Performance | Sample 7.5 s (22 s with OCR); API medians 4–104 ms; 20 concurrent reads 0.3 s | Complete and verified (single PC; not load-tested at scale) |
| Server deployment | Outline in the installation guide | Not implemented (outline only; no deployment approved) |

## 5. Deliverables and supporting material

| Item | File | Status |
|---|---|---|
| 1 Concept note | `01_Concept_Note/DPR_Drishti_Concept_Note.pdf` | Complete and verified |
| 2 Working prototype | `05_Source_Code/dpr_drishti`, `02_Working_Prototype/` | Complete and verified |
| 2 Demo video | `07_Demo_Video_Kit/` (script, captions, thumbnail, title, procedure) | Not implemented: the MP4 has not been recorded (your action) |
| 3 Sample discrepancy outputs | `03_Sample_Discrepancy_Outputs/` | Complete and verified |
| 4 Technical documentation | `04_Technical_Documentation/` | Complete and verified |
| 5 Source code | `05_Source_Code/` with release information and SHA-256 manifest | Complete and verified |
| Judge presentation | `06_Presentation/DPR_Drishti_Judge_Presentation.pdf` (11 slides) | Complete and verified (rendered and inspected) |
| Installation and user guide | `08_Installation_Guide/…pdf` (4 pages) | Complete and verified (commands tested; deployment part is an outline) |
| Presentation website | `09_Website/` | Complete and verified locally; not published |
| GitHub repository | `.gitignore`, README sections, release information | Partially implemented: ready, but no repository created, committed or pushed (needs your approval) |
| Portal submission | `SUBMISSION_CHECKLIST.md` | Not implemented: needs you (form, captcha, declaration) |
