# DPR Drishti – AI-assisted DPR Review (NHAI Hackathon 8.0)

DPR Drishti reads a complete Detailed Project Report package (main report, technical schedules A–D, TCS schedule, TCS drawings, cost-estimate workbook), rebuilds the tables inside the PDFs, cross-checks the schedules, structures, quantities and costs, checks key parameters against IRC / MoRTH requirements, and produces **evidence-linked observations** that the reviewing officer accepts, modifies or rejects.

Every observation carries:
- the **document, page / sheet-cell, extracted value and verbatim source text**, with one click to view the page with the value highlighted
- the **requirement relied upon** (IRC clause or governing schedule clause)
- a **severity**: Critical / Major / Minor / Advisory
- a **suggested compliance action** and a **machine-confidence** score
- the status **"Pending officer review"** plus an audit trail of the officer's decisions

## Run it (Windows)

1. Install Python 3.10 or newer (tick "Add Python to PATH").
2. Double-click `START_DPR_DRISHTI.bat`. It installs the 5 libraries and opens http://127.0.0.1:8000.
3. Either check your own documents (below), or click **"See it work on the NHAI sample"**.
   The sample button needs the hackathon sample data (the 4 zips as downloaded, or unzipped) in a folder named `sample_data` placed next to the `dpr_drishti` folder:
   ```
   <any folder>\dpr_drishti\...
   <any folder>\sample_data\TechSchedules.zip, Reports.zip, TCS.zip, PATSC.zip   (or the unzipped folders)
   ```

### Check your own DPR

On the home page card **"Check your own DPR"**:

1. **Drop** files, a whole folder, or `.zip` packages, or use **Choose files or .zip** / **Choose a whole folder**.
   PDF, `.xlsx` and `.xlsm` are read. ZIPs (also nested ones) are unpacked safely on the server; anything else (Word, PowerPoint, RAR, images) is listed as *not checked*.
2. **See what was recognised**: each file (and each file inside a zip) gets a label such as *Schedule B* or *TCS drawings*, and the card shows **"Key documents found: n of 5"**. A missing document only skips its own checks.
3. Click **Start checking**. A progress bar shows the upload; the results open when the check finishes.

### Compare two versions (resubmitted DPR)

Home page card **"Compare two versions of a DPR"**: box **A** = earlier version, box **B** = revised version. Each box takes an earlier check from the list, or new files / a folder / zips. **Compare versions** checks both (if needed) and opens the revision check:

- **Fixed** (in A, no longer found in B), **Still open** (in both; flagged when the values changed), **New** (only in B), and **Not re-checked** (the document was missing from B, so it is not counted as fixed).
- Findings are matched by rule and location (chainage, TCS id, item), not by observation number. The officer's decision in A is shown next to each finding.
- **Numbers that changed** (structure counts, TCS stretches, project limits, Excel error cells) and **Documents** (changed / renamed / missing, by SHA-1 content fingerprint).
- **Excel – revision register** with Fixed / Still open / New / Values changed sheets.

API: `GET /api/compare?a=<run>&b=<run>` and `GET /api/compare.xlsx?a=<run>&b=<run>`.

Limits: 500 files per zip, 4 GB unpacked. Password-protected zip entries and macOS `__MACOSX` files are skipped and reported.

Manual start: `pip install -r requirements.txt` and then `python backend/app.py`. The server listens only on 127.0.0.1, so documents never leave the machine.
For a reproducible install use `requirements-lock.txt` (exact versions verified with the test suite and pip-audit), preferably in a virtual environment. `requirements-ocr.txt` adds the optional OCR engine.

## Folder layout

```
backend/
  app.py                 FastAPI server: upload, background run, review API, page viewer, exports
  report.py              Excel observation register + printable HTML report
  compare.py             Revision check: earlier vs revised DPR (fixed / still open / new), Excel revision register
  engine/
    pdf_extract.py       Layout-aware text extraction: words → visual table rows (PyMuPDF)
    parsers.py           Document classification; parsers for TCS rows, structures, service/slip roads,
                         summary counts, key parameters, project limits
    excel_audit.py       Workbook audit: formula errors, recap, Qty×Rate=Amount, totals, untotalled blocks, TCS sheet
    checks.py            Validation checks C01–C11 → Observation objects
    rulebook.json        Editable rule library (IRC/MoRTH clauses, limits, required documents, DPR chapters)
    analyzer.py          Runs one review end to end
frontend/                index.html, styles.css, app.js (vanilla JS, no build step)
data/runs/<id>/          result.json, reviews.json (officer decisions and audit trail), uploaded files
```

