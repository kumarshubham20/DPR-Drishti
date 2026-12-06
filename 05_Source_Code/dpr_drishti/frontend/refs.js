/* DPR Drishti v2.1 – engineering reference library: list, add / upload / import, detail, review and verification,
   clauses (proposed → approved, with validation limits), documents, editions and change log.
   The server enforces every permission; buttons are only hidden here for clarity. */

const REVIEW_LABEL = { pending_review: "Pending review", under_review: "Under review", verified: "Verified", rejected: "Rejected" };
const REVIEW_TAG = { pending_review: "warn", under_review: "info", verified: "ok", rejected: "bad" };
const LIFE_LABEL = { current: "Active", superseded: "Superseded", withdrawn: "Withdrawn" };
const LIFE_TAG = { current: "ok", superseded: "", withdrawn: "bad" };
const CAT_SHORT = { "IRC Code": "IRC", "MoRTH Specification": "MoRTH", "NHAI Circular": "NHAI", "Ministry Circular": "Ministry", "Other verified document": "Other" };
const ORIGIN_LABEL = { manual: "entered manually", extracted: "extracted from the PDF", carried: "carried from the previous edition", seed: "pre-loaded" };
const FILE_KIND = { primary: ["Main document", "ok"], supporting: ["Supporting", "info"], replaced: ["Replaced (kept)", ""] };
const refStateTag = (s) => `<span class="tag ${REVIEW_TAG[s] || ""}">${esc(REVIEW_LABEL[s] || s)}</span>`;
const refLifeTag = (s) => `<span class="tag ${LIFE_TAG[s] ?? ""}">${esc(LIFE_LABEL[s] || s)}</span>`;
const goRef = (id) => { const h = `#/references/${id}`; if (location.hash === h) route(); else location.hash = h; };
const DATE_OK = /^\d{4}(-\d{2}(-\d{2})?)?$/;
const MAX_REF_MB = 200;

let REF_META = null;
async function refMeta() {
  if (!REF_META || REF_META._uid !== App.user?.id) REF_META = { ...(await api("/api/references/meta")), _uid: App.user?.id };
  return REF_META;
}
const fmtLimit = (v) => (Array.isArray(v) ? v.join(", ") : v);
function limitsText(meta, ruleKey, params) {
  const defs = meta.params[ruleKey] || [];
  return defs.filter((d) => params && params[d.path] != null).map((d) => `${d.label}: ${fmtLimit(params[d.path])} ${d.unit}`);
}
function pdfCheck(file) {
  if (!file) return "";
  if (!/\.pdf$/i.test(file.name)) return "Only PDF files can be uploaded as reference documents.";
  if (file.size > MAX_REF_MB * 1048576) return `The file is larger than ${MAX_REF_MB} MB.`;
  if (file.size === 0) return "The file is empty.";
  return "";
}
/* drop zone + hidden file input; calls onPick(file) */
function pdfDrop(id, label = "Drop the reference PDF here or click to choose") {
  return `<div class="drop small ref-drop" id="${id}" tabindex="0" role="button" aria-label="${esc(label)}"><div class="drop-icon" aria-hidden="true">📄</div>
    <div class="drop-main">${esc(label)}</div><div class="small muted" id="${id}Name">PDF only · up to ${MAX_REF_MB} MB · password-protected PDFs cannot be read</div>
    <input type="file" id="${id}In" accept=".pdf,application/pdf" hidden></div>`;
}
function wireDrop(id, onPick) {
  const z = $("#" + id), inp = $("#" + id + "In");
  const pick = (f) => { if (!f) return; const err = pdfCheck(f); $("#" + id + "Name").innerHTML = err ? `<span class="err-text">${esc(err)}</span>` : `<b>${esc(f.name)}</b> · ${fmtBytes(f.size)}`; onPick(err ? null : f); };
  z.onclick = () => inp.click();
  z.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); inp.click(); } };
  inp.onchange = () => pick(inp.files[0]);
  z.ondragover = (e) => { e.preventDefault(); z.classList.add("over"); };
  z.ondragleave = () => z.classList.remove("over");
  z.ondrop = (e) => { e.preventDefault(); z.classList.remove("over"); pick(e.dataTransfer.files[0]); };
}

