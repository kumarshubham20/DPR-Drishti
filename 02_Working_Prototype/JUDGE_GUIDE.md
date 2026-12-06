# DPR Drishti – guide for evaluators (about 10 minutes)

This guide uses the fictitious package in `11_Illustrative_Demo_Data` (ILLUSTRATIVE DEMONSTRATION DATA), so anyone
can repeat it. The NHAI sample package is not published, as the hackathon terms require.

## Start it

1. Install Python 3.10 or newer (Windows: tick "Add Python to PATH").
2. Double-click `05_Source_Code/dpr_drishti/START_DPR_DRISHTI.bat`. It installs five libraries and opens http://127.0.0.1:8000.
   On Linux / macOS: `pip install -r requirements.txt`, then `cd backend && python app.py`.
3. On first start, create the administrator account with your own user name and password.
   Add an engineer and a reviewer under **Users** to try the role rules.

## Walk-through

| # | Where | What you should see |
|---|---|---|
| 1 | **Projects → New project** | Create a project, for example "NH-000X demo" |
| 2 | Project → **Documents** → upload the six files of `11_Illustrative_Demo_Data/pkg_v1` | Each file is classified (DPR main report, Schedule B, Schedule D, TCS schedule, TCS drawings, cost estimate) |
| 3 | **Run analysis** | 18 findings: 2 critical, 13 major, 1 minor, 2 advisory, all "Pending officer review" |
| 4 | Open **OBS-001** → **Open page with highlight** | The Schedule B page with the 4.5 m clearance of the VUP at 18+400 highlighted |
| 5 | **Technical validation** | 18 Pass, 2 Potential Non-Compliance, 1 Unable to Verify, each with its limit and source |
| 6 | **Cross-document comparison** | VUPs 4 vs 3 and box culverts 5 vs 4 between the DPR and Schedule B; TCS gap 27+300 to 27+400 |
| 7 | **BOQ & cost audit** | Sub-estimate 2: Rs 96,30,000 in the DPR, Rs 1,46,00,000 in the workbook (+51.61 %); Abs-Road total 1,85,40,000 vs items 1,94,40,000 |
| 8 | Decide a finding as a reviewer | "Not a problem" and "Uncertain" need a remark; every decision is logged |
| 9 | Upload `pkg_r2/Schedule B - NH-000X Demo.pdf` as a revised version, run again, open **Change impact** | 2 fixed, 16 still open, 1 new |
| 10 | **Reports** | Consolidated report, Excel observation register, letter to the consultant |

`11_Illustrative_Demo_Data/pkg_v1/PLANTED_ISSUES.md` lists what was planted. DPR Drishti found 8 of the 9 planted groups;
it did not flag the design-speed conflict (100 km/h in the DPR, 80 km/h in Schedule D).

More detail: `08_Installation_Guide/DPR_Drishti_User_Manual.pdf`.