## Checks implemented

| ID | Check | Area |
|---|---|---|
| C01 | TCS schedule integrity: Length = To − From, gaps, overlaps, coverage of project limits | iii |
| C02 | TCS schedule vs Schedule B Cl. 2.10, row by row; cost-estimate TCS sheet vs project (wrong-project detection) | iii, iv |
| C03 | Service/slip/connecting roads: length arithmetic, LHS+RHS total, width plausibility, limits vs TCS schedule | iii |
| C04 | Structures, Schedule B vs DPR report: missing/extra, chainage, span arrangement, skew | iv |
| C05 | Grade-separated structures located inside an approach TCS | iii |
| C06 | VUP/LVUP/SVUP/PUP vertical and horizontal clearance vs IRC:SP:84; flyover spans vs length; outliers | ii |
| C07 | Structure counts across every summary table and the detailed lists | iv |
| C08 | Design length vs chainages; MSA, design speed and existing length across volumes; civil cost in report vs workbook | iv |
| C09 | Workbook: formula errors, recap sequence and sum, HAM vs EPC, Qty×Rate, abstract totals, untotalled blocks, duplicates | iv |
| C10 | Completeness: required documents, DPR chapters, TCS types without drawings | iv |
| C11 | TCS drawings vs TCS schedule (each sub-type must have a matching drawing; wrong title blocks); 7.0 m carriageway and camber on drawings | ii, iii |

To add or change a rule (for example a new MoRTH circular), edit `engine/rulebook.json`. No code change is needed for the values.

## Engineering intelligence (v3.0)

Five views under **Engineering intelligence** in the sidebar, also available as tabs on every analysis. They are computed on demand from the analysis's own source files and cached per analysis, so existing analyses gain them without being re-run. Every value shows its source, and every machine result can be confirmed, rejected, marked uncertain or assigned. Decisions are stored next to the machine result (never overwriting it) and written to the activity log.

| View | What it does | What it does not do |
|---|---|---|
| Drawing intelligence | Reads title-block fields and labelled annotations (drawing no., title, scale, revision, structure, chainage, span arrangement, length, width, TCS code) from each sheet's text layer; compares them with Schedule B and the TCS schedule; flags sheets without a text layer for manual entry (or OCR, if installed, for checking only); confirm / correct / reject / enter values | OCR text is never used for comparisons; drawn geometry is not measured |
| BOQ & cost audit | Recomputes Qty × Rate, block totals, recap totals, percentage and sum lines, recap ↔ abstract links; flags missing rates / quantities / units, unit mismatches, repeated item numbers, Excel error cells | Uses Excel's saved values; never judges rates against market prices |
| Change impact analysis | Compares two analyses of the same project: document versions, structures, TCS segments, parameters, BOQ; lists affected documents and what to re-validate; classifies each change | Does not decide whether a change is intended – the reviewer does |
| GIS highway intelligence | Geographic map (OpenStreetMap basemap; satellite when configured) of coordinates written in the documents and of verified GIS data imported as GeoJSON (alignment, structures, km posts); marker types and legend; search by chainage or structure ID; filters, layer toggles, full screen; coordinate status (extracted / imported / engineer-verified / requires verification); checks for invalid, repeated and missing coordinates, chainage limits, distance from the alignment, chainage order, possible duplicates, imported structures vs Schedule B; each location links to its source page and DPR chapter, Schedule B, TCS, drawings, findings, comparison, validation, BOQ items and changes | The alignment appears only from an imported, verified file – survey points are never joined into a road; never derives coordinates from chainage; basemap needs internet (falls back to a plain grid) |
| AI accuracy & trust | Per-finding trust breakdown; precision, recall and extraction accuracy with 95 % intervals computed only from reviewer decisions; missed-problem log; benchmark-complete flag | Shows no figure until reviewers have decided |

