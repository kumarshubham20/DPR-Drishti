"""Validation checks. Each check returns Observation objects linked to evidence.

Design rules for every observation:
  * cite the document, page / sheet-cell and the verbatim value extracted
  * cite the requirement relied upon (code clause or the governing document)
  * never assert anything that is not supported by the extracted evidence
  * carry a suggested compliance action and a machine confidence
  * start in status "Pending officer review" – the officer decides
"""
from __future__ import annotations

import contextvars
import json
import os
import re
from collections import defaultdict

from .excel_audit import WorkbookAudit
from .models import CountStatement, Evidence, Observation, Parameter, Stretch, Structure, TcsSegment
from .parsers import ITEM_LABEL, fmt_ch, road_features

RULES = json.load(open(os.path.join(os.path.dirname(__file__), "rulebook.json"), encoding="utf-8"))
# Rules in force for the analysis running in this thread: rulebook.json with the limits of verified reference
# clauses applied (set by analyzer.analyze). Defaults to the built-in rule book.
ACTIVE_RULES: contextvars.ContextVar[dict] = contextvars.ContextVar("active_rules", default=RULES)


def R() -> dict:
    return ACTIVE_RULES.get()

AREA_EXTRACT = "i. Information extraction"
AREA_TECH = "ii. Technical validation (IRC / MoRTH)"
AREA_SCHED = "iii. Technical schedule validation"
AREA_CONSIST = "iv. Completeness & consistency"
AREA_COST = "iv. Quantities & cost estimate"

SEV_ORDER = {"Critical": 0, "Major": 1, "Minor": 2, "Advisory": 3}


class ObsBuilder:
    def __init__(self):
        self.items: list[Observation] = []

    def add(self, **kw) -> None:
        kw.setdefault("confidence", 0.9)
        self.items.append(Observation(id="", **kw))

    def finalise(self) -> list[Observation]:
        self.items.sort(key=lambda o: (SEV_ORDER.get(o.severity, 9), o.area, o.check))
        for i, o in enumerate(self.items, start=1):
            o.id = f"OBS-{i:03d}"
        return self.items


def _speeds_compatible(ps) -> bool:
    """Design speeds agree when one stated range covers every single value and minimum ("80-100", "100", "at least 80"),
    or, without a range, when there is one single value and every minimum is not above it."""
    rng, pts, mins = [], set(), set()
    for p in ps:
        t = p.ev.value.replace(" km/h", "")
        mm = re.match(r"^(\d+)-(\d+)$", t)
        if mm:
            rng.append((float(mm.group(1)), float(mm.group(2))))
        elif t.startswith("at least "):
            mins.add(float(t[9:]))
        else:
            pts.add(float(t))
    others = pts | mins
    if rng:
        return any(all(lo <= v <= hi for v in others) and all(lo2 >= lo and hi2 <= hi or (lo2 <= hi and hi2 >= lo) for lo2, hi2 in rng)
                   for lo, hi in rng)
    return len(pts) <= 1 and all(v <= min(pts or {v}) for v in mins)


def m(v_km: float) -> int:
    return int(round(v_km * 1000))


# ---------------------------------------------------------------------------
# C01 – TCS schedule internal integrity
# ---------------------------------------------------------------------------
def check_tcs_internal(ob: ObsBuilder, segs: list[TcsSegment], label: str, limits):
    if not segs:
        return
    ref = R()["tcs_continuity"]["ref"]
    for s in segs:
        calc = m(s.end) - m(s.start)
        if s.length is not None and abs(calc - s.length) > R()["tcs_continuity"]["tolerance_m"]:
            ob.add(title=f"TCS length does not match chainages at {fmt_ch(s.start)}–{fmt_ch(s.end)}",
                   severity="Major", area=AREA_SCHED, check="C01-TCS-LENGTH",
                   description=f"{label}: stated length {s.length:.0f} m, but {fmt_ch(s.end)} − {fmt_ch(s.start)} = {calc} m.",
                   evidence=[s.ev], requirement=ref,
                   action="Correct the stated length or the chainage limits so that Length = To − From.", confidence=0.97)
    ordered = sorted(segs, key=lambda s: s.start)
    for a, b in zip(ordered, ordered[1:]):
        gap = m(b.start) - m(a.end)
        if gap > 0:
            ob.add(title=f"Gap in TCS coverage between {fmt_ch(a.end)} and {fmt_ch(b.start)}",
                   severity="Critical", area=AREA_SCHED, check="C01-TCS-GAP",
                   description=f"{label}: no typical cross-section is specified for {gap} m between {fmt_ch(a.end)} and {fmt_ch(b.start)}.",
                   evidence=[a.ev, b.ev], requirement=ref,
                   action="Specify the TCS applicable to the uncovered stretch.", confidence=0.95)
        elif gap < 0:
            ob.add(title=f"Overlapping TCS stretches at {fmt_ch(b.start)}–{fmt_ch(a.end)}",
                   severity="Major", area=AREA_SCHED, check="C01-TCS-OVERLAP",
                   description=f"{label}: {a.tcs} ends at {fmt_ch(a.end)} but {b.tcs} starts at {fmt_ch(b.start)} – {abs(gap)} m is covered twice.",
                   evidence=[a.ev, b.ev], requirement=ref,
                   action="Resolve which cross-section governs the overlapping length.", confidence=0.95)
    if limits:
        lo, hi, lev = limits
        if abs(m(ordered[0].start) - m(lo)) > 1 or abs(m(ordered[-1].end) - m(hi)) > 1:
            ob.add(title="TCS schedule does not span the full project length",
                   severity="Major", area=AREA_SCHED, check="C01-TCS-LIMITS",
                   description=f"{label} covers {fmt_ch(ordered[0].start)}–{fmt_ch(ordered[-1].end)}; project limits are {fmt_ch(lo)}–{fmt_ch(hi)}.",
                   evidence=[ordered[0].ev, ordered[-1].ev, lev], requirement=ref,
                   action="Extend/trim the TCS schedule to the design chainage limits of the project.", confidence=0.9)