/* ================================================================ library list */
on(/^#\/references(?:\?.*)?$/, async (token) => {
  const box = page("references", pageHeader("Reference library",
    "IRC codes, MoRTH specifications, NHAI and Ministry circulars. Technical validation applies only approved clauses of verified, active references; everything else is listed but never applied.",
    `<button class="btn primary" id="rAdd">＋ Add New Reference</button><button class="btn secondary" id="rUp">⬆ Upload Reference Document</button>
     <button class="btn ghost" id="rImp">⇪ Import Multiple References</button>`) +
    `<div class="kpis ref-kpis" id="rKpis"></div>
     <div class="card"><div class="filters"><input id="rQ" type="search" placeholder="Search number, title, authority, category or version" aria-label="Search references">
       <select id="rCat" aria-label="Category"><option value="">All categories</option></select>
       <select id="rRev" aria-label="Review state"><option value="">Any review state</option></select>
       <select id="rSt" aria-label="Status"><option value="">Any status</option></select>
       <label class="check small"><input type="checkbox" id="rText"> Also search clause and document text</label></div>
       <div id="rList">${UI.loading()}</div></div>`);
  let meta;
  try { meta = await refMeta(); } catch (e) { if (alive(token)) $("#rList").innerHTML = UI.error(e.message); return; }
  if (!alive(token)) return;
  $("#rCat").innerHTML += meta.categories.map((c) => `<option value="${esc(c)}">${esc(CAT_SHORT[c] || c)}</option>`).join("");
  $("#rRev").innerHTML += meta.review_states.map((s) => `<option value="${s}">${REVIEW_LABEL[s]}</option>`).join("");
  $("#rSt").innerHTML += meta.statuses.map((s) => `<option value="${s}">${LIFE_LABEL[s]}</option>`).join("");
  const load = async () => {
    const params = new URLSearchParams({ q: $("#rQ").value.trim(), category: $("#rCat").value, review_state: $("#rRev").value, status: $("#rSt").value, text: $("#rText").checked ? 1 : 0 });
    $("#rList").innerHTML = UI.loading();
    let out;
    try { out = await api("/api/references?" + params); } catch (e) { if (alive(token)) $("#rList").innerHTML = UI.error(e.message, "rRetry"); if ($("#rRetry")) $("#rRetry").onclick = load; return; }
    if (!alive(token)) return;
    const s = out.stats;
    const kpi = (n, l, sub, cls, f) => `<button class="kpi ${cls}" data-f='${JSON.stringify(f)}'><span class="kn">${n}</span><span class="kl">${l}</span><span class="ks">${sub}</span></button>`;
    $("#rKpis").innerHTML = kpi(s.total, "References", `${s.with_document} with a document`, "", {}) +
      kpi(s.verified, "Verified", "may be used by validation", "accent", { review_state: "verified", status: "current" }) +
      kpi(s.pending_review, "Pending review", "proposed or uploaded", "warn", { review_state: "pending_review", status: "current" }) +
      kpi(s.under_review, "Under review", "being checked", "", { review_state: "under_review", status: "current" }) +
      kpi(s.superseded, "Superseded editions", "kept as history", "", { status: "superseded" });
    $$("#rKpis [data-f]").forEach((b) => (b.onclick = () => { const f = JSON.parse(b.dataset.f); $("#rRev").value = f.review_state || ""; $("#rSt").value = f.status || ""; load(); }));
    const list = out.items;
    $("#rList").innerHTML = list.length ? `<div class="dt-wrap"><table class="dt ref-table"><thead><tr><th>Reference</th><th>Issuing authority</th><th>Category</th><th>Version · effective</th><th>Status</th><th>Review</th><th class="num">Clauses</th><th>Used by validation</th><th>Document</th></tr></thead><tbody>
      ${list.map((r) => `<tr class="${r.status !== "current" ? "dim-row" : ""}"><td><a href="#/references/${r.id}"><b>${esc(r.ref_no)}</b></a><div class="small muted">${esc(r.title)}</div></td>
        <td class="small">${esc(r.source || "–")}</td><td><span class="chip ch">${esc(CAT_SHORT[r.category] || r.category)}</span></td>
        <td class="small">${esc(r.version || "–")}${r.effective_date ? `<div class="muted">in force ${esc(r.effective_date)}</div>` : ""}</td>
        <td>${refLifeTag(r.status)}</td><td>${refStateTag(r.review_state)}${r.verified_by_name ? `<div class="small muted">by ${esc(r.verified_by_name)}</div>` : ""}</td>
        <td class="num">${r.clauses}${r.proposed ? `<div><span class="chip hot" title="Proposed clauses awaiting review">${r.proposed} proposed</span></div>` : ""}</td>
        <td class="small">${r.governs.length ? r.governs.map((g) => `<span class="chip ch">${esc(g)}</span>`).join(" ") : `<span class="muted">–</span>`}</td>
        <td>${r.has_file ? `<a class="btn ghost small" href="/api/references/${r.id}/file" target="_blank" rel="noopener" aria-label="Open PDF of ${esc(r.ref_no)}">PDF ↗</a>` : `<span class="muted small">none</span>`}</td></tr>`).join("")}</tbody></table></div>
      <p class="small muted mt">${list.length} reference${list.length === 1 ? "" : "s"} shown.</p>`
      : UI.empty("📚", "No reference found", "Change the filters, or add the codes and circulars your reviews rely on.", `<button class="btn primary" id="rAdd2">＋ Add New Reference</button>`);
    if ($("#rAdd2")) $("#rAdd2").onclick = () => refForm(meta, {});
  };
  let t;
  $("#rQ").oninput = () => { clearTimeout(t); t = setTimeout(load, 300); };
  ["#rCat", "#rRev", "#rSt", "#rText"].forEach((s) => ($(s).onchange = load));
  $("#rAdd").onclick = () => refForm(meta, {});
  $("#rUp").onclick = () => uploadRefDialog(meta);
  $("#rImp").onclick = () => importRefsDialog(load);
  load();
});

