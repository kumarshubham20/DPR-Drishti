# DPR Drishti: end-to-end functional audit (6 December 2026)

**Scope:** the whole application as built (v3.0 + v3.1 GIS), audited before submission.
**Method:** a separate audit server (port 8010) with its own empty data folder, so the demo data
(`_demo_env\data`) and the real data folder (`dpr_drishti\data`) were never written to. Real NHAI sample files
were uploaded through the API and through the user interface. Results were then recomputed independently (BOQ from the Excel cells,
evidence from the page text) and compared with what the application reports.
**Backup taken before any change:** `_backup_before_audit_2026-12-06\` (code + demo data).
**Model used:** Claude Opus 5.5, in the main session, with no sub-agents. Nothing was committed, pushed or deployed.

---

## 1. Summary

| Item | Result |
|---|---|
| Page routes inspected | 26 route patterns; 39 concrete URLs visited (29 swept at 3 screen widths) |
| Sidebar items | 19 (all visited) |
| Interactive controls on the swept pages | 1,945 visible buttons / links / inputs / selects counted across 29 routes (includes the sidebar and top bar repeated on every page) |
| API endpoints in the code | 87 |
| Scripted API checks | 100 (first audit run: 99 passed; the 1 failure was a mistake in my script, re-verified by hand) + 14 final acceptance checks after restart (12 passed at first; 1 was a real defect, fixed as AUD-010, and 1 was a mistake in my script) |
| Automated test suite | **102 tests, 102 passed, 0 failed** (`python -m pytest tests -q`, 48 s). Before the audit: 81 + 13 GIS tests. Added: 8 regression tests |
| Issues found | 15 (1 critical environment problem, 2 high, 8 medium, 4 low; 2 of them reported by you during the audit) |
| Issues fixed and retested | 15 |
| Issues still open | 0 defects. 9 known limitations are listed in section 6 |

---

## 2. Issue register

| ID | Module | Severity | What was wrong | Root cause | Fix | Retest | Status |
|---|---|---|---|---|---|---|---|
| AUD-012 | Install / files | **Critical** | Server would not start: `cannot import name 'gis_import'` | Three v3.1 files (`frontend\gismap.js`, `backend\services\gis_import.py`, `tests\test_gis_v31.py`) disappeared from disk at about 11:15. No session or tool of mine deleted them, and the cause is unknown (possibly OneDrive sync) | Restored from the 10:33 backup (they were missing, so nothing was overwritten). Every other file was checked against the backup: none is missing | Server starts; the 13 GIS tests pass | Fixed |
| AUD-001 | Analysis engine | High | **One damaged file stopped the whole analysis**: "Analysis failed: Failed to open file … escape.pdf" | `analyze()` opened every file with no per-file error handling | Each file is read separately. An unreadable file is listed as "⛔ Could not be read – nothing in this file was checked", with a Major finding (C00-READ) and its reason, and the other files are still analysed. If no file can be read, the analysis fails with a clear message | `test_analysis_continues_when_one_file_cannot_be_read`, `test_analysis_fails_clearly_when_no_file_can_be_read` | Fixed |
| AUD-009 | Review / permissions | High | A finding could be **assigned to a user who cannot open the project** (the list showed every user) | The directory endpoint returned all users, and the assign APIs checked only role and active status | `GET /api/users/directory?project_id=` lists only people who can open the project; the observation and item review APIs refuse other assignees ("… is not assigned to this project") | `test_assignment_only_to_people_on_the_project`; UI list checked | Fixed |
| AUD-002 | Uploads | Medium | A PDF with a valid header but no readable content, a truncated `.xlsx`, or a ZIP renamed to `.xlsx` was accepted | The upload check compared only the first bytes of the file | PDFs must open and have pages; workbooks must be valid ZIPs containing `xl/workbook.xml`. Damaged files are refused at upload with the reason "the file is damaged or its content does not match the extension" | `test_upload_rejects_damaged_pdf_and_workbook` | Fixed |
| AUD-003 | Engineering checks | Medium | **False finding**: "Design speed stated inconsistently: 80, 100". The DPR says "80-100 kmph"; Schedule B says 100 kmph generally and "at least 80 kmph" at constrained curves, and these agree | The parser kept only the first number of a range and dropped "at least" | Ranges and minimums are kept as written. A finding is raised only when the values really conflict (e.g. 100 against 80, or 60-80 against 100) | `test_design_speed_ranges_and_minimums`, `test_design_speed_parser_keeps_range_and_minimum`; sample re-run: finding gone, 32 findings | Fixed |
| AUD-005 | Review | Medium | A finding could be rejected or marked uncertain with no reason, although BOQ and drawing items required one. Rejections feed the accuracy figures | No check in the API or the UI | The API returns 400 without a remark; the UI asks for the remark and focuses the box. The field now reads "required for Not a problem and Uncertain" | `test_reject_and_uncertain_need_a_remark` | Fixed |
| AUD-007 | Analysis view | Medium | A link to a finding (`#/runs/…/OBS-004`) did nothing while another tab of the same analysis was open; the tabs did not change the address, so reload lost the tab | `openRun()` re-selected a tab only when one was named in the link | A finding link always opens the findings list and the finding; clicking a tab updates the address without reloading | Browser: GIS tab → OBS-004 link opened the finding; BOQ tab → address `…/boq` | Fixed |
| AUD-008 | Dashboard | Medium | Step 2 of the review route said "Every page and cell read" for a project containing a scanned PDF with no readable text | Fixed wording | The analysis records which files had no readable text. Step 2 shows "N file(s) without readable text – check them" (highlighted) or "163 pages and every Excel cell read". Older analyses say "see the Documents tab" | Browser + API | Fixed |
| AUD-010 | Dashboard | Medium | The "Critical findings 3" KPI opened a list of **4** findings | The KPI leaves out rejected findings; its link did not | New register filter "All except rejected" (`origin=open`), used by the KPI and the severity bars | `test_dashboard_kpi_matches_its_drilldown`; browser: KPI 3 → 3 rows | Fixed |
| AUD-004 | Technical validation | Low | The design-speed table showed "80 km/h" where the document says "80-100 km/h" or "at least 80 km/h" | Display used the number only | Shows the stated text; for a range it notes which stretches to check | Re-run checked | Fixed |
| AUD-006 | Drawings tab | Low | Horizontal scroll of 6 px on desktop | Grid column `1fr` grew with its content | `minmax(0,1fr)` | Sweep: no overflow at 1026 / 768 / 375 px | Fixed |
| AUD-011 | Analysis view | Low | Opening an analysis you may not see showed "Something went wrong" under running-progress steps | One generic failure state | Separate states: "You cannot open this analysis" (with the reason), "Analysis not found", "The analysis could not be completed"; the progress steps are hidden | Screenshot as reviewer | Fixed |
| AUD-014 | Analysis view | Medium | **Reported by you:** on a narrower window the **Download** menu opened to the left and its labels were hidden behind the sidebar | The menu was always anchored to the button's right edge | The menu now opens towards the side that has room, its width is capped to the window, and a long menu scrolls | Browser at 1000 px with the sidebar collapsed: the menu starts at 96 px (main area starts at 72 px), and all 11 labels are readable | Fixed |
| AUD-015 | Sidebar | Low | **Reported by you:** on a narrow screen the opened sidebar showed centred items if the sidebar had been collapsed on desktop | The desktop "collapsed" centring still applied in the mobile overlay | Left-aligned in the overlay | Browser at 800 px: items aligned at the same left edge | Fixed |
| AUD-013 | Analysis status | Low | For an instant after a failure, the status could read "No result" instead of the reason | The status was read between two updates | Falls back to the live message | Code review + rerun | Fixed |

