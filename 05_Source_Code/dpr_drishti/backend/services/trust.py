"""AI accuracy and trust: per-finding confidence breakdown and measured accuracy from reviewer decisions.

Ground truth is ONLY what authorised reviewers recorded:
  * a finding confirmed (Accepted / Modified / Resolved, or "confirmed") is a true positive;
  * a finding rejected is a false positive;
  * a problem the reviewer logged as "missed" is a false negative;
  * a drawing value confirmed is a correct extraction; corrected or rejected is an incorrect one.
Recall is reported only for analyses a reviewer marked "benchmark review complete" (every finding
reviewed and missed problems logged) – otherwise missing false negatives would inflate it.
No figure is shown when there is nothing verified to measure.
"""
from __future__ import annotations

import math
import os
from datetime import datetime

from core.config import RUNS_DIR
from core.storage import load_json

TP_STATUSES = ("Accepted", "Modified", "Resolved")
MIN_SAMPLE = 30           # below this many verified decisions a ratio is shown for information only, never as a claim
CONF_BUCKETS = ((0.0, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 1.01))
SYNTHETIC_MARKERS = ("synthetic", "fixture")


def add_trust(res: dict) -> None:
    """Separate confidence dimensions for every observation (in place)."""
    docs = {d["name"]: d for d in res.get("documents", [])}
    for o in res.get("observations", []):
        ev = o.get("evidence") or []
        names = sorted({e.get("doc") for e in ev if e.get("doc")})
        dims = []
        quality = []
        for n in names:
            d = docs.get(n, {})
            if n.lower().endswith((".xlsx", ".xlsm")):
                quality.append(("high", f"{n}: spreadsheet values (exact)"))
            elif d.get("scanned"):
                quality.append(("low", f"{n}: scanned pages – text may be missing"))
            else:
                quality.append(("high", f"{n}: machine-readable text layer"))
        lvl = "low" if any(q[0] == "low" for q in quality) else ("high" if quality else "unknown")
        dims.append({"dim": "Source document quality", "level": lvl, "basis": "; ".join(q[1] for q in quality) or "No source document cited"})
        located = [e for e in ev if e.get("page") or e.get("location")]
        dims.append({"dim": "Extraction", "level": "high" if located and all(e.get("snippet") or e.get("value") for e in located) else ("medium" if located else "low"),
                     "basis": (f"Value shown with page / cell reference in {len(located)} place(s); open the evidence to check it" if located
                               else "No page or cell reference recorded")})
        dims.append({"dim": "Document matching", "level": "medium" if len(names) >= 2 else "not applicable",
                     "basis": (f"Entities matched across {len(names)} documents by identifier and chainage (tolerance applies)" if len(names) >= 2
                               else "Single-document check – no matching between documents involved")})
        req = (o.get("requirement") or "").strip()
        dims.append({"dim": "Validation basis", "level": "medium" if req else "unknown",
                     "basis": (req[:160] + ("…" if len(req) > 160 else "")) if req else "No requirement recorded",
                     "note": "Clause-level basis (reference version and clause) is shown in Technical validation."})
        st = o.get("status") or "Pending officer review"
        dims.append({"dim": "Human verification", "level": {"Accepted": "verified", "Modified": "verified", "Resolved": "verified", "Rejected": "rejected",
                                                            "Uncertain": "uncertain"}.get(st, "not reviewed"),
                     "basis": st + (f" – assigned to {o['assigned_name']}" if o.get("assigned_name") else "")})
        if isinstance(o.get("confidence"), (int, float)):
            dims.append({"dim": "Rule-engine score", "level": "heuristic", "basis": f"{round(o['confidence'] * 100)}% – a rule weight set by the "
                         "check's author, not a measured accuracy"})
        o["trust"] = dims


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def _ratio(k, n):
    return {"value": round(k / n, 3) if n else None, "k": k, "n": n, "ci95": wilson(k, n)}


def _latest(rows):
    out = {}
    for r in rows:
        if r["action"] == "assigned":
            continue
        out[(r["run_id"], r["module"], r["item_key"])] = r
    return out


