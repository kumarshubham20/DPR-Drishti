"use strict";
/* the steps behind each view, in plain words (shown above the results) */
const HOW_DWG = () => howItWorks("dwg", "How drawings are checked", [
  ["Find the drawing sheets", "PDFs marked as drawings (GA, structure or TCS drawings) are opened sheet by sheet."],
  ["Read the title block and labels", "Drawing number, title, scale, revision, chainage, spans, length and width are read from the sheet's text. A sheet without text (scanned) is marked for you to fill in."],
  ["Match with the schedules", "A structure is looked up in Schedule B by its type and chainage (within 60 m); spans and width are then compared. A TCS sheet is looked up in the TCS schedule by its code."],
  ["You confirm or correct", "Tick a value that is right, correct one that is wrong, or enter a missing one. The value the computer read stays visible next to yours."],
], "Only the text on the drawing is read. Lines and dimensions drawn as graphics are not measured.");
const HOW_BOQ = () => howItWorks("boq", "How the cost estimate is checked", [
  ["Find the BOQ sheets", "Every sheet with Quantity, Rate and Amount columns is read, item by item."],
  ["Redo each item", "Quantity × Rate is recalculated and compared with the Amount in the sheet (allowed difference: Rs 1 or 0.5 %)."],
  ["Add up the totals", "Block totals, the recapitulation, percentage lines (contingency, supervision, GST) and sum lines are recalculated; each recap line is matched to its abstract sheet."],
  ["Flag gaps", "Missing rates, quantities or units, quantity and rate in different units, repeated item numbers and #REF! cells are listed."],
  ["You decide", "Confirm a real problem, reject a false alarm, mark it uncertain or assign it to a colleague."],
], "Rates are never judged against market prices: no verified rate source is available.");
const HOW_GIS = () => howItWorks("gis", "How locations are mapped and checked", [
  ["Search every page for coordinates", "Latitude and longitude written in the documents are collected, with the page they came from. Impossible or out-of-India values are listed, not placed."],
  ["Add verified GIS data", "An engineer can import the alignment and structure locations as GeoJSON from a verified source. Nothing is re-projected, repaired or snapped."],
  ["Place only those points", "Nothing is placed from chainage alone, and survey points are never joined into a road line. Without an imported alignment, a dashed line joins the documented start and end points."],
  ["Check against the chainage", "Is each point inside the project limits? Near the alignment (or the start–end corridor)? In chainage order? Two records at the same place?"],
  ["Link the records", "Select a location to see its source page and DPR chapter, the Schedule B entry, cross-section, drawings, findings, comparison, validation, BOQ items and changes at that chainage."],
  ["You verify", "Confirm, reject or mark a location or an alignment uncertain. Imported structure types stay 'as stated in the file' until confirmed."],
]);
const HOW_CHG = () => howItWorks("chg", "How two analyses are compared", [
  ["Pick two analyses of the same project", "Usually the analysis before and after the consultant resubmitted a document."],
  ["Match the documents", "A document is 'revised' when it has the same name or was uploaded as a new version, and its content changed."],
  ["Compare the extracted values", "Structures (matched by type and chainage within 60 m), cross-section stretches, design parameters and BOQ items."],
  ["Trace what depends on each change", "For each change, the documents that should change with it are listed, and whether they were revised."],
  ["Classify", "Confirmed inconsistency (the new documents disagree), potential downstream impact (a dependent document was not revised), or manual verification."],
  ["You decide", "Mark a change as an expected revision or a real inconsistency. The documents themselves are never changed."],
]);
const HOW_TRUST = () => howItWorks("trust", "How accuracy is measured", [
  ["Officers decide on findings", "Every Confirm or Reject is recorded with the officer's name and time."],
  ["Count the decisions", "Confirmed = correct finding. Rejected = false alarm. Precision = confirmed ÷ (confirmed + rejected)."],
  ["Log what was missed", "Problems the tool did not report are logged as missed findings."],
  ["Close the benchmark", "When every finding of an analysis is decided, mark it complete. Only then is recall (how much the tool caught) calculated."],
  ["Show the uncertainty", "Each figure comes with a 95 % range. Few decisions means a wide range."],
], "No figure is shown until officers have decided. Nothing here is estimated.");
/* DPR Drishti v3 – engineering intelligence views:
   drawings, BOQ audit and GIS (tabs of an analysis), change impact and AI accuracy & trust (pages).
   Every value is shown with its source; machine results are labelled and reviewable. */

const ST_TAG = { Match: "ok", Pass: "ok", "Potential Discrepancy": "bad", "Potential Error": "bad", "Confirmed inconsistency": "bad", Check: "warn",
  "Manual Review Required": "warn", "Requires manual verification": "warn", "Potential downstream impact": "warn", "Unable to Verify": "",
  "Expected revision": "ok" };
const stTag = (s) => `<span class="tag ${ST_TAG[s] ?? ""}">${esc(s)}</span>`;
const evBtn = (doc, page, val = "") => (doc && page ? `<button class="linkish small" data-open="${esc(doc)}" data-page="${page}" data-val="${esc(String(val ?? ""))}">${esc(doc)} · p.${page} ↗</button>` : doc ? `<span class="small muted">${esc(doc)}</span>` : "–");
const num = (v, d = 2) => (v === null || v === undefined || v === "" ? "–" : typeof v === "number" ? v.toLocaleString("en-IN", { maximumFractionDigits: d }) : esc(String(v)));
const REVIEW_TXT = { confirmed: "✔ Confirmed", corrected: "✎ Corrected", rejected: "✕ Rejected", entered: "✍ Entered manually", uncertain: "? Uncertain",
  expected: "✔ Expected revision", inconsistency: "✕ Confirmed inconsistency", reopened: "↺ Reopened" };
const reviewTag = (r) => (r && r.action ? `<span class="tag ${["confirmed", "corrected", "entered", "expected"].includes(r.action) ? "ok" : r.action === "uncertain" ? "warn" : r.action === "reopened" ? "" : "bad"}"
  title="${esc((r.by_name || "") + " · " + (r.at || "") + (r.note ? " – " + r.note : ""))}">${REVIEW_TXT[r.action] || esc(r.action)}</span>` : `<span class="tag info">Machine result – not reviewed</span>`);
const limitsBox = (items) => `<details class="limits"><summary>What this view can and cannot do</summary><ul>${items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>`;

/* people a finding of this project can be assigned to: reviewers who can open the project */
const reviewerLists = {};
function runProjectId(rid) {
  return (typeof state !== "undefined" && state.rid === rid && state.res?.project?.id) || App.projectId || 0;
}
async function reviewers(pid) {
  const k = String(pid || 0);
  if (!reviewerLists[k]) reviewerLists[k] = (await api("/api/users/directory" + (pid ? `?project_id=${pid}` : "")))
    .filter((u) => ["admin", "engineer", "reviewer"].includes(u.role) && u.active !== 0);
  return reviewerLists[k];
}

/* generic review dialog for BOQ findings, changes and locations */
function itemReviewDialog(rid, module, key, label, actions, done) {
  const opts = actions.map(([a, t]) => `<option value="${a}">${esc(t)}</option>`).join("");
  openDialog("Review: " + label.slice(0, 80), `<form id="irF" class="vform" novalidate>
      <label>Decision<select name="action" id="irA">${opts}</select></label>
      <label id="irAsg" hidden>Assign to<select name="assigned_to" id="irU"><option value="">Loading…</option></select></label>
      <label>Comment<textarea name="note" maxlength="1000" rows="3" placeholder="Why – e.g. checked against sheet row 31; consultant to correct"></textarea></label>
      <p class="small muted">Recorded with your name and time in the audit log. A machine result is never changed by this – your decision is stored next to it.</p>
      <div class="form-actions"><button type="button" class="btn ghost" id="irX">Cancel</button><button class="btn primary">Save decision</button></div></form>`, async () => {
    $("#irX").onclick = closeDialog;
    const sync = async () => {
      const asg = $("#irA").value === "assigned";
      $("#irAsg").hidden = !asg;
      if (asg && $("#irU").options.length <= 1) {
        try { $("#irU").innerHTML = (await reviewers(runProjectId(rid))).map((u) => `<option value="${u.id}">${esc(u.full_name)} (${esc(u.role)})</option>`).join(""); }
        catch (e) { $("#irU").innerHTML = `<option value="">Could not load users</option>`; }
      }
    };
    $("#irA").onchange = sync;
    $("#irF").onsubmit = async (e) => {
      e.preventDefault();
      const f = formData(e.target);
      const body = { module, key, action: f.action, note: f.note || "" };
      if (f.action === "assigned") body.assigned_to = +f.assigned_to;
      try { await api(`/api/runs/${rid}/items/review`, { method: "POST", json: body }); closeDialog(); toast("Decision saved"); done(); }
      catch (ex) { fieldError(e.target, ex.message); }
    };
  });
}