# ---------------------------------------------------------------------------
# C02 – TCS schedule vs TCS table in Schedule B (and vs workbook)
# ---------------------------------------------------------------------------
def check_tcs_cross(ob: ObsBuilder, a: list[TcsSegment], a_label: str, b: list[TcsSegment], b_label: str):
    if not a or not b:
        return
    bmap = {m(s.start): s for s in b}
    amap = {m(s.start): s for s in a}
    for k, s in amap.items():
        t = bmap.get(k)
        if t is None:
            ob.add(title=f"TCS stretch starting {fmt_ch(s.start)} not found in {b_label}",
                   severity="Major", area=AREA_SCHED, check="C02-TCS-XDOC",
                   description=f"{a_label} has {s.tcs} from {fmt_ch(s.start)} to {fmt_ch(s.end)}; {b_label} has no stretch starting at this chainage.",
                   evidence=[s.ev], requirement="Technical schedules shall be mutually consistent (Schedule B Cl. 2.10 governs TCS).",
                   action=f"Reconcile the TCS break-points between {a_label} and {b_label}.", confidence=0.85)
            continue
        diffs = []
        if m(t.end) != m(s.end):
            diffs.append(f"end chainage {fmt_ch(s.end)} vs {fmt_ch(t.end)}")
        if t.tcs != s.tcs:
            diffs.append(f"TCS type {s.tcs} vs {t.tcs}")
        if diffs:
            ob.add(title=f"TCS mismatch at {fmt_ch(s.start)} between {a_label} and {b_label}",
                   severity="Major", area=AREA_SCHED, check="C02-TCS-XDOC",
                   description="; ".join(diffs) + ".", evidence=[s.ev, t.ev],
                   requirement="Technical schedules shall be mutually consistent (Schedule B Cl. 2.10 governs TCS).",
                   action="Confirm the correct cross-section and correct the other document.", confidence=0.92)
    for k, t in bmap.items():
        if k not in amap:
            ob.add(title=f"TCS stretch starting {fmt_ch(t.start)} not found in {a_label}",
                   severity="Major", area=AREA_SCHED, check="C02-TCS-XDOC",
                   description=f"{b_label} has {t.tcs} from {fmt_ch(t.start)} to {fmt_ch(t.end)}; {a_label} has no stretch starting here.",
                   evidence=[t.ev], requirement="Technical schedules shall be mutually consistent.",
                   action=f"Reconcile the TCS break-points between {a_label} and {b_label}.", confidence=0.85)


def check_workbook_tcs(ob: ObsBuilder, wa: WorkbookAudit, limits, lanes_hint: str | None):
    if not wa.tcs_rows or not limits:
        return
    lo, hi, lev = limits
    outside = [r for r in wa.tcs_rows if r["from_km"] < lo - 0.001 or r["to_km"] > hi + 0.001]
    six = [r for r in wa.tcs_rows if re.search(r"6[\s-]*lane|six[\s-]*lane", r["desc"], re.I)]
    if outside or (six and lanes_hint == "4"):
        ev = [Evidence(doc=wa.name, location=f"Sheet '{wa.tcs_sheet}' row {r['row']}",
                      value=f"{fmt_ch(r['from_km'])}–{fmt_ch(r['to_km'])} {r['tcs']}", snippet=r["desc"]) for r in (six or outside)[:4]]
        ev.append(lev)
        bits = []
        if six and lanes_hint == "4":
            bits.append(f"{len(six)} of {len(wa.tcs_rows)} rows describe a 6-lane configuration, whereas the project is a 4-lane upgradation")
        if outside:
            bits.append(f"{len(outside)} rows fall outside the project limits {fmt_ch(lo)}–{fmt_ch(hi)}")
        ob.add(title=f"Cost-estimate sheet '{wa.tcs_sheet}' appears to belong to a different project",
               severity="Critical", area=AREA_COST, check="C02-TCS-WORKBOOK",
               description="; ".join(bits) + ". Quantities that look up this sheet (e.g. Normative, Crash Barrier, Retaining wall, Bridges) may therefore be derived from wrong cross-sections.",
               evidence=ev, requirement="Cost estimate quantities shall be derived from the project's own TCS schedule (Schedule B Cl. 2.10).",
               action="Replace the sheet with the NH project's TCS schedule and re-derive all dependent quantities and amounts.", confidence=0.93)


# ---------------------------------------------------------------------------
# C03 – Service / slip road stretches vs TCS schedule
# ---------------------------------------------------------------------------
def _tcs_at(segs: list[TcsSegment], km: float) -> TcsSegment | None:
    for s in segs:
        if m(s.start) <= m(km) < m(s.end):
            return s
    return None