/* ================================================================ add reference / new edition */
function refForm(meta, { base = null, file = null } = {}) {
  const me = meta.me;
  const states = [["pending_review", "Pending review (proposed)"], ...(me.is_reviewer ? [["under_review", "Under review"]] : []), ...(me.can_verify ? [["verified", "Verified – I checked it against the official publication"]] : [])];
  let chosen = file;
  const guessTitle = file ? file.name.replace(/\.pdf$/i, "").replace(/[_]+/g, " ").trim() : "";
  openDialog(base ? `New edition of ${base.ref_no}` : "Add New Reference", `<form id="rf" novalidate>
    ${base ? `<div class="disc-note">The ${esc(base.version || "current")} edition stays active and keeps governing validation until this edition is verified. Its approved clauses are copied here for review; nothing in the old edition is changed.</div>` : ""}
    <div class="form-grid mt">
      <div class="fld full"><label for="r_title" class="req">Reference title</label><input type="text" id="r_title" name="title" maxlength="200" value="${esc(base?.title || guessTitle)}" placeholder="Title as printed on the publication"></div>
      <div class="fld"><label for="r_no" class="req">Reference number / code</label><input type="text" id="r_no" name="ref_no" maxlength="60" value="${esc(base?.ref_no || "")}" placeholder="e.g. IRC:SP:84-2019"></div>
      <div class="fld"><label for="r_cat" class="req">Category</label><select id="r_cat" name="category">${meta.categories.map((c) => `<option value="${esc(c)}" ${base?.category === c ? "selected" : ""}>${esc(CAT_SHORT[c] || c)} – ${esc(c)}</option>`).join("")}</select></div>
      <div class="fld"><label for="r_ver">Version / edition</label><input type="text" id="r_ver" name="version" maxlength="40" placeholder="e.g. 2019, Amendment 1"></div>
      <div class="fld"><label for="r_src">Issuing authority</label><input type="text" id="r_src" name="source" maxlength="200" value="${esc(base?.source || "")}" placeholder="e.g. Indian Roads Congress"></div>
      <div class="fld"><label for="r_pub">Publication date</label><input type="text" id="r_pub" name="pub_date" maxlength="10" inputmode="numeric" placeholder="YYYY or YYYY-MM-DD"></div>
      <div class="fld"><label for="r_eff">Effective date</label><input type="text" id="r_eff" name="effective_date" maxlength="10" inputmode="numeric" placeholder="YYYY-MM-DD"><div class="hint">Validation applies the reference only from this date.</div></div>
      <div class="fld full"><label for="r_state">Status</label><select id="r_state" name="review_state">${states.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join("")}</select>
        <div class="hint">${me.can_verify ? "Only mark it verified if you checked it against the official publication." : "Your account cannot verify references: it is saved for review by an authorised verifier."}</div>
        <label class="check mt" id="rfConfirmBox" hidden><input type="checkbox" name="confirm_verified"> I confirm I checked this reference against the official publication</label></div>
      <div class="fld full"><label for="r_notes">Technical notes</label><textarea id="r_notes" name="notes" maxlength="4000" placeholder="Scope, applicability, amendments, remarks for reviewers"></textarea></div>
      <div class="fld full"><span class="lbl">Reference document</span>${pdfDrop("rfDrop")}
        <label class="check mt"><input type="checkbox" name="extract" checked> Extract text, tables and clause headings for review (nothing is approved automatically)</label></div>
    </div>
    <div class="fld mt"><div class="row between wrap gap"><span class="lbl">Relevant clauses</span><button type="button" class="btn ghost small" id="rfAddRow">＋ Add clause row</button></div>
      <div class="hint">Clause number, title and the requirement as written in the publication. ${me.can_verify ? "Clauses you enter are recorded as approved." : "They are recorded as proposals until an authorised verifier approves them."}</div>
      <div id="rfRows" class="clause-rows"></div></div>
    <div class="form-actions"><span class="small muted" id="rfProg" aria-live="polite"></span><button type="button" class="btn ghost" id="rfCancel">Cancel</button><button class="btn primary" id="rfSave">${base ? "Save new edition" : "Save reference"}</button></div></form>`, () => {
    $(".modal-box").classList.remove("narrow");
    wireDrop("rfDrop", (f) => (chosen = f));
    $("#r_state").onchange = () => ($("#rfConfirmBox").hidden = $("#r_state").value !== "verified");
    if (file) { $("#rfDropName").innerHTML = `<b>${esc(file.name)}</b> · ${fmtBytes(file.size)}`; }
    const addRow = () => {
      const d = document.createElement("div");
      d.className = "clause-row";
      d.innerHTML = `<input type="text" class="cr-no" maxlength="40" placeholder="Cl. 2.10.2" aria-label="Clause number">
        <input type="text" class="cr-t" maxlength="200" placeholder="Clause title" aria-label="Clause title">
        <textarea class="cr-r" maxlength="4000" rows="2" placeholder="Requirement as written in the publication" aria-label="Clause requirement"></textarea>
        <button type="button" class="btn ghost small" aria-label="Remove clause row">✕</button>`;
      d.querySelector("button").onclick = () => d.remove();
      $("#rfRows").append(d);
      d.querySelector(".cr-no").focus();
    };
    $("#rfAddRow").onclick = addRow;
    $("#rfCancel").onclick = closeDialog;
    $("#rf").onsubmit = async (e) => {
      e.preventDefault();
      const f = formData($("#rf"));
      if (!f.title.trim() || !f.ref_no.trim()) return fieldError($("#rf"), "Reference title and number are required.");
      if (f.pub_date && !DATE_OK.test(f.pub_date.trim())) return fieldError($("#rf"), "Publication date: use YYYY, YYYY-MM or YYYY-MM-DD.");
      if (f.effective_date && !DATE_OK.test(f.effective_date.trim())) return fieldError($("#rf"), "Effective date: use YYYY, YYYY-MM or YYYY-MM-DD.");
      const clauses = $$(".clause-row", $("#rf")).map((r) => ({ clause: $(".cr-no", r).value.trim(), title: $(".cr-t", r).value.trim(), requirement: $(".cr-r", r).value.trim() }))
        .filter((c) => c.clause || c.title || c.requirement);
      if (clauses.some((c) => !c.clause)) return fieldError($("#rf"), "Every clause row needs a clause number (or remove the row).");
      if (f.review_state === "verified" && !f.confirm_verified) return fieldError($("#rf"), "Tick the confirmation to save it as verified, or choose pending review.");
      const fd = new FormData();
      ["category", "ref_no", "title", "version", "pub_date", "effective_date", "source", "notes", "review_state"].forEach((k) => fd.append(k, (f[k] || "").trim()));
      fd.append("extract", String(!!f.extract));
      fd.append("clauses_json", JSON.stringify(clauses));
      if (base) fd.append("supersedes_id", base.id);
      if (chosen) fd.append("file", chosen, chosen.name);
      $("#rfSave").disabled = true;
      try {
        const r = await uploadXHR("/api/references", fd, (p) => ($("#rfProg").textContent = chosen ? `Uploading ${p}%` : "")).promise;
        closeDialog(); toast(base ? "New edition saved – pending review" : "Reference saved"); goRef(r.id);
      } catch (ex) { fieldError($("#rf"), ex.message); $("#rfSave").disabled = false; $("#rfProg").textContent = ""; }
    };
  });
}

/* ================================================================ upload reference document */
async function uploadRefDialog(meta, presetRef = null) {
  let refs = [];
  if (!presetRef) { try { refs = (await api("/api/references?status=current")).items; } catch (e) { return toast(e.message, "error"); } }
  let chosen = null;
  openDialog("Upload Reference Document", `<form id="uf2" novalidate>${pdfDrop("upDrop")}
    ${presetRef ? `<input type="hidden" name="target" value="existing"><input type="hidden" name="ref_id" value="${presetRef.id}">
      <p class="mt">Attach to <b>${esc(presetRef.ref_no)} ${esc(presetRef.version || "")}</b></p>`
    : `<fieldset class="fld mt"><legend class="lbl">What is this document?</legend>
      <label class="check"><input type="radio" name="target" value="new" checked> A new reference – I will fill in its details next</label>
      <label class="check"><input type="radio" name="target" value="existing" ${refs.length ? "" : "disabled"}> A document for a reference already in the library</label></fieldset>
      <div class="fld" id="upExisting" hidden><label for="up_ref">Reference</label><select id="up_ref" name="ref_id">${refs.map((r) => `<option value="${r.id}">${esc(r.ref_no)} ${esc(r.version || "")} – ${esc(r.title.slice(0, 60))} (${REVIEW_LABEL[r.review_state]})</option>`).join("")}</select></div>`}
    <div class="fld" id="upKindBox" ${presetRef ? "" : "hidden"}><label for="up_kind">Document type</label><select id="up_kind" name="kind">
      <option value="primary">Main reference document (replaces an unverified one; the old file is kept)</option><option value="supporting">Supporting document (errata, circular, annexure)</option></select>
      <div class="hint">The main document of a verified reference cannot be replaced – add a new edition instead.</div></div>
    <div class="form-actions"><span class="small muted" id="upProg" aria-live="polite"></span><button type="button" class="btn ghost" id="upCancel">Cancel</button><button class="btn primary" id="upGo">Continue</button></div></form>`, () => {
    wireDrop("upDrop", (f) => (chosen = f));
    $("#upCancel").onclick = closeDialog;
    $$("[name=target]").forEach((r) => (r.onchange = () => { const ex = $("[name=target]:checked").value === "existing"; $("#upExisting").hidden = !ex; $("#upKindBox").hidden = !ex; }));
    $("#uf2").onsubmit = async (e) => {
      e.preventDefault();
      const f = formData($("#uf2"));
      const target = presetRef ? "existing" : $("[name=target]:checked").value;
      if (!chosen) return fieldError($("#uf2"), "Choose a PDF file first.");
      if (target === "new") { closeDialog(); return refForm(meta, { file: chosen }); }
      const fd = new FormData();
      fd.append("kind", f.kind); fd.append("extract", "true"); fd.append("file", chosen, chosen.name);
      $("#upGo").disabled = true;
      try {
        await uploadXHR(`/api/references/${f.ref_id}/files`, fd, (p) => ($("#upProg").textContent = `Uploading ${p}%`)).promise;
        closeDialog(); toast("Document uploaded"); goRef(f.ref_id);
      } catch (ex) { fieldError($("#uf2"), ex.message); $("#upGo").disabled = false; $("#upProg").textContent = ""; }
    };
  });
}