/* ================================================================ drawings */
state.dwgSel = null;
async function renderDrawings(force) {
  const box = $("#dwgBox"), rid = state.rid;
  if (force || state.dwgFor !== rid) {
    box.innerHTML = `<div class="card">${UI.loading("Reading drawing sheets (text layer)…")}</div>`;
    try { state.dwg = await api(`/api/runs/${rid}/drawings`); state.dwgFor = rid; }
    catch (e) { box.innerHTML = `<div class="card">${UI.error("Could not load drawing intelligence: " + e.message, "dwgRetry")}</div>`; $("#dwgRetry") && ($("#dwgRetry").onclick = () => renderDrawings(true)); return; }
    if (state.rid !== rid) return;
  }
  const d = state.dwg, s = d.summary;
  if (!d.documents.length) {
    box.innerHTML = `<div class="card">${UI.empty("📐", "No drawings in this analysis", "Upload drawing PDFs (category GAD or Engineering Drawing, or TCS drawings) and run the analysis again. Image drawings are stored and listed for manual entry.")}</div>`;
    return;
  }
  const sheets = d.documents.flatMap((doc) => doc.sheets.map((sh) => ({ ...sh, doc: doc.doc })));
  if (!state.dwgSel || !sheets.some((x) => x.doc === state.dwgSel.doc && x.page === state.dwgSel.page)) state.dwgSel = { doc: sheets[0].doc, page: (sheets.find((x) => x.status === "text") || sheets[0]).page };
  const disc = d.comparisons.filter((c) => c.status !== "Match");
  const keyOf = (sh) => { const f = Object.fromEntries(sh.fields.map((x) => [x.field, x])); return f.tcs?.value || f.structure?.value || f.title?.value || ""; };
  box.innerHTML = HOW_DWG() + `<div class="card"><div class="row between wrap gap"><div><h3>📐 Drawing intelligence</h3>
      <p class="muted small" style="margin:0">Title-block fields and labelled annotations read from each sheet's text layer, compared with the schedules. Text extraction only – drawn geometry is not measured.</p></div>
      <button class="btn ghost small" id="dwgAll">${state.dwgAll ? "Show selected sheet" : `Show all differences (${disc.length})`}</button></div>
      <div class="kpis mt"><div class="kpi"><span class="kn">${s.sheets}</span><span class="kl">Sheets</span><span class="ks">${s.documents} drawing document(s)</span></div>
      <div class="kpi"><span class="kn">${s.text_sheets}</span><span class="kl">With text layer</span><span class="ks">read automatically</span></div>
      <div class="kpi ${s.no_text_sheets ? "warn" : ""}"><span class="kn">${s.no_text_sheets}</span><span class="kl">Not readable</span><span class="ks">scanned / image – manual entry</span></div>
      <div class="kpi"><span class="kn">${s.fields}</span><span class="kl">Values extracted</span><span class="ks">${s.reviewed_fields} reviewed</span></div>
      <div class="kpi ${disc.length ? "warn" : "accent"}"><span class="kn">${disc.length}</span><span class="kl">To look at</span><span class="ks">${Object.entries(s.comparisons).map(([k, v]) => `${v} ${esc(k)}`).join(" · ") || "no comparisons"}</span></div></div>
      ${limitsBox(d.limits)}</div>
    <div class="dwg-grid"><div class="card dwg-list" role="listbox" aria-label="Drawing sheets">${d.documents.map((doc) => `<div class="dwg-doc"><b class="small">${esc(doc.doc)}</b>
        ${doc.message ? `<div class="small err-text">${esc(doc.message)}</div>` : ""}
        ${doc.sheets.map((sh) => `<button class="dwg-sheet ${state.dwgSel.doc === doc.doc && state.dwgSel.page === sh.page ? "on" : ""}" data-doc="${esc(doc.doc)}" data-page="${sh.page}" role="option">
          <span>Sheet ${sh.page}</span><span class="small muted">${esc(keyOf(sh)).slice(0, 40)}</span>
          ${sh.status === "text" ? "" : `<span class="tag warn">${sh.status === "image" ? "image" : "no text"}</span>`}
          ${d.comparisons.some((c) => c.doc === doc.doc && c.page === sh.page && c.status !== "Match") ? `<span class="tag bad" title="has differences">!</span>` : ""}</button>`).join("")}</div>`).join("")}</div>
      <div id="dwgSheet"></div></div>`;
  $("#dwgAll").onclick = () => { state.dwgAll = !state.dwgAll; renderDrawings(); };
  $$(".dwg-sheet", box).forEach((b) => (b.onclick = () => { state.dwgSel = { doc: b.dataset.doc, page: +b.dataset.page }; state.dwgAll = false; renderDrawings(); }));
  renderSheet(d, sheets.find((x) => x.doc === state.dwgSel.doc && x.page === state.dwgSel.page));
}
function renderSheet(d, sh) {
  const rid = state.rid, box = $("#dwgSheet");
  const cmp = state.dwgAll ? d.comparisons.filter((c) => c.status !== "Match") : d.comparisons.filter((c) => c.doc === sh.doc && c.page === sh.page);
  const isPdf = sh.status !== "image";
  box.innerHTML = `<div class="card"><div class="row between wrap gap"><h3 style="margin:0">${esc(sh.doc)} – sheet ${sh.page}</h3>
      <span class="small muted">${sh.size_mm ? `${sh.size_mm[0]} × ${sh.size_mm[1]} mm · ` : ""}${sh.words} words in text layer</span></div>
      ${sh.notes.map((n) => `<div class="alert warn mt small">${esc(n)}</div>`).join("")}
      <div class="dwg-body mt">${isPdf ? `<figure class="dwg-prev"><img alt="Preview of ${esc(sh.doc)} sheet ${sh.page}" loading="lazy" src="/api/runs/${rid}/page?doc=${encodeURIComponent(sh.doc)}&page=${sh.page}">
        <figcaption><button class="linkish small" data-open="${esc(sh.doc)}" data-page="${sh.page}" data-val="">Open in page viewer ↗</button></figcaption></figure>` : `<div class="empty small">Image file – preview not generated.</div>`}
      <div class="dwg-fields"><div class="row between wrap"><b>Extracted values</b>${d.can_review ? `<button class="btn ghost small" id="dwgEnter">＋ Enter a value</button>` : ""}</div>
        ${sh.fields.length ? `<div class="dt-wrap mt"><table class="dt"><thead><tr><th>Value</th><th>Read from</th><th>Confidence</th><th>Review</th></tr></thead><tbody>
        ${sh.fields.map((f, i) => `<tr><td><div class="small muted">${esc(f.label)}</div><b>${fmtVal(f)}</b>${f.extracted_value !== undefined ? `<div class="small muted">extracted: ${esc(JSON.stringify(f.extracted_value))}</div>` : ""}</td>
          <td class="small"><span class="pre-wrap" title="${esc(f.raw)}">${esc(f.raw.length > 140 ? f.raw.slice(0, 140) + "…" : f.raw)}</span><div class="muted">${esc(f.method)}</div></td>
          <td class="small">${esc(f.confidence)}</td>
          <td>${reviewTag(f.review)}${d.can_review ? `<div class="row gap mt nowrap"><button class="btn ghost small" data-fa="confirmed" data-i="${i}" title="Value is correct">✔</button><button class="btn ghost small" data-fa="corrected" data-i="${i}" title="Correct the value">✎</button><button class="btn ghost small" data-fa="rejected" data-i="${i}" title="Value is wrong">✕</button></div>` : ""}</td></tr>`).join("")}
        </tbody></table></div>` : `<p class="muted small mt">No values could be read from this sheet.</p>`}</div></div></div>
    <div class="card"><h3>${state.dwgAll ? "All differences across drawings" : "Comparison with schedules"}</h3>
      ${cmp.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Check</th><th>Drawing value</th><th>Compared value</th><th>Status</th><th>Method · confidence</th><th>Suggested action</th></tr></thead><tbody>
      ${cmp.map((c) => `<tr><td>${esc(c.check)}<div>${evBtn(c.doc, c.page)}</div></td><td><b>${esc(c.drawing_value)}</b></td>
        <td>${esc(c.compared_value)}${c.compared_ref ? `<div>${evBtn(c.compared_ref.doc, c.compared_ref.page)}</div>` : ""}</td><td>${stTag(c.status)}</td>
        <td class="small">${esc(c.method)}<div class="muted">${esc(c.confidence)}</div></td><td class="small">${esc(c.action || "–")}</td></tr>`).join("")}</tbody></table></div>`
      : `<p class="muted small">Nothing to compare for this sheet (no structure, chainage or TCS type was read).</p>`}</div>`;
  wireEvLinks(box);
  $$("[data-fa]", box).forEach((b) => (b.onclick = () => fieldDialog(d, sh, b.dataset.fa, sh.fields[+b.dataset.i])));
  if ($("#dwgEnter")) $("#dwgEnter").onclick = () => fieldDialog(d, sh, "entered", null);
}
function fmtVal(f) {
  const v = f.value;
  if (Array.isArray(v)) return esc(v.map((k) => (typeof k === "number" ? `${Math.floor(k)}+${String(Math.round((k % 1) * 1000)).padStart(3, "0")}` : k)).join(", "));
  return esc(String(v)) + (f.unit && typeof v === "number" ? " " + esc(f.unit) : "");
}
function fieldDialog(d, sh, action, f) {
  const needVal = action === "corrected" || action === "entered";
  const title = { confirmed: "Confirm value", corrected: "Correct value", rejected: "Reject value", entered: "Enter a value from the drawing" }[action];
  openDialog(title, `<form id="fdF" class="vform" novalidate>
    ${action === "entered" ? `<label>Field<select name="field">${d.manual_fields.map((k) => `<option value="${k}">${esc(d.fields[k].label)}</option>`).join("")}</select></label>`
      : `<p><b>${esc(f.label)}</b>: ${fmtVal(f)}<br><span class="small muted">read from: ${esc(f.raw)}</span></p>`}
    ${needVal ? `<label>Value as shown on the drawing<input name="value" maxlength="200" required placeholder="e.g. 136+310, 3x30, 45.6"></label><p class="small muted">Chainage as km+m · span arrangement as n x length · lengths in metres.</p>` : ""}
    <label>${action === "rejected" ? "Why is it wrong? (required)" : "Comment"}<textarea name="note" maxlength="1000" rows="2"></textarea></label>
    <p class="small muted">Sheet ${sh.page} of ${esc(sh.doc)}. Your decision is recorded in the audit log; the extracted value stays visible next to it.</p>
    <div class="form-actions"><button type="button" class="btn ghost" id="fdX">Cancel</button><button class="btn primary">Save</button></div></form>`, () => {
    $("#fdX").onclick = closeDialog;
    $("#fdF").onsubmit = async (e) => {
      e.preventDefault();
      const v = formData(e.target);
      try {
        await api(`/api/runs/${state.rid}/drawings/review`, { method: "POST", json: { doc: sh.doc, page: sh.page, field: action === "entered" ? v.field : f.field, action, value: v.value || "", note: v.note || "" } });
        closeDialog(); toast("Saved"); renderDrawings(true);
      } catch (ex) { fieldError(e.target, ex.message); }
    };
  });
}

/* ================================================================ BOQ audit */
state.boqSev = ""; state.boqQ = "";
async function renderBoq(force) {
  const box = $("#boqBox"), rid = state.rid;
  if (force || state.boqFor !== rid) {
    box.innerHTML = `<div class="card">${UI.loading("Re-doing the arithmetic of the cost estimate…")}</div>`;
    try { state.boq = await api(`/api/runs/${rid}/boq`); state.boqFor = rid; }
    catch (e) { box.innerHTML = `<div class="card">${UI.error("Could not load the BOQ audit: " + e.message, "boqRetry")}</div>`; $("#boqRetry") && ($("#boqRetry").onclick = () => renderBoq(true)); return; }
    if (state.rid !== rid) return;
  }
  const B = state.boq;
  if (!B.workbooks.length) {
    box.innerHTML = `<div class="card">${UI.empty("💰", "No cost estimate in this analysis", "Upload the BOQ / cost-estimate workbook (.xlsx) with the project documents and run the analysis again.")}</div>`;
    return;
  }
  box.innerHTML = HOW_BOQ() + `<div id="reconBox"></div>` + B.workbooks.map((wb, wi) => {
    if (wb.error) return `<div class="card">${UI.error(`${wb.workbook}: ${wb.error}`)}</div>`;
    const f = wb.findings.filter((x) => (!state.boqSev || x.severity === state.boqSev) && (!state.boqQ || (x.title + x.sheet + x.description).toLowerCase().includes(state.boqQ)));
    const sev = (s) => wb.findings.filter((x) => x.severity === s).length;
    const rc = wb.recap;
    return `<div class="card"><div class="row between wrap gap"><div><h3>💰 BOQ & cost audit – ${esc(wb.workbook)}</h3>
        <p class="muted small" style="margin:0">Quantity × Rate, block totals, recapitulation and percentage lines recomputed from the saved cell values. Rates are not judged.</p></div></div>
      <div class="kpis mt"><div class="kpi"><span class="kn">${wb.totals.sheets}</span><span class="kl">BOQ sheets</span><span class="ks">with Qty / Rate / Amount columns</span></div>
        <div class="kpi"><span class="kn">${wb.totals.items}</span><span class="kl">Items read</span><span class="ks">${wb.totals.items_checked} with Qty × Rate checked</span></div>
        <div class="kpi accent"><span class="kn">${wb.findings.filter((x) => x.kind === "arithmetic").length}</span><span class="kl">Arithmetic errors</span><span class="ks">amount ≠ quantity × rate</span></div>
        <div class="kpi ${sev("Potential Error") ? "bad" : ""}"><span class="kn">${sev("Potential Error")}</span><span class="kl">Potential errors</span><span class="ks">broken totals, #REF!, missing rates</span></div>
        <div class="kpi ${sev("Manual Review Required") + sev("Potential Discrepancy") ? "warn" : ""}"><span class="kn">${sev("Manual Review Required") + sev("Potential Discrepancy")}</span><span class="kl">To verify</span><span class="ks">units, blanks, repeats, labels</span></div></div>
      ${limitsBox(B.limits)}</div>
    ${rc ? `<div class="card"><h3>Recapitulation – ${esc(rc.sheet)}</h3><div class="dt-wrap"><table class="dt"><thead><tr><th>Line</th><th class="num">Stated (Rs.)</th><th class="num">Recalculated</th><th>Method</th><th>Result</th></tr></thead><tbody>
      ${rc.checks.map((c) => `<tr><td>${esc(c.description)}<div class="small muted">row ${c.row}</div></td><td class="num">${num(c.stated)}</td><td class="num">${num(c.recalculated)}</td><td class="small">${esc(c.method)}</td>
        <td>${stTag(c.status || (c.ok ? "Match" : "Potential Error"))}</td></tr>`).join("")}</tbody></table></div>
      <h4 class="mt">Recap line ↔ abstract sheet total</h4><div class="dt-wrap"><table class="dt"><thead><tr><th>Sub-estimate</th><th class="num">Recap (Rs.)</th><th>Abstract sheet</th><th class="num">Sheet total</th><th>Result</th></tr></thead><tbody>
      ${rc.links.map((l) => `<tr><td>${esc(l.no)} – ${esc(l.description.replace(/^Sub Estimate No\.?\s*\S+\s*:?\s*/i, ""))}</td><td class="num">${num(l.amount)}</td><td class="small">${esc(l.sheet || "–")}</td><td class="num">${num(l.sheet_total)}</td>
        <td>${stTag(l.status)}${l.note ? `<div class="small muted">${esc(l.note)}</div>` : ""}</td></tr>`).join("")}</tbody></table></div></div>` : ""}
    <div class="card"><div class="row between wrap gap"><h3 style="margin:0">Findings (${f.length} of ${wb.findings.length})</h3>
      <div class="row gap wrap"><input type="search" id="boqQ${wi}" placeholder="Filter by sheet, item or text" value="${esc(state.boqQ)}" aria-label="Filter findings">
      <select id="boqS${wi}" aria-label="Severity"><option value="">All severities</option>${["Potential Error", "Potential Discrepancy", "Manual Review Required"].map((s) => `<option ${state.boqSev === s ? "selected" : ""}>${s}</option>`).join("")}</select></div></div>
      ${f.length ? `<div class="dt-wrap mt"><table class="dt"><thead><tr><th>ID</th><th>Finding</th><th>Where</th><th class="num">Original</th><th class="num">Recalculated</th><th class="num">Difference</th><th>Method</th><th>Suggested action</th><th>Review</th></tr></thead><tbody>
      ${f.map((x) => `<tr><td class="nowrap">${esc(x.id)}<div>${stTag(x.severity)}</div></td><td><b>${esc(x.title)}</b>${x.description ? `<div class="small muted">${esc(x.item_no ? "Item " + x.item_no + " – " : "")}${esc(x.description.slice(0, 120))}</div>` : ""}</td>
        <td class="small nowrap">${esc(x.sheet)}${x.row ? ` · row ${x.row}` : ""}${x.unit ? `<div class="muted">unit ${esc(x.unit)}</div>` : ""}</td>
        <td class="num">${num(x.original)}</td><td class="num">${num(x.recalculated)}</td><td class="num">${num(x.difference)}</td><td class="small">${esc(x.method || "")}</td><td class="small">${esc(x.action || "")}</td>
        <td>${reviewTag(x.review)}${x.review?.assigned_name ? `<div class="small muted">assigned: ${esc(x.review.assigned_name)}</div>` : ""}${B.can_review ? `<div class="mt"><button class="btn ghost small" data-rv="${esc(wb.workbook + "|" + x.key)}" data-l="${esc(x.id + " " + x.title)}">Review</button></div>` : ""}</td></tr>`).join("")}
      </tbody></table></div>` : `<p class="muted small mt">${wb.findings.length ? "No finding matches the filter." : "No arithmetic or consistency problem was found in the BOQ sheets."}</p>`}</div>
    <div class="card"><details><summary><b>All ${wb.items.length} items read</b> <span class="small muted">(item, quantity, rate, amount and the recalculated amount)</span></summary>
      <div class="dt-wrap mt"><table class="dt"><thead><tr><th>Sheet · row</th><th>No.</th><th>Description</th><th>Reference</th><th class="num">Qty</th><th>Unit</th><th class="num">Rate</th><th class="num">Amount</th><th class="num">Qty × Rate</th></tr></thead><tbody>
      ${wb.items.map((it) => `<tr class="${it.issues.length ? "warn-row" : ""}"><td class="small nowrap">${esc(it.sheet)} · ${it.row}</td><td>${esc(it.no)}</td><td class="small">${esc(it.description.slice(0, 110))}</td><td class="small">${esc(it.reference)}</td>
        <td class="num">${num(it.qty, 3)}</td><td class="small">${esc(it.qty_unit)}${it.rate_unit && it.rate_unit !== it.qty_unit ? ` / ${esc(it.rate_unit)}` : ""}</td><td class="num">${num(it.rate)}</td><td class="num">${it.issues.includes("amount_error") ? `<span class="err-text">#REF!</span>` : num(it.amount)}</td><td class="num">${num(it.recalculated)}</td></tr>`).join("")}
      </tbody></table></div></details></div>`;
  }).join("");
  B.workbooks.forEach((_wb, wi) => {
    const q = $(`#boqQ${wi}`), s = $(`#boqS${wi}`);
    if (q) q.oninput = () => { state.boqQ = q.value.trim().toLowerCase(); clearTimeout(state.boqT); state.boqT = setTimeout(() => { renderBoq(); const n = $(`#boqQ${wi}`); n.focus(); n.setSelectionRange(n.value.length, n.value.length); }, 250); };
    if (s) s.onchange = () => { state.boqSev = s.value; renderBoq(); };
  });
  $$("[data-rv]", box).forEach((b) => (b.onclick = () => itemReviewDialog(state.rid, "boq", b.dataset.rv, b.dataset.l,
    [["confirmed", "Confirmed – it is a real problem"], ["rejected", "Rejected – not a problem"], ["uncertain", "Uncertain – needs more information"], ["assigned", "Assign to a colleague"], ["reopened", "Reopen (clear my decision)"]], () => renderBoq(true))));
  renderRecon(force);
}

