# Illustrative demonstration data (NH-000X)

Everything here is invented: the highway "NH-000X", places, chainages, structures, quantities and costs.
It contains no NHAI sample content. Every page and sheet is stamped ILLUSTRATIVE DEMONSTRATION DATA.

| Item | Content |
|---|---|
| `make_synthetic_package.py` | Generator. `python make_synthetic_package.py pkg_v1` and `python make_synthetic_package.py pkg_r2 --r2` (needs `pymupdf` and `openpyxl`) |
| `pkg_v1/` | The package: DPR main report, Schedule B, Schedule D, TCS schedule, TCS drawings, cost-estimate workbook |
| `pkg_r2/` | The revised package: three planted changes in Schedule B |
| `PLANTED_ISSUES.md` (in each package) | The inconsistencies planted on purpose |

Result of DPR Drishti 3.2 on `pkg_v1`: 18 findings; 8 of the 9 planted groups found. The design-speed conflict
was not flagged. See `02_Working_Prototype/JUDGE_GUIDE.md` to repeat the run.