API: `GET /api/runs/{id}/drawings`, `POST /api/runs/{id}/drawings/review`, `GET /api/runs/{id}/boq`, `GET /api/runs/{id}/gis`, `POST /api/runs/{id}/items/review`, `GET /api/changes?a=&b=`, `GET /api/trust?project_id=`, `GET|POST /api/runs/{id}/missed`, `POST /api/runs/{id}/benchmark`, report `GET /api/runs/{id}/report.html?kind=intelligence`.

## Using the results screen
- **Readiness score and "In simple words" summary** – how much work the DPR needs, in one sentence.
- **Colour cards** – Must fix (red), Should fix (orange), Check (yellow), For info (blue). Click one to filter.
- **Topic cards** – Cost & quantities, Schedules & cross-sections, Structures, IRC rules, Numbers that don't match, Missing items.
- **Each finding** – what is wrong, why it matters, where to see it (page opens with the value highlighted), the rule, and what to do.
- **Compare side by side** – opens the two conflicting pages next to each other, with zoom.
- **Guided review** – one finding at a time; keys A (accept), M (accept with edit), R (reject – needs a remark), ←/→ (move).
- **Search and group** – search by chainage (e.g. 136+310) or word; group by importance, topic, document or chainage.
- **Road map, Documents, Extracted data, Help & terms** – visual chainage map, per-file finding counts, raw tables, and a glossary (TCS, VUP, MSA…).
- **Search the DPR** – any word or chainage across every page of every PDF, with chapter; click to open the page, ← / → to turn pages.
- **Rule library** – every rule and IRC clause used, and how many findings each one produced in this DPR.
- **Officer name** (top right) – saved with every decision and printed on the letter.
- **Help & NHAI checklist** – where each point of NHAI's problem statement is covered.
- **Download** – Excel with all findings, Excel with only accepted findings, the printable report, or a draft letter to the consultant.


## GIS map and verified GIS data (v3.1)

