> **Superseded.** This is the readiness report of the earlier round (before the December 2026 update). Since then the narrated videos were produced, the presentation, guides and manuals were rebuilt with illustrative screenshots, and the website was replaced. Current status: `README.md` and the reports in this folder.

# DPR Drishti 3.2 – final submission report

Date: 6 December 2026 · Build: DPR Drishti 3.2 (assets v50) · Deadline: **7 December 2026, 11:00 AM**

The previous round's detailed report is in `10_Verification_and_Checklist/PREVIOUS_ROUND_REPORT.md`. The full requirement-by-requirement status is in `10_Verification_and_Checklist/REQUIREMENT_TRACEABILITY_MATRIX.md`.

## A. Overall status

**Partially complete. The package is ready to submit except for steps that only the author can do.**

- Everything that software can build and verify is done and verified: the prototype, all five written deliverables, the presentation, the installation guide, the website and the video kit.
- **Still needs the author:**
  - recording the demo video;
  - the portal submission (form, captcha, declaration);
  - optionally, a highway engineer's confirmation of 9 cited clauses;
  - optionally, approval to create a Git repository and publish it.
- **Not implemented:** re-evaluation of Excel formulas, and a server deployment (an outline is provided).
- 100 % completion is **not** claimed.

## B. Development this round

| Area | Change |
|---|---|
| Source code | No change to application code. Added `config.example.env` and `.gitignore`. README gained sections on venv installation, tests, data and security, known limitations, licence (not chosen) and repository status. One stale menu path corrected (backups are under Settings → Database backups). |
| Release record | `05_Source_Code/RELEASE_INFORMATION.txt` and `SOURCE_MANIFEST_SHA256.txt`. There is no Git repository, so a content hash of the 64-file source tree stands in for a commit hash. |
| Clean copy | `05_Source_Code/dpr_drishti` re-synced: 64 / 64 files identical to the working copy (SHA-256). |
| Demo plan | Test count corrected from 120 to 125. |
| Security review | Headers (CSP, nosniff, frame options, referrer), generic errors and SQL parameterisation re-checked. No change needed. |

Model and routing (CLAUDE.md): Level 3, inline in one session on **Opus 5.5**. No subagents, escalation or fallback.

## C. Testing this round

| Check | Result |
|---|---|
| Fresh install from the documented commands (new folder, new venv, `requirements-lock.txt`) | Install exit 0; pytest 110 passed, 15 skipped; server started with `setup_needed: true`; index page served |
| Full test suite on the working copy, NHAI sample present, OCR environment | Result recorded in the ZIP CHECK file |
| Installation guide | Every command in Parts 1–4 was run before it was written; menu names checked against the front-end code |
| Judge presentation and installation guide PDFs | Rendered with Edge and every page inspected (11 slides; 4 pages) |
| Website | Desktop and 375 px mobile widths; light and dark themes; 14 / 14 local links and images return 200; no horizontal overflow on mobile. Two layout defects found and fixed: image height, and the sticky header on mobile. |
| Final ZIP | Extracted to an empty folder, then structure, tests, fresh-install and secrets checks; results in `DPRDrishtiFinalSubmission.zip.CHECK.txt` |
| Not tested | Firefox and Safari; Linux and macOS; scanned text-heavy pages (none in the sample); server deployment |

## D. Deliverable register

| # | Deliverable | File | Status |
|---|---|---|---|
| 1 | Concept note | `01_Concept_Note/DPR_Drishti_Concept_Note.pdf` | Complete and verified |
| 2 | Working prototype | `05_Source_Code/dpr_drishti` (START_DPR_DRISHTI.bat), `02_Working_Prototype/` | Complete and verified |
| 2 | Demo video | `07_Demo_Video_Kit/` | **Not recorded**: the kit is complete, the MP4 does not exist |
| 3 | Sample discrepancy outputs | `03_Sample_Discrepancy_Outputs/` (real and synthetic kept apart) | Complete and verified |
| 4 | Technical documentation | `04_Technical_Documentation/` | Complete and verified |
| 5 | Source code | `05_Source_Code/` | Complete and verified |
| – | Judge presentation | `06_Presentation/DPR_Drishti_Judge_Presentation.pdf` | Complete and verified |
| – | Installation and user guide | `08_Installation_Guide/DPR_Drishti_Installation_and_User_Guide.pdf` | Complete and verified (deployment part is an outline) |
| – | Website | `09_Website/index.html` | Complete and verified locally; not published |
| – | Traceability matrix and checklist | `10_Verification_and_Checklist/` | Complete |

## E. Website

A static single page in `09_Website/`: no JavaScript, no web fonts, no external requests. It has sections on the problem, how it works, what it checks (each item labelled Working / Sample result / Limited / Planned), results, screens, technology, status and limits, and documents.

- **Not published, and there is no URL.**
- The screenshots show the NHAI sample, so they must be replaced, or NHAI's permission obtained, before any public hosting. See `09_Website/README.md`.

## F. Video

**The video has not been recorded.** No screen recorder is installed on the build PC, and none was installed.

`07_Demo_Video_Kit/` contains:
- a 10-minute narration script in 11 segments (525 words) with the matching screen actions;
- English captions (`.srt`, 52 captions, timed to the script);
- a 1280 × 720 thumbnail;
- a title and a description with chapter times;
- a recording procedure for Clipchamp, Game Bar or OBS.

The demo instance on port 8020 has a fresh analysis with OCR, ready to record.

## G. GitHub

- **Ready for a repository:** `.gitignore` (excludes data, databases, `.env`, `sample_data`, virtual environments and caches), README, `config.example.env`, release information and a SHA-256 manifest.
- **Not done:** no repository has been created and nothing has been committed or pushed. There is **no GitHub URL**.
- **Licence:** not chosen. The README states all rights reserved, shared for hackathon evaluation.
- **Needs your approval:** `git init` and a first commit in `dpr_drishti/`, plus a licence choice. Creating a remote and pushing would be a separate approval.

## H. Installation

- **The guide:** `08_Installation_Guide/DPR_Drishti_Installation_and_User_Guide.pdf`.
- **Tested on Windows 11 with Python 3.11.9:**
  - double-click start;
  - venv install from the lock file;
  - optional OCR;
  - tests;
  - configuration through environment variables;
  - first-run administrator setup.
- **Server deployment:** the Linux, nginx, HTTPS, backup and update section is an untested outline.

## I. Actions for you

1. **Record the demo video** with `07_Demo_Video_Kit/`. Upload it **unlisted** and test the link.
2. **Submit on the portal** before 7 December 2026, 11:00 AM:
   - upload `DPRDrishtiFinalSubmission.zip` (the name has letters only, as the form requires);
   - put the video link in "Link for the proposal";
   - solve the captcha and read the declaration yourself.

   `10_Verification_and_Checklist/SUBMISSION_CHECKLIST.md` has the steps. Do not upload the older ZIPs or the `Submission\` folder.
3. Optional: a highway engineer's sign-off of CV-01…CV-09 (`CLAUSE_VERIFICATION_REGISTER.xlsx`).
4. Optional: approve `git init` and a commit, choose a licence, and decide whether to publish the source. Never publish folder 03 or the screenshots.

## J. Recommendation

Submit `DPRDrishtiFinalSubmission.zip` once the video link exists. If the video cannot be recorded in time, submit anyway: deliverables 1, 3, 4 and 5 and the prototype are complete. Note in the link field that the prototype runs locally, and include the judge guide.

The main risks are stated plainly in the package:
- the 9 cited clauses are unconfirmed;
- formulas are not re-evaluated;
- testing covers one real package and Chromium only.

These do not block submission.