/* DPR <-> BOQ reconciliation (sub-estimate amounts and item quantities) */
const RECON_TAG = { "Match": "ok", "Amount differs": "bad", "Quantity differs": "bad", "Needs human review": "warn" };
async function renderRecon(force) {
  const box = $("#reconBox"), rid = state.rid;
  if (!box) return;
  if (force || state.reconFor !== rid) {
    box.innerHTML = `<div class="card">${UI.loading("Reconciling the DPR report with the BOQ workbook…")}</div>`;
    try { state.recon = await api(`/api/runs/${rid}/reconciliation`); state.reconFor = rid; }
    catch (e) { box.innerHTML = `<div class="card">${UI.error("Could not load the reconciliation: " + e.message, "rcRetry")}</div>`; $("#rcRetry") && ($("#rcRetry").onclick = () => renderRecon(true)); return; }
    if (state.rid !== rid || !$("#reconBox")) return;
  }
  const R = state.recon, S = R.summary;
  const row = (r) => `<tr><td class="nowrap"><b>${esc(r.item)}</b><div class="small muted">${esc(r.level)}</div></td>
      <td class="small">${esc((r.description || "").slice(0, 110))}${r.boq_description && r.level === "item" ? `<div class="muted">BOQ: ${esc(r.boq_description.slice(0, 90))}</div>` : ""}</td>
      <td class="small">${esc(r.unit || "")}</td><td class="num">${num(r.dpr_qty)}</td><td class="num">${num(r.boq_qty)}</td><td class="num">${num(r.difference)}</td>
      <td class="num">${r.pct == null ? "–" : (r.pct > 0 ? "+" : "") + r.pct + " %"}</td>
      <td class="small">${esc(r.dpr_source || "–")}<div class="muted">${esc(r.boq_source || "–")}</div></td>
      <td class="num">${r.confidence == null ? "–" : Math.round(r.confidence * 100) + " %"}</td>
      <td><span class="tag ${RECON_TAG[r.status] || "warn"}">${esc(r.status)}</span>${r.reason ? `<div class="small muted">${esc(r.reason)}</div>` : ""}
        ${(r.candidates || []).length && r.status === "Needs human review" ? `<div class="small muted">Candidates: ${r.candidates.map((c) => `${esc(c.sheet)} row ${c.row} (${Math.round(c.score * 100)} %)`).join(", ")}</div>` : ""}</td>
      <td>${reviewTag(r.review)}${R.can_review ? `<div class="mt"><button class="btn ghost small" data-rc="${esc(r.key)}" data-l="${esc(r.item + " – " + r.status)}">Review</button></div>` : ""}</td></tr>`;
  const se = R.rows.filter((r) => r.level === "sub-estimate"), it = R.rows.filter((r) => r.level === "item");
  const head = `<thead><tr><th>Item</th><th>Description</th><th>Unit</th><th class="num">DPR</th><th class="num">BOQ</th><th class="num">Difference (BOQ − DPR)</th><th class="num">%</th><th>Source (DPR / BOQ)</th><th class="num">Match confidence</th><th>Result</th><th>Review</th></tr></thead>`;
  box.innerHTML = `<div class="card"><h3>🔗 DPR report ↔ BOQ workbook reconciliation</h3>
    <p class="muted small" style="margin:0">Cost-summary amounts and item quantities stated in the report, compared with the workbook. Uncertain matches are never decided automatically.</p>
    <div class="kpis mt"><div class="kpi"><span class="kn">${S.subestimates}</span><span class="kl">Sub-estimates compared</span><span class="ks">report cost summary ↔ workbook recap</span></div>
      <div class="kpi"><span class="kn">${S.items}</span><span class="kl">Items compared</span><span class="ks">report quantity table ↔ BOQ items</span></div>
      <div class="kpi"><span class="kn">${S.match}</span><span class="kl">Match</span><span class="ks">within tolerance</span></div>
      <div class="kpi ${S.differs ? "bad" : ""}"><span class="kn">${S.differs}</span><span class="kl">Differ</span><span class="ks">amount or quantity</span></div>
      <div class="kpi ${S.needs_review + S.one_side_only ? "warn" : ""}"><span class="kn">${S.needs_review + S.one_side_only}</span><span class="kl">For an officer</span><span class="ks">uncertain match or one side only</span></div></div>
    ${R.not_available.length ? `<div class="alert warn mt">${R.not_available.map(esc).join("<br>")}</div>` : ""}
    ${se.length ? `<h4 class="mt">Sub-estimate amounts (Rs.)</h4><div class="dt-wrap"><table class="dt">${head}<tbody>${se.map(row).join("")}</tbody></table></div>` : ""}
    ${it.length ? `<h4 class="mt">Item quantities</h4><div class="dt-wrap"><table class="dt">${head}<tbody>${it.map(row).join("")}</tbody></table></div>` : ""}
    <details class="mt"><summary class="small"><b>Method and limits</b></summary><ul class="small">${R.method.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></details></div>`;
  $$("[data-rc]", box).forEach((b) => (b.onclick = () => itemReviewDialog(state.rid, "recon", b.dataset.rc, b.dataset.l,
    [["confirmed", "Confirmed – the difference is real"], ["rejected", "Rejected – not a real difference / wrong match"], ["uncertain", "Uncertain – needs more information"], ["assigned", "Assign to a colleague"], ["reopened", "Reopen (clear my decision)"]], () => renderRecon(true))));
}

/* ================================================================ GIS */
const GIS_CAT_ORDER = ["project_limit", "bridge", "culvert", "structure", "survey", "chainage", "location"];
const COORD_TAG = { "Engineer-verified": "ok", "Extracted from document": "info", "Imported GIS": "navy", "Rejected by engineer": "bad" };
const coordTag = (p) => `<span class="tag ${COORD_TAG[p.coord_status] || ""}">${esc(p.coord_status)}</span>${p.needs_verification ? ` <span class="tag warn">Requires verification</span>` : ""}`;
state.gisUi = state.gisUi || { filter: null, show: { markers: true, labels: true, alignment: true, ref: true, names: false }, base: "road" };

function gisPointMeta(p, G) {
  const cat = G.categories[p.category] || p.category;
  p.short = shortName(p);
  p.aria = `${p.name} – ${cat}${p.chainage != null ? ", chainage " + kmFmt(p.chainage) : ""}, ${p.coord_status}${p.needs_verification ? ", requires verification" : ""}`;
  return p;
}