* **Basemap.** The GIS tab draws OpenStreetMap's standard tiles (© OpenStreetMap contributors; light use under the
  [tile usage policy](https://operations.osmfoundation.org/policies/tiles/)). Only the map area being viewed is
  requested – documents and coordinates are never sent. Without internet the map falls back to a plain grid and says so;
  every location stays in the records table.
  * `DD_MAP_TILES=off` – no basemap at all (fully offline).
  * `DD_MAP_TILES=https://…/{z}/{x}/{y}.png` and `DD_MAP_ATTRIBUTION=…` – another tile service you are licensed to use.
  * `DD_SATELLITE_TILES=https://…/{z}/{y}/{x}.jpg` and `DD_SATELLITE_ATTRIBUTION=…` – enables the Satellite button.
    No imagery provider is assumed.
* **Importing verified GIS data** (engineer or administrator, GIS tab → "Verified GIS data"): a GeoJSON file in WGS84
  longitude/latitude, a note on where it comes from, and a declaration that the coordinates are verified.
  LineString = alignment (`name`, `chainage_from`, `chainage_to`); Point = structure / survey / km post / project start–end
  (`type`, `structure_id`, `name`, `chainage`). Files in another projection are refused; a feature with any invalid
  position is refused and listed; nothing is repaired, snapped or re-projected. The file is stored unchanged and can be
  downloaded again. A newer alignment marks the older one "replaced"; a layer can be withdrawn with a reason; nothing is deleted.
* **Verification.** A reviewer can confirm, reject or mark uncertain each location and each imported alignment. Imported
  structure types stay "as stated in the file" until confirmed. Decisions on imported data hold for the whole project.

## Final-round additions (v3.2)

* **DPR ↔ BOQ reconciliation** (BOQ audit tab, reports): sub-estimate amounts from the report's cost-summary table against the
  workbook recap, and item quantities from report quantity tables against BOQ items (same unit required; reference code or
  description overlap; ties, low scores and unit conflicts go to an officer). Fields: item, description, unit, DPR, BOQ,
  difference, %, sources, match confidence, result, review. `GET /api/runs/{id}/reconciliation`; review with
  `POST /api/runs/{id}/items/review` (`module: "recon"`).
* **Scanned pages / OCR** (optional): pages without a text layer are listed per document. With an OCR engine installed
  (`pip install -r requirements-ocr.txt` installs RapidOCR, about 100 MB; Tesseract via pytesseract also works), those pages are
  read at their original page numbers.
  - OCR text, per-line confidence and a readability verdict are stored apart from the text layer and never used by the checks.
  - The readability verdict is one of: readable – verify before use / low confidence – check every value / not readable.
  - Lines below 80 % confidence, or containing characters that do not belong in an English document, are flagged.
  - Every page needs officer verification (`GET /api/runs/{id}/ocr`, review `module: "ocr"`; reject or uncertain need a reason).
  - Without an engine, the pages are listed for manual entry.
  - Tested on the six image-only pages of the NHAI sample with RapidOCR 1.4.4: all six were read. The one drawing sheet was
    correctly flagged "low confidence" (Ø read as 0, one misread symbol, garbled small text).
* **Rule catalogue** (Rule library tab, `GET /api/rules/catalogue`): every check with inputs, method, condition, result,
  evidence, action and a computed verification status (Verified clause / Cited, not verified / No external standard).
* **Trust engine**: F1, confusion matrix (true negatives shown as not measured), confidence distribution, per-rule and
  comparison / OCR accuracy, a 30-decision minimum before a figure is presented as measured, and synthetic analyses kept
  out of the headline figures (`POST /api/runs/{id}/dataset` to label an analysis real or synthetic).
* Validation converts millimetre widths ("5500 mm" = 5.5 m).

## Backup and restore

* **Backup**: Settings → Database backups, administrators only (or `POST /api/admin/backups`) writes a consistent copy of the database to
  `data/backups/drishti-YYYYMMDD-HHMMSS.db`. Copy `data/projects`, `data/runs` and `data/references` together with it.
* **Restore**: stop the server; in an empty data folder put the backup as `drishti.db` and the three folders next to it; start
  the server with `DD_DATA_DIR` pointing at that folder. Test a restore in a separate folder first – never over live data.

## Install in a virtual environment (reproducible)

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-lock.txt
.venv\Scripts\python backend\app.py            # add --no-browser to skip opening the browser
.venv\Scripts\python -m pip install -r requirements-ocr.txt   # optional OCR, about 100 MB
```

Configuration is through environment variables only; see `config.example.env` (`PORT`, `DD_DATA_DIR`, `DD_SAMPLE_DIR`, map
tile settings). No API keys or passwords are needed. The server listens on 127.0.0.1 only.

## Tests

```
.venv\Scripts\python -m pip install pytest httpx
.venv\Scripts\python -m pytest -q
```

125 tests. Without the NHAI sample package and the optional OCR engine: 110 pass and 15 skip (tested 6 December 2026,
Windows 11, Python 3.11.9, in a new virtual environment).

## Data, security and privacy

* Documents, the database and analysis results stay in `data/` (or `DD_DATA_DIR`) and are excluded from version control by
  `.gitignore`. Never commit `data/`, a `.env` file or the NHAI sample documents.
* Passwords are stored as scrypt hashes with a random salt; sessions use HttpOnly, SameSite=Strict cookies; state-changing requests need the `X-DD` header.
* Pinned dependencies (`requirements-lock.txt`) were audited with `pip-audit` on 6 December 2026: no known vulnerabilities.
  To repeat the audit: `pip install pip-audit` and then `pip-audit -r requirements-lock.txt`.

## Known limitations

* 9 checks cite an IRC / MoRTH clause; none has been confirmed by a highway engineer yet (status "Cited, not verified").
* Saved Excel values are recomputed; formulas are not re-evaluated.
* No accuracy figure is claimed until at least 30 real officer decisions exist.
* Tested on one real DPR package (NH-753B) and in Chromium-based browsers only.

## Licence

No open-source licence has been chosen yet. Until the author adds a `LICENSE` file, all rights are reserved, and the code is
shared only for evaluation in NHAI Innovation Hackathon 8.0.

## Repository status

Not yet published. This folder is prepared for a Git repository (`.gitignore`, no data or secrets), but no repository has
been created or pushed, and there is no public URL.
