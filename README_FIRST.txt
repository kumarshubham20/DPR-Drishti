DPR Drishti 3.2 - NHAI Innovation Hackathon 8.0 - final submission package
============================================================================

Problem statement: AI-enabled automation of checks in the review and validation of Detailed Project
Reports (DPRs) for National Highway projects.

Contents (mapped to the five deliverables)
  01_Concept_Note/                    1. Concept note (PDF, 3 pages)
  02_Working_Prototype/               2. How to run and evaluate the prototype (JUDGE_GUIDE.md) and the
                                         8-12 minute demonstration plan. The demo video link goes in the proposal form.
  03_Sample_Discrepancy_Outputs/      3. Outputs from the NHAI sample DPR (REAL) and test fixtures (SYNTHETIC), kept apart,
                                         with an independent verification of the DPR <-> BOQ differences
  04_Technical_Documentation/         4. Technical documentation (PDF), rule catalogue, clause-verification register
                                         (Markdown + Excel sign-off sheet), test report, dependency audit, audit report
  05_Source_Code/dpr_drishti/         5. Full source code, tests, README, START_DPR_DRISHTI.bat (no data, no secrets)
  06_Presentation/                    Judge presentation (PDF, 11 slides, 16:9)
  07_Demo_Video_Kit/                  Narration script, captions (.srt), thumbnail, title and description,
                                         recording procedure. The video itself is recorded by the author.
  08_Installation_Guide/              Installation and user guide (PDF), with a server-deployment outline
  09_Website/                         Static presentation website - open 09_Website\index.html (offline; not published)
  10_Verification_and_Checklist/      Requirement traceability matrix and submission checklist
  FINAL_JUDGE_READINESS_REPORT.md     Completion status of every requirement, with evidence

Run it (Windows)
  1. Install Python 3.10+ ("Add Python to PATH").
  2. Double-click 05_Source_Code\dpr_drishti\START_DPR_DRISHTI.bat  -> http://127.0.0.1:8000
  3. Create the administrator account on first start.
  4. Optional one-click demo: put the NHAI sample data (4 zips or unzipped folders) in
     05_Source_Code\sample_data and click "Analyse NHAI sample".
  5. Optional OCR for image-only pages (about 100 MB download):
     python -m pip install -r 05_Source_Code\dpr_drishti\requirements-ocr.txt

The original NHAI sample documents are not included, in line with the hackathon terms. Folder 03 contains
outputs generated from them for NHAI's evaluation; do not publish that folder, the website screenshots
or the slides, which show the sample.
All findings are machine-generated and remain "Pending officer review" until an authorised officer decides.
No engineering-standard compliance is certified: 9 cited clauses await a highway engineer's confirmation
(04_Technical_Documentation\CLAUSE_VERIFICATION_REGISTER.xlsx).