async function renderGis(force) {
  const box = $("#gisBox"), rid = state.rid;
  if (force || state.gisFor !== rid) {
    box.innerHTML = `<div class="card">${UI.loading("Collecting locations stated in the documents and imported GIS data…")}</div>`;
    try { state.gis = await api(`/api/runs/${rid}/gis`); state.gisFor = rid; }
    catch (e) { box.innerHTML = `<div class="card">${UI.error("Could not load the GIS view: " + e.message, "gisRetry")}</div>`; $("#gisRetry") && ($("#gisRetry").onclick = () => renderGis(true)); return; }
    if (state.rid !== rid) return;
  }
  const G = state.gis, U = state.gisUi;
  const pts = G.points.map((p) => gisPointMeta(p, G));
  const A = G.alignment, lines = A.lines.filter((l) => l.status !== "Rejected by engineer");
  const used = lines.find((l) => l.used_for_checks);
  const cats = GIS_CAT_ORDER.filter((c) => pts.some((p) => p.category === c));
  if (!U.filter || U.filterFor !== state.rid) { U.filter = new Set(cats); U.known = new Set(cats); U.filterFor = state.rid; }
  for (const c of cats) if (!U.known.has(c)) { U.known.add(c); U.filter.add(c); }       // a type that appears after an import starts visible
  const nCheck = G.checks.filter((c) => c.status === "Check").length;
  const st = pts.find((p) => p.name === "Project start" && p.source === "document"), en = pts.find((p) => p.name === "Project end" && p.source === "document");
  const nDoc = pts.filter((p) => p.source === "document").length, nImp = pts.length - nDoc;
  const iss = G.issues;
  const alignKpi = used ? (used.status === "Engineer-verified alignment" ? "Verified" : "Imported") : "Unavailable";

  box.innerHTML = HOW_GIS() + `<div class="card"><h3>🌐 GIS highway intelligence</h3>
      <p class="muted small" style="margin:0">Locations written in the project documents and verified GIS data imported by an engineer, on a geographic map. Nothing is placed from chainage alone.</p>
      <div class="kpis mt"><div class="kpi"><span class="kn">${nDoc}${nImp ? ` + ${nImp}` : ""}</span><span class="kl">Located records</span><span class="ks">${nImp ? "documents + imported GIS" : "coordinates found in documents"}</span></div>
        <div class="kpi ${used ? "" : "warn"}"><span class="kn">${alignKpi}</span><span class="kl">Highway alignment</span><span class="ks">${used ? esc(kmRange(used)) : "no alignment coordinates"}</span></div>
        <div class="kpi"><span class="kn">${G.limits ? esc(G.limits.join(" – ")) : "–"}</span><span class="kl">Project limits</span><span class="ks">chainage</span></div>
        <div class="kpi ${nCheck ? "warn" : ""}"><span class="kn">${nCheck}</span><span class="kl">Location checks to look at</span><span class="ks">limits, order, corridor, duplicates</span></div>
        <div class="kpi"><span class="kn">${G.unlocated_structures.length}</span><span class="kl">Unlocated structures</span><span class="ks">chainage only – not on the map</span></div></div>
      ${limitsBox(G.notes)}</div>

    <div class="gis-stage" id="gisStage">
      <div class="card gis-mapcard">
        <div class="gis-toolbar" role="toolbar" aria-label="Map controls">
          <div class="seg" role="group" aria-label="Basemap">
            <button class="btn ghost small ${U.base === "road" ? "on" : ""}" data-base="road" aria-pressed="${U.base === "road"}" ${G.map.road ? "" : "disabled title=\"Basemap switched off (DD_MAP_TILES=off)\""}>Road map</button>
            <button class="btn ghost small ${U.base === "satellite" ? "on" : ""}" data-base="satellite" aria-pressed="${U.base === "satellite"}" ${G.map.satellite ? "" : "disabled title=\"Satellite imagery is not configured (set DD_SATELLITE_TILES and its attribution)\""}>Satellite${G.map.satellite ? "" : " (not configured)"}</button>
          </div>
          <div class="seg" role="group" aria-label="Zoom">
            <button class="btn ghost small" id="gmIn" aria-label="Zoom in">+</button><button class="btn ghost small" id="gmOut" aria-label="Zoom out">−</button>
            <button class="btn ghost small" id="gmFit" title="Show the whole project">Whole project</button>
            <button class="btn ghost small" id="gmFull" aria-label="Full screen">⛶ Full screen</button>
          </div>
          <form class="gis-search" id="gmSearch" role="search"><label class="sr-only" for="gmQ">Search by chainage or structure ID</label>
            <input id="gmQ" placeholder="Chainage (145+200) or structure ID / name" autocomplete="off" value="${esc(U.q || "")}"><button class="btn secondary small" type="submit">Find</button></form>
        </div>
        <div class="gis-toggles small">
          <span class="muted">Show:</span>
          ${[["markers", "Markers"], ["labels", "Chainage labels"], ["names", "Names"], ["alignment", "Highway alignment"], ["ref", "Start–end reference line"]].map(([k, l]) =>
            `<label class="check"><input type="checkbox" data-show="${k}" ${U.show[k] !== false ? "checked" : ""} ${k === "alignment" && !lines.length ? "disabled" : ""} ${k === "ref" && (!(st && en) || used) ? "disabled title=\"Shown only when no alignment is available\"" : ""}> ${l}</label>`).join("")}
          <span class="muted" style="margin-left:8px">Types:</span>
          ${cats.map((c) => `<label class="check">${gmLegendIcon(c)}<input type="checkbox" data-cat="${c}" ${U.filter.has(c) ? "checked" : ""}> ${esc(G.categories[c])} (${pts.filter((p) => p.category === c).length})</label>`).join("")}
        </div>
        <div id="gmSearchOut" class="small" aria-live="polite"></div>
        <div class="gis-mapwrap">
          <div id="gisMap" aria-label="Map of the project: ${pts.length} located records. Use arrow keys to pan and plus or minus to zoom; Tab moves between markers."></div>
          ${used ? "" : `<div class="gm-banner small" role="note"><b>Highway alignment unavailable.</b> ${esc(A.message.replace(/^Highway alignment unavailable:\s*/, ""))}
            ${G.can_import ? ` <a href="#gisImport" class="linkish" id="gmToImport">Import verified GIS data</a>` : " An engineer can import verified GIS data (GeoJSON)."}</div>`}
        </div>
        <div class="gis-legend small" aria-label="Legend">
          ${GIS_CAT_ORDER.filter((c) => c !== "location" || cats.includes(c)).map((c) => `<span>${gmLegendIcon(c)}${esc(G.categories[c])}</span>`).join("")}
          <span>${gmLegendIcon("survey", "needs")}Requires verification</span>
          <span>${gmLegendIcon("survey", "verified")}Engineer-verified</span>
          <span><i class="lg-line imported"></i>Imported alignment</span><span><i class="lg-line verified"></i>Engineer-verified alignment</span>
          <span><i class="lg-line ref"></i>Start–end reference (not the road)</span>
        </div>
        <p class="small muted" style="margin:6px 0 0">${esc(G.map.note)}</p>
      </div>
      <div class="card gis-panel" id="gisSel" tabindex="-1"><p class="muted small">Select a marker on the map, or a row in the records below, to see its details, source document and linked records.</p></div>
    </div>

    <div class="card"><h3>Location records</h3>
      <p class="small muted" style="margin:0 0 8px">Every located record, whether or not the map can be shown.</p>
      <div class="dt-wrap"><table class="dt" id="gisRecords"><thead><tr><th>ID / name</th><th>Type</th><th>Latitude, longitude</th><th>Chainage</th><th>Coordinates</th><th>Source</th><th>Review</th></tr></thead><tbody>
      ${pts.map((p) => `<tr data-key="${esc(p.key)}" tabindex="0" class="clickable"><td><b>${esc(p.structure_id || p.short)}</b><div class="small muted">${esc(p.name)}</div></td>
        <td class="small">${esc(G.categories[p.category])}${p.source === "imported" && !p.type_verified && ["bridge", "culvert", "structure"].includes(p.category) ? `<div class="muted">as stated in the file</div>` : ""}</td>
        <td class="small mono">${p.lat.toFixed(6)}, ${p.lon.toFixed(6)}</td><td>${p.chainage != null ? esc(kmFmt(p.chainage)) : "–"}</td><td>${coordTag(p)}</td>
        <td class="small">${p.source === "document" ? evBtn(p.doc, p.page, p.lat.toFixed(4)) : `Imported: ${esc(p.layer)}`}</td><td>${reviewTag(p.review)}</td></tr>`).join("") || `<tr><td colspan="7" class="muted">No located records.</td></tr>`}
      </tbody></table></div></div>

    <div class="card"><h3>Location checks</h3><div class="dt-wrap"><table class="dt"><thead><tr><th>Check</th><th>Location</th><th>Result</th><th>Detail</th><th>Suggested action</th></tr></thead><tbody>
      ${G.checks.map((c) => `<tr ${c.key ? `data-key="${esc(c.key)}" class="clickable" tabindex="0"` : ""}><td>${esc(c.check)}</td><td>${esc(c.point)}</td><td>${stTag(c.status)}</td><td class="small">${esc(c.detail)}</td><td class="small">${esc(c.action || "–")}</td></tr>`).join("")}</tbody></table></div>
      <p class="small muted mt">${used ? "Distances are measured to the imported alignment." : "Without an alignment, the order check compares each point's position along the straight start→end direction with its chainage. Roads curve, so this is a prompt to check, not proof of an error."}</p></div>

    <div class="card"><h3>Coordinate data validation</h3>
      <div class="kpis"><div class="kpi ${iss.missing_coordinates ? "warn" : ""}"><span class="kn">${iss.missing_coordinates}</span><span class="kl">Missing coordinates</span><span class="ks">Schedule B structures – chainage only</span></div>
        <div class="kpi ${iss.invalid.length ? "warn" : ""}"><span class="kn">${iss.invalid.length}</span><span class="kl">Invalid coordinates</span><span class="ks">in the documents – not placed</span></div>
        <div class="kpi"><span class="kn">${iss.repeated.length}</span><span class="kl">Repeated statements</span><span class="ks">same coordinates stated again</span></div>
        <div class="kpi ${iss.rejected_features.length ? "warn" : ""}"><span class="kn">${iss.rejected_features.length}</span><span class="kl">Refused GIS features</span><span class="ks">from imported files</span></div></div>
      ${iss.invalid.length ? `<h4>Invalid coordinates in the documents</h4><div class="dt-wrap"><table class="dt"><thead><tr><th>Text</th><th>Problem</th><th>Source</th></tr></thead><tbody>
        ${iss.invalid.map((x) => `<tr><td class="mono small">${esc(x.text)}</td><td class="small">${esc(x.reason)}</td><td>${evBtn(x.doc, x.page, x.text)}</td></tr>`).join("")}</tbody></table></div>` : ""}
      ${iss.repeated.length ? `<h4>Same coordinates stated again</h4><div class="dt-wrap"><table class="dt"><thead><tr><th>Coordinates</th><th>Stated again in</th></tr></thead><tbody>
        ${iss.repeated.map((x) => `<tr><td class="mono small">${x.lat.toFixed(6)}, ${x.lon.toFixed(6)}</td><td>${evBtn(x.doc, x.page, x.text)}</td></tr>`).join("")}</tbody></table></div>
        <p class="small muted">Each place is shown once on the map; repeats are listed so that a different value elsewhere would be noticed.</p>` : ""}
      ${iss.rejected_features.length ? `<h4>Features refused from imported files</h4><div class="dt-wrap"><table class="dt"><thead><tr><th>File</th><th>Feature</th><th>Reason</th></tr></thead><tbody>
        ${iss.rejected_features.map((x) => `<tr><td class="small">${esc(x.layer)}</td><td class="small">#${x.index}${x.name ? " – " + esc(x.name) : ""}</td><td class="small">${esc(x.reason)}</td></tr>`).join("")}</tbody></table></div>` : ""}
      ${!iss.invalid.length && !iss.repeated.length && !iss.rejected_features.length ? `<p class="small muted mt">No invalid, repeated or refused coordinates. Missing coordinates are listed under "Unlocated structures".</p>` : ""}
    </div>

    <div class="card"><details><summary><b>${G.unlocated_structures.length} unlocated structures</b> <span class="small muted">(Schedule B – chainage and source page; no coordinates in the documents or imported data)</span></summary>
      <div class="dt-wrap mt"><table class="dt"><thead><tr><th>Structure</th><th>Chainage</th><th>Spans</th><th>Source</th></tr></thead><tbody>
      ${G.unlocated_structures.map((s) => `<tr><td>${esc(s.kind.replace(/_/g, " ").toLowerCase())}</td><td>${esc(s.chainage)}</td><td>${esc(s.spans || "–")}</td><td>${evBtn(s.doc, s.page, s.chainage)}</td></tr>`).join("")}
      </tbody></table></div></details></div>

    ${gisImportCard(G)}`;

  wireEvLinks(box);
  /* the map */
  const baseCfg = () => (U.base === "satellite" && G.map.satellite ? { ...G.map.satellite, kind: "satellite" } : G.map.road ? { ...G.map.road, kind: "road" } : null);
  if (state.gisMap) state.gisMap.destroy();
  const map = (state.gisMap = new GisMap($("#gisMap"), { base: baseCfg(), onSelect: (k) => sel(k, false) }));
  const lineData = U.show.alignment !== false ? lines.map((l) => ({ parts: l.parts, verified: l.status === "Engineer-verified alignment", title: `${l.name} – ${l.status} (${l.layer})` })) : [];
  const draw = () => map.setData({ points: pts, lines: lineData, ref: st && en && !used ? [st, en] : null, show: U.show, filter: U.filter, selected: state.gisSel });
  map.setData({ points: pts, lines: lineData, ref: st && en && !used ? [st, en] : null, show: U.show, filter: U.filter, selected: state.gisSel });
  map.fit(G.bbox);
  /* controls */
  $$("[data-base]", box).forEach((b) => (b.onclick = () => { U.base = b.dataset.base; $$("[data-base]", box).forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); }); map.setBase(baseCfg()); }));
  $("#gmIn").onclick = () => map.zoomAt(map.z + 1);
  $("#gmOut").onclick = () => map.zoomAt(map.z - 1);
  $("#gmFit").onclick = () => map.fit(G.bbox);
  $("#gmFull").onclick = () => {
    const stg = $("#gisStage");
    if (document.fullscreenElement) document.exitFullscreen();
    else if (stg.requestFullscreen) stg.requestFullscreen().catch(() => toast("Full screen is not available here", "error"));
  };
  document.onfullscreenchange = () => { const b = $("#gmFull"); if (b) b.textContent = document.fullscreenElement ? "✕ Exit full screen" : "⛶ Full screen"; map.render(); };
  $$("[data-show]", box).forEach((c) => (c.onchange = () => {
    U.show[c.dataset.show] = c.checked;
    if (c.dataset.show === "alignment") lineData.splice(0, lineData.length, ...(c.checked ? lines.map((l) => ({ parts: l.parts, verified: l.status === "Engineer-verified alignment", title: `${l.name} – ${l.status} (${l.layer})` })) : []));
    draw();
  }));
  $$("[data-cat]", box).forEach((c) => (c.onchange = () => { c.checked ? U.filter.add(c.dataset.cat) : U.filter.delete(c.dataset.cat); draw(); }));
  $("#gmToImport") && ($("#gmToImport").onclick = (e) => { e.preventDefault(); $("#gisImport").scrollIntoView({ behavior: REDUCED ? "auto" : "smooth" }); $("#giFile") && $("#giFile").focus(); });
  $("#gmSearch").onsubmit = (e) => { e.preventDefault(); U.q = $("#gmQ").value.trim(); gisSearch(U.q, pts, G, sel); };
  $$("tr[data-key]", box).forEach((tr) => { tr.onclick = (e) => { if (!e.target.closest("button,a")) sel(tr.dataset.key, true); }; tr.onkeydown = (e) => { if (e.key === "Enter") sel(tr.dataset.key, true); }; });
  wireGisImport(G);

  async function sel(key, zoom) {
    const p = pts.find((x) => x.key === key);
    if (!p) return;
    state.gisSel = key;
    if (!U.filter.has(p.category)) { U.filter.add(p.category); const cb = $(`[data-cat="${p.category}"]`, box); if (cb) cb.checked = true; }
    if (zoom) { map.centerOn(p.lat, p.lon, Math.max(map.z, 13)); $("#gisMap").scrollIntoView({ block: "nearest", behavior: REDUCED ? "auto" : "smooth" }); }
    draw();
    const checks = G.checks.filter((c) => c.key === key);
    const panel = $("#gisSel");
    const runMeta = state.res && state.res.run ? state.res.run : {};
    const sid = p.structure_id || (/^([A-Z]{2,5}-?\d{0,3})\b/.exec(p.name) || [])[1] || "";
    panel.innerHTML = `<div class="spread"><h3 style="margin:0">${esc(p.name)}</h3><button class="btn ghost small" id="gisZoom">Zoom to</button></div>
      <div class="mt-s">${coordTag(p)}</div>
      <dl class="kv-grid mt">
        <dt>Structure ID</dt><dd>${sid ? esc(sid) : `<span class="muted">not stated in the source</span>`}</dd>
        <dt>Name</dt><dd>${esc(p.name)}</dd>
        <dt>Type</dt><dd>${esc(G.categories[p.category])}<div class="small muted">${esc(p.type_basis || "")}${p.type_stated ? ` – “${esc(p.type_stated)}”` : ""}</div></dd>
        <dt>Latitude, longitude</dt><dd class="mono">${p.lat.toFixed(6)}° N, ${p.lon.toFixed(6)}° E</dd>
        <dt>Chainage</dt><dd>${p.chainage != null ? esc(kmFmt(p.chainage)) + `<div class="small muted">${esc(p.chainage_source || "")}</div>` : `<span class="muted">not stated with these coordinates</span>`}</dd>
        <dt>Project</dt><dd>${esc(runMeta.project_name || runMeta.project_code || (App.projects || []).find((x) => x.id === runMeta.project_id)?.name || "–")}</dd>
        <dt>Source</dt><dd>${p.source === "document" ? `${evBtn(p.doc, p.page, p.lat.toFixed(4))}<div class="small muted">${esc(p.method)}</div>`
          : `Imported GIS file <b>${esc(p.layer)}</b>, feature #${p.feature_index}<div class="small muted">${esc(p.source_note)}</div>
             <a class="linkish small" href="/api/runs/${state.rid}/gis/layers/${p.layer_id}/file">Download the original file</a>`}</dd>
        <dt>Page / table</dt><dd id="gisSrcPg">${p.source === "document" ? `Page ${p.page}${/table/.test(p.method) ? " – table row" : " – text"}` : "–"}</dd>
        <dt>DPR chapter</dt><dd id="gisChap"><span class="muted">loading…</span></dd>
        ${p.snippet ? `<dt>Text</dt><dd class="small pre-wrap">${esc(p.snippet)}</dd>` : ""}
        ${p.alignment_offset_km != null ? `<dt>From alignment</dt><dd>${p.alignment_offset_km} km</dd>` : ""}
        <dt>Engineer review</dt><dd>${reviewTag(p.review)}${(p.review?.history || []).length > 1 ? `<div class="small muted">${p.review.history.length} decisions recorded</div>` : ""}</dd></dl>
      ${checks.map((c) => `<div class="alert warn small mt">${esc(c.check)}: ${esc(c.detail)}</div>`).join("")}
      <div class="row gap wrap mt">${G.can_review ? `<button class="btn ghost small" id="gisRv">Review this location</button>` : ""}
        ${p.source === "document" ? `<button class="btn secondary small" data-open="${esc(p.doc)}" data-page="${p.page}" data-val="${esc(p.lat.toFixed(4))}">Open source document ↗</button>` : ""}</div>
      <div id="gisRel" class="mt">${UI.loading("Finding linked drawings, schedules, findings and costs…")}</div>`;
    wireEvLinks(panel);
    $("#gisZoom").onclick = () => map.centerOn(p.lat, p.lon, Math.max(map.z, 14));
    if ($("#gisRv")) $("#gisRv").onclick = () => itemReviewDialog(state.rid, "geo", p.key, p.name,
      [["confirmed", p.source === "imported" ? "Confirmed – position, type and chainage verified" : "Confirmed – coordinates and chainage are right"], ["rejected", "Rejected – location is wrong"], ["uncertain", "Uncertain – needs verification"], ["reopened", "Reopen"]], () => renderGis(true));
    if (matchMedia("(max-width: 860px)").matches && zoom === false) panel.scrollIntoView({ block: "start", behavior: REDUCED ? "auto" : "smooth" });
    let R;
    try { R = await api(`/api/runs/${state.rid}/gis/related?key=${enc(key)}`); }
    catch (e) { if (state.gisSel === key && $("#gisRel")) { $("#gisRel").innerHTML = UI.error("Could not load linked records: " + e.message); $("#gisChap").textContent = "–"; } return; }
    if (state.gisSel !== key || !$("#gisRel")) return;
    $("#gisChap").innerHTML = R.source && R.source.chapter ? esc(R.source.chapter) : `<span class="muted">${p.source === "document" ? "no chapter heading for this page in the PDF outline" : "–"}</span>`;
    $("#gisRel").innerHTML = gisRelatedHtml(R, p);
    wireEvLinks($("#gisRel"));
  }
  if (state.gisSel && pts.some((p) => p.key === state.gisSel)) sel(state.gisSel, false);
}

