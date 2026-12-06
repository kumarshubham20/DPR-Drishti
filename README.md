# DPR Drishti

AI-assisted review of Detailed Project Reports (DPRs) for National Highway projects. Built for the
NHAI Innovation Hackathon 8.0.

DPR Drishti reads a DPR package (main report, technical schedules A–D, TCS schedule and drawings,
cost-estimate workbook), extracts the tables from the PDFs and Excel files, cross-checks schedules,
structures, quantities and costs, checks key parameters against IRC / MoRTH limits, and produces
observations that link to the page or cell they came from. Every observation stays
"Pending officer review" until a reviewing officer accepts, modifies or rejects it.

Version 3.2 · FastAPI, SQLite and plain JavaScript · runs locally on Windows

## Run it

1. Install Python 3.10 or newer (tick "Add Python to PATH").
2. Double-click `05_Source_Code/dpr_drishti/START_DPR_DRISHTI.bat`, then open http://127.0.0.1:8000.
3. Create the administrator account on first start, then upload a DPR package.

Installation with a virtual environment, optional OCR, tests and configuration are described in
[`05_Source_Code/dpr_drishti/README.md`](05_Source_Code/dpr_drishti/README.md).

## What is in this repository

| Folder | Content |
|---|---|
| `01_Concept_Note/` | Concept note (PDF) |
| `02_Working_Prototype/` | Judge guide and demonstration plan |
| `03_Sample_Discrepancy_Outputs/` | Synthetic test-fixture example only (see below) |
| `04_Technical_Documentation/` | Technical documentation, rule catalogue, clause-verification register, test report, dependency audit |
| `05_Source_Code/dpr_drishti/` | Application source, tests and startup script |
| `07_Demo_Video_Kit/` | Narration script, captions, title and recording procedure. The video has not been recorded yet. |
| `09_Website/` | Static presentation page (screenshots withheld, see below) |
| `10_Verification_and_Checklist/` | Requirement traceability matrix and submission checklist |

## What is not in this repository

The NHAI hackathon sample documents are not published, and neither is anything that reproduces them:
the reports generated from the sample, the app screenshots, and the PDFs that embed those screenshots
(judge presentation, installation guide, video thumbnail). These are in the submission package given
to the NHAI jury. [`PUBLICATION_NOTE.md`](PUBLICATION_NOTE.md) lists each withheld file and why.

No database, uploaded file, credential or `.env` file is included.

## Status and limits

- 125 automated tests. Without the NHAI sample and OCR, 110 pass and 15 are skipped.
- Findings are machine results, not official NHAI findings. Nine cited IRC / MoRTH clauses still need
  confirmation by a highway engineer (`04_Technical_Documentation/CLAUSE_VERIFICATION_REGISTER.xlsx`).
- Tested on one real DPR package, on Windows 11, in Chromium-based browsers only. Excel formulas are
  not re-evaluated. The app has not been deployed to a server.

## Licence

No open-source licence has been chosen. All rights reserved; the code is shared for evaluation in
the NHAI Innovation Hackathon 8.0.