def check_stretches(ob: ObsBuilder, stretches: list[Stretch], segs: list[TcsSegment], seg_label: str):
    rw = R()["service_road_width_m"]
    for st in stretches:
        span = m(st.end) - m(st.start)
        kind = st.kind.replace("_", " ").lower()
        for side, val in (("LHS", st.lhs), ("RHS", st.rhs)):
            if val is not None and abs(val - span) > 1:
                ob.add(title=f"{kind.capitalize()} length inconsistent at {fmt_ch(st.start)}–{fmt_ch(st.end)} ({side})",
                       severity="Major", area=AREA_SCHED, check="C03-STRETCH-LENGTH",
                       description=f"{side} length stated as {val:.0f} m, but chainages give {span} m.",
                       evidence=[st.ev], requirement="Schedule B Cl. 2.8 – lengths shall correspond to the specified chainages.",
                       action="Correct the chainage limits or the stated length.", confidence=0.95)
        parts = [v for v in (st.lhs, st.rhs) if v is not None]
        if st.total is not None and parts and abs(sum(parts) - st.total) > 1:
            ob.add(title=f"{kind.capitalize()} total length incorrect at {fmt_ch(st.start)}",
                   severity="Minor", area=AREA_SCHED, check="C03-STRETCH-TOTAL",
                   description=f"Total stated {st.total:.0f} m but LHS + RHS = {sum(parts):.0f} m.",
                   evidence=[st.ev], requirement="Arithmetic consistency of schedule tables.",
                   action="Correct the total.", confidence=0.95)
        if st.width is not None and not (rw["min"] <= st.width <= rw["max"]):
            ob.add(title=f"Implausible {kind} width '{st.width_text or st.width}' at {fmt_ch(st.start)}–{fmt_ch(st.end)}",
                   severity="Major", area=AREA_TECH, check="C03-STRETCH-WIDTH",
                   description=f"Paved carriageway width read as {st.width_text or st.width} m – outside the expected {rw['min']}–{rw['max']} m range. Likely a data-entry error (value equals a length).",
                   evidence=[st.ev], requirement=rw["ref"],
                   action="State the correct paved carriageway width including shyness.", confidence=0.9)
        if not segs:
            continue
        # where does the schedule's TCS say this stretch lies?
        covering = [s for s in segs if m(s.end) > m(st.start) and m(s.start) < m(st.end)]
        code_family = re.sub(r"[A-Z]$", "", st.tcs)
        same = [s for s in covering if s.tcs.startswith(code_family)]
        if not same:
            got = ", ".join(sorted({s.tcs for s in covering})) or "none"
            ob.add(title=f"{kind.capitalize()} at {fmt_ch(st.start)}–{fmt_ch(st.end)} refers to {st.tcs}, TCS schedule shows {got}",
                   severity="Major", area=AREA_SCHED, check="C03-STRETCH-TCS",
                   description=f"Schedule B lists this {kind} against {st.tcs}, but the {seg_label} specifies {got} over this length.",
                   evidence=[st.ev] + [s.ev for s in covering[:3]], requirement="Schedule B Cl. 2.8 and Cl. 2.10 shall be consistent.",
                   action="Align the service/slip road table with the TCS schedule.", confidence=0.85)
            continue
        lo = min(m(s.start) for s in same)
        hi = max(m(s.end) for s in same)
        d_start, d_end = m(st.start) - lo, m(st.end) - hi
        if abs(d_start) > 5 or abs(d_end) > 5:
            ob.add(title=f"{kind.capitalize()} limits differ from TCS stretch ({st.tcs}) near {fmt_ch(st.start)}",
                   severity="Major", area=AREA_SCHED, check="C03-STRETCH-TCS",
                   description=(f"Schedule B {kind}: {fmt_ch(st.start)}–{fmt_ch(st.end)} ({span} m). "
                                f"{seg_label} {st.tcs}: {fmt_ch(lo / 1000)}–{fmt_ch(hi / 1000)} ({hi - lo} m). "
                                f"Difference at start {d_start:+d} m, at end {d_end:+d} m – quantities (slip road, RS wall) will differ by up to {abs(d_start) + abs(d_end)} m per side."),
                   evidence=[st.ev] + [s.ev for s in same[:2]], requirement="Schedule B Cl. 2.8 and Cl. 2.10 shall be consistent.",
                   action="Confirm the correct limits from the plan & profile and correct either table.", confidence=0.9)


# ---------------------------------------------------------------------------
# C04 – Structures: Schedule B vs DPR main report
# ---------------------------------------------------------------------------
def _span_key(sp):
    return tuple(sorted(sp))