/* ================================================================ import multiple references */
function importRefsDialog(done) {
  let file = null;
  openDialog("Import Multiple References", `<form id="imf" novalidate>
    <p class="small">Import reference details (not documents) from a <b>.csv</b> or <b>.xlsx</b> file – one reference per row, up to 500.
      Columns: category, reference_number, title, version, publication_date, effective_date, issuing_authority, notes.
      <a href="/api/references/import-template.csv">Download the template</a>.</p>
    <div class="fld"><label for="im_file" class="req">File</label><input type="file" id="im_file" accept=".csv,.xlsx"></div>
    <div id="imPrev"></div>
    <p class="small muted">Imported references arrive as <b>pending review</b>; documents and clauses are added afterwards. Nothing is verified by an import.</p>
    <div class="form-actions"><button type="button" class="btn ghost" id="imCancel">Cancel</button><button class="btn secondary" id="imCheck">Check file</button><button type="button" class="btn primary" id="imGo" hidden>Import</button></div></form>`, () => {
    $(".modal-box").classList.remove("narrow");
    $("#imCancel").onclick = closeDialog;
    $("#im_file").onchange = () => { file = $("#im_file").files[0]; $("#imGo").hidden = true; $("#imPrev").innerHTML = ""; };
    const send = async (commit) => {
      const fd = new FormData(); fd.append("file", file, file.name); fd.append("commit", String(commit));
      return uploadXHR("/api/references/import", fd).promise;
    };
    $("#imf").onsubmit = async (e) => {
      e.preventDefault();
      if (!file) return fieldError($("#imf"), "Choose a .csv or .xlsx file.");
      fieldError($("#imf"), "");
      $("#imPrev").innerHTML = UI.loading("Checking rows…");
      try {
        const r = await send(false);
        $("#imPrev").innerHTML = `<p><span class="tag ok">${r.valid} ready</span> <span class="tag ${r.invalid ? "bad" : ""}">${r.invalid} with problems</span></p>
          <div class="dt-wrap" style="max-height:300px"><table class="dt"><thead><tr><th>Row</th><th>Reference</th><th>Title</th><th>Result</th></tr></thead><tbody>
          ${r.rows.map((o) => `<tr><td>${o.row}</td><td>${esc(o.data.ref_no || "–")} ${esc(o.data.version || "")}</td><td class="small">${esc(o.data.title || "–")}</td>
            <td class="small">${o.errors.length ? `<span class="err-text">${esc(o.errors.join("; "))}</span>` : `<span class="tag ok">ready</span>`}</td></tr>`).join("")}</tbody></table></div>`;
        $("#imGo").hidden = !r.valid; $("#imGo").textContent = `Import ${r.valid} reference${r.valid === 1 ? "" : "s"}`;
      } catch (ex) { $("#imPrev").innerHTML = ""; fieldError($("#imf"), ex.message); }
    };
    $("#imGo").onclick = async () => {
      $("#imGo").disabled = true;
      try { const r = await send(true); closeDialog(); toast(`${r.created.length} references imported – pending review`); done(); }
      catch (ex) { fieldError($("#imf"), ex.message); $("#imGo").disabled = false; }
    };
  });
}