const kmRange = (l) => (l.chainage_from != null && l.chainage_to != null ? `${kmFmt(l.chainage_from)} – ${kmFmt(l.chainage_to)}` : `${l.length_km} km long`);

function gisSearch(q, pts, G, sel) {
  const out = $("#gmSearchOut");
  if (!q) { out.textContent = ""; return; }
  const m = /^(?:km\s*)?(\d{1,3})\s*\+\s*(\d{1,3})$/i.exec(q) || /^(?:km\s*)?(\d{1,3})(?:\.(\d{1,3}))$/i.exec(q);
  if (m) {
    const ch = +m[1] + +(m[2] || "0").padEnd(3, "0") / 1000;
    const withCh = pts.filter((p) => p.chainage != null);
    const near = withCh.sort((a, b) => Math.abs(a.chainage - ch) - Math.abs(b.chainage - ch))[0];
    const sb = G.unlocated_structures.filter((s) => { const k = /(\d+)\+(\d{3})/.exec(s.chainage); return k && Math.abs(+k[1] + +k[2] / 1000 - ch) <= 0.1; });
    const sbTxt = sb.length ? ` Schedule B lists ${sb.map((s) => `${esc(s.kind.replace(/_/g, " ").toLowerCase())} at ${esc(s.chainage)}`).slice(0, 4).join(", ")}${sb.length > 4 ? "…" : ""} near this chainage, without coordinates.` : "";
    if (near && Math.abs(near.chainage - ch) <= 0.1) {
      out.innerHTML = `Found <b>${esc(near.name)}</b> at ${esc(kmFmt(near.chainage))}.${sbTxt}`;
      sel(near.key, true);
    } else {
      out.innerHTML = `<span class="tag warn">No located record at ${esc(kmFmt(ch))}</span> ${near ? `Nearest located record: <button class="linkish" id="gmNear">${esc(near.name)} at ${esc(kmFmt(near.chainage))}</button> (${Math.round(Math.abs(near.chainage - ch) * 1000).toLocaleString("en-IN")} m of chainage away).` : ""}
        Positions are never estimated from chainage.${sbTxt}`;
      $("#gmNear") && ($("#gmNear").onclick = () => sel(near.key, true));
    }
    return;
  }
  const ql = q.toLowerCase();
  const hits = pts.filter((p) => (p.structure_id || "").toLowerCase() === ql || p.name.toLowerCase().includes(ql) || (p.structure_id || "").toLowerCase().includes(ql));
  if (!hits.length) { out.innerHTML = `<span class="tag warn">No location named “${esc(q)}”</span> Try a chainage such as 145+200.`; return; }
  out.innerHTML = hits.length === 1 ? `Found <b>${esc(hits[0].name)}</b>.` : `${hits.length} matches: ${hits.slice(0, 8).map((p, i) => `<button class="linkish" data-hit="${i}">${esc(p.name)}</button>`).join(", ")}`;
  $$("[data-hit]", out).forEach((b) => (b.onclick = () => sel(hits[+b.dataset.hit].key, true)));
  sel(hits[0].key, true);
}