def check_structures_cross(ob: ObsBuilder, a: list[Structure], a_label: str, b: list[Structure], b_label: str):
    tol = R()["chainage_match_tolerance_m"]
    kinds = {"VUP", "LVUP", "SVUP", "PUP", "FLYOVER", "FOB"}
    ka = {k for k in kinds if any(s.kind == k for s in a)}
    kb = {k for k in kinds if any(s.kind == k for s in b)}
    for kind in sorted(ka & kb):
        la = sorted([s for s in a if s.kind == kind], key=lambda s: s.chainage)
        lb = sorted([s for s in b if s.kind == kind], key=lambda s: s.chainage)
        used = set()
        for s in la:
            best, bd = None, None
            for j, t in enumerate(lb):
                if j in used:
                    continue
                d = abs(m(t.chainage) - m(s.chainage))
                if bd is None or d < bd:
                    best, bd = j, d
            label = ITEM_LABEL.get(kind, kind)
            if best is None or bd > tol["match_window"]:
                ob.add(title=f"{kind} at {fmt_ch(s.chainage)} in {a_label} missing from {b_label}",
                       severity="Critical", area=AREA_CONSIST, check="C04-STRUCT-MISSING",
                       description=f"{label}: structure listed in {a_label} has no counterpart within ±{tol['match_window']} m in {b_label}.",
                       evidence=[s.ev], requirement="DPR report and technical schedules shall describe the same scope of structures.",
                       action="Confirm whether the structure is in scope and update the deficient document.", confidence=0.85)
                continue
            used.add(best)
            t = lb[best]
            issues = []
            sev = "Minor"
            if bd > 0:
                issues.append(f"chainage {fmt_ch(s.chainage)} vs {fmt_ch(t.chainage)} (Δ {bd} m)")
                if bd > tol["minor"]:
                    sev = "Major"
            if s.spans and t.spans and _span_key(s.spans) != _span_key(t.spans):
                issues.append(f"span arrangement {s.spans} vs {t.spans}")
                sev = "Major"
            if (s.skew or 0) != (t.skew or 0) and (s.skew is not None and t.skew is not None):
                shown = lambda x: "'-' (read as 0°)" if x.skew_text == "-" else f"{x.skew:g}°"  # noqa: E731
                issues.append(f"skew {shown(s)} vs {shown(t)}")
                if abs((s.skew or 0) - (t.skew or 0)) >= 10:
                    sev = "Major"
            if issues:
                ob.add(title=f"{kind} at {fmt_ch(s.chainage)}: {a_label} and {b_label} disagree",
                       severity=sev, area=AREA_CONSIST, check="C04-STRUCT-XDOC",
                       description=f"{label}: " + "; ".join(issues) + ". A skew/chainage change alters span, length and cost of the structure.",
                       evidence=[s.ev, t.ev], requirement="Schedule B (contractual) and DPR report shall be identical for structure particulars.",
                       action="Confirm the correct particulars from the GAD and correct the other document.", confidence=0.9)
        for j, t in enumerate(lb):
            if j not in used:
                ob.add(title=f"{kind} at {fmt_ch(t.chainage)} in {b_label} missing from {a_label}",
                       severity="Critical", area=AREA_CONSIST, check="C04-STRUCT-MISSING",
                       description=f"{ITEM_LABEL.get(kind, kind)} listed in {b_label} has no counterpart in {a_label}.",
                       evidence=[t.ev], requirement="DPR report and technical schedules shall describe the same scope of structures.",
                       action="Confirm whether the structure is in scope and update the deficient document.", confidence=0.85)


# ---------------------------------------------------------------------------
# C05 – grade-separated structures must sit inside an approach TCS
# ---------------------------------------------------------------------------
def check_structure_location(ob: ObsBuilder, structs: list[Structure], segs: list[TcsSegment], seg_label: str):
    if not segs:
        return
    pref = tuple(R()["approach_tcs_prefixes"])
    for s in structs:
        if s.kind not in ("VUP", "LVUP", "SVUP", "FLYOVER"):
            continue
        here = [t for t in segs if m(t.start) - 1 <= m(s.chainage) <= m(t.end) + 1]
        if here and not any(t.tcs.startswith(pref) for t in here):
            ob.add(title=f"{s.kind} at {fmt_ch(s.chainage)} is not within an approach cross-section",
                   severity="Major", area=AREA_SCHED, check="C05-STRUCT-TCS",
                   description=f"{seg_label} shows {', '.join(t.tcs + (' (' + t.desc[:50] + ')' if t.desc else '') for t in here)} at this chainage; a {s.kind} normally requires an RS-wall approach section ({'/'.join(pref)}).",
                   evidence=[s.ev] + [t.ev for t in here], requirement="Schedule B Cl. 2.9 / 2.10 – approaches of grade separated structures shall have matching TCS.",
                   action="Verify the structure chainage or the TCS at this location.", confidence=0.75)