---

## 3. What was tested, with evidence

### 3.1 Sign-in and roles (API, then UI)
These passed: setup refuses a weak password and a second setup; a wrong password and an unknown user get the same 401 message;
after 5 failures the account is locked (429); a POST without the `X-DD` header is blocked (CSRF); 19 protected GET endpoints refuse anonymous
access (401); a deactivated user's live session stops at once and they cannot sign in; engineers and reviewers are refused
on users, backups and system pages (403) and cannot create users or change roles; a reviewer cannot create or edit
projects, upload, delete or run analyses; an "outsider" engineer cannot open, edit, upload to, download from,
preview, review or report on a project they are not assigned to (each 403, IDOR included), and that project does not appear in their lists.
In the UI, a reviewer typing admin and engineer URLs by hand sees "Only administrators can manage users." and
"Your role (reviewer) cannot create or edit projects." **Session expiry:** after forcing the session's expiry in the
database, the next click returned to the sign-in screen with "Please sign in again." **Sign out** cleared the server session.
Sessions survived 4 server restarts.

### 3.2 Projects
Create (in the UI form: an empty form is blocked; a duplicate project ID shows "A project with this Project ID already exists"; a valid form
saves and opens Documents), status update, invalid status / negative length / empty code refused, search, and project isolation all passed.
The SQL-injection string `' OR 1=1 --` as a search returns no rows. A project named `<img src=x onerror=alert(1)>` is
shown as text everywhere: 0 injected elements across 29 pages, and it is escaped in the printed report.

