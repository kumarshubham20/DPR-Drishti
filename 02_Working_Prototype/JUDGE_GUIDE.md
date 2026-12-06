# DPR Drishti – Guide for evaluators (about 10 minutes)

## Start it

1. Install Python 3.10 or newer (Windows: tick "Add Python to PATH").
2. Optional, for the one-click demo: put the hackathon sample data (the 4 NHAI zips as downloaded, or their unzipped folders) in a folder named
   `sample_data` **next to** the `dpr_drishti` folder (`05_Source_Code/sample_data`). The sample data is not in this package, as the hackathon terms require.
3. Double-click `05_Source_Code/dpr_drishti/START_DPR_DRISHTI.bat`. It installs five libraries and opens http://127.0.0.1:8000.
   On Linux / macOS: `pip install -r requirements.txt`, then `cd backend && python -m uvicorn app:app --port 8000`.
4. On first start, create the administrator account (your own user name and password). Add an engineer or reviewer under **Users** if you
   want to try the role rules.

## What to look at

| # | Where | What you should see |
|---|---|---|
| 1 | Home → **▶ Analyse NHAI sample** | 10 documents read and checked in seconds; the review steps fill in. |
| 2 | Analysis → **Findings** | 27 findings with severity, evidence (document + page / cell), rule, suggested action; all "Pending officer review". |
| 3 | Click a finding → **Open evidence** | The PDF page with the value highlighted. |
| 4 | **Reject** a finding without a remark | Refused: a reason is required for Rejected / Uncertain. |
| 5 | **Cross-document** tab | Schedule B ↔ DPR structures, TCS schedule ↔ Schedule B, TCS ↔ drawings, counts, completeness – side by side. |
| 6 | **Technical validation** | 134 rows: Pass / Potential Non-Compliance / Unable to Verify / Manual review, each with its basis and "Cited, not verified" where applicable. |
| 7 | **BOQ audit** → reconciliation card | DPR Table 10-1 vs workbook recap: 14 of 17 sub-estimates match; Bus Bay differs by +14.3 %. Click **Review** to record a decision. |
| 8 | **BOQ audit** → findings | Qty × Rate, totals, recap, percentage lines recomputed; #REF! cells and untotalled blocks. |
| 9 | **Documents** tab | Pages without a text layer are listed. With the optional OCR engine (`requirements-ocr.txt`) they are read for verification only: open the line list of the drawing page (p. 133) to see the flagged lines. Without it, values are entered manually. |
| 10 | **Rule library** tab | Rule catalogue: 25 checks, each with inputs, method, condition, evidence and verification status. |
| 11 | **AI accuracy & trust** | Precision / recall / F1 only from officer decisions; "No accuracy claim can be made yet" until 30 decisions; confusion matrix with TN "not measured". |
| 12 | **Change impact** | Upload a revised document as a new version, re-analyse, and compare: changed values and fixed / open / new findings. |
| 13 | **Reports** | Consolidated, technical, BOQ, discrepancy and intelligence reports (HTML / print to PDF) and the Excel register. |

## Ground rules the prototype follows

- Findings are machine results until an officer decides. Nothing is auto-approved.
- No engineering standard, coordinate, rate or accuracy figure is invented. Where data is missing the screen says "not available" or "Unable to Verify".
- Synthetic test material is labelled SYNTHETIC and kept out of the accuracy figures.