# ---------------------------------------------------------------------------
# C06 – code compliance of structure particulars
# ---------------------------------------------------------------------------
def check_structure_codes(ob: ObsBuilder, structs: list[Structure]):
    rules = R()["underpass_clearance"]
    for s in structs:
        r = rules.get(s.kind)
        if r:
            if s.vertical_clearance is not None and s.vertical_clearance < r["min_vertical_m"]:
                ob.add(title=f"{s.kind} at {fmt_ch(s.chainage)}: vertical clearance below minimum",
                       severity="Critical", area=AREA_TECH, check="C06-CLEARANCE-V",
                       description=f"Minimum vertical clearance {s.vertical_clearance:g} m < required {r['min_vertical_m']:g} m.",
                       evidence=[s.ev], requirement=r["ref"],
                       action="Raise the profile / revise the structure to provide the minimum clearance, or record an approved deviation in Schedule D.", confidence=0.9)
            if s.spans:
                clear = max(L for _, L in s.spans)
                if clear < r["min_horizontal_m"]:
                    ob.add(title=f"{s.kind} at {fmt_ch(s.chainage)}: clear span below minimum",
                           severity="Critical", area=AREA_TECH, check="C06-CLEARANCE-H",
                           description=f"Clear span {clear:g} m < required horizontal clearance {r['min_horizontal_m']:g} m.",
                           evidence=[s.ev], requirement=r["ref"],
                           action="Revise the span arrangement or record an approved deviation.", confidence=0.9)
        if s.kind == "FLYOVER" and s.spans and s.total_length:
            total = sum(n * L for n, L in s.spans)
            if abs(total - s.total_length) > 0.5:
                ob.add(title=f"Flyover at {fmt_ch(s.chainage)}: span arrangement does not add up to total length",
                       severity="Major", area=AREA_TECH, check="C06-SPAN-SUM",
                       description=f"Spans {s.spans} sum to {total:g} m but total length is stated as {s.total_length:g} m.",
                       evidence=[s.ev], requirement="Arithmetic consistency of structure particulars.",
                       action="Correct the span arrangement or the total length.", confidence=0.95)