### 3.3 Documents (real NHAI files plus damaged files)
- **Accepted:** Schedule B (61 pages, "Technical Schedule"), TCS schedule (5), TCS drawings (20, "Engineering Drawing"),
  DPR main report (77, "DPR Report"), the cost-estimate workbook (74 sheets, "Cost Estimate"), and a scanned image-only PDF (2 pages,
  flagged "⚠ Scanned – text could not be read (needs OCR)").
- **Refused with a reason:** `.exe` ("file type not accepted"), a non-PDF named `.pdf`, an empty file, PDF bytes named `.xlsx`,
  a damaged PDF and damaged workbooks (after AUD-002). A ZIP entry `../../escape.pdf` stayed inside the project folder.
  An identical second upload is reported as a duplicate.
- Download returns byte-identical content; page preview works; an out-of-range preview page returns 404.
- **Through the UI:** 5 files uploaded with the page's own file picker (5 × POST 200, "Upload finished – run the analysis…").

### 3.4 Core NHAI workflow (twice: API and UI)
Project → upload → **Run analysis** (progress "Reading …" messages) → results in **≈10–12 s for 163–184 pages**.
Run 1: 7 documents, 32 findings (2 Critical, 21 Major, 5 Minor, 4 Advisory). UI run: 5 documents, 32 findings (2 / 22 / 5 / 3).
- **Traceability:** of 54 evidence items with a page number, 48 have their quoted text found on the cited page by an automatic match.
  The other 6 were checked by hand: 2 are counted values ("92 rows" counted from the list), and 4 are
  design-speed evidence where the page says "80 kmph" / "80-100 kmph" (it led to AUD-003). The 5 findings with no page number
  are "Document not supplied" findings, which have no page by nature.
- **Review:** confirm, reject, resolve and assign through the API and the UI (PATCH 200, message "OBS-004: ✅ Confirmed").
  Decisions persisted in a new session and after restart, and are written to the activity log.
- **Reports:** the consolidated and intelligence reports, the Excel register and the letter all generate. Every finding ID appears in the report and the
  Excel register; outsiders get 403.

### 3.5 BOQ and cost audit: independent recalculation
The audit recomputed every item from the original workbook with openpyxl, reading cached values.
- **230 items:** quantity, rate and amount match the Excel cells **230 / 230**.
- **152 items checked, 134 with quantity and rate > 0:** the independent Quantity × Rate agrees with the app within Rs 1 / 0.5 % for every item
  (the app rounds to 2 decimals). There are 0 arithmetic errors, by both the app and the audit.
- **`#REF!` claims:** every claim checked (Abs-Toll rows 12, 15, 27, 29, 34, 74; Abs-SR(Wid) 6, 8, 33; ABS Light 7, 19) is
  really `#REF!` in the cell.
- **Recomputed block total:** Abs-Toll rows 6–33 = Rs 28,162,788.72. This equals the audit's own column-G sum.
- **Rejecting a BOQ finding** without a reason → "Add a short reason"; with a reason → saved, the row shows "✕ Rejected", and it persists after restart.
- **Original values are never changed:** the item table shows the original value next to the recomputed one.