/* ================================================================ reference detail */
on(/^#\/references\/(\d+)$/, async (rid, token) => {
  const box = page("references", UI.loading());
  let r, meta;
  try { [r, meta] = await Promise.all([api(`/api/references/${rid}`), refMeta()]); }
  catch (e) { if (alive(token)) box.innerHTML = pageHeader("Reference", `<a href="#/references">Reference library</a>`) + UI.error(e.message); return; }
  if (!alive(token)) return;
  const p = r.perms;
  const approved = r.clause_list.filter((c) => c.state === "approved"), proposed = r.clause_list.filter((c) => c.state === "proposed");
  const today = new Date().toISOString().slice(0, 10);
  const future = r.effective_date && r.effective_date > today;
  const newer = r.newer_versions[0];
  const banner = r.status === "superseded" ? ["", "🗄️", `Superseded${newer ? ` by <a href="#/references/${newer.id}">${esc(newer.ref_no)} ${esc(newer.version || "")}</a>` : ""}. Kept unchanged as history; not used by validation.`]
    : r.status === "withdrawn" ? ["bad", "⛔", "Withdrawn. Not used by technical validation."]
    : r.review_state === "verified" ? ["ok", "✔", `Verified${r.verified_by_name ? ` by <b>${esc(r.verified_by_name)}</b>` : ""}${r.verified_at ? ` on ${fmtDay(r.verified_at)}` : ""}. ${future ? `Comes into force on ${esc(r.effective_date)}; validation uses it from then.` : r.governs.some((g) => g.verified) ? "Its approved clauses are used by technical validation." : "Link an approved clause to a validation rule for it to be used."}`]
    : r.review_state === "rejected" ? ["bad", "✕", `Rejected${r.review_comment ? `: ${esc(r.review_comment)}` : ""}. Not used by validation.`]
    : r.review_state === "under_review" ? ["info", "🔎", "Under review. Not used by technical validation until it is verified."]
    : ["warn", "⏳", `Pending review${r.created_by_name ? ` – proposed by ${esc(r.created_by_name)}` : ""}. Not used by technical validation until it is verified.`];
  const act = [];
  if (r.has_file) act.push(`<a class="btn secondary" href="/api/references/${r.id}/file" target="_blank" rel="noopener">Open PDF ↗</a>`);
  if (p.edit) act.push(`<button class="btn ghost" id="rEdit">✎ Edit details</button>`);
  if (p.upload_primary || p.upload_supporting) act.push(`<button class="btn ghost" id="rUpload">⬆ Upload document</button>`);
  if (p.new_edition) act.push(`<button class="btn ghost" id="rNew">＋ New edition</button>`);
  if (p.review) act.push(`<button class="btn secondary" id="rUnder">🔎 Take under review</button>`);
  if (p.verify) act.push(`<button class="btn primary" id="rVerify">✔ Verify</button>`);
  if (p.reject) act.push(`<button class="btn danger" id="rReject">✕ Reject</button>`);
  if (p.reopen) act.push(`<button class="btn ghost" id="rReopen">Withdraw verification</button>`);
  if (p.withdraw) act.push(`<button class="btn ghost" id="rWithdraw">Withdraw reference</button>`);
  if (p.reactivate) act.push(`<button class="btn ghost" id="rReact">Reactivate</button>`);
  const clauseRow = (c) => {
    const lim = limitsText(meta, c.rule_key, c.params);
    const src = c.page ? (r.has_file ? `<a href="/api/references/${r.id}/file#page=${c.page}" target="_blank" rel="noopener" class="small">p.${c.page} ↗</a>` : `<span class="small">p.${c.page}</span>`) : "";
    return `<tr class="${c.state === "proposed" ? "proposed-row" : ""}"><td><b>${esc(c.clause)}</b><div>${src}</div></td>
      <td>${esc(c.title)}${c.requirement ? `<div class="small">${esc(c.requirement)}</div>` : c.excerpt ? `<div class="small muted excerpt"><i>Extracted text (not a requirement until approved):</i> ${esc(c.excerpt.slice(0, 320))}${c.excerpt.length > 320 ? "…" : ""}</div>` : ""}
        ${c.notes ? `<div class="small muted">Note: ${esc(c.notes)}</div>` : ""}</td>
      <td class="small">${c.rule_key ? `<span class="chip ch">${esc(meta.rule_keys[c.rule_key] || c.rule_key)}</span>${lim.map((l) => `<div>${esc(l)}</div>`).join("")}` : `<span class="muted">–</span>`}</td>
      <td class="small">${c.state === "approved" ? `<span class="tag ok">approved</span>${c.approved_by_name ? `<div class="muted">by ${esc(c.approved_by_name)}</div>` : ""}` : `<span class="tag warn">proposed</span>`}<div class="muted">${esc(ORIGIN_LABEL[c.origin] || c.origin)}</div></td>
      <td class="nowrap">${c.perms.approve ? `<button class="btn primary small" data-ca="${c.id}">Review &amp; approve</button>` : ""}
        ${c.perms.edit ? `<button class="btn ghost small" data-ce="${c.id}" aria-label="Edit clause ${esc(c.clause)}">✎</button>` : ""}
        ${c.perms.delete ? `<button class="btn ghost small" data-cd="${c.id}" aria-label="${c.state === "proposed" ? "Discard" : "Delete"} clause ${esc(c.clause)}">🗑</button>` : ""}</td></tr>`;
  };
  const clauseTable = (list) => list.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Clause</th><th>Title and requirement</th><th>Validation rule · limits</th><th>State</th><th></th></tr></thead><tbody>${list.map(clauseRow).join("")}</tbody></table></div>`
    : UI.empty("📄", "No clauses here", "Add a clause, or upload the PDF and run extraction to get clause headings to review.");
  const ext = { running: ["info", "Extraction running…"], done: ["ok", "Extraction finished"], no_text: ["warn", "No text layer"], failed: ["bad", "Extraction failed"] }[r.extract_status];
  box.innerHTML = pageHeader(`${r.ref_no}${r.version ? " · " + r.version : ""}`, `<a href="#/references">Reference library</a> / ${esc(CAT_SHORT[r.category] || r.category)}`, act.join("")) +
    `<div class="ref-banner ${banner[0]}" role="status"><span aria-hidden="true">${banner[1]}</span><div>${banner[2]}${r.review_comment && r.review_state !== "rejected" ? `<div class="small muted">Review note: ${esc(r.review_comment)}</div>` : ""}</div></div>
    <div class="dash-grid"><div class="stack">
      <div class="card"><h2>${esc(r.title)}</h2>
        <dl class="kv-grid"><dt>Reference number</dt><dd>${esc(r.ref_no)}</dd><dt>Category</dt><dd>${esc(r.category)}</dd><dt>Version / edition</dt><dd>${esc(r.version || "–")}</dd>
        <dt>Issuing authority</dt><dd>${esc(r.source || "–")}</dd><dt>Publication date</dt><dd>${esc(r.pub_date || "–")}</dd>
        <dt>Effective date</dt><dd>${esc(r.effective_date || "–")}${future ? ` <span class="tag warn">not yet in force</span>` : ""}</dd>
        <dt>Status</dt><dd>${refLifeTag(r.status)} ${refStateTag(r.review_state)}</dd>
        <dt>Added</dt><dd>${fmtDay(r.created_at)}${r.created_by_name ? " by " + esc(r.created_by_name) : ""}</dd>
        ${r.updated_at ? `<dt>Last changed</dt><dd>${fmtDay(r.updated_at)}${r.updated_by_name ? " by " + esc(r.updated_by_name) : ""}</dd>` : ""}
        ${r.verified_at ? `<dt>Verified</dt><dd>${fmtDay(r.verified_at)}${r.verified_by_name ? " by " + esc(r.verified_by_name) : ""}</dd>` : ""}</dl>
        ${r.notes ? `<h3 class="mt">Technical notes</h3><p class="pre-wrap">${esc(r.notes)}</p>` : ""}</div>
      <div class="card"><div class="row between wrap gap"><h2>Clauses</h2><span class="row gap wrap">
          ${p.add_clause ? `<button class="btn secondary small" id="cAdd">＋ Add clause</button>` : ""}
          ${proposed.some((c) => c.origin === "extracted") && meta.me.is_reviewer && r.status !== "superseded" ? `<button class="btn ghost small" id="cDiscard">Discard extracted proposals</button>` : ""}</span></div>
        <div class="tabs" role="tablist"><button class="tab ${proposed.length && !approved.length ? "" : "active"}" data-ct="approved" role="tab">Approved (${approved.length})</button>
          <button class="tab ${proposed.length && !approved.length ? "active" : ""}" data-ct="proposed" role="tab">Proposed – to review (${proposed.length})</button></div>
        <div id="cBody"></div>
        <p class="small muted">Only <b>approved</b> clauses of a <b>verified, active</b> reference are used by technical validation. Limits are entered by an authorised user – never read automatically from the PDF.</p></div>
    </div><div class="stack">
      <div class="card"><h2>Use in technical validation</h2>
        ${r.governs.length ? r.governs.map((g) => `<div class="gov ${g.verified ? "on" : "off"}"><b>${esc(g.rule)}</b> <span class="tag ${g.verified ? "ok" : "warn"}">${g.verified ? (g.limits_source === "reference" ? "limits from this reference" : "cited, rule-book limits") : "not applied"}</span>
            <div class="small">${esc(g.text)}</div>${g.applied.length ? `<ul class="small">${g.applied.map((a) => `<li>${esc(a.label)}: <b>${fmtLimit(a.value)} ${esc(a.unit)}</b> <span class="muted">(rule book ${fmtLimit(a.rulebook)} ${esc(a.unit)})</span></li>`).join("")}</ul>` : ""}
            ${g.note ? `<div class="small muted">${esc(g.note)}</div>` : ""}</div>`).join("")
          : `<p class="small muted">Not used. A reference is applied when it is <b>verified</b>, <b>active</b> and in force, and an <b>approved</b> clause is linked to a validation rule.</p>`}</div>
      <div class="card"><div class="row between wrap gap"><h2>Text extraction</h2>${p.extract && r.has_file ? `<button class="btn ghost small" id="xRun" ${r.extract_status === "running" ? "disabled" : ""}>${r.extract_status ? "Run again" : "Extract now"}</button>` : ""}</div>
        ${ext ? `<p><span class="tag ${ext[0]}">${ext[1]}</span></p><p class="small">${esc(r.extract_message)}</p>` : `<p class="small muted">${r.has_file ? "Not extracted yet." : "Upload the reference PDF to extract its text, tables and clause headings."}</p>`}
        ${r.extracted_pages ? `<form class="row gap wrap" id="xPage"><label class="small" for="xp">View extracted page</label><input type="number" id="xp" min="1" max="${r.extracted_pages}" value="1" style="width:90px;min-height:36px"><button class="btn ghost small">Show</button>
          <span class="small muted">${r.extracted_pages} pages · ${r.extracted_tables} tables</span></form>` : ""}</div>
      <div class="card"><h2>Documents</h2>${r.files.length ? r.files.map((f) => `<div class="file-row"><span class="tag ${FILE_KIND[f.kind]?.[1] ?? ""}">${FILE_KIND[f.kind]?.[0] || esc(f.kind)}</span>
          <a href="/api/references/files/${f.id}" target="_blank" rel="noopener"><b>${esc(f.name)}</b></a>
          <div class="small muted">${f.pages ? f.pages + " pages · " : ""}${fmtBytes(f.size)} · ${fmtDay(f.uploaded_at)}${f.by_name ? " by " + esc(f.by_name) : ""}${f.sha256 ? ` · SHA-256 <code title="${esc(f.sha256)}">${esc(f.sha256.slice(0, 12))}…</code>` : ""}</div></div>`).join("")
          : `<p class="small muted">No document uploaded.</p>`}</div>
      <div class="card"><h2>Version history</h2>
        ${[...r.newer_versions.map((v) => ({ ...v, rel: "newer" })), { ...r, rel: "this" }, ...r.older_versions.map((v) => ({ ...v, rel: "older" }))].map((v) =>
          `<div class="row between wrap gap ver-row"><span>${v.rel === "this" ? `<b>${esc(v.version || "this version")}</b> <span class="muted small">(shown)</span>` : `<a href="#/references/${v.id}">${esc(v.ref_no)} ${esc(v.version || "")}</a>`}</span><span>${refLifeTag(v.status)} ${refStateTag(v.review_state)}</span></div>`).join("")}</div>
      <div class="card"><h2>Change log</h2>${r.activity.length ? feedHTML(r.activity.map((a) => ({ ...a, project_code: null }))) : `<p class="small muted">No changes recorded.</p>`}</div>
    </div></div>`;
  const showClauses = (k) => { $("#cBody").innerHTML = clauseTable(k === "proposed" ? proposed : approved); wireClauses(); $$("[data-ct]").forEach((b) => b.classList.toggle("active", b.dataset.ct === k)); };
  $$("[data-ct]").forEach((b) => (b.onclick = () => showClauses(b.dataset.ct)));
  const reload = () => { if (alive(token)) route(); };
  const wireClauses = () => {
    $$("[data-ca]").forEach((b) => (b.onclick = () => clauseDialog(meta, r, r.clause_list.find((c) => c.id === +b.dataset.ca), "approve", reload)));
    $$("[data-ce]").forEach((b) => (b.onclick = () => clauseDialog(meta, r, r.clause_list.find((c) => c.id === +b.dataset.ce), "edit", reload)));
    $$("[data-cd]").forEach((b) => (b.onclick = async () => {
      const c = r.clause_list.find((x) => x.id === +b.dataset.cd);
      const ok = await confirmDialog(c.state === "proposed" ? "Discard proposed clause" : "Delete approved clause",
        c.state === "proposed" ? `Discard <b>${esc(c.clause)}</b>? It was never approved.` : `Delete <b>${esc(c.clause)}</b>? If it governs a validation rule, validation falls back to the built-in rule book.`, c.state === "proposed" ? "Discard" : "Delete", true);
      if (!ok) return;
      try { await api(`/api/clauses/${c.id}`, { method: "DELETE" }); toast("Clause removed"); reload(); } catch (e) { toast(e.message, "error"); }
    }));
  };
  showClauses(proposed.length && !approved.length ? "proposed" : "approved");
  const doReview = async (action, title, text, okLabel, danger, needComment) => {
    openDialog(title, `<form id="rvf" novalidate><p class="confirm-text">${text}</p><div class="fld"><label for="rv_c" ${needComment ? `class="req"` : ""}>${needComment ? "Reason" : "Comment (optional)"}</label><textarea id="rv_c" name="comment" maxlength="1000"></textarea></div>
      <div class="form-actions"><button type="button" class="btn ghost" id="rvCancel">Cancel</button><button class="btn ${danger ? "danger" : "primary"}">${esc(okLabel)}</button></div></form>`, () => {
      $("#rvCancel").onclick = closeDialog;
      $("#rvf").onsubmit = async (e) => {
        e.preventDefault();
        const comment = $("#rv_c").value.trim();
        if (needComment && !comment) return fieldError($("#rvf"), "Give the reason.");
        try { await api(`/api/references/${rid}/review`, { method: "POST", json: { action, comment } }); closeDialog(); toast(title.replace(/\?$/, "") + " – done"); reload(); }
        catch (ex) { fieldError($("#rvf"), ex.message); }
      };
    });
  };
  const on_ = (id, fn) => { if ($(id)) $(id).onclick = fn; };
  on_("#rEdit", () => refEditForm(meta, r, reload));
  on_("#rUpload", () => uploadRefDialog(meta, r));
  on_("#rNew", () => refForm(meta, { base: r }));
  on_("#rUnder", () => doReview("under_review", "Take under review?", "The reference is marked <b>under review</b>. It is still not used by validation.", "Take under review"));
  on_("#rVerify", () => doReview("verify", "Verify this reference?", `Confirm that <b>${esc(r.ref_no)} ${esc(r.version || "")}</b> was checked against the official publication. Its <b>approved</b> clauses linked to validation rules will be used by technical validation${r.supersedes_id ? ", and the previous edition will be marked superseded" : ""}.`, "Verify"));
  on_("#rReject", () => doReview("reject", "Reject this reference?", "Rejected references stay in the library for the record but are never used.", "Reject", true, true));
  on_("#rReopen", () => doReview("reopen", "Withdraw verification?", "The reference returns to <b>pending review</b> and validation stops using it.", "Withdraw verification", true));
  on_("#rWithdraw", async () => {
    if (!(await confirmDialog("Withdraw reference", `Withdraw <b>${esc(r.ref_no)}</b>? It stays in the library as history and validation stops using it.`, "Withdraw", true))) return;
    try { await api(`/api/references/${rid}`, { method: "PATCH", json: { status: "withdrawn" } }); toast("Reference withdrawn"); reload(); } catch (e) { toast(e.message, "error"); }
  });
  on_("#rReact", async () => { try { await api(`/api/references/${rid}`, { method: "PATCH", json: { status: "current" } }); toast("Reference reactivated"); reload(); } catch (e) { toast(e.message, "error"); } });
  on_("#cAdd", () => clauseDialog(meta, r, null, "add", reload));
  on_("#cDiscard", async () => {
    if (!(await confirmDialog("Discard extracted proposals", `Discard the ${proposed.filter((c) => c.origin === "extracted").length} clause headings proposed by extraction? Approved and manually entered clauses are kept.`, "Discard", true))) return;
    try { const o = await api(`/api/references/${rid}/clauses/discard-proposed`, { method: "POST" }); toast(`${o.discarded} proposals discarded`); reload(); } catch (e) { toast(e.message, "error"); }
  });
  on_("#xRun", async () => { try { await api(`/api/references/${rid}/extract`, { method: "POST" }); toast("Extraction started"); reload(); } catch (e) { toast(e.message, "error"); } });
  if ($("#xPage")) $("#xPage").onsubmit = async (e) => {
    e.preventDefault();
    const n = +$("#xp").value;
    try {
      const pg = await api(`/api/references/${rid}/pages/${n}`);
      openDialog(`${r.ref_no} – extracted page ${n}`, `<p class="small muted">Text as read from the PDF text layer${r.has_file ? ` · <a href="/api/references/${r.id}/file#page=${n}" target="_blank" rel="noopener">open this page in the PDF ↗</a>` : ""}</p>
        <pre class="page-text">${esc(pg.text || "(no text on this page)")}</pre>
        ${pg.tables.map((t, i) => `<h3>Table ${i + 1}</h3><div class="dt-wrap"><table class="dt">${t.map((row) => `<tr>${row.map((c) => `<td class="small">${esc(c)}</td>`).join("")}</tr>`).join("")}</table></div>`).join("")}`,
      () => $(".modal-box").classList.remove("narrow"));
    } catch (ex) { toast(ex.message, "error"); }
  };
  if (r.extract_status === "running") App.pollers.add(setTimeout(reload, 2500));
});

/* ================================================================ edit details */
function refEditForm(meta, r, done) {
  openDialog(`Edit ${r.ref_no}`, `<form id="ref" novalidate><div class="form-grid">
    <div class="fld full"><label for="e_title" class="req">Reference title</label><input type="text" id="e_title" name="title" maxlength="200" value="${esc(r.title)}"></div>
    <div class="fld"><label for="e_no" class="req">Reference number / code</label><input type="text" id="e_no" name="ref_no" maxlength="60" value="${esc(r.ref_no)}"></div>
    <div class="fld"><label for="e_cat">Category</label><select id="e_cat" name="category">${meta.categories.map((c) => `<option value="${esc(c)}" ${r.category === c ? "selected" : ""}>${esc(CAT_SHORT[c] || c)} – ${esc(c)}</option>`).join("")}</select></div>
    <div class="fld"><label for="e_ver">Version / edition</label><input type="text" id="e_ver" name="version" maxlength="40" value="${esc(r.version)}"></div>
    <div class="fld"><label for="e_src">Issuing authority</label><input type="text" id="e_src" name="source" maxlength="200" value="${esc(r.source)}"></div>
    <div class="fld"><label for="e_pub">Publication date</label><input type="text" id="e_pub" name="pub_date" maxlength="10" value="${esc(r.pub_date)}" placeholder="YYYY or YYYY-MM-DD"></div>
    <div class="fld"><label for="e_eff">Effective date</label><input type="text" id="e_eff" name="effective_date" maxlength="10" value="${esc(r.effective_date)}" placeholder="YYYY-MM-DD"></div>
    <div class="fld full"><label for="e_notes">Technical notes</label><textarea id="e_notes" name="notes" maxlength="4000">${esc(r.notes)}</textarea></div></div>
    <p class="small muted">Every change is recorded in the change log with the previous and new value.</p>
    <div class="form-actions"><button type="button" class="btn ghost" id="eCancel">Cancel</button><button class="btn primary" id="eSave">Save changes</button></div></form>`, () => {
    $(".modal-box").classList.remove("narrow");
    $("#eCancel").onclick = closeDialog;
    $("#ref").onsubmit = async (e) => {
      e.preventDefault();
      const f = formData($("#ref"));
      if (!f.title.trim() || !f.ref_no.trim()) return fieldError($("#ref"), "Reference title and number are required.");
      for (const k of ["pub_date", "effective_date"]) if (f[k].trim() && !DATE_OK.test(f[k].trim())) return fieldError($("#ref"), "Dates: use YYYY, YYYY-MM or YYYY-MM-DD.");
      const body = {};
      ["title", "ref_no", "category", "version", "source", "pub_date", "effective_date", "notes"].forEach((k) => { if ((f[k] || "").trim() !== (r[k] || "")) body[k] = f[k].trim(); });
      if (!Object.keys(body).length) return closeDialog();
      $("#eSave").disabled = true;
      try { await api(`/api/references/${r.id}`, { method: "PATCH", json: body }); closeDialog(); toast("Changes saved"); done(); }
      catch (ex) { fieldError($("#ref"), ex.message); $("#eSave").disabled = false; }
    };
  });
}

/* ================================================================ clause add / edit / review-and-approve */
function clauseDialog(meta, r, c, mode, done) {
  const canApprove = r.perms.approve_clauses;
  const req = c?.requirement || "";
  const title = mode === "approve" ? `Review clause ${c.clause}` : mode === "edit" ? `Edit clause ${c.clause}` : "Add clause";
  const paramInputs = (key, values) => (meta.params[key] || []).map((d) => `<div class="fld"><label for="pp_${esc(d.path)}">${esc(d.label)} (${esc(d.unit)})</label>
      <input type="text" id="pp_${esc(d.path)}" data-param="${esc(d.path)}" inputmode="decimal" value="${values && values[d.path] != null ? esc(fmtLimit(values[d.path])) : ""}" placeholder="rule book: ${esc(d.default == null ? "–" : fmtLimit(d.default))}">
      ${d.kind === "list" ? `<div class="hint">Comma-separated values</div>` : ""}</div>`).join("");
  openDialog(title, `<form id="cf" novalidate>
    ${c?.excerpt ? `<div class="fld"><span class="lbl">Text extracted from ${c.page ? `page ${c.page}` : "the PDF"}${c.page && r.has_file ? ` · <a href="/api/references/${r.id}/file#page=${c.page}" target="_blank" rel="noopener">open page ↗</a>` : ""}</span><pre class="page-text small">${esc(c.excerpt)}</pre>
      <div class="hint">Extracted text is a suggestion only. Check it against the page before approving.</div></div>` : ""}
    <div class="form-grid">
      <div class="fld"><label for="c_no" class="req">Clause number</label><input type="text" id="c_no" name="clause" maxlength="40" value="${esc(c?.clause || "")}" placeholder="e.g. Cl. 2.10.2 or Table 2.1"></div>
      <div class="fld"><label for="c_pg">Source page</label><input type="number" id="c_pg" name="page" min="1" value="${c?.page || ""}"></div>
      <div class="fld full"><label for="c_t">Title</label><input type="text" id="c_t" name="title" maxlength="200" value="${esc(c?.title || "")}"></div>
      <div class="fld full"><label for="c_r" ${mode === "approve" ? `class="req"` : ""}>Requirement (exact wording of the publication)</label><textarea id="c_r" name="requirement" maxlength="4000" rows="4">${esc(req)}</textarea>
        ${mode === "approve" && !req && c?.excerpt ? `<button type="button" class="btn ghost small mt" id="cCopy">Copy the extracted text, then edit it</button>` : ""}</div>
      <div class="fld full"><label for="c_n">Notes</label><input type="text" id="c_n" name="notes" maxlength="2000" value="${esc(c?.notes || "")}"></div>
      <div class="fld full"><label for="c_k">Used by validation rule</label><select id="c_k" name="rule_key"><option value="">– not linked –</option>${Object.entries(meta.rule_keys).map(([k, l]) => `<option value="${k}" ${c?.rule_key === k ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>
        <div class="hint">Link only if this clause sets the requirement that rule checks.</div></div></div>
    <div id="cParams"></div>
    <div class="form-actions"><button type="button" class="btn ghost" id="cfCancel">Cancel</button>
      ${mode === "approve" ? `<button type="button" class="btn ghost" id="cfSaveOnly">Save, keep proposed</button><button class="btn primary">✔ Approve clause</button>`
        : `<button class="btn primary">${mode === "add" ? (canApprove ? "Add approved clause" : "Add as proposed") : "Save"}</button>`}</div></form>`, () => {
    $(".modal-box").classList.remove("narrow");
    const renderParams = () => {
      const k = $("#c_k").value;
      $("#cParams").innerHTML = k && (meta.params[k] || []).length ? `<fieldset class="param-box"><legend>Limits stated in this clause (optional)</legend>
        <p class="small muted">Enter only values printed in this clause. Empty fields keep the built-in rule-book value. Limits take effect only when the clause is approved and the reference is verified, active and in force.</p>
        <div class="form-grid">${paramInputs(k, c?.params)}</div></fieldset>` : "";
    };
    $("#c_k").onchange = renderParams; renderParams();
    if ($("#cCopy")) $("#cCopy").onclick = () => { $("#c_r").value = c.excerpt; $("#c_r").focus(); };
    $("#cfCancel").onclick = closeDialog;
    const collect = () => {
      const f = formData($("#cf"));
      const params = {};
      $$("[data-param]", $("#cf")).forEach((i) => { if (i.value.trim()) params[i.dataset.param] = i.value.trim(); });
      return { clause: f.clause.trim(), title: f.title.trim(), requirement: f.requirement.trim(), notes: f.notes.trim(), rule_key: f.rule_key, page: f.page ? +f.page : null, params };
    };
    const save = async (approve) => {
      const b = collect();
      if (!b.clause) return fieldError($("#cf"), "Clause number is required.");
      if (approve && !b.requirement) return fieldError($("#cf"), "Write the requirement as stated in the publication before approving.");
      if (Object.keys(b.params).length && !b.rule_key) return fieldError($("#cf"), "Link the clause to a validation rule before entering limits.");
      try {
        if (mode === "add") await api(`/api/references/${r.id}/clauses`, { method: "POST", json: { ...b, approve: canApprove } });
        else if (approve) await api(`/api/clauses/${c.id}/approve`, { method: "POST", json: b });
        else await api(`/api/clauses/${c.id}`, { method: "PATCH", json: b });
        closeDialog(); toast(approve ? "Clause approved" : "Clause saved"); done();
      } catch (ex) { fieldError($("#cf"), ex.message); }
    };
    if ($("#cfSaveOnly")) $("#cfSaveOnly").onclick = () => save(false);
    $("#cf").onsubmit = (e) => { e.preventDefault(); save(mode === "approve"); };
  });
}