def check_pup_widths(ob: ObsBuilder, structs: list[Structure]):
    pups = [s for s in structs if s.kind == "PUP" and s.width]
    if len(pups) < 4:
        return
    widths = sorted(s.width for s in pups)
    med = widths[len(widths) // 2]
    for s in pups:
        if s.width > med * 1.25 and s.width - med > 4:
            ob.add(title=f"PUP at {fmt_ch(s.chainage)}: roadway width {s.width:g} m is unusually large",
                   severity="Advisory", area=AREA_TECH, check="C06-OUTLIER",
                   description=f"Other PUPs have a typical roadway width of {med:g} m; {s.width:g} m may indicate a typo or an unexplained special case.",
                   evidence=[s.ev], requirement="Structure width shall match the TCS roadway width at the location.",
                   action="Confirm the width against the GAD / TCS at this chainage.", confidence=0.6)


# ---------------------------------------------------------------------------
# C07 – quantities stated in summaries vs each other and vs detailed lists
# ---------------------------------------------------------------------------
def check_counts(ob: ObsBuilder, counts: list[CountStatement], list_counts: dict[str, tuple[int, Evidence]]):
    by = defaultdict(list)
    for c in counts:
        by[c.item].append(c)
    for item, cs in by.items():
        vals = {c.count for c in cs}
        lc = list_counts.get(item)
        if lc:
            vals_with_list = vals | {lc[0]}
        else:
            vals_with_list = vals
        if len(vals_with_list) <= 1:
            continue
        ev = [c.ev for c in cs]
        desc = "; ".join(f"{c.count} ({c.ev.doc}, p.{c.ev.page})" for c in cs)
        if lc:
            ev.append(lc[1])
            desc += f"; detailed list in {lc[1].doc} contains {lc[0]} rows"
        ob.add(title=f"{ITEM_LABEL.get(item, item)}: number differs between documents/tables ({', '.join(str(v) for v in sorted(vals_with_list))})",
               severity="Major", area=AREA_CONSIST, check="C07-COUNT",
               description=f"Stated counts: {desc}. Tables that include retained/existing structures may legitimately differ – the officer should confirm.",
               evidence=ev, requirement="Quantities stated in the DPR, summaries and schedules shall be consistent.",
               action="Reconcile the number with the detailed structure list and correct all summary tables.",
               confidence=0.8 if lc else 0.7)


# ---------------------------------------------------------------------------
# C08 – key parameters
# ---------------------------------------------------------------------------
def check_parameters(ob: ObsBuilder, params: list[Parameter], limits, wa_list: list[WorkbookAudit]):
    by = defaultdict(list)
    for p in params:
        by[p.name].append(p)
    if limits:
        lo, hi, lev = limits
        lim_len = round(hi - lo, 3)
        for p in by.get("design_length_km", []):
            if abs(p.value - lim_len) > 0.0015 and abs(round(p.value, 2) - round(lim_len, 2)) >= 0.0:
                if abs(p.value - lim_len) < 0.0005:
                    continue
                ob.add(title=f"Design length {p.value:g} km differs from chainage limits ({lim_len:g} km)",
                       severity="Minor", area=AREA_CONSIST, check="C08-LENGTH",
                       description=f"{p.ev.doc} p.{p.ev.page} states {p.value:g} km; design chainages {fmt_ch(lo)}–{fmt_ch(hi)} give {lim_len:.3f} km.",
                       evidence=[p.ev, lev], requirement="Project length shall be stated consistently across the DPR and schedules.",
                       action="Adopt one design length and end chainage across all documents.", confidence=0.85)
    for name, label in (("existing_length_km", "Existing length"), ("design_msa", "Design traffic (MSA)"),
                        ("design_speed_kmph", "Design speed")):
        ps = by.get(name, [])
        vals = sorted({round(p.value, 2) for p in ps})
        if name == "design_speed_kmph" and len(vals) > 1 and _speeds_compatible(ps):
            continue
        if len(vals) > 1:
            if name == "design_speed_kmph":
                vals_txt = sorted({p.ev.value.replace(" km/h", "") for p in ps})
            sev = {"design_msa": "Major", "design_speed_kmph": "Advisory"}.get(name, "Minor")
            if name == "existing_length_km" and max(vals) - min(vals) < 0.01:
                sev = "Advisory"
            shown = ", ".join(vals_txt) + " km/h" if name == "design_speed_kmph" else ", ".join(f"{v:g}" for v in vals)
            ob.add(title=f"{label} stated inconsistently: {shown}",
                   severity=sev, area=AREA_CONSIST, check="C08-PARAM",
                   description="; ".join(f"{p.ev.value if name == 'design_speed_kmph' else f'{p.value:g} {p.unit}'} – {p.ev.doc} p.{p.ev.page}" for p in ps),
                   evidence=[p.ev for p in ps][:6], requirement=R()["design_speed_kmph"]["ref"] if name == "design_speed_kmph" else "Key design parameters shall be identical in all DPR volumes.",
                   action="Confirm the governing value and correct the other references.", confidence=0.8)
    # civil cost in report vs workbook recap
    for p in by.get("civil_cost_cr", []):
        for wa in wa_list:
            for sheet, (val, row) in wa.recap_totals.items():
                cr = val / 1e7
                if abs(cr - p.value) > 0.01:
                    ob.add(title=f"Civil cost in report (Rs. {p.value:.2f} Cr) differs from workbook {sheet} (Rs. {cr:.2f} Cr)",
                           severity="Critical", area=AREA_COST, check="C08-COST",
                           description=f"Difference Rs. {cr - p.value:+.2f} Cr.", evidence=[p.ev, Evidence(doc=wa.name, location=f"{sheet}!row {row}", value=f"Rs. {cr:.2f} Cr")],
                           requirement="Cost stated in the DPR shall match the detailed estimate.",
                           action="Update the report or the estimate so both state the same civil cost.", confidence=0.9)


# ---------------------------------------------------------------------------
# C09 – cost workbook integrity
# ---------------------------------------------------------------------------
def check_workbook(ob: ObsBuilder, wa: WorkbookAudit):
    if wa.errors:
        total = sum(len(e.cells) for e in wa.errors)
        broken = sum(e.broken_formulas for e in wa.errors)
        worst = sorted(wa.errors, key=lambda e: -len(e.cells))
        ev = [Evidence(doc=wa.name, location=f"Sheet '{e.sheet}' ({len(e.cells)} error cells, {e.broken_formulas} broken references)",
                       value=", ".join(e.cells[:6]) + ("…" if len(e.cells) > 6 else ""), snippet=" | ".join(e.samples[:2]))
              for e in worst[:8]]
        ob.add(title=f"{total} formula error cells in {len(wa.errors)} sheets of the cost estimate",
               severity="Critical", area=AREA_COST, check="C09-FORMULA-ERR",
               description=(f"Cells evaluate to #REF!/#N/A/#DIV/0! and {broken} formulas contain broken references (#REF!). "
                            f"Most affected: " + ", ".join(f"{e.sheet} ({len(e.cells)})" for e in worst[:5]) +
                            ". Quantities/amounts depending on these cells cannot be verified."),
               evidence=ev, requirement="Detailed estimate shall be complete and arithmetically verifiable (MoRTH/NHAI DPR appraisal practice).",
               action="Repair broken links, re-evaluate the workbook and confirm no amount in the recap depends on an error cell.", confidence=0.97,
               extra={"sheets": [{"sheet": e.sheet, "cells": e.cells[:200], "broken": e.broken_formulas} for e in worst]})
    for sheet, lines in wa.recaps.items():
        nums = [l.number for l in lines if l.number is not None]
        if nums:
            missing = sorted(set(range(min(nums), max(nums) + 1)) - set(nums))
            if missing:
                ob.add(title=f"{sheet}: sub-estimate number(s) {', '.join(map(str, missing))} missing in recapitulation",
                       severity="Minor", area=AREA_COST, check="C09-RECAP-SEQ",
                       description="Sub-estimates are numbered " + ", ".join(map(str, nums)) + ". A missing item may be an omitted scope component or a renumbering error.",
                       evidence=[Evidence(doc=wa.name, location=f"{sheet}!row {l.row}", value=l.description[:70]) for l in lines[:3]],
                       requirement="Recapitulation shall list every sub-estimate of the project.",
                       action="Confirm whether the missing sub-estimate is intentionally excluded.", confidence=0.7)
        amounts = [l.amount for l in lines if l.amount is not None]
        if sheet in wa.recap_totals and amounts:
            tot, row = wa.recap_totals[sheet]
            if abs(sum(amounts) - tot) > 10:
                ob.add(title=f"{sheet}: total civil cost does not equal sum of sub-estimates",
                       severity="Critical", area=AREA_COST, check="C09-RECAP-SUM",
                       description=f"Sum of sub-estimates Rs. {sum(amounts) / 1e7:.2f} Cr vs stated total Rs. {tot / 1e7:.2f} Cr.",
                       evidence=[Evidence(doc=wa.name, location=f"{sheet}!row {row}", value=f"{tot:,.0f}")],
                       requirement="Arithmetic accuracy of the recapitulation.", action="Correct the total.", confidence=0.95)
    rt = list(wa.recap_totals.items())
    if len(rt) >= 2 and abs(rt[0][1][0] - rt[1][1][0]) > 10:
        ob.add(title=f"Recap totals differ between '{rt[0][0]}' and '{rt[1][0]}'", severity="Major", area=AREA_COST,
               check="C09-RECAP-MODES", description=f"{rt[0][1][0] / 1e7:.2f} Cr vs {rt[1][1][0] / 1e7:.2f} Cr.",
               evidence=[Evidence(doc=wa.name, location=f"{s}!row {r}", value=f"{v:,.0f}") for s, (v, r) in rt[:2]],
               requirement="Civil cost should be identical across HAM/EPC recaps unless a reason is recorded.",
               action="Explain or remove the difference.", confidence=0.8)
    for a in wa.arithmetic[:25]:
        ob.add(title=f"{a.sheet} row {a.row}: Qty × Rate ≠ Amount", severity="Major", area=AREA_COST, check="C09-ARITH",
               description=f"{a.description or 'Item'}: {a.qty:g} × {a.rate:g} = {a.expected:,.2f}, but amount shown {a.amount:,.2f}.",
               evidence=[Evidence(doc=wa.name, location=f"{a.sheet}!row {a.row}", value=f"{a.amount:,.2f}", snippet=a.description)],
               requirement="Arithmetic accuracy of the BOQ / abstract of cost.", action="Correct the amount.", confidence=0.9)
    for sheet, row, stated, calc in wa.total_issues[:15]:
        ob.add(title=f"{sheet}: abstract total does not equal sum of item amounts", severity="Major", area=AREA_COST,
               check="C09-ABS-TOTAL", description=f"Total shown Rs. {stated:,.2f}; sum of item amounts Rs. {calc:,.2f} (difference Rs. {stated - calc:+,.2f}).",
               evidence=[Evidence(doc=wa.name, location=f"{sheet}!row {row}", value=f"{stated:,.2f}")],
               requirement="Arithmetic accuracy of the abstract of cost.", action="Correct the total or the item amounts.", confidence=0.85)
    for sheet, a, b, amt, nerr in wa.untotalled[:10]:
        ob.add(title=f"{sheet}: items in rows {a}–{b} are not carried to any total", severity="Major",
               area=AREA_COST, check="C09-UNTOTALLED",
               description=(f"A block of priced items (Rs. {amt:,.0f} of valid amounts" + (f", plus {nerr} item(s) whose amount is an error value" if nerr else "") +
                            ") ends without a 'Total' row before the next sub-estimate heading, so it does not flow into the sheet total or the recapitulation. "
                            "Verify whether the block is intentionally superseded (e.g. by a lump-sum item in the recap) or has been omitted."),
               evidence=[Evidence(doc=wa.name, location=f"{sheet}!rows {a}–{b}", value=f"Rs. {amt:,.0f}")],
               requirement="Every priced item of the detailed estimate shall be carried to the abstract total and recapitulation.",
               action="Add the missing total and link it to the recapitulation; repair items with error values.", confidence=0.85)
    for sheet, d, rows in wa.duplicates[:15]:
        ob.add(title=f"Possible duplicated BOQ item in {sheet}", severity="Minor", area=AREA_COST, check="C09-DUP",
               description=f"Item '{d[:80]}' appears in rows {', '.join(map(str, rows))} at the same rate.",
               evidence=[Evidence(doc=wa.name, location=f"{sheet}!rows {rows}", value=d[:80])],
               requirement="Each item of work shall be measured once.", action="Confirm the items are distinct or merge them.", confidence=0.6)


# ---------------------------------------------------------------------------
# C10 – completeness
# ---------------------------------------------------------------------------
def check_completeness(ob: ObsBuilder, doc_types: dict[str, list[str]], dpr_text: str | None, dpr_name: str | None,
                       tcs_codes_used: set[str], tcs_codes_drawn: set[str], drawings_name: str | None):
    for key, label, sev in R()["required_documents"]:
        if key not in doc_types:
            ob.add(title=f"Document not supplied: {label}", severity=sev, area=AREA_CONSIST, check="C10-DOC-MISSING",
                   description=f"No uploaded file was recognised as {label}. Checks that depend on it could not be run.",
                   evidence=[Evidence(doc="(submission package)", value="not found")],
                   requirement="DPR submission shall include all volumes, schedules, drawings and estimates.",
                   action=f"Obtain the {label} from the DPR consultant.", confidence=0.8)
    if dpr_text:
        toc = dpr_text[:15000].lower()
        missing = [lab for lab, pat in R()["dpr_chapters"] if not re.search(pat, toc)]
        if missing:
            ob.add(title=f"DPR main report: {len(missing)} expected chapter(s) not found in contents",
                   severity="Advisory", area=AREA_CONSIST, check="C10-CHAPTERS",
                   description="Not found in the table of contents: " + "; ".join(missing) + ". They may be in separate volumes – verify.",
                   evidence=[Evidence(doc=dpr_name, page=2, location="Table of contents")],
                   requirement="MoRTH / NHAI DPR content requirements (IRC:SP:19 – Manual for survey, investigation & preparation of road projects).",
                   action="Confirm the chapters exist in the report or in separate volumes.", confidence=0.6)
    if tcs_codes_used and tcs_codes_drawn:
        base = lambda c: re.sub(r"[A-Z]$", "", c)
        undrawn = sorted({c for c in tcs_codes_used if base(c) not in {base(d) for d in tcs_codes_drawn}})
        if undrawn:
            ob.add(title=f"TCS type(s) used in schedule without a drawing: {', '.join(undrawn)}", severity="Major",
                   area=AREA_CONSIST, check="C10-TCS-DRAWING",
                   description="Every TCS referenced in the schedule must have a typical cross-section drawing.",
                   evidence=[Evidence(doc=drawings_name or "", location="TCS drawing titles", value=", ".join(sorted(tcs_codes_drawn)))],
                   requirement="Schedule B Annexure-II – typical cross-section drawings.",
                   action="Provide the missing TCS drawings.", confidence=0.8)


# ---------------------------------------------------------------------------
# C11 – TCS drawings vs TCS schedule, and drawing geometry vs IRC:SP:84
# ---------------------------------------------------------------------------
def _feat_text(f):
    w = f"{f['width']:g} m " if f.get("width") else ""
    return f"{'' if f['present'] else 'no '}{w}{f['kind']} road"


def check_tcs_drawings(ob: ObsBuilder, sheets: list[dict], segs: list[TcsSegment], label: str):
    if not sheets:
        return
    rule = R()["tcs_drawings"]
    by_base = defaultdict(list)
    for sh in sheets:
        by_base[sh["tcs"]].append(sh)
    first_seg = {}
    for s in segs:
        first_seg.setdefault(s.tcs, s)
    for code, seg in first_seg.items():
        m = re.match(r"TCS-(\d+)", code)
        if not m or f"TCS-{m.group(1)}" not in by_base:
            continue
        dwgs = by_base[f"TCS-{m.group(1)}"]
        for f in [f for f in road_features(seg.desc) if f["present"] and f["width"]]:
            ok = [d for d in dwgs if any(r["kind"] == f["kind"] and r["present"] and r["width"] == f["width"] for r in d["roads"])]
            if ok:
                continue
            mm = int(round(f["width"] * 1000))
            cand = [d for d in dwgs if mm in d["dims_mm"]]
            hint = ""
            if cand:
                c = cand[0]
                hint = (f" Drawing page {c['page']} does dimension a {mm} mm road, but its title reads "
                        f"\"{c['title']}\" ({', '.join(_feat_text(r) for r in c['roads']) or 'no road width stated'}). "
                        f"The title block appears to be wrong or copied from another sheet.")
            ev = [Evidence(doc=seg.ev.doc, page=seg.ev.page, location=f"{label} – {code}", value=f"{code}: {_feat_text(f)}",
                           snippet=seg.desc)]
            ev += [Evidence(doc=d["doc"], page=d["page"], location=f"TCS drawing sheet {d['tcs']}", value=d["title"][:80],
                            snippet=d["title"]) for d in dwgs[:3]]
            ob.add(title=f"No TCS drawing matches {code} ({_feat_text(f)})",
                   severity="Major", area=AREA_SCHED, check="C11-DWG-TCS",
                   description=(f"The {label} specifies {code} as \"{seg.desc}\". None of the {len(dwgs)} drawing sheet(s) for "
                                f"{dwgs[0]['tcs']} shows a {_feat_text(f)} in its title.{hint} The contractor builds from the drawings, "
                                f"so the cross-section to be constructed for {code} is ambiguous."),
                   evidence=ev, requirement=rule["ref"],
                   action=f"Consultant to issue a TCS drawing for {code} (or correct the title block) consistent with the {label}.",
                   confidence=0.85 if cand else 0.75)
    for d in sheets:
        four = re.search(r"4\s*-?\s*LANE|FOUR[\s-]*LANE", d["title"], re.I)
        if four and not d["carriageway_7m"]:
            ob.add(title=f"TCS drawing {d['tcs']} (page {d['page']}) does not dimension a 7.0 m carriageway",
                   severity="Major", area=AREA_TECH, check="C11-DWG-CW",
                   description=f"The drawing is titled \"{d['title']}\" but no 7000 mm carriageway dimension was found on the sheet.",
                   evidence=[Evidence(doc=d["doc"], page=d["page"], location=f"TCS drawing {d['tcs']}", value="dimensions: " +
                                      ", ".join(map(str, d["dims_mm"][:10])), snippet=d["title"])],
                   requirement=rule["ref"], action="Verify the carriageway width on the drawing.", confidence=0.6)
        bad = [c for c in d["cambers"] if c not in rule["allowed_camber_pct"]]
        if bad:
            ob.add(title=f"Unusual camber {', '.join(f'{c:g}%' for c in bad)} on TCS drawing {d['tcs']} (page {d['page']})",
                   severity="Minor", area=AREA_TECH, check="C11-DWG-CAMBER",
                   description=f"Cambers shown: {', '.join(f'{c:g}%' for c in d['cambers'])}. Expected values: "
                               f"{', '.join(f'{c:g}%' for c in rule['allowed_camber_pct'])}.",
                   evidence=[Evidence(doc=d["doc"], page=d["page"], location=f"TCS drawing {d['tcs']}",
                                      value=f"CAMBER {bad[0]:g}%", snippet=d["title"])],
                   requirement=rule["ref"], action="Confirm the cross-fall against IRC:SP:84 and correct the drawing.", confidence=0.6)