### 3.6 Cross-document comparison and technical validation
- **Cross-document:** 6 sections. Structures: 35 compared, 31 match, 2 "Different", 2 "Chainage differs". Every non-match shows both
  values and both source pages, and the chainages were found on those pages. The 2 "Different" rows are real:
  skew 45° / 20° in Schedule B against "–" in the DPR table. TCS: 126 stretches, all match. Counts: 4 differ, each with all
  source pages (box culverts 92 / 94 / 95 / 92 against 36 rows counted). DPR quantities against the BOQ are not compared (this is labelled in the UI).
- **Validation:** 133 rows, all with document, page and method: 128 Pass, 1 Potential non-compliance, 4 Manual review
  (design speed below the ruling 100 km/h). Statuses offered: Pass, Potential Non-Compliance, Unable to Verify, Manual review.

### 3.7 Change impact (labelled synthetic revision)
Schedule B revision R2 was uploaded as a new version: the old file shows as "superseded", and the analysis was re-run.
The comparison found **exactly the 3 edited values**, each with old and new pages:
- the span of one VUP (Confirmed inconsistency);
- the width of the same structure (Confirmed inconsistency);
- the chainage of another VUP (Potential downstream impact: DPR, GAD and cost estimate not revised).

The values themselves come from the NHAI sample and are given only in the submission to NHAI.

The 4 unchanged documents were recognised as unchanged. Comparing analyses of two different projects is refused (400).

### 3.8 GIS (also checked against your separate GIS specification)
- **Basemap:** real OpenStreetMap tiles load (9 / 9 tiles). Satellite shows "not configured" because no imagery provider is set.
- **Map controls:** zoom (level 9 → 10), "Whole project", full screen, and the layer switches all work.
- **Search:** searching by chainage (175+000) opens the record. An unknown chainage shows "No located record", with the nearest documented record.
- **Marker click:** opens the panel with structure ID, name, type, coordinates, chainage, project, source document, page and table row,
  DPR chapter, review status, and linked Schedule B, TCS, drawing, findings, cross-document and validation records.
- **Alignment:** shows "Highway alignment unavailable … Survey points are never joined into an assumed road line."
- **Labelling:** survey stations are labelled "Survey location – survey station named in the document table (not a structure)".
- **Unlocated records:** 181 Schedule B structures are listed as unlocated, because there are no coordinates in the documents.
- **Not done by hand:** a valid GeoJSON import was not performed on the audit instance, to avoid creating an invented
  alignment. The import path is covered by the 13 automated GIS tests.

### 3.9 Accuracy and trust
Precision appears only after decisions: 2 confirmed out of 3 decided = 0.667, with 95 % interval 0.21–0.94. Recall says "No analysis is marked
'benchmark review complete' yet". Marking the benchmark complete is refused while findings are still pending. Logging a missed finding works.
No figure is shown without decisions.

### 3.10 Pages, layout and responsiveness
Every sidebar page, every project sub-page, all 13 analysis tabs, a finding detail and an unknown URL were visited (the unknown URL goes to the dashboard).
The automatic sweep checked each page for failed API calls, JavaScript errors, visible error boxes and horizontal overflow at
**1026 px, 768 px (tablet) and 375 px (mobile)**. Final result: **0 problems on 29 / 29 routes at each width**, after fixing AUD-006.
There are no placeholder `#` links, and the code contains no "coming soon", mock or lorem text.

### 3.11 Performance (audit instance, this laptop)
**Analysis:** 163–184 pages plus a 74-sheet workbook in 10–12 s.

**API medians of 3 calls:**

| Endpoint | Median |
|---|---|
| dashboard | 10 ms |
| projects | 4 ms |
| observations | 11 ms |
| run | 20 ms |
| BOQ | 19 ms |
| GIS | 101 ms |
| validation | 12 ms |
| cross-document | 14 ms |
| drawings | 13 ms |
| consolidated report | 106 ms |
| change impact | 48 ms |

**Load and memory:** 20 concurrent reads of an analysis completed in 0.3 s, all 200. The server process uses about 105 MB of memory when idle;
peak memory during an analysis was not measured.

### 3.12 Security
**Checked:** parameterised SQL (injection string harmless), output escaping (XSS test above), CSRF header, scrypt
password hashing, HttpOnly + SameSite=Strict session cookie, login throttling, per-project authorisation on every
document, run and report endpoint, upload type and content checks, ZIP path traversal and size limits, the CSP header, and no
secrets in the code. The activity log records "Password changed" without the password.

