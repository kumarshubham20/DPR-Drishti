# DPR Drishti – Demonstration plan (10 minutes, fits 8–12)

Before recording: start the app, sign in as an administrator, have the `sample_data` folder in place, set the browser to 1366 × 768 or larger,
close other windows. Recording: Win + Alt + R (Xbox Game Bar), OBS or Clipchamp; export MP4 1080p. Speak over the screen; no slides needed.
Do not show passwords or the NHAI sample documents outside the application window. Keep the video **unlisted / private** (the sample data must not be published).

| Time | Screen | Say (key points) | Judging criterion |
|---|---|---|---|
| 0:00–0:45 | Home page | The problem: a DPR package is hundreds of pages across many volumes, and inconsistencies become change-of-scope claims later. DPR Drishti checks the package and the officer decides. | Innovation – problem fit |
| 0:45–1:45 | Click **Analyse NHAI sample** | 10 documents, 509 pages and a 74-sheet estimate checked in about 8 seconds on a laptop, offline. The review steps fill in. | Feasibility |
| 1:45–3:00 | **Findings** → open OBS-015 (bridge counts) → **Open evidence** | Each finding has the document, page, value, rule and action. The highlighted PDF page proves it. It stays "Pending officer review". | Innovation – explainability |
| 3:00–3:45 | Reject a finding without a remark → error; add a remark → saved; assign to a reviewer | Human in control: a reason is required, assignment only to people on the project, everything in the activity log. | Feasibility – governance |
| 3:45–4:45 | **Cross-document** tab | Schedule B vs DPR structures matched by chainage; TCS schedule vs Schedule B (126 stretches match); TCS types without drawings. | Innovation |
| 4:45–5:45 | **Technical validation** + **Rule library** catalogue | 134 rows with four statuses. Each rule shows its standard and whether the clause is verified. We label unverified citations rather than invent compliance. | Feasibility – honesty |
| 5:45–7:00 | **BOQ audit** → reconciliation card → Sub-estimate 17 → **Review** | Arithmetic recomputed from saved values. DPR Table 10-1 vs workbook: 14 of 17 agree. Bus Bay is Rs. 78.8 lakh in the report and Rs. 90.1 lakh in the workbook. Confirm with a note. | Innovation – cost assurance |
| 7:00–7:45 | **Documents** tab | Pages without a text layer are listed and read by the optional OCR engine. Show page 133 (drawing): "low confidence – check every value", and open the line list to show Ø read as 0. OCR text is kept separate, needs verification, and is never used by the checks. | Feasibility – limits |
| 7:45–8:45 | **Change impact** (prepared comparison) | A revised Schedule B: exactly the changed span, width and chainage, with downstream impact. *State clearly that this revision is a synthetic test file.* | Scalability – resubmissions |
| 8:45–9:30 | **AI accuracy & trust** | Precision, recall and F1 come only from officer decisions. With fewer than 30 decisions the screen says no accuracy claim can be made. Synthetic runs are excluded. | Presentation – credibility |
| 9:30–10:00 | **Reports** → consolidated PDF; closing | Excel register and reports for the file. Runs on one PC or a server; 125 automated tests; the rule book is editable for new IRC editions. Next step: expert verification of the rule library and a pilot on past DPRs. | Scalability & sustainability |

Fallback if something fails live: use the already-analysed sample run under **Analysis history**; reports can be opened from **Reports**.