function gisRelatedHtml(R, p) {
  const rid = state.rid, w = `within ${R.window_m} m of ${R.chainage != null ? kmFmt(R.chainage) : ""}`;
  if (R.chainage == null) return `<div class="alert small">${esc(R.note)}</div>${gisNavLinks(rid)}`;
  const sec = (title, body, link) => `<div class="rel-sec"><div class="spread"><b class="small">${title}</b>${link || ""}</div>${body}</div>`;
  const none = (txt) => `<p class="small muted" style="margin:2px 0 0">${txt}</p>`;
  const tab = (t, l) => `<a class="linkish small" href="#/runs/${rid}${t ? "/" + t : ""}">${l} →</a>`;
  const sb = (R.schedule_b || []);
  return `<h4 style="margin:6px 0">Linked records <span class="small muted">(${esc(w)})</span></h4>
    ${sec("Technical schedule (Schedule B)", sb.length ? `<ul class="rel-list">${sb.map((s) => `<li><b>${esc(s.kind.replace(/_/g, " ").toLowerCase())}</b> at ${esc(s.chainage)}${s.spans ? ` · spans ${esc(s.spans)}` : ""}${s.width ? ` · width ${s.width} m` : ""}${s.clearance ? ` · clearance ${s.clearance} m` : ""}
        ${evBtn(s.doc, s.page, s.chainage)}${s.chapter ? `<div class="small muted">${esc(s.chapter)}</div>` : ""}</li>`).join("")}</ul>` : none("No Schedule B structure at this chainage."), tab("data", "Extracted data"))}
    ${(R.tcs || []).length || (R.stretches || []).length ? sec("Cross-section (TCS) and service / slip roads", `<ul class="rel-list">${(R.tcs || []).map((t) => `<li><b>${esc(t.tcs)}</b> ${esc(t.from)}–${esc(t.to)}: ${esc(t.desc || "")} ${evBtn(t.doc, t.page, t.from)}</li>`).join("")}
        ${(R.stretches || []).map((t) => `<li>${esc((t.kind || "").replace(/_/g, " ").toLowerCase())} ${esc(t.from)}–${esc(t.to)}${t.tcs ? " · " + esc(t.tcs) : ""} ${evBtn(t.doc, t.page, t.from)}</li>`).join("")}</ul>`) : ""}
    ${(R.dpr_structures || []).length ? sec("DPR main report – structures table", `<ul class="rel-list">${R.dpr_structures.map((s) => `<li>${esc(s.kind.replace(/_/g, " ").toLowerCase())} at ${esc(s.chainage)} ${evBtn(s.doc, s.page, s.chainage)}</li>`).join("")}</ul>`) : ""}
    ${sec("Drawings", R.drawings_error ? none("Drawing intelligence is not available for this analysis.") : (R.drawings || []).length ? `<ul class="rel-list">${R.drawings.map((d) => `<li>${esc(d.drawing_no || "Sheet")} ${esc(d.title)} ${evBtn(d.doc, d.page)}</li>`).join("")}</ul>` : none("No drawing sheet names this chainage."), tab("dwg", "Drawing intelligence"))}
    ${sec("Observations", (R.observations || []).length ? `<ul class="rel-list">${R.observations.map((o) => `<li>${UI.sevBadge(o.severity)} <a class="linkish" href="#/runs/${rid}/${esc(o.id)}">${esc(o.id)}</a> ${esc(o.title)}</li>`).join("")}</ul>` : none("No finding mentions this chainage."), tab("", "All findings"))}
    ${sec("Cross-document comparison", R.comparison_error ? none("Not available.") : (R.comparison || []).length ? `<ul class="rel-list">${R.comparison.map((c) => `<li>${esc(c.entity)} at ${esc((c.a || c.b).chainage)}: ${stTag(c.status)}${c.diffs.length ? ` <span class="small">${c.diffs.map((d) => `${esc(d.field)} ${esc(String(d.a))} ↔ ${esc(String(d.b))}`).join("; ")}</span>` : ""}</li>`).join("")}</ul>`
      : none(R.comparison_available ? "No compared structure at this chainage." : "Needs Schedule B and the DPR main report."), tab("xdoc", "Comparison"))}
    ${sec("Technical validation", R.validation_error ? none("Not available.") : (R.validation || []).length ? `<ul class="rel-list">${R.validation.map((v) => `<li>${esc(v.group)}: ${esc(v.element)} – ${esc(String(v.value))} <span class="tag ${v.status === "Pass" ? "ok" : v.status === "Unable to Verify" ? "" : "warn"}">${esc(v.status)}</span></li>`).join("")}</ul>` : none("No validation row covers this chainage."), tab("val", "Technical validation"))}
    ${sec("BOQ & cost", R.boq_error ? none("Not available.") : (R.boq || []).length ? `<ul class="rel-list">${R.boq.map((b) => `<li>${esc(b.sheet)} row ${b.row}${b.item_no ? ` · item ${esc(b.item_no)}` : ""}: ${esc(b.description)}${b.quantity != null ? ` · ${num(b.quantity)} ${esc(b.unit || "")}` : ""}</li>`).join("")}</ul>` : none("No BOQ item names this chainage – cost items are usually not split by location."), tab("boq", "BOQ & cost audit"))}
    ${sec("Change impact", (R.changes || []).length ? `<ul class="rel-list">${R.changes.map((c) => `<li>${esc(c.label)}: ${esc(String(c.old ?? "–"))} → ${esc(String(c.new ?? "–"))} ${stTag(c.classification)}</li>`).join("")}</ul>`
      : none(R.changes_against ? "No change at this chainage against the previous analysis." : R.changes_error ? esc(R.changes_error) : "No earlier analysis of this project to compare with."), `<a class="linkish small" href="#/changes">Change impact →</a>`)}
    ${gisNavLinks(rid)}`;
}
const gisNavLinks = (rid) => `<p class="small mt" style="margin-bottom:0"><a class="linkish" href="#/runs/${rid}/docs">Documents of this analysis →</a></p>`;