**Not run:** a dependency vulnerability scan. pip-audit is not installed, and installing it needs a download you have not approved.
Installed versions: fastapi 0.142.4, starlette 1.7.0, uvicorn 0.54.0, PyMuPDF (fitz binding 2.2), openpyxl 3.1.5, python-multipart 0.0.32.

---

## 4. Changed files

- **Backend:**
  - `engine\analyzer.py` (AUD-001, 003)
  - `engine\parsers.py`, `engine\checks.py` (AUD-003)
  - `core\storage.py` (AUD-002)
  - `core\security.py`, `routers\auth.py`, `routers\intel.py` (AUD-009)
  - `routers\runs.py` (AUD-005, 009, 013, 008)
  - `routers\projects.py` (message)
  - `routers\dashboard.py` (AUD-010)
  - `services\analysis.py` (AUD-008)
  - `services\validation.py` (AUD-004)
- **Frontend:**
  - `review.js` (AUD-001 display, 005, 007, 011, 014)
  - `pages.js` (AUD-008, 010)
  - `intel.js` (AUD-009)
  - `styles.css` (AUD-006, 014, 015)
  - `index.html` (asset version v=44)
- **Restored:** `frontend\gismap.js`, `backend\services\gis_import.py`, `tests\test_gis_v31.py` (AUD-012).
- **Tests:** new `tests\test_audit_fixes.py` (6 tests); `tests\test_workflow_sample.py` (+2).
- **Docs:** `README.md` and `_demo_env\DEMO_TESTING_GUIDE.md` (remark now required).

Demo data was not modified. Its analyses were made before these fixes, so the earlier design-speed finding
(AUD-003) still appears in them until they are re-run.

---

## 5. How to run

**This laptop, demo environment (sample data already analysed):**
```
_demo_env\START_DEMO.bat           → http://127.0.0.1:8020
```
**Clean application (empty data folder; first start asks you to create the administrator):**
```
dpr_drishti\START_DPR_DRISHTI.bat  → http://127.0.0.1:8000
```
**Tests:**
```
cd dpr_drishti
python -m pytest tests -q
```
**Another laptop (Windows):**
1. Install Python 3.10 or newer from python.org and tick "Add to PATH".
2. Copy the `dpr_drishti` folder, and the `sample_data` folder next to it if you want "Analyse NHAI sample".
3. Double-click `START_DPR_DRISHTI.bat`. On first start it installs fastapi, uvicorn, python-multipart, pymupdf and openpyxl
   (internet needed once).
4. Create the administrator account, then the engineer and reviewer accounts under **Users**.

The GIS basemap needs internet. Everything else works offline. To turn the basemap off, set `DD_MAP_TILES=off`.

**Judge / demo sign-in:** the demo accounts are in `_demo_env\DEMO_ACCESS.txt` (not repeated here).

---

## 6. Known limitations (not defects; already labelled in the app)

1. No OCR. Scanned pages are flagged and never treated as read.
2. Drawings are read from the PDF text layer only; drawn dimensions are not measured. The NHAI sample has no bridge GAD,
   so the structure-drawing comparison is proven only by an automated test on a synthetic drawing.
3. DPR quantities are not yet compared with the BOQ item by item.
4. The BOQ audit uses the values Excel last saved; it does not recalculate formulas, and it never judges rates.
5. A file larger than 1 GB was not uploaded in the audit; the limit was checked in the code.
6. Only the Chromium-based in-app browser was used; Firefox and Safari were not tested.
7. The backup is created through the Settings / admin API; a full restore was not exercised.
8. Accuracy figures on the audit instance come from 3 test decisions and only demonstrate the calculation.
9. A dependency vulnerability scan was not run (see 3.12).

## 7. Audit artefacts (scratchpad, temporary)
These are the scripts and their saved outputs. They are not part of the application.
- `audit_api.py` and `audit_out.json`
- `audit_change.py` and `change_out.json`
- `audit_final.py`
- the audit data folder `testdata\`

All are in a temporary working folder on the build PC (not published).