def _metrics(con, runs: list[dict]) -> dict:
    ids = [r["id"] for r in runs]
    q = ",".join("?" * len(ids)) or "NULL"
    item_rows = [dict(x) for x in con.execute(f"SELECT * FROM item_reviews WHERE run_id IN ({q}) ORDER BY id", ids).fetchall()]
    latest = _latest(item_rows)
    missed = [dict(x) for x in con.execute(f"SELECT * FROM missed_findings WHERE run_id IN ({q})", ids).fetchall()]
    completed = {k[0] for k, v in latest.items() if k[1] == "benchmark" and v["action"] == "completed"}

    per_run, totals = [], {"tp": 0, "fp": 0, "uncertain": 0, "pending": 0}
    by_module = {m: {"tp": 0, "fp": 0, "uncertain": 0} for m in ("observations", "boq", "geo")}
    extraction = {"correct": 0, "incorrect": 0, "entered": 0}
    comp = {"tp": 0, "fn": 0, "fp": 0}
    comparison = {"tp": 0, "fp": 0, "uncertain": 0}      # change-impact and DPR<->BOQ reconciliation decisions
    ocr_acc = {"correct": 0, "incorrect": 0}
    by_rule, buckets = {}, [{"range": f"{lo:.2f}–{min(hi, 1):.2f}", "lo": lo, "hi": hi, "findings": 0, "tp": 0, "fp": 0} for lo, hi in CONF_BUCKETS]
    decisions_at = {}
    for r in runs:
        res = load_json(os.path.join(RUNS_DIR, r["id"], "result.json"), {}) or {}
        rv = load_json(os.path.join(RUNS_DIR, r["id"], "reviews.json"), {}) or {}
        tp = fp = un = pend = 0
        for o in res.get("observations", []):
            st = (rv.get(o["id"]) or {}).get("status") or "Pending officer review"
            for h in (rv.get(o["id"]) or {}).get("history", []):
                decisions_at.setdefault(r["id"], []).append(h["at"])
            rule = by_rule.setdefault(o.get("check") or "?", {"tp": 0, "fp": 0, "findings": 0, "title": o.get("title", "")[:80]})
            rule["findings"] += 1
            c = o.get("confidence")
            b = next((b for b in buckets if isinstance(c, (int, float)) and b["lo"] <= c < b["hi"]), None)
            if b:
                b["findings"] += 1
            if st in TP_STATUSES:
                tp += 1
                rule["tp"] += 1
                if b:
                    b["tp"] += 1
            elif st == "Rejected":
                fp += 1
                rule["fp"] += 1
                if b:
                    b["fp"] += 1
            elif st == "Uncertain":
                un += 1
            else:
                pend += 1
        by_module["observations"]["tp"] += tp
        by_module["observations"]["fp"] += fp
        by_module["observations"]["uncertain"] += un
        rtp, rfp = tp, fp
        for (rid, mod, _k), v in latest.items():
            if rid != r["id"]:
                continue
            decisions_at.setdefault(rid, []).append(v["at"])
            if mod in ("boq", "geo"):
                if v["action"] == "confirmed":
                    by_module[mod]["tp"] += 1
                    rtp += 1
                elif v["action"] == "rejected":
                    by_module[mod]["fp"] += 1
                    rfp += 1
                elif v["action"] == "uncertain":
                    by_module[mod]["uncertain"] += 1
            elif mod in ("change", "recon"):
                if v["action"] in ("confirmed", "inconsistency"):
                    comparison["tp"] += 1
                elif v["action"] in ("rejected", "expected"):
                    comparison["fp"] += 1
                elif v["action"] == "uncertain":
                    comparison["uncertain"] += 1
            elif mod == "ocr":
                if v["action"] == "confirmed":
                    ocr_acc["correct"] += 1
                elif v["action"] == "rejected":
                    ocr_acc["incorrect"] += 1
            elif mod == "drawing":
                if v["action"] == "confirmed":
                    extraction["correct"] += 1
                elif v["action"] in ("corrected", "rejected"):
                    extraction["incorrect"] += 1
                elif v["action"] == "entered":
                    extraction["entered"] += 1
        fn = sum(1 for m in missed if m["run_id"] == r["id"])
        if r["id"] in completed:
            comp["tp"] += rtp
            comp["fn"] += fn
            comp["fp"] += rfp
        totals["tp"] += rtp
        totals["fp"] += rfp
        totals["uncertain"] += un
        totals["pending"] += pend
        secs = None
        if r.get("finished_at") and r.get("created_at"):
            try:
                secs = (datetime.fromisoformat(r["finished_at"]) - datetime.fromisoformat(r["created_at"])).total_seconds()
            except ValueError:
                secs = None
        ts = sorted(decisions_at.get(r["id"], []))
        span = None
        if len(ts) >= 2:
            try:
                span = (datetime.fromisoformat(ts[-1]) - datetime.fromisoformat(ts[0])).total_seconds()
            except ValueError:
                span = None
        per_run.append({"id": r["id"], "project": r.get("project_code"), "created_at": r["created_at"], "processing_seconds": secs,
                        "findings": len(res.get("observations", [])), "tp": rtp, "fp": rfp, "fn": fn, "uncertain": un, "pending": pend,
                        "decisions": len(ts), "review_span_seconds": span, "benchmark_complete": r["id"] in completed})
    verified = totals["tp"] + totals["fp"] + extraction["correct"] + extraction["incorrect"] + comparison["tp"] + comparison["fp"] + ocr_acc["correct"] + ocr_acc["incorrect"]
    proc = [p["processing_seconds"] for p in per_run if p["processing_seconds"] is not None]
    return {
        "evaluated_at": datetime.now().isoformat(timespec="seconds"),
        "dataset": {"analyses": len(runs), "analyses_with_decisions": sum(1 for p in per_run if p["decisions"]),
                    "benchmark_complete_analyses": len(completed), "verified_examples": verified,
                    "missed_findings_logged": len(missed)},
        "metrics": {
            "precision": _ratio(totals["tp"], totals["tp"] + totals["fp"]),
            "precision_by_module": {m: _ratio(v["tp"], v["tp"] + v["fp"]) for m, v in by_module.items()},
            "recall": _ratio(comp["tp"], comp["tp"] + comp["fn"]) if completed else {"value": None, "k": 0, "n": 0, "ci95": None,
                                                                                    "reason": "No analysis is marked 'benchmark review complete' yet."},
            "extraction_accuracy": _ratio(extraction["correct"], extraction["correct"] + extraction["incorrect"]),
            "false_positives": totals["fp"], "false_negatives": len(missed), "uncertain": totals["uncertain"], "not_reviewed": totals["pending"],
            "manual_entries": extraction["entered"],
            "f1": _f1(comp) if completed else {"value": None, "reason": "Needs recall, so at least one analysis marked 'benchmark review complete'."},
            "confusion": {"tp": totals["tp"], "fp": totals["fp"], "fn": len(missed), "tn": None,
                          "tn_reason": "Not measurable: a true negative is a problem-free item the tool correctly left alone, and DPR Drishti "
                                       "does not keep a labelled list of all problem-free items. Accuracy and specificity are therefore not reported."},
            "comparison_accuracy": _ratio(comparison["tp"], comparison["tp"] + comparison["fp"]),
            "ocr_accuracy": _ratio(ocr_acc["correct"], ocr_acc["correct"] + ocr_acc["incorrect"]),
            "rule_accuracy": sorted(({"check": k, "title": v["title"], "findings": v["findings"], **_ratio(v["tp"], v["tp"] + v["fp"])}
                                     for k, v in by_rule.items()), key=lambda x: (-x["n"], x["check"])),
            "confidence_distribution": [{"range": b["range"], "findings": b["findings"], "confirmed": b["tp"], "rejected": b["fp"],
                                         "observed_precision": _ratio(b["tp"], b["tp"] + b["fp"])} for b in buckets],
            "processing_seconds_median": sorted(proc)[len(proc) // 2] if proc else None,
            "decisions": sum(p["decisions"] for p in per_run),
        },
        "runs": per_run,
        "definitions": {
            "Precision": "Confirmed findings ÷ (confirmed + rejected findings). Pending and uncertain findings are excluded.",
            "Recall": "Confirmed findings ÷ (confirmed + missed problems logged by reviewers), only for analyses marked benchmark review complete.",
            "Extraction accuracy": "Drawing values confirmed ÷ (confirmed + corrected + rejected) by reviewers.",
            "False positive": "A finding a reviewer rejected.", "False negative": "A problem a reviewer logged as missed by the tool.",
            "Processing time": "From the start to the end of the analysis run, as recorded by the server.",
            "Manual review effort": "Number of reviewer decisions, and the elapsed time between the first and last decision on an analysis "
                                    "(elapsed time, not active working time).",
            "95% interval": "Wilson score interval for a proportion – wide when few examples are verified.",
            "F1": "Harmonic mean of precision and recall, computed only over analyses marked benchmark review complete.",
            "True negative": "Not measured – see the confusion matrix note.",
            "Comparison accuracy": "Change-impact and DPR↔BOQ reconciliation results confirmed ÷ (confirmed + rejected / expected).",
            "Confidence distribution": "Findings grouped by the rule-engine score, with how many reviewers confirmed or rejected in each group. "
                                       "The score is a rule weight, not a probability; this table shows whether it tracks reviewer decisions.",
        },
        "method": ["Ground truth is the decision of an authorised reviewer recorded in DPR Drishti (who and when is in the audit log).",
                   "Each finding counts once, using its latest decision.",
                   "Recall needs a complete review: a reviewer marks the analysis 'benchmark review complete' after reviewing every finding "
                   "and logging any problems the tool missed."],
        "limitations": ["Results describe only the documents reviewed so far; they do not predict accuracy on other DPRs.",
                        "Reviewer decisions can themselves be wrong; disagreements are not adjudicated.",
                        "With few verified examples the intervals are wide – read the interval, not just the value.",
                        "Rule changes are never made automatically from this feedback; they go through the reference library review."],
    }


def _f1(comp: dict) -> dict:
    tp, fp, fn = comp["tp"], comp["fp"], comp["fn"]
    if tp == 0 or (tp + fp) == 0 or (tp + fn) == 0:
        return {"value": None, "tp": tp, "fp": fp, "fn": fn, "reason": "No confirmed finding in the benchmark analyses."}
    p, r = tp / (tp + fp), tp / (tp + fn)
    return {"value": round(2 * p * r / (p + r), 3), "precision": round(p, 3), "recall": round(r, 3), "tp": tp, "fp": fp, "fn": fn}


def _sample_flags(m: dict) -> dict:
    """Mark every ratio with whether it rests on enough verified decisions to be stated as a measured figure."""
    def flag(x):
        if isinstance(x, dict) and "n" in x and "value" in x:
            x["sufficient_sample"] = x["n"] >= MIN_SAMPLE
            if x["n"] and x["n"] < MIN_SAMPLE:
                x["warning"] = f"Only {x['n']} verified decision(s) – fewer than {MIN_SAMPLE}. Shown for information; not an accuracy claim."
    for k in ("precision", "recall", "extraction_accuracy", "comparison_accuracy", "ocr_accuracy"):
        flag(m.get(k))
    for x in m.get("precision_by_module", {}).values():
        flag(x)
    for x in m.get("rule_accuracy", []):
        flag(x)
    for b in m.get("confidence_distribution", []):
        flag(b["observed_precision"])
    return m


def is_synthetic(run: dict, res: dict | None = None, label: str | None = None) -> bool:
    """A run counts as synthetic when a reviewer labelled it so, or (unlabelled) when its project or a document is named as a fixture."""
    if label in ("real", "synthetic"):
        return label == "synthetic"
    hay = " ".join([str(run.get("project_code") or ""), str(run.get("project_name") or "")] +
                   [d.get("name", "") for d in (res or {}).get("documents", [])]).lower()
    return any(m in hay for m in SYNTHETIC_MARKERS)


def metrics(con, runs: list[dict]) -> dict:
    """Headline metrics use real documents only; synthetic / fixture analyses are reported separately."""
    labels = {}
    if runs:
        q = ",".join("?" * len(runs))
        for r in con.execute(f"SELECT run_id, action FROM item_reviews WHERE module = 'dataset' AND run_id IN ({q}) ORDER BY id",
                             [r["id"] for r in runs]).fetchall():
            labels[r[0]] = r[1]
    syn, real = [], []
    for r in runs:
        res = load_json(os.path.join(RUNS_DIR, r["id"], "result.json"), {}) or {}
        (syn if is_synthetic(r, res, labels.get(r["id"])) else real).append(r)
    out = _metrics(con, real)
    _sample_flags(out["metrics"])
    out["dataset"]["synthetic_analyses_excluded"] = len(syn)
    out["dataset"]["kind"] = "real documents only (synthetic / fixture analyses are listed separately)"
    out["minimum_sample"] = MIN_SAMPLE
    if syn:
        s = _metrics(con, syn)
        _sample_flags(s["metrics"])
        out["synthetic"] = {"dataset": s["dataset"], "metrics": s["metrics"], "runs": s["runs"],
                            "note": "Synthetic fixtures test that the method works. They are not evidence of accuracy on real DPRs."}
    for r in out["runs"]:
        r["dataset"] = labels.get(r["id"]) or "real (unlabelled)"
    claimable = [k for k in ("precision", "recall", "extraction_accuracy", "comparison_accuracy")
                 if out["metrics"].get(k, {}).get("sufficient_sample")]
    out["claim_status"] = ("Measured on enough verified decisions: " + ", ".join(claimable)) if claimable else \
        (f"No accuracy claim can be made yet: no metric has {MIN_SAMPLE} or more verified decisions on real documents.")
    out["method"].append(f"A ratio is presented as a measured figure only with at least {MIN_SAMPLE} verified decisions; below that it is labelled "
                         "'information only'.")
    out["method"].append("Analyses whose project or documents are named as synthetic fixtures, or that a reviewer labelled synthetic, are "
                         "excluded from the headline figures and shown separately.")
    return out