function gisImportCard(G) {
  const L = G.layers || [];
  return `<div class="card" id="gisImport"><h3>Verified GIS data</h3>
    <p class="small muted" style="margin:0">Import the alignment and structure locations from a verified source (for example the consultant's survey or the approved alignment file), as GeoJSON in WGS84 longitude/latitude. Nothing is re-projected, repaired or snapped: a feature with an invalid position is refused and listed.</p>
    ${L.length ? `<div class="dt-wrap mt"><table class="dt"><thead><tr><th>File</th><th>Source</th><th>Contents</th><th>Status</th><th></th></tr></thead><tbody>
      ${L.map((l) => `<tr><td><b>${esc(l.name)}</b><div class="small muted">${esc(l.uploaded_by || "")} · ${fmtDate(l.uploaded_at)}</div></td><td class="small">${esc(l.source_note)}</td>
        <td class="small">${l.counts.lines} line(s), ${l.counts.points} point(s)${l.counts.rejected ? `, <span class="tag warn">${l.counts.rejected} refused</span>` : ""}${l.warnings.length ? `<details><summary>${l.warnings.length} warning(s)</summary><ul>${l.warnings.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>` : ""}</td>
        <td>${UI.statusTag({ active: "current", replaced: "superseded", withdrawn: "withdrawn" }[l.state] || l.state)}${l.state_note ? `<div class="small muted">${esc(l.state_note)}</div>` : ""}
          ${l.alignment_key ? `<div class="mt-s">${l.alignment_review && l.alignment_review.action ? reviewTag(l.alignment_review) : `<span class="tag info">Alignment not yet verified</span>`}</div>` : ""}</td>
        <td class="row gap wrap"><a class="btn ghost small" href="/api/runs/${state.rid}/gis/layers/${l.id}/file">Download</a>
          ${l.alignment_key && l.state === "active" && G.can_review ? `<button class="btn ghost small" data-verify="${esc(l.alignment_key)}" data-name="${esc(l.name)}">Review alignment</button>` : ""}
          ${l.state === "active" && G.can_import ? `<button class="btn ghost small danger" data-withdraw="${l.id}" data-name="${esc(l.name)}">Withdraw</button>` : ""}</td></tr>`).join("")}
    </tbody></table></div>` : `<div class="mt">${UI.empty("🗺️", "No GIS data imported", "The alignment is shown only from an imported, verified file – survey points are never joined into an assumed road line.")}</div>`}
    ${G.can_import ? `<form id="giForm" class="vform mt" novalidate>
      <label>GeoJSON file (.geojson or .json, up to 5 MB)<input type="file" id="giFile" name="file" accept=".geojson,.json,application/geo+json,application/json" required></label>
      <label>Where the data comes from<textarea name="source_note" rows="2" maxlength="500" required placeholder="e.g. Approved alignment, consultant's topographic survey, drawing NH753B/ALN/01 rev 2"></textarea></label>
      <label class="check"><input type="checkbox" name="declaration" value="yes" required> The coordinates come from a verified source; I have not drawn or estimated them.</label>
      <div class="form-actions"><button class="btn primary" type="submit">Import GIS data</button></div>
      <div id="giOut" aria-live="polite"></div></form>
      <details class="limits"><summary>What the file should contain</summary><ul>
        <li>The alignment as a <b>LineString</b> or <b>MultiLineString</b>; optional properties <code>name</code>, <code>chainage_from</code>, <code>chainage_to</code> (e.g. "116+670").</li>
        <li>Structures and other places as <b>Point</b> features with <code>type</code> (bridge, culvert, VUP, survey, km post, project start / end …), <code>structure_id</code>, <code>name</code>, <code>chainage</code>.</li>
        <li>Coordinates in longitude, latitude order (GeoJSON standard). Files in UTM or another projection are refused.</li>
        <li>A new alignment replaces the previous one (kept in the list as superseded). A structure's type stays "as stated in the file" until an engineer confirms it.</li></ul></details>`
      : `<p class="small muted mt">Only an engineer or administrator can import GIS data.</p>`}</div>`;
}

function wireGisImport(G) {
  const f = $("#giForm");
  if (f) f.onsubmit = async (e) => {
    e.preventDefault();
    const out = $("#giOut"), file = $("#giFile").files[0], note = f.source_note.value.trim();
    if (!file) { out.innerHTML = UI.error("Choose a GeoJSON file."); return; }
    if (note.length < 10) { out.innerHTML = UI.error("Say where the data comes from (at least 10 characters)."); return; }
    if (!f.declaration.checked) { out.innerHTML = UI.error("Confirm that the coordinates come from a verified source."); return; }
    const fd = new FormData(); fd.append("file", file); fd.append("source_note", note); fd.append("declaration", "yes");
    const btn = f.querySelector("button[type=submit]"); btn.disabled = true; out.innerHTML = UI.loading("Checking the file…");
    try {
      const r = await uploadXHR(`/api/runs/${state.rid}/gis/layers`, fd).promise;
      toast(`Imported: ${r.counts.lines} line(s), ${r.counts.points} point(s)${r.counts.rejected ? `, ${r.counts.rejected} refused` : ""}`, r.counts.rejected ? "" : "ok");
      await renderGis(true);
      $("#gisImport") && $("#gisImport").scrollIntoView({ block: "start" });
    } catch (err) { out.innerHTML = UI.error("Not imported: " + err.message); btn.disabled = false; }
  };
  $$("[data-withdraw]").forEach((b) => (b.onclick = () => openDialog("Withdraw GIS data", `<form class="vform" id="wdF" novalidate><p class="small">“${esc(b.dataset.name)}” stays in the list as withdrawn and is no longer shown on the map or used in checks.</p>
      <label>Reason<textarea name="reason" rows="2" maxlength="500" required></textarea></label><div class="form-actions"><button class="btn danger" type="submit">Withdraw</button></div><div id="wdOut"></div></form>`, (dlg) => {
      $("#wdF", dlg).onsubmit = async (e) => {
        e.preventDefault();
        const reason = e.target.reason.value.trim();
        if (reason.length < 5) { $("#wdOut", dlg).innerHTML = UI.error("Give a reason (at least 5 characters)."); return; }
        try { await api(`/api/runs/${state.rid}/gis/layers/${b.dataset.withdraw}/withdraw`, { method: "POST", json: { reason } }); closeDialog(); toast("GIS data withdrawn"); renderGis(true); }
        catch (err) { $("#wdOut", dlg).innerHTML = UI.error(err.message); }
      };
    })));
  $$("[data-verify]").forEach((b) => (b.onclick = () => itemReviewDialog(state.rid, "geo", b.dataset.verify, `Alignment ${b.dataset.name}`,
    [["confirmed", "Confirmed – the alignment is verified"], ["rejected", "Rejected – do not use this alignment"], ["uncertain", "Uncertain – needs verification"], ["reopened", "Reopen"]], () => renderGis(true))));
}

const shortName = (p) => { const id = /^([A-Z]{2,5}-?\d{0,3})\b/.exec(p.name); return p.kind === "project_limit" ? p.name.replace("Project ", "") : id ? id[1] : p.name.slice(0, 16) + (p.name.length > 16 ? "…" : ""); };
const kmFmt = (k) => `${Math.floor(k)}+${String(Math.round((k - Math.floor(k)) * 1000)).padStart(3, "0")}`;

/* ================================================================ change impact (page) */
const AREA_LABEL = { structure: "Structures", tcs: "Cross-section (TCS) segments", parameter: "Design parameters", stretch: "Service / slip roads", boq: "BOQ and cost" };
on(/^#\/changes(?:\/([a-f0-9]{12})\/([a-f0-9]{12}))?$/, async (a, b, token) => {
  const pid = needProject("changes", "Change impact analysis", token);
  if (!pid) return;
  page("changes", pageHeader("Change impact analysis", esc(App.project(pid)?.code || "")) + UI.loading());
  const runs = (await api(`/api/runs?project_id=${pid}`)).filter((r) => r.status === "done");
  if (!alive(token)) return;
  if (runs.length < 2) {
    page("changes", pageHeader("Change impact analysis", esc(App.project(pid)?.code || "")) + `<div class="card">${UI.empty("🔁", "Needs two analyses of this project",
      "Upload the revised document as a new version (the earlier version is kept), run the analysis again, then compare the two analyses here.",
      App.canEdit ? `<a class="btn primary small" href="#/projects/${pid}/documents">Go to documents</a>` : "")}</div>`);
    return;
  }
  if (!a || !b) { location.replace(`#/changes/${runs[1].id}/${runs[0].id}`); return; }
  const opt = (sel) => runs.map((r) => `<option value="${r.id}" ${r.id === sel ? "selected" : ""}>${esc(r.created_at.replace("T", " ").slice(0, 16))} · ${esc(r.kind)} · ${r.doc_count} docs</option>`).join("");
  const head = pageHeader("Change impact analysis", esc(App.project(pid)?.code || "")) + `<div class="card"><div class="row gap wrap end vform">
    <label>Earlier analysis<select id="chA">${opt(a)}</select></label><label>Later analysis<select id="chB">${opt(b)}</select></label>
    <button class="btn primary" id="chGo">Compare</button><a class="btn ghost" href="#/compare/${a}/${b}">Findings comparison ⇆</a></div></div>`;
  const box = page("changes", head + `<div id="chBox">${UI.loading("Comparing extracted engineering values…")}</div>`);
  $("#chGo").onclick = () => { const x = $("#chA").value, y = $("#chB").value; if (x === y) return toast("Choose two different analyses", "error"); location.hash = `#/changes/${x}/${y}`; };
  let C;
  try { C = await api(`/api/changes?a=${a}&b=${b}`); }
  catch (e) { if (alive(token)) $("#chBox").innerHTML = `<div class="card">${UI.error(e.message)}</div>`; return; }
  if (!alive(token)) return;
  state.chFilter = state.chFilter || "";
  const draw = () => {
    const list = C.changes.filter((c) => !state.chFilter || c.area === state.chFilter || c.classification === state.chFilter || (c.review && c.review.action === state.chFilter));
    const D = C.documents;
    $("#chBox").innerHTML = HOW_CHG() + `<div class="card"><div class="kpis"><div class="kpi"><span class="kn">${C.changes.length}</span><span class="kl">Changed values</span><span class="ks">${esc(C.a.created_at.slice(0, 16).replace("T", " "))} → ${esc(C.b.created_at.slice(0, 16).replace("T", " "))}</span></div>
        ${["Confirmed inconsistency", "Potential downstream impact", "Requires manual verification"].map((k) => `<button class="kpi ${k === "Confirmed inconsistency" ? "bad" : "warn"}" data-cf="${k}"><span class="kn">${C.summary[k] || 0}</span><span class="kl">${esc(k)}</span><span class="ks">machine classification</span></button>`).join("")}
        <button class="kpi accent" data-cf="expected"><span class="kn">${C.changes.filter((c) => c.review?.action === "expected").length}</span><span class="kl">Expected revisions</span><span class="ks">set by reviewers</span></button></div>
        ${limitsBox(C.rules)}</div>
      <div class="card"><h3>Documents</h3><div class="row gap wrap start">${[["revised", "Revised", "warn"], ["renamed", "Renamed (same content)", "info"], ["added", "Added", "info"], ["removed", "Not in later set", "bad"], ["unchanged", "Unchanged", ""]].map(([k, l, t]) =>
        `<div class="doc-col"><b>${l} (${(D[k] || []).length})</b>${(D[k] || []).map((d) => `<div class="small"><span class="tag ${t}">${esc(d.type || d.category || "")}</span> ${esc(d.name)}${d.previous && d.previous !== d.name ? `<div class="muted">was: ${esc(d.previous)}</div>` : ""}</div>`).join("") || `<div class="small muted">none</div>`}</div>`).join("")}</div></div>
      <div class="card"><div class="row between wrap gap"><h3 style="margin:0">Changes (${list.length})</h3>
        <select id="chF" aria-label="Filter"><option value="">All areas and classes</option>${Object.entries(AREA_LABEL).map(([k, l]) => `<option value="${k}" ${state.chFilter === k ? "selected" : ""}>${l} (${C.by_area[k] || 0})</option>`).join("")}
        ${["Confirmed inconsistency", "Potential downstream impact", "Requires manual verification", "expected", "uncertain"].map((k) => `<option value="${k}" ${state.chFilter === k ? "selected" : ""}>${esc(k === "expected" ? "Expected revision (reviewer)" : k === "uncertain" ? "Uncertain (reviewer)" : k)}</option>`).join("")}</select></div>
      ${list.length ? `<div class="dt-wrap mt"><table class="dt"><thead><tr><th>What changed</th><th>Previous</th><th>New</th><th>Classification</th><th>May affect</th><th>Re-validate</th><th>Review</th></tr></thead><tbody>
        ${list.map((c, i) => `<tr><td><div class="small muted">${esc(AREA_LABEL[c.area] || c.area)}</div><b>${esc(c.entity)}</b><div class="small">${esc(c.field)}</div></td>
          <td>${num(c.old, 3)}${c.old_ref ? `<div>${c.old_ref.page ? evBtn(c.old_ref.doc, c.old_ref.page, c.old) : `<span class="small muted">${esc(c.old_ref.cell || c.old_ref.doc || "")}</span>`}</div>` : ""}</td>
          <td><b>${num(c.new, 3)}</b>${c.new_ref ? `<div>${c.new_ref.page ? evBtn(c.new_ref.doc, c.new_ref.page, c.new) : `<span class="small muted">${esc(c.new_ref.cell || c.new_ref.doc || "")}</span>`}</div>` : ""}</td>
          <td>${stTag(c.classification)}<div class="small muted">${esc(c.why)}</div></td>
          <td class="small">${c.affected.map((x) => `<div>${esc(x.label)} – <i>${esc(x.state)}</i></div>`).join("")}${c.related_observations.length ? `<div class="mt">Earlier findings: ${c.related_observations.map((o) => `<a href="#/runs/${C.a.id}/${o.id}">${esc(o.id)}</a>`).join(", ")}</div>` : ""}</td>
          <td class="small">${c.revalidate.map((x) => `<div>${esc(x)}</div>`).join("") || "–"}</td>
          <td>${reviewTag(c.review)}${C.can_review ? `<div class="mt"><button class="btn ghost small" data-ci="${i}">Review</button></div>` : ""}</td></tr>`).join("")}
      </tbody></table></div>` : `<p class="muted small mt">${C.changes.length ? "No change matches the filter." : "No extracted engineering value changed between these analyses."}</p>`}</div>`;
    $("#chF").onchange = (e) => { state.chFilter = e.target.value; draw(); };
    $$("[data-cf]", $("#chBox")).forEach((k) => (k.onclick = () => { state.chFilter = k.dataset.cf; draw(); }));
    wireEvLinks($("#chBox"));
    $$("[data-ci]", $("#chBox")).forEach((btn) => (btn.onclick = () => {
      const c = list[+btn.dataset.ci];
      itemReviewDialog(C.b.id, "change", c.review_key, c.label, [["expected", "Expected revision – intended change"], ["inconsistency", "Confirmed inconsistency – documents disagree"],
        ["uncertain", "Uncertain – needs verification"], ["assigned", "Assign to a colleague"], ["reopened", "Reopen"]], async () => { C = await api(`/api/changes?a=${a}&b=${b}`); draw(); });
    }));
  };
  draw();
});

