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
| `01_Concept_Note/` | Concept note (PDF, Word) |
| `02_Working_Prototype/` | Guide for evaluators, using the illustrative package |
| `03_Sample_Discrepancy_Outputs/` | The application's report on the illustrative package; a synthetic item-reconciliation example |
| `04_Technical_Documentation/` | Technical documentation (PDF, Word), architecture and workflow diagrams, rule catalogue, clause-verification register, test report, dependency audit |
| `05_Source_Code/dpr_drishti/` | Application source, tests and startup script |
| `06_Presentation/` | Presentation (PowerPoint, PDF) |
| `07_Demo_Video_Kit/` | Voiceover script, captions, thumbnail and description of the narrated videos (computer-generated voice) |
| `08_Installation_Guide/` | Installation guide, server operations manual, user manual (PDF, Word) |
| `09_Website/` | Static presentation website: open `09_Website/index.html` |
| `10_Verification_and_Checklist/` | Testing, security, performance and backup/restore reports, requirement traceability matrix, raw evidence transcripts |
| `11_Illustrative_Demo_Data/` | The fictitious NH-000X package, its generator and the list of planted issues |

All screenshots and sample results in this repository come from the fictitious NH-000X package, marked
ILLUSTRATIVE DEMONSTRATION DATA.

## What is not in this repository

The NHAI hackathon sample documents are not published, and neither is anything that reproduces them, such as the
reports generated from the sample. These are only in the submission package given to the NHAI jury.
[`PUBLICATION_NOTE.md`](PUBLICATION_NOTE.md) explains what is withheld.

No database, uploaded file, password or `.env` file is included. The narrated MP4 videos are not stored here
because of their size.

## Status and limits

- 125 automated tests. Without the NHAI sample and OCR, 110 pass and 15 are skipped.
- Findings are machine results, not official NHAI findings. Nine cited IRC / MoRTH clauses still need
  confirmation by a highway engineer (`04_Technical_Documentation/CLAUSE_VERIFICATION_REGISTER.xlsx`).
- Tested on one real DPR package and on the illustrative package, on Windows 11, in Chromium-based browsers
  only. Excel formulas are not re-evaluated. The app has not been deployed to a server.
- On the illustrative package it found 8 of the 9 planted issue groups; the design-speed conflict was missed.

## Licence

No open-source licence has been chosen. All rights reserved; the code is shared for evaluation in
the NHAI Innovation Hackathon 8.0.