/* ================================================================ AI accuracy & trust (page) */
const pct = (r) => (r && r.value !== null && r.value !== undefined ? `${(r.value * 100).toFixed(1)}%` : "–");
const ci = (r) => (r && r.ci95 ? `95% interval ${(r.ci95[0] * 100).toFixed(0)}–${(r.ci95[1] * 100).toFixed(0)}% · ${r.k} of ${r.n}` + (r.warning ? `<div class="t-warn">⚠ ${esc(r.warning)}</div>` : "") : r && r.reason ? esc(r.reason) : "no verified examples yet");
on(/^#\/trust$/, async (token) => {
  const pid = App.projectId;
  page("trust", pageHeader("AI accuracy & trust", pid ? esc(App.project(pid)?.code || "") : "") + UI.loading("Computing from reviewer decisions…"));
  let T;
  try { T = await api(`/api/trust${pid ? `?project_id=${pid}` : ""}`); }
  catch (e) { if (alive(token)) page("trust", pageHeader("AI accuracy & trust") + UI.error(e.message)); return; }
  if (!alive(token)) return;
  const M = T.metrics, D = T.dataset;
  const none = D.verified_examples === 0;
  page("trust", pageHeader("AI accuracy & trust", pid ? esc(App.project(pid)?.code || "") : "", `<span class="small muted">Evaluated ${esc(T.evaluated_at.replace("T", " "))}</span>`) + HOW_TRUST() + `
    <div class="card"><p style="margin:0">Every figure here is computed from decisions recorded by authorised reviewers in DPR Drishti – nothing is estimated or assumed.
      ${none ? "<b>No finding or extracted value has been verified yet, so no accuracy figure can be shown.</b>" : ""}</p>
      <div class="alert ${T.claim_status.startsWith("No accuracy") ? "warn" : "info"} mt">${esc(T.claim_status)} Headline figures use <b>real documents only</b>${D.synthetic_analyses_excluded ? ` – ${D.synthetic_analyses_excluded} synthetic / fixture analysis(es) are shown separately below` : ""}.</div>
      <div class="kpis mt trust-kpis"><div class="kpi"><span class="kn">${D.analyses}</span><span class="kl">Analyses in scope</span><span class="ks">${D.analyses_with_decisions} with reviewer decisions</span></div>
        <div class="kpi"><span class="kn">${D.verified_examples}</span><span class="kl">Verified examples</span><span class="ks">findings, drawing values, comparisons and OCR pages decided</span></div>
        <div class="kpi"><span class="kn">${D.benchmark_complete_analyses}</span><span class="kl">Complete benchmark reviews</span><span class="ks">needed for recall</span></div>
        <div class="kpi"><span class="kn">${D.missed_findings_logged}</span><span class="kl">Missed problems logged</span><span class="ks">false negatives</span></div></div></div>
    <div class="card"><h3>Measured results</h3><div class="dt-wrap"><table class="dt"><thead><tr><th>Metric</th><th>Value</th><th>Basis</th></tr></thead><tbody>
      <tr><td>Discrepancy detection precision</td><td><b>${pct(M.precision)}</b></td><td class="small">${ci(M.precision)}</td></tr>
      ${Object.entries(M.precision_by_module).map(([k, r]) => `<tr><td class="small">– ${esc({ observations: "Findings (analysis)", boq: "BOQ audit findings", geo: "Location checks" }[k] || k)}</td><td>${pct(r)}</td><td class="small">${ci(r)}</td></tr>`).join("")}
      <tr><td>Discrepancy detection recall</td><td><b>${pct(M.recall)}</b></td><td class="small">${ci(M.recall)}</td></tr>
      <tr><td>F1 score</td><td><b>${pct(M.f1)}</b></td><td class="small">${M.f1 && M.f1.value != null ? `precision ${(M.f1.precision * 100).toFixed(1)}% · recall ${(M.f1.recall * 100).toFixed(1)}% on complete benchmark reviews` : esc((M.f1 || {}).reason || "")}</td></tr>
      <tr><td>Drawing extraction accuracy (field level)</td><td><b>${pct(M.extraction_accuracy)}</b></td><td class="small">${ci(M.extraction_accuracy)}</td></tr>
      <tr><td>Comparison accuracy (changes, DPR↔BOQ reconciliation)</td><td><b>${pct(M.comparison_accuracy)}</b></td><td class="small">${ci(M.comparison_accuracy)}</td></tr>
      <tr><td>OCR page verification</td><td><b>${pct(M.ocr_accuracy)}</b></td><td class="small">${ci(M.ocr_accuracy)}</td></tr>
      <tr><td>False positives (rejected findings)</td><td>${M.false_positives}</td><td class="small">count</td></tr>
      <tr><td>False negatives (missed problems logged)</td><td>${M.false_negatives}</td><td class="small">count</td></tr>
      <tr><td>Uncertain / not yet reviewed</td><td>${M.uncertain} / ${M.not_reviewed}</td><td class="small">excluded from the ratios</td></tr>
      <tr><td>Processing time (median per analysis)</td><td>${M.processing_seconds_median != null ? `${Math.round(M.processing_seconds_median)} s` : "–"}</td><td class="small">server-recorded start → end</td></tr>
      <tr><td>Manual review effort</td><td>${M.decisions} decisions</td><td class="small">see per-analysis elapsed time below</td></tr></tbody></table></div></div>
    <div class="grid2"><div class="card"><h3>Confusion matrix (findings)</h3><div class="dt-wrap"><table class="dt"><thead><tr><th></th><th>Real problem</th><th>Not a problem</th></tr></thead><tbody>
        <tr><th>Reported by the tool</th><td><b>TP ${M.confusion.tp}</b><div class="small muted">confirmed</div></td><td><b>FP ${M.confusion.fp}</b><div class="small muted">rejected</div></td></tr>
        <tr><th>Not reported</th><td><b>FN ${M.confusion.fn}</b><div class="small muted">missed, logged by reviewers</div></td><td><b>TN –</b><div class="small muted">not measured</div></td></tr></tbody></table></div>
        <p class="small muted">${esc(M.confusion.tn_reason)}</p></div>
      <div class="card"><h3>Confidence distribution</h3><p class="small muted">Findings grouped by rule-engine score, with reviewer outcomes. The score is a rule weight, not a probability.</p>
        <div class="dt-wrap"><table class="dt"><thead><tr><th>Score</th><th class="num">Findings</th><th class="num">Confirmed</th><th class="num">Rejected</th><th>Observed precision</th></tr></thead><tbody>
        ${M.confidence_distribution.map((b) => `<tr><td>${esc(b.range)}</td><td class="num">${b.findings}</td><td class="num">${b.confirmed}</td><td class="num">${b.rejected}</td><td class="small">${pct(b.observed_precision)}${b.observed_precision.n && !b.observed_precision.sufficient_sample ? ` <span class="t-warn">(n=${b.observed_precision.n}, information only)</span>` : ""}</td></tr>`).join("")}</tbody></table></div></div></div>
    <div class="card"><details><summary><b>Rule accuracy</b> <span class="small muted">(precision per check, from reviewer decisions)</span></summary>
      <div class="dt-wrap mt"><table class="dt"><thead><tr><th>Check</th><th>Example finding</th><th class="num">Findings</th><th class="num">Decided</th><th>Precision</th></tr></thead><tbody>
      ${M.rule_accuracy.map((r) => `<tr><td class="nowrap">${esc(r.check)}</td><td class="small">${esc(r.title)}</td><td class="num">${r.findings}</td><td class="num">${r.n}</td><td class="small">${pct(r)}${r.n && !r.sufficient_sample ? ` <span class="t-warn">(information only)</span>` : ""}</td></tr>`).join("") || `<tr><td colspan="5" class="muted">No findings yet.</td></tr>`}</tbody></table></div></details></div>
    ${T.synthetic ? `<div class="card"><h3>Synthetic / fixture analyses (kept separate)</h3><p class="small muted">${esc(T.synthetic.note)}</p>
      <div class="dt-wrap"><table class="dt"><thead><tr><th>Metric</th><th>Value</th><th>Basis</th></tr></thead><tbody>
        <tr><td>Precision</td><td>${pct(T.synthetic.metrics.precision)}</td><td class="small">${ci(T.synthetic.metrics.precision)}</td></tr>
        <tr><td>Recall</td><td>${pct(T.synthetic.metrics.recall)}</td><td class="small">${ci(T.synthetic.metrics.recall)}</td></tr>
        <tr><td>Analyses</td><td>${T.synthetic.dataset.analyses}</td><td class="small">${T.synthetic.runs.map((r) => `<a href="#/runs/${r.id}">${esc(r.project || r.id)}</a>`).join(", ")}</td></tr></tbody></table></div></div>` : ""}
    <div class="card"><h3>Per analysis</h3><div class="dt-wrap"><table class="dt"><thead><tr><th>Analysis</th><th class="num">Findings</th><th class="num">Confirmed</th><th class="num">Rejected</th><th class="num">Missed</th><th class="num">Uncertain</th><th class="num">Not reviewed</th><th>Processing</th><th>Review</th><th>Benchmark</th></tr></thead><tbody>
      ${T.runs.map((r) => `<tr><td><a href="#/runs/${r.id}">${esc(r.project || "")} · ${esc(r.created_at.slice(0, 16).replace("T", " "))}</a></td><td class="num">${r.findings}</td><td class="num">${r.tp}</td><td class="num">${r.fp}</td><td class="num">${r.fn}</td><td class="num">${r.uncertain}</td><td class="num">${r.pending}</td>
        <td class="small">${r.processing_seconds != null ? Math.round(r.processing_seconds) + " s" : "–"}</td><td class="small">${r.decisions} decisions${r.review_span_seconds != null ? ` over ${Math.round(r.review_span_seconds / 60)} min` : ""}</td>
        <td>${r.benchmark_complete ? `<span class="tag ok">complete</span>` : `<span class="tag">open</span>`}${T.can_review ? ` <button class="btn ghost small" data-bm="${r.id}">Missed / complete…</button> <button class="btn ghost small" data-syn="${r.id}" title="Exclude this analysis from the headline figures">Mark synthetic</button>` : ""}</td></tr>`).join("") || `<tr><td colspan="10">${UI.empty("🎯", "No analyses yet")}</td></tr>`}</tbody></table></div></div>
    <div class="grid2"><div class="card"><h3>Method</h3><ul>${T.method.map((x) => `<li>${esc(x)}</li>`).join("")}</ul><h3>Definitions</h3><dl class="kv-grid">${Object.entries(T.definitions).map(([k, v]) => `<dt>${esc(k)}</dt><dd class="small">${esc(v)}</dd>`).join("")}</dl></div>
      <div class="card"><h3>Limitations</h3><ul>${T.limitations.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div></div>`);
  $$("[data-bm]").forEach((b) => (b.onclick = () => benchmarkDialog(b.dataset.bm, () => route())));
  $$("[data-syn]").forEach((b) => (b.onclick = async () => {
    try { await api(`/api/runs/${b.dataset.syn}/dataset`, { method: "POST", json: { kind: "synthetic", note: "marked on the accuracy page" } }); toast("Marked as synthetic – excluded from the headline figures"); route(); }
    catch (e) { toast(e.message, "error"); }
  }));
});
async function benchmarkDialog(rid, done) {
  let M;
  try { M = await api(`/api/runs/${rid}/missed`); } catch (e) { return toast(e.message, "error"); }
  openDialog("Benchmark review", `<p class="small">Log problems the tool did not report (false negatives). When every finding is reviewed and missed problems are logged, mark the review complete so recall can be measured.</p>
    ${M.items.length ? `<ul class="small">${M.items.map((m) => `<li><b>${esc(m.module)}</b>: ${esc(m.description)}${m.doc ? ` – ${esc(m.doc)}${m.page ? " p." + m.page : ""}` : ""} <span class="muted">(${esc(m.by_name || "")})</span></li>`).join("")}</ul>` : `<p class="small muted">No missed problems logged.</p>`}
    <form id="msF" class="vform" novalidate><label>Area<select name="module"><option value="observations">Findings</option><option value="drawing">Drawings</option><option value="boq">BOQ</option><option value="geo">Locations</option><option value="change">Changes</option></select></label>
      <label>What did the tool miss?<textarea name="description" minlength="5" maxlength="1000" rows="2" required></textarea></label>
      <div class="form-actions"><button type="button" class="btn ghost" id="msDone">${M.benchmark?.action === "completed" ? "Reopen benchmark" : "Mark benchmark review complete"}</button><button class="btn primary">Log missed problem</button></div></form>
    <p class="small muted">${M.benchmark ? `Last: ${esc(M.benchmark.action)} by ${esc(M.benchmark.by_name || "")} at ${esc(M.benchmark.at)}` : ""}</p>`, () => {
    $("#msF").onsubmit = async (e) => {
      e.preventDefault();
      const f = formData(e.target);
      try { await api(`/api/runs/${rid}/missed`, { method: "POST", json: { module: f.module, description: f.description } }); toast("Logged"); closeDialog(); done(); }
      catch (ex) { fieldError(e.target, ex.message); }
    };
    $("#msDone").onclick = async () => {
      try { await api(`/api/runs/${rid}/benchmark`, { method: "POST", json: { complete: M.benchmark?.action !== "completed" } }); toast("Saved"); closeDialog(); done(); }
      catch (ex) { fieldError($("#msF"), ex.message); }
    };
  });
}

/* ================================================================ observation detail: trust breakdown + assignment */
const LVL_TAG = { high: "ok", verified: "ok", medium: "info", low: "bad", rejected: "bad", uncertain: "warn", heuristic: "", unknown: "", "not reviewed": "", "not applicable": "" };
function trustHTML(o) {
  const dims = o.trust || [];
  if (!dims.length) return "";
  return `<details class="trust"><summary><b>Why trust this finding?</b> <span class="small muted">${dims.map((d) => `<span class="tag ${LVL_TAG[d.level] ?? ""}">${esc(d.dim.split(" ")[0])}: ${esc(d.level)}</span>`).join(" ")}</span></summary>
    <dl class="kv-grid mt">${dims.map((d) => `<dt>${esc(d.dim)}</dt><dd><span class="tag ${LVL_TAG[d.level] ?? ""}">${esc(d.level)}</span> <span class="small">${esc(d.basis)}</span>${d.note ? `<div class="small muted">${esc(d.note)}</div>` : ""}</dd>`).join("")}</dl>
    <p class="small muted">Each dimension is shown separately; they are not combined into one score. Measured accuracy is on the “AI accuracy &amp; trust” page.</p></details>`;
}
function assignDialog(o, guided) {
  openDialog(`Assign ${o.id}`, `<form id="asF" class="vform" novalidate><label>Assign to<select name="u" id="asU"><option value="">Loading…</option></select></label>
    <label>Remark<textarea name="note" maxlength="2000" rows="2">${esc(o.officer_note || "")}</textarea></label>
    <p class="small muted">The finding keeps its current decision (${esc(stLabel(o.status || PENDING))}); the assignment is recorded in its history and the activity log.</p>
    <div class="form-actions"><button type="button" class="btn ghost" id="asX">Cancel</button><button class="btn primary">Assign</button></div></form>`, async () => {
    $("#asX").onclick = closeDialog;
    try { $("#asU").innerHTML = (await reviewers(runProjectId(state.rid))).map((u) => `<option value="${u.id}">${esc(u.full_name)} (${esc(u.role)})</option>`).join(""); }
    catch (e) { $("#asU").innerHTML = `<option value="">Could not load users</option>`; }
    $("#asF").onsubmit = async (e) => {
      e.preventDefault();
      const f = formData(e.target);
      if (!f.u) return fieldError(e.target, "Choose a person.");
      try {
        const r = await api(`/api/runs/${state.rid}/observations/${o.id}`, { method: "PATCH", json: { status: o.status || PENDING, note: f.note || "", assigned_to: +f.u } });
        o.officer_note = f.note; o.history = r.review.history; o.assigned_name = r.review.assigned_name;
        closeDialog(); toast(`${o.id} assigned to ${r.review.assigned_name}`);
        if (guided) renderGuide(); else if (state.sel === o.id) renderDetail(o);
      } catch (ex) { fieldError(e.target, ex.message); }
    };
  });
}
