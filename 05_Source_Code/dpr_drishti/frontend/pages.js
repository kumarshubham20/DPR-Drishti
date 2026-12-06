/* DPR Drishti v2.0 – pages: dashboard, projects, documents, observations, references, reports, history, users, activity, settings */
const ACT_IC = { "Analysis completed": "✅", "Analysis failed": "⚠️", "Analysis started": "⏳", "Observation reviewed": "📝", "Documents uploaded": "📁",
  "Document deleted": "🗑️", "Project created": "🛣️", "Project updated": "✎", "Project archived": "🗄️", "Report generated": "🖨️", "Versions compared": "⇆",
  "Signed in": "🔑", "Reference added": "📚", "Reference version added": "📚", "Reference edition added": "📚", "Reference verified": "✅",
  "Reference rejected": "⛔", "Reference updated": "✎", "Reference document uploaded": "📄", "Supporting document uploaded": "📎", "Clause approved": "✔",
  "Clause proposed": "📝", "Reference text extracted": "🔎", "Reference taken under review": "🔎", "Reference superseded": "🗄️", "User created": "👤", "User updated": "👤", "Database backup created": "💾" };
const SEV_COLOR = { Critical: "var(--crit)", Major: "var(--major)", Minor: "var(--minor)", Advisory: "var(--adv)" };
function feedHTML(items) {
  if (!items.length) return UI.empty("🗒️", "No activity yet", "Uploads, analyses and reviews will appear here.");
  return `<ul class="feed">${items.map((a) => `<li><span class="fi" aria-hidden="true">${ACT_IC[a.action] || "•"}</span><div style="min-width:0">
    <div><b>${esc(a.action)}</b>${a.project_code ? ` · <a href="#/projects/${a.project_id}">${esc(a.project_code)}</a>` : ""}</div>
    ${a.details ? `<div class="small" style="overflow-wrap:anywhere">${esc(a.details)}</div>` : ""}
    <div class="ft">${esc(a.by_name || "System")} · <time datetime="${esc(a.at)}" title="${esc(fmtDate(a.at))}">${ago(a.at)}</time></div></div></li>`).join("")}</ul>`;
}
async function runDemo(btn) {
  if (btn) btn.disabled = true;
  try { const r = await api("/api/demo", { method: "POST" }); await App.loadProjects(); App.projectId = r.project_id; location.hash = `#/runs/${r.id}`; }
  catch (e) { toast("Could not start the sample analysis: " + e.message, "error"); }
  finally { if (btn) btn.disabled = false; }
}
async function startAnalysis(pid, btn) {
  if (btn) { btn.disabled = true; btn.textContent = "Starting…"; }
  try { const r = await api(`/api/projects/${pid}/analyses`, { method: "POST" }); location.hash = `#/runs/${r.id}`; }
  catch (e) { toast(e.message, "error"); if (btn) { btn.disabled = false; btn.textContent = "▶ Run analysis"; } }
}

/* ================================================================ dashboard */
/* the review route: the real sequence a DPR goes through, with the state of the current project at each step */
function reviewRoute(st) {
  const steps = [
    ["Upload the DPR package", "PDF reports, schedules A–D, TCS, drawings and the cost-estimate workbook go into one project.", st.docs ? `${st.docs} document(s) uploaded` : "No documents yet", st.docs ? "done" : "next", st.pid ? `#/projects/${st.pid}/documents` : "#/projects"],
    ["Read every page", "Text and tables are read from each PDF page and every Excel cell, with the page or cell kept as the source.", st.run ? (st.unread == null ? "Pages read – see the Documents tab" : st.unread.length ? `${st.unread.length} file(s) without readable text – check them` : `${st.pages} pages and every Excel cell read`) : "Waits for the analysis", st.run ? (st.unread?.length ? "next" : "done") : st.docs ? "next" : "", st.run ? `#/runs/${st.run}/docs` : ""],
    ["Compare the documents", "The same structure, chainage, span or quantity is matched across documents and every difference is listed.", st.run ? "Cross-document table ready" : "Waits for the analysis", st.run ? "done" : "", st.run ? `#/runs/${st.run}/xdoc` : ""],
    ["Check against IRC / MoRTH", "Design values are checked against the clause limits in the reference library.", st.run ? "Validation table ready" : "Waits for the analysis", st.run ? "done" : "", st.run ? `#/runs/${st.run}/val` : ""],
    ["Officer decides", "Each finding stays a machine suggestion until you confirm, edit or reject it.", st.run ? `${st.reviewed} of ${st.findings} decided` : "Nothing to decide yet", st.run ? (st.reviewed >= st.findings && st.findings ? "done" : "next") : "", st.run ? `#/runs/${st.run}` : ""],
    ["Issue the report", "Printable review report, Excel register and a draft letter to the consultant.", st.run ? "Reports available" : "After the review", st.run && st.reviewed ? "done" : "", st.run ? "#/reports" : ""],
  ];
  const nxt = steps.findIndex((s) => s[3] === "next");
  return `<ol class="road" aria-label="Review steps for the current project">${steps.map(([t, d, s, state, href], i) => `<li class="road-step ${state} ${i === nxt ? "now" : ""}">
      <span class="road-km" aria-hidden="true">km ${i}</span><span class="road-pin" aria-hidden="true">${state === "done" ? "✓" : i + 1}</span>
      <b>${href ? `<a href="${href}">${esc(t)}</a>` : esc(t)}</b><small>${esc(d)}</small><span class="road-st">${state === "done" ? "Done" : i === nxt ? "Your next step" : "Later"} · ${esc(s)}</span></li>`).join("")}</ol>`;
}

/* what is compared with what – shown on the dashboard so every check is visible */
const COMPARISONS = [
  ["Schedule B", "DPR main report", "Structures: kind, chainage, span arrangement, skew", "comparison"],
  ["TCS schedule", "Schedule B", "Cross-section type for every stretch; lengths, gaps and overlaps", "comparison"],
  ["TCS drawings", "TCS schedule", "A drawing for every cross-section type; carriageway and camber on the sheet", "drawings"],
  ["GA / structure drawings", "Schedule B", "Title block, chainage, spans, length and width read from the sheet", "drawings"],
  ["Cost estimate", "Its own totals", "Quantity × rate, block totals, recap lines and percentages", "boq"],
  ["Design parameters", "IRC / MoRTH clauses", "Clearance, carriageway, design speed and other limits", "validation"],
  ["Coordinates in documents", "Project chainage limits", "Location inside the stretch and in chainage order", "gis"],
  ["Earlier analysis", "Revised documents", "What changed and which documents it affects", "changes"],
];
function comparisonMap() {
  return `<ul class="cmp-map">${COMPARISONS.map(([a, b, what, href]) => `<li><a href="#/${href}"><span class="cmp-doc">${esc(a)}</span><span class="cmp-vs" aria-label="compared with">⇄</span><span class="cmp-doc">${esc(b)}</span><span class="cmp-what">${esc(what)}</span></a></li>`).join("")}</ul>`;
}

on(/^#\/(?:dashboard)?$/, async (token) => {
  const box = page("dashboard", `<div id="dBody">${UI.loading("Loading dashboard…")}</div>`);
  let d, runs = [];
  const pid = App.projectId;
  try { [d, runs] = await Promise.all([api("/api/dashboard"), pid ? api(`/api/runs?project_id=${pid}`) : Promise.resolve([])]); }
  catch (e) { if (alive(token)) { $("#dBody").innerHTML = UI.error("Could not load the dashboard: " + e.message, "dRetry"); $("#dRetry").onclick = route; } return; }
  if (!alive(token)) return;
  const p = pid ? App.project(pid) : null;
  const rp = d.recent_projects.find((x) => x.id === pid) || {};
  const run = runs.find((r) => r.status === "done");
  const st = { pid, docs: rp.documents || 0, run: run?.id, pages: run?.pages_read ?? run?.pages ?? "all", findings: run?.total ?? 0, reviewed: run?.reviewed ?? 0, unread: run ? run.unreadable : null };
  const o = d.observations, sevTot = Math.max(1, ...Object.values(o.by_severity));
  const areaTot = Math.max(1, ...Object.values(o.by_area), 1);
  box.innerHTML = `
  <section class="sign" aria-label="Current project">
    <div class="sign-top"><div><span class="sign-nh">${esc(p?.nh_number || "NH")}</span><h1 class="sign-title">${p ? esc(p.name) : `Welcome, ${esc(App.user.full_name.split(" ")[0])}`}</h1>
      <p class="sign-sub">${p ? [p.code, p.start_location && p.end_location ? `${p.start_location} to ${p.end_location}` : "", p.length_km ? `${p.length_km} km` : ""].filter(Boolean).map(esc).join("  ·  ") : "Choose or create a project to start a review."}</p></div>
      <div class="sign-actions">${App.canEdit ? `<a class="btn sign-btn" href="#/projects/new">＋ New project</a><button class="btn sign-btn solid" id="dDemo">▶ Analyse NHAI sample</button>` : ""}</div></div>
    <h2 class="sign-h">How this DPR is reviewed</h2>
    ${reviewRoute(st)}
  </section>
  <div class="kpis dash-kpis">
    <a class="kpi accent" href="#/projects"><span class="kl">Active projects</span><span class="kn">${d.projects.total}</span><span class="ks">${d.projects.by_status["Under Review"]} under review, ${d.projects.archived} archived</span></a>
    <a class="kpi" href="#/documents"><span class="kl">Documents</span><span class="kn">${d.documents.total}</span><span class="ks">${fmtBytes(d.documents.bytes)} stored</span></a>
    <a class="kpi" href="#/history"><span class="kl">Analyses</span><span class="kn">${d.analyses.total}</span><span class="ks">${d.analyses.running ? `${d.analyses.running} running now` : "none running"}</span></a>
    <a class="kpi danger" href="#/observations?severity=Critical&origin=open"><span class="kl">Critical findings</span><span class="kn">${o.by_severity.Critical}</span><span class="ks">${o.by_severity.Major} major, ${o.by_severity.Minor} minor</span></a>
    <a class="kpi warn" href="#/observations?origin=ai"><span class="kl">Waiting for your decision</span><span class="kn">${o.pending}</span><span class="ks">${o.confirmed} confirmed, ${o.rejected} rejected</span></a>
  </div>
  <div class="dash-grid">
    <div class="stack">
      <div class="card"><div class="card-h"><h2>What is compared with what</h2><p class="muted small">Every check DPR Drishti runs. Open one to see the result for the current project.</p></div>${comparisonMap()}</div>
      <div class="card"><div class="card-h"><h2>Findings by importance</h2><p class="muted small">Latest analysis of each project. Rejected findings are left out.</p></div>
        ${o.total ? Object.entries(o.by_severity).map(([k, n]) => `<a class="hbar" href="#/observations?severity=${k}&origin=open" aria-label="${n} ${k}"><span>${UI.sevBadge(k)}</span><span class="track"><i style="width:${(n / sevTot) * 100}%;background:${SEV_COLOR[k]}"></i></span><b>${n}</b></a>`).join("")
          : UI.empty("📊", "No findings yet", "Run an analysis to see how serious the problems are.")}
        ${Object.keys(o.by_area).length ? `<h3 class="sub-h">By review area</h3>` + Object.entries(o.by_area).sort((a, b) => b[1] - a[1]).map(([k, n]) => `<div class="hbar area"><span class="small">${esc(k)}</span><span class="track"><i style="width:${(n / areaTot) * 100}%"></i></span><b>${n}</b></div>`).join("") : ""}
      </div>
      <div class="card"><div class="card-h row between"><h2>Recent projects</h2><a class="small" href="#/projects">All projects</a></div>
        ${d.recent_projects.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Project</th><th>NH</th><th>Status</th><th class="num">Docs</th><th>Last analysis</th><th class="num">Findings</th></tr></thead><tbody>
          ${d.recent_projects.map((p) => `<tr><td><a href="#/projects/${p.id}">${esc(p.code)}</a><div class="small muted">${esc(p.name.length > 60 ? p.name.slice(0, 58) + "…" : p.name)}</div></td><td>${esc(p.nh_number || "–")}</td>
            <td>${UI.statusTag(p.status)}</td><td class="num">${p.documents}</td><td>${p.last_run ? `<a href="#/runs/${p.last_run}">${UI.statusTag(p.last_run_status)}</a>` : `<span class="muted small">none</span>`}</td>
            <td class="num">${p.observations ?? "–"}${p.critical ? ` <span class="badge Critical" title="critical">${p.critical}</span>` : ""}</td></tr>`).join("")}</tbody></table></div>`
          : UI.empty("🛣️", "No projects yet", "Create a project or analyse the NHAI sample to get started.", App.canEdit ? `<a class="btn primary small" href="#/projects/new">＋ New project</a>` : "")}
      </div>
    </div>
    <div class="stack">
      <div class="card"><div class="card-h"><h2>Engineering intelligence</h2><p class="muted small">For the project selected at the top. Every result shows its source and waits for an engineer's confirmation.</p></div><div class="qa">
        <a href="#/drawings"><span class="qi">📐</span><b>Drawings</b><small>Title blocks against the schedules</small></a>
        <a href="#/boq"><span class="qi">💰</span><b>BOQ & cost audit</b><small>Arithmetic, totals and recap</small></a>
        <a href="#/changes"><span class="qi">🔁</span><b>Change impact</b><small>What a revision affects</small></a>
        <a href="#/gis"><span class="qi">🌐</span><b>Locations</b><small>Coordinates in the documents</small></a>
        <a href="#/trust"><span class="qi">🎯</span><b>Accuracy & trust</b><small>Measured from your decisions</small></a>
      </div></div>
      <div class="card"><div class="card-h"><h2>Quick actions</h2></div><div class="qa">
        ${App.canEdit ? `<a href="#/documents"><span class="qi">⬆️</span><b>Upload documents</b><small>To the current project</small></a>` : ""}
        <a href="#/observations?origin=ai"><span class="qi">📝</span><b>Review findings</b><small>${o.pending} waiting</small></a>
        <a href="#/reports"><span class="qi">🖨️</span><b>Print a report</b><small>PDF and Excel</small></a>
        <a href="#/references"><span class="qi">📚</span><b>Reference library</b><small>Codes and circulars</small></a>
        <a href="#/help"><span class="qi">❓</span><b>Help</b><small>How the review works</small></a>
      </div></div>
      <div class="card"><div class="card-h row between"><h2>Recent activity</h2><a class="small" href="#/activity">Full log</a></div>${feedHTML(d.activity)}</div>
    </div>
  </div>`;
  if ($("#dDemo")) $("#dDemo").onclick = (e) => runDemo(e.currentTarget);
});

/* ================================================================ projects list */
function projectsQuery() { return new URLSearchParams((location.hash.split("?")[1]) || ""); }
on(/^#\/projects(?:\?.*)?$/, async (token) => {
  const qs = projectsQuery();
  const box = page("projects", pageHeader("Projects", "Each project keeps its own documents and analyses: documents of different projects are never mixed.",
    App.canEdit ? `<a class="btn primary" href="#/projects/new">＋ New project</a>` : "") +
    `<div class="card"><div class="filters">
      <label class="sr" for="pQ">Search projects</label><input id="pQ" type="search" placeholder="Search name, Project ID, NH number, location" value="${esc(qs.get("q") || "")}">
      <label class="sr" for="pState">State</label><select id="pState"><option value="">All states</option></select>
      <label class="sr" for="pStatus">Status</label><select id="pStatus"><option value="">All statuses</option>${App.options.project_statuses.map((s) => `<option ${qs.get("status") === s ? "selected" : ""}>${esc(s)}</option>`).join("")}</select>
      <label class="check"><input type="checkbox" id="pArch" ${qs.get("archived") === "1" ? "checked" : ""}> Archived</label>
    </div><div id="pList">${UI.loading()}</div></div>`);
  const load = async () => {
    const params = new URLSearchParams({ q: $("#pQ").value.trim(), state: $("#pState").value, status: $("#pStatus").value, archived: $("#pArch").checked ? 1 : 0 });
    history.replaceState(null, "", "#/projects?" + params.toString());
    $("#pList").innerHTML = UI.loading();
    let r;
    try { r = await api("/api/projects?" + params.toString()); } catch (e) { if (alive(token)) $("#pList").innerHTML = UI.error(e.message); return; }
    if (!alive(token)) return;
    const st = $("#pState"), cur = st.value || qs.get("state") || "";
    st.innerHTML = `<option value="">All states</option>` + r.states.map((s) => `<option ${s === cur ? "selected" : ""}>${esc(s)}</option>`).join("");
    const filtered = params.get("q") || params.get("state") || params.get("status");
    $("#pList").innerHTML = r.projects.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Project ID</th><th>Name</th><th>NH</th><th>State</th><th class="num">Length</th><th>Status</th><th>Officer</th><th class="num">Docs</th><th>Last analysis</th><th>Updated</th></tr></thead><tbody>
      ${r.projects.map((p) => `<tr><td><a href="#/projects/${p.id}">${esc(p.code)}</a>${p.is_sample ? ` <span class="tag info">sample</span>` : ""}</td><td>${esc(p.name)}</td><td>${esc(p.nh_number || "–")}</td><td>${esc(p.state || "–")}</td>
        <td class="num">${p.length_km ? p.length_km + " km" : "–"}</td><td>${UI.statusTag(p.status)}</td><td class="small">${esc(p.officer?.full_name || "–")}</td><td class="num">${p.documents}</td>
        <td>${p.last_run ? `<a href="#/runs/${p.last_run.id}">${UI.statusTag(p.last_run.status)}</a> <span class="small muted">${p.last_done_run?.total ?? ""}${p.last_done_run ? " findings" : ""}</span>` : `<span class="muted small">none</span>`}</td>
        <td class="small muted">${ago(p.updated_at)}</td></tr>`).join("")}</tbody></table></div>`
      : filtered ? UI.empty("🔍", "No project matches these filters", "Clear the search or choose another state or status.")
      : $("#pArch").checked ? UI.empty("🗄️", "No archived projects")
      : UI.empty("🛣️", "No projects yet", "A project holds one DPR package: its documents, analyses and reports.", App.canEdit ? `<a class="btn primary small" href="#/projects/new">＋ Create the first project</a> <button class="btn secondary small" id="pDemo">▶ Use the NHAI sample</button>` : "");
    if ($("#pDemo")) $("#pDemo").onclick = (e) => runDemo(e.currentTarget);
  };
  let t;
  $("#pQ").oninput = () => { clearTimeout(t); t = setTimeout(load, 300); };
  ["#pState", "#pStatus", "#pArch"].forEach((s) => ($(s).onchange = load));
  load();
});

/* ================================================================ project form */
async function projectForm(pid, token) {
  const editing = !!pid;
  if (!App.canEdit) return page("projects", UI.error("Your role (reviewer) cannot create or edit projects."));
  const box = page("projects", pageHeader(editing ? "Edit project" : "New project", `<a href="#/projects">Projects</a>${editing ? ` / <a href="#/projects/${pid}">project</a>` : ""}`) + `<div class="card">${UI.loading()}</div>`);
  let p = {}, users = [];
  try {
    [users, p] = await Promise.all([api("/api/users/directory"), editing ? api(`/api/projects/${pid}`) : Promise.resolve({})]);
  } catch (e) { if (alive(token)) box.querySelector(".card").innerHTML = UI.error(e.message); return; }
  if (!alive(token)) return;
  const memberIds = new Set((p.members || []).map((m) => m.id));
  const opt = (list, cur) => list.map((x) => `<option ${x === cur ? "selected" : ""}>${esc(x)}</option>`).join("");
  box.querySelector(".card").innerHTML = `<form id="pf" novalidate><div class="form-grid">
    <div class="fld"><label for="f_code" class="req">Project ID</label><input id="f_code" name="code" maxlength="40" value="${esc(p.code || "")}" ${editing ? "disabled" : "required"} placeholder="e.g. NHAI/GJ/NH-753B/PKG-1"><div class="hint">${editing ? "The Project ID cannot be changed." : "Unique. Letters, numbers, space . _ / -"}</div></div>
    <div class="fld"><label for="f_name" class="req">Project name</label><input id="f_name" name="name" maxlength="150" required value="${esc(p.name || "")}"></div>
    <div class="fld"><label for="f_nh">NH number</label><input id="f_nh" name="nh_number" maxlength="20" value="${esc(p.nh_number || "")}" placeholder="e.g. NH-753B"></div>
    <div class="fld"><label for="f_state">State</label><input id="f_state" name="state" maxlength="60" value="${esc(p.state || "")}" list="stateList"></div>
    <div class="fld"><label for="f_start">Start location / chainage</label><input id="f_start" name="start_location" maxlength="120" value="${esc(p.start_location || "")}"></div>
    <div class="fld"><label for="f_end">End location / chainage</label><input id="f_end" name="end_location" maxlength="120" value="${esc(p.end_location || "")}"></div>
    <div class="fld"><label for="f_len">Project length (km)</label><input id="f_len" name="length_km" type="number" min="0.01" max="4999" step="0.001" value="${p.length_km ?? ""}"></div>
    <div class="fld"><label for="f_cat">Category</label><select id="f_cat" name="category">${opt(App.options.project_categories, p.category || "Widening / upgradation")}</select></div>
    <div class="fld"><label for="f_status">Status</label><select id="f_status" name="status">${opt(App.options.project_statuses, p.status || "Active")}</select></div>
    <div class="fld"><label for="f_off">Assigned officer</label><select id="f_off" name="assigned_officer_id"><option value="">– not assigned –</option>${users.map((u) => `<option value="${u.id}" ${p.assigned_officer_id === u.id ? "selected" : ""}>${esc(u.full_name)}${u.designation ? ", " + esc(u.designation) : ""} (${u.role})</option>`).join("")}</select></div>
    <div class="fld full"><label for="f_mem">Project team (can see this project)</label><select id="f_mem" name="member_ids" multiple size="${Math.min(6, Math.max(3, users.length))}">${users.map((u) => `<option value="${u.id}" ${memberIds.has(u.id) ? "selected" : ""}>${esc(u.full_name)} (${u.role})</option>`).join("")}</select><div class="hint">Ctrl / Cmd + click to select several. Administrators see every project. ${editing ? "" : "You are added automatically."}</div></div>
    <div class="fld full"><label for="f_desc">Description</label><textarea id="f_desc" name="description" maxlength="2000">${esc(p.description || "")}</textarea></div>
  </div><datalist id="stateList">${["Andhra Pradesh", "Assam", "Bihar", "Chhattisgarh", "Delhi", "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Odisha", "Punjab", "Rajasthan", "Tamil Nadu", "Telangana", "Uttar Pradesh", "Uttarakhand", "West Bengal"].map((s) => `<option>${s}</option>`).join("")}</datalist>
  <div class="form-actions"><a class="btn ghost" href="${editing ? `#/projects/${pid}` : "#/projects"}">Cancel</a><button class="btn primary" type="submit" id="pfSave">${editing ? "Save changes" : "Create project"}</button></div></form>`;
  $("#pf").onsubmit = async (e) => {
    e.preventDefault();
    const f = formData($("#pf"));
    const body = { name: f.name.trim(), nh_number: f.nh_number.trim(), state: f.state.trim(), start_location: f.start_location.trim(), end_location: f.end_location.trim(),
      length_km: f.length_km === "" ? null : +f.length_km, category: f.category, status: f.status, description: f.description.trim(),
      assigned_officer_id: f.assigned_officer_id ? +f.assigned_officer_id : null, member_ids: f.member_ids.map(Number) };
    if (!editing) body.code = f.code.trim();
    if (!editing && !/^[A-Za-z0-9][A-Za-z0-9 ._/\-]{1,39}$/.test(body.code)) return fieldError($("#pf"), "Project ID: 2–40 characters, letters, numbers, space . _ / -");
    if (!body.name) return fieldError($("#pf"), "Project name is required.");
    if (body.length_km !== null && !(body.length_km > 0 && body.length_km < 5000)) return fieldError($("#pf"), "Project length must be between 0 and 5000 km.");
    fieldError($("#pf"), "");
    const btn = $("#pfSave"); btn.disabled = true;
    try {
      const r = await api(editing ? `/api/projects/${pid}` : "/api/projects", { method: editing ? "PATCH" : "POST", json: body });
      await App.loadProjects(); App.projectId = r.id;
      toast(editing ? "Project saved" : "Project created – now add its documents");
      location.hash = editing ? `#/projects/${r.id}` : `#/projects/${r.id}/documents`;
    } catch (ex) { fieldError($("#pf"), ex.message); btn.disabled = false; }
  };
}
on(/^#\/projects\/new$/, (token) => projectForm(null, token));
on(/^#\/projects\/(\d+)\/edit$/, (pid, token) => projectForm(+pid, token));

/* ================================================================ project detail */
on(/^#\/projects\/(\d+)(?:\/(overview|documents|analyses))?$/, async (pid, tab, token) => {
  pid = +pid; tab = tab || "overview";
  App.projectId = pid;
  const box = page(tab === "documents" ? "documents" : "projects", UI.loading("Loading project…"));
  let p;
  try { p = await api(`/api/projects/${pid}`); }
  catch (e) { if (alive(token)) box.innerHTML = pageHeader("Project", `<a href="#/projects">Projects</a>`) + UI.error(e.status === 403 ? "You are not assigned to this project." : e.message); return; }
  if (!alive(token)) return;
  const active = p.documents_list.filter((d) => d.state === "active");
  const done = p.runs_list.filter((r) => r.status === "done");
  const running = p.runs_list.find((r) => r.status === "running");
  const actions = (p.can_edit ? `<a class="btn ghost" href="#/projects/${pid}/edit">✎ Edit</a>` : "") +
    (App.canEdit ? `<button class="btn ghost" id="pjArch">${p.archived ? "↺ Restore" : "🗄️ Archive"}</button>` : "") +
    (done.length ? `<a class="btn secondary" href="#/runs/${done[0].id}">Open latest results</a>` : "") +
    (p.can_edit ? `<button class="btn primary" id="pjRun" ${active.some((d) => d.analysable) && !running ? "" : "disabled"} title="${running ? "An analysis is already running" : active.some((d) => d.analysable) ? "Analyse all active PDF / Excel documents" : "Upload a PDF or Excel document first"}">▶ Run analysis</button>` : "");
  box.innerHTML = pageHeader(p.name, `<a href="#/projects">Projects</a> / ${esc(p.code)} ${p.is_sample ? `<span class="tag info">NHAI sample – demonstration data</span>` : ""} ${p.archived ? `<span class="tag warn">archived</span>` : ""}`, actions) +
    `<nav class="ptabs" aria-label="Project sections">
      <a href="#/projects/${pid}" class="${tab === "overview" ? "on" : ""}">Overview</a>
      <a href="#/projects/${pid}/documents" class="${tab === "documents" ? "on" : ""}">Documents<span class="cnt">${active.length}</span></a>
      <a href="#/projects/${pid}/analyses" class="${tab === "analyses" ? "on" : ""}">Analyses &amp; versions<span class="cnt">${p.runs_list.length}</span></a></nav>
    ${running ? `<div class="alert info-alert" style="margin-bottom:14px"><span class="spin"></span>An analysis is running. <a href="#/runs/${running.id}">Follow progress →</a></div>` : ""}
    <div id="pjBody"></div>`;
  if ($("#pjRun")) $("#pjRun").onclick = (e) => startAnalysis(pid, e.currentTarget);
  if ($("#pjArch")) $("#pjArch").onclick = async () => {
    const arch = !p.archived;
    if (!(await confirmDialog(arch ? "Archive project" : "Restore project", arch ? "The project is hidden from lists and becomes read-only. Documents, analyses and reports are kept and it can be restored at any time." : "The project becomes active and editable again.", arch ? "Archive" : "Restore"))) return;
    try { await api(`/api/projects/${pid}/archive?archived=${arch}`, { method: "POST" }); await App.loadProjects(); toast(arch ? "Project archived" : "Project restored"); route(); }
    catch (e) { toast(e.message, "error"); }
  };
  const body = $("#pjBody");
  if (tab === "overview") projectOverview(body, p, done);
  else if (tab === "documents") projectDocuments(body, p, token);
  else projectAnalyses(body, p);
});

function projectOverview(body, p, done) {
  const last = done[0];
  body.innerHTML = `<div class="dash-grid"><div class="stack">
    <div class="card"><h2>Project details</h2><dl class="kv-grid">
      <dt>Project ID</dt><dd>${esc(p.code)}</dd><dt>NH number</dt><dd>${esc(p.nh_number || "–")}</dd><dt>State</dt><dd>${esc(p.state || "–")}</dd>
      <dt>From</dt><dd>${esc(p.start_location || "–")}</dd><dt>To</dt><dd>${esc(p.end_location || "–")}</dd><dt>Length</dt><dd>${p.length_km ? p.length_km + " km" : "–"}</dd>
      <dt>Category</dt><dd>${esc(p.category)}</dd><dt>Status</dt><dd>${UI.statusTag(p.status)}</dd>
      <dt>Assigned officer</dt><dd>${esc(p.officer ? p.officer.full_name + (p.officer.designation ? ", " + p.officer.designation : "") : "–")}</dd>
      <dt>Team</dt><dd>${p.members.length ? p.members.map((m) => esc(m.full_name)).join(", ") : "–"}</dd>
      <dt>Created</dt><dd>${fmtDay(p.created_at)}</dd></dl>
      ${p.description ? `<p class="mt">${esc(p.description)}</p>` : ""}</div></div>
    <div class="stack"><div class="card"><h2>Latest analysis</h2>${last ? `
      <div class="hbar" style="grid-template-columns:110px 1fr 44px">${["critical", "major", "minor", "advisory"].map((k) => {
        const n = last[k] || 0, K = k[0].toUpperCase() + k.slice(1);
        return `<span>${UI.sevBadge(K)}</span><span class="track"><i style="width:${(n / Math.max(1, last.total)) * 100}%;background:${SEV_COLOR[K]}"></i></span><b>${n}</b>`;
      }).join("")}</div>
      <p class="muted small">${fmtDate(last.created_at)} · ${plural(last.doc_count, "document")} · by ${esc(last.by_name || "–")}</p>
      <div class="row gap wrap"><a class="btn primary small" href="#/runs/${last.id}">Open findings</a><a class="btn secondary small" href="#/runs/${last.id}/xdoc">⇆ Cross-document</a>
        <a class="btn secondary small" href="#/runs/${last.id}/val">📏 Validation</a><a class="btn ghost small" href="#/reports">🖨️ Reports</a></div>`
      : UI.empty("🔎", "Not analysed yet", p.documents ? "Run the analysis to check the documents." : "Upload the DPR documents first.", p.can_edit ? `<a class="btn primary small" href="#/projects/${p.id}/documents">⬆ Upload documents</a>` : "")}</div></div></div>`;
}

/* ---------------- documents: upload queue + list ---------------- */
const UPLOAD_EXT = /\.(pdf|xlsx|xlsm|zip|docx?|pptx?|xls|csv|txt|dwg|dxf|jpe?g|png|tiff?)$/i;
function projectDocuments(body, p, token) {
  const cats = App.options.document_categories;
  const canEdit = p.can_edit;
  body.innerHTML = `${canEdit ? `<div class="card">
    <div class="row between wrap gap"><h2>⬆ Upload documents</h2><span class="muted small">PDF and Excel are analysed · ZIP is unpacked · office, image and CAD files are stored</span></div>
    <div class="row gap wrap" style="margin-bottom:10px">
      <div class="fld" style="min-width:230px"><label for="upCat">Category</label><select id="upCat"><option value="auto">Detect automatically</option>${cats.map((c) => `<option>${esc(c)}</option>`).join("")}</select></div>
      <label class="check" style="margin-top:22px"><input type="checkbox" id="upRev"> These are revised versions (replace the older file of the same document)</label>
    </div>
    <div id="upDrop" class="drop" tabindex="0" role="button" aria-label="Choose files, a folder or zip packages to upload">
      <div class="drop-icon" aria-hidden="true">📂</div><div class="drop-main">Drag &amp; drop files, folders or .zip here</div>
      <div class="muted small">or use the buttons below · up to 1 GB per file</div>
      <input id="upFiles" type="file" multiple hidden><input id="upFolder" type="file" webkitdirectory multiple hidden></div>
    <div class="row gap wrap pick-row"><button type="button" class="btn secondary small" id="upPick">📄 Choose files or .zip</button>
      <button type="button" class="btn secondary small" id="upPickDir">📁 Choose a folder</button>
      <button type="button" class="btn primary small" id="upStart" disabled>Upload</button><button type="button" class="btn ghost small" id="upClear" hidden>Clear list</button></div>
    <ul class="uq" id="upQueue" aria-live="polite"></ul></div>` : (p.archived ? `<div class="alert info-alert" style="margin-bottom:14px">This project is archived and read-only.</div>` : "")}
  <div class="card"><div class="row between wrap gap"><h2>Project documents</h2>
    <div class="filters" style="margin:0"><label class="sr" for="dQ">Filter documents</label><input id="dQ" type="search" placeholder="Filter by name">
    <label class="sr" for="dCat">Category</label><select id="dCat"><option value="">All categories</option>${cats.map((c) => `<option>${esc(c)}</option>`).join("")}</select>
    <label class="check"><input type="checkbox" id="dOld"> Show replaced versions</label></div></div>
    <div id="docList"></div></div>`;
  const all = p.documents_list;
  const renderDocs = () => {
    const q = $("#dQ").value.trim().toLowerCase(), c = $("#dCat").value, old = $("#dOld").checked;
    const ds = all.filter((d) => (old || d.state === "active") && (!c || d.category === c) && (!q || d.name.toLowerCase().includes(q)));
    $("#docList").innerHTML = ds.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Document</th><th>Category</th><th>Processing</th><th>Extraction</th><th class="num">Pages</th><th class="num">Size</th><th>Uploaded</th><th><span class="sr">Actions</span></th></tr></thead><tbody>
      ${ds.map((d) => `<tr ${d.state !== "active" ? `style="opacity:.6"` : ""}><td style="overflow-wrap:anywhere"><b>${esc(d.name)}</b>${d.state === "superseded" ? ` <span class="tag">replaced by a newer version</span>` : ""}${d.supersedes_id ? ` <span class="tag info">revised version</span>` : ""}${d.source === "sample" ? ` <span class="tag info">sample, read in place</span>` : ""}${d.engine_type ? `<div class="small muted">recognised as ${esc(d.engine_type)}</div>` : ""}</td>
        <td>${canEdit && d.state === "active" ? `<label class="sr" for="dc${d.id}">Category of ${esc(d.name)}</label><select id="dc${d.id}" data-cat="${d.id}" style="min-height:34px;padding:4px 8px;font-size:13px">${cats.map((x) => `<option ${x === d.category ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>` : esc(d.category)}</td>
        <td>${d.processing === "Processed" ? `<span class="tag ok">Processed</span>` : d.processing === "Failed" ? `<span class="tag bad">Failed</span>` : d.processing.startsWith("Stored") ? `<span class="tag">Stored only</span>` : `<span class="tag warn">${esc(d.processing)}</span>`}</td>
        <td class="small">${esc(d.extraction)}</td><td class="num">${d.pages ?? "–"}</td><td class="num">${fmtBytes(d.size)}</td>
        <td class="small">${esc(d.uploaded_by_name || "–")}<div class="muted">${fmtDay(d.uploaded_at)}</div></td>
        <td style="white-space:nowrap">${/\.pdf$/i.test(d.name) ? `<button class="btn ghost small" data-prev="${d.id}" aria-label="Preview ${esc(d.name)}">👁</button>` : ""}
          <a class="btn ghost small" href="/api/documents/${d.id}/file" aria-label="Download ${esc(d.name)}">⬇</a>
          ${canEdit && d.state === "active" ? `<button class="btn ghost small" data-del="${d.id}" aria-label="Delete ${esc(d.name)}">🗑</button>` : ""}</td></tr>`).join("")}</tbody></table></div>`
      : all.length ? UI.empty("🔍", "No document matches the filter") : UI.empty("📁", "No documents yet", "Upload the DPR report, schedules, drawings and the cost estimate of this project.");
    $$("[data-cat]").forEach((s) => (s.onchange = async () => {
      try { await api(`/api/documents/${s.dataset.cat}`, { method: "PATCH", json: { category: s.value } }); all.find((d) => d.id === +s.dataset.cat).category = s.value; toast("Category saved"); }
      catch (e) { toast(e.message, "error"); }
    }));
    $$("[data-del]").forEach((b) => (b.onclick = async () => {
      const d = all.find((x) => x.id === +b.dataset.del);
      const extra = d.source === "sample" ? " The NHAI sample file itself stays on disk." : d.supersedes_id ? " The previous version becomes active again." : "";
      if (!(await confirmDialog("Delete document", `Remove <b>${esc(d.name)}</b> from this project? Earlier analyses keep their results.${extra}`, "Delete", true))) return;
      try { await api(`/api/documents/${d.id}`, { method: "DELETE" }); toast("Document deleted"); route(); } catch (e) { toast(e.message, "error"); }
    }));
    $$("[data-prev]").forEach((b) => (b.onclick = () => previewDoc(all.find((x) => x.id === +b.dataset.prev))));
  };
  $("#dQ").oninput = renderDocs; $("#dCat").onchange = renderDocs; $("#dOld").onchange = renderDocs;
  renderDocs();
  if (canEdit) wireUploader(p, token);
}
function previewDoc(d) {
  let pg = 1;
  const draw = () => {
    $("#dlgBody").innerHTML = `<div class="row between wrap gap" style="margin-bottom:8px"><span class="pgnav"><button class="btn ghost small" id="pvPrev" ${pg <= 1 ? "disabled" : ""}>‹ Page</button>
      <b>${pg}${d.pages ? " / " + d.pages : ""}</b><button class="btn ghost small" id="pvNext" ${d.pages && pg >= d.pages ? "disabled" : ""}>Page ›</button></span>
      <a class="btn ghost small" href="/api/documents/${d.id}/file#page=${pg}" target="_blank" rel="noopener">Open full PDF ↗</a></div>
      <div class="loading" id="pvLoad">Loading page…</div><img id="pvImg" alt="${esc(d.name)} page ${pg}" style="width:100%;border:1px solid var(--line);border-radius:8px" hidden src="/api/documents/${d.id}/preview?page=${pg}">`;
    $("#pvImg").onload = () => { $("#pvLoad").hidden = true; $("#pvImg").hidden = false; };
    $("#pvImg").onerror = () => { $("#pvLoad").textContent = "This page could not be shown."; };
    $("#pvPrev").onclick = () => { pg--; draw(); };
    $("#pvNext").onclick = () => { pg++; draw(); };
  };
  openDialog(d.name, "", draw);
  $("#dlg .modal-box").classList.remove("narrow");
  const restore = new MutationObserver(() => { if ($("#dlg").hidden) { $("#dlg .modal-box").classList.add("narrow"); restore.disconnect(); } });
  restore.observe($("#dlg"), { attributes: true, attributeFilter: ["hidden"] });
}
function wireUploader(p, token) {
  const queue = [];         // {file, state: ready|uploading|done|error|cancelled, pct, msg, xhr}
  let busy = false;
  const dz = $("#upDrop"), fi = $("#upFiles"), fo = $("#upFolder");
  const add = (list) => {
    let skipped = [];
    for (const f of list) {
      if (f.name.startsWith(".")) continue;
      if (!UPLOAD_EXT.test(f.name)) { skipped.push(f.name); continue; }
      if (queue.some((q) => q.file.name === f.name && q.file.size === f.size && q.state !== "done")) continue;
      queue.push({ file: f, state: "ready", pct: 0, msg: "" });
    }
    // nothing is dropped silently: unsupported files are listed with the reason
    skipped.forEach((n) => queue.push({ file: { name: n, size: 0 }, state: "error", pct: 0, msg: "file type not accepted", noretry: true }));
    draw();
  };
  const draw = () => {
    $("#upQueue").innerHTML = queue.map((q, i) => `<li class="${q.state === "error" || q.state === "cancelled" ? "err" : q.state === "done" ? "done" : ""}">
      <span style="overflow-wrap:anywhere"><b>${esc(q.file.name)}</b> <span class="muted small">${q.file.size ? fmtBytes(q.file.size) : ""}</span>
        <span class="small"> · ${q.state === "ready" ? "ready" : q.state === "uploading" ? (q.pct < 100 ? `uploading ${q.pct}%` : "unpacking and checking…") : q.state === "cancelled" ? "cancelled" : esc(q.msg)}</span></span>
      <span class="row gap">${q.state === "uploading" ? `<button class="btn ghost small" data-cancel="${i}">Cancel</button>` : ""}
        ${(q.state === "error" || q.state === "cancelled") && !q.noretry ? `<button class="btn ghost small" data-retry="${i}">Retry</button>` : ""}
        ${q.state !== "uploading" ? `<button class="btn ghost small" data-rm="${i}" aria-label="Remove ${esc(q.file.name)} from the list">✕</button>` : ""}</span>
      <span class="uq-bar"><i style="width:${q.state === "done" ? 100 : q.pct}%"></i></span></li>`).join("");
    $$("[data-cancel]").forEach((b) => (b.onclick = () => queue[+b.dataset.cancel].xhr?.abort()));
    $$("[data-retry]").forEach((b) => (b.onclick = () => { const q = queue[+b.dataset.retry]; q.state = "ready"; q.pct = 0; q.msg = ""; draw(); upload(); }));
    $$("[data-rm]").forEach((b) => (b.onclick = () => { queue.splice(+b.dataset.rm, 1); draw(); }));
    const ready = queue.filter((q) => q.state === "ready").length;
    $("#upStart").disabled = busy || !ready;
    $("#upStart").textContent = ready ? `Upload ${plural(ready, "file")}` : "Upload";
    $("#upClear").hidden = busy || !queue.length;
  };
  const upload = async () => {
    if (busy) return;
    busy = true; draw();
    let addedAny = false;
    for (const q of queue) {
      if (q.state !== "ready" || !alive(token)) continue;
      q.state = "uploading"; q.pct = 0; draw();
      const fd = new FormData();
      fd.append("files", q.file, q.file.name);
      fd.append("category", $("#upCat").value);
      fd.append("revision", $("#upRev").checked ? "true" : "false");
      const x = uploadXHR(`/api/projects/${p.id}/documents`, fd, (pct) => { q.pct = pct; draw(); });
      q.xhr = x;
      try {
        const r = await x.promise;
        const parts = [];
        if (r.added.length) parts.push(r.added.length === 1 && r.added[0].name === q.file.name ? `added as ${r.added[0].category}` : `${plural(r.added.length, "file")} added`);
        if (r.duplicates.length) parts.push(r.duplicates.length === 1 ? `already in the project as “${r.duplicates[0].duplicate_of}”` : `${r.duplicates.length} already in the project`);
        if (r.rejected.length) parts.push(`${r.rejected.length} not accepted: ` + r.rejected.slice(0, 3).map((x) => `${x.name} (${x.reason})`).join("; "));
        if (r.superseded.length) parts.push(`replaces ${r.superseded.map((s) => s.name).join(", ")}`);
        q.state = r.added.length || r.duplicates.length ? "done" : "error";
        q.msg = parts.join(" · ") || "nothing to add";
        if (r.added.length) addedAny = true;
      } catch (e) {
        q.state = e.status === -1 ? "cancelled" : "error"; q.msg = e.message;
      }
      draw();
    }
    busy = false; draw();
    if (addedAny && alive(token)) {
      toast("Upload finished – run the analysis to check the new documents");
      const keep = queue.filter((q) => q.state !== "done");
      setTimeout(() => { if (!alive(token)) return; route(); setTimeout(() => { if (keep.length) toast(`${plural(keep.length, "file")} could not be added – see the reasons in the list before re-uploading`, "error"); }, 400); }, 900);
    }
  };
  dz.onclick = () => fi.click();
  dz.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fi.click(); } };
  $("#upPick").onclick = () => fi.click();
  $("#upPickDir").onclick = () => fo.click();
  fi.onchange = () => { add([...fi.files]); fi.value = ""; };
  fo.onchange = () => { add([...fo.files]); fo.value = ""; };
  ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("over"); }));
  dz.addEventListener("drop", async (e) => {
    const items = [...(e.dataTransfer.items || [])].map((i) => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
    if (items.some((en) => en.isDirectory)) { const out = []; for (const en of items) await walkEntry(en, out); add(out); }
    else add([...e.dataTransfer.files]);
  });
  $("#upStart").onclick = upload;
  $("#upClear").onclick = () => { queue.length = 0; draw(); };
  draw();
}

/* ---------------- analyses and version comparison ---------------- */
function projectAnalyses(body, p) {
  const runs = p.runs_list, done = runs.filter((r) => r.status === "done");
  body.innerHTML = `<div class="card"><div class="row between wrap gap"><h2>Compare two versions</h2><span class="muted small">For a resubmitted DPR: what was fixed, what is still open, what is new</span></div>
    ${done.length >= 2 ? `<div class="row gap wrap" style="align-items:flex-end">
      <div class="fld" style="flex:1;min-width:220px"><label for="cvA">A · earlier version</label><select id="cvA">${done.map((r, i) => `<option value="${r.id}" ${i === 1 ? "selected" : ""}>${fmtDate(r.created_at)} · ${r.total} findings · ${plural(r.doc_count, "doc")}</option>`).join("")}</select></div>
      <div class="fld" style="flex:1;min-width:220px"><label for="cvB">B · revised version</label><select id="cvB">${done.map((r, i) => `<option value="${r.id}" ${i === 0 ? "selected" : ""}>${fmtDate(r.created_at)} · ${r.total} findings · ${plural(r.doc_count, "doc")}</option>`).join("")}</select></div>
      <button class="btn primary" id="cvGo">⇄ Compare</button></div><p class="muted small">Tip: upload the revised files with “These are revised versions” ticked, run the analysis again, then compare the two analyses here.</p>`
      : `<p class="muted small" style="margin:0">Needs two completed analyses of this project. Upload the revised documents (tick “These are revised versions”) and run the analysis again.</p>`}</div>
    <div class="card"><h2>Analysis history</h2>${runs.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Started</th><th>Type</th><th>Status</th><th class="num">Docs</th><th class="num">Critical</th><th class="num">Major</th><th class="num">Minor</th><th class="num">Advisory</th><th>By</th><th></th></tr></thead><tbody>
      ${runs.map((r) => `<tr><td>${fmtDate(r.created_at)}</td><td class="small">${esc(r.kind)}</td><td>${UI.statusTag(r.status)}${r.status === "error" ? `<div class="small muted">${esc(r.message)}</div>` : ""}</td><td class="num">${r.doc_count}</td>
        <td class="num">${r.critical ?? "–"}</td><td class="num">${r.major ?? "–"}</td><td class="num">${r.minor ?? "–"}</td><td class="num">${r.advisory ?? "–"}</td><td class="small">${esc(r.by_name || "–")}</td>
        <td>${r.status !== "error" ? `<a class="btn ghost small" href="#/runs/${r.id}">Open</a>` : ""}</td></tr>`).join("")}</tbody></table></div>`
      : UI.empty("🕘", "No analysis yet", "Upload documents and press Run analysis.")}</div>`;
  if ($("#cvGo")) $("#cvGo").onclick = () => {
    const a = $("#cvA").value, b = $("#cvB").value;
    if (a === b) return toast("Choose two different analyses", "error");
    location.hash = `#/compare/${a}/${b}`;
  };
}

/* ================================================================ project-scoped shortcuts */
function needProject(navKey, title, token) {
  const pid = App.projectId;
  if (!pid) { page(navKey, pageHeader(title) + `<div class="card">${UI.empty("🛣️", "No project selected", "Create a project or analyse the NHAI sample first.", App.canEdit ? `<a class="btn primary small" href="#/projects/new">＋ New project</a>` : "")}</div>`); return null; }
  return pid;
}
async function latestRunOf(pid) {
  const runs = await api(`/api/runs?project_id=${pid}`);
  return runs.find((r) => r.status === "done");
}
on(/^#\/documents$/, (token) => { const pid = needProject("documents", "Documents", token); if (pid) location.replace(`#/projects/${pid}/documents`); });
for (const [key, title, tab] of [["analysis", "Analysis results", ""], ["comparison", "Cross-document comparison", "/xdoc"], ["validation", "Technical validation", "/val"], ["drawings", "Drawing intelligence", "/dwg"], ["boq", "BOQ & cost audit", "/boq"], ["gis", "GIS highway intelligence", "/gis"]]) {
  on(new RegExp(`^#\\/${key}$`), async (token) => {
    const pid = needProject(key, title, token);
    if (!pid) return;
    page(key, pageHeader(title) + UI.loading());
    const r = await latestRunOf(pid);
    if (!alive(token)) return;
    if (r) return location.replace(`#/runs/${r.id}${tab}`);
    const p = App.project(pid);
    page(key, pageHeader(title, esc(p?.code || "")) + `<div class="card">${UI.empty("🔎", "This project has not been analysed yet", "Upload its documents and run the analysis. Choose another project in the selector at the top to see its results.",
      `<a class="btn primary small" href="#/projects/${pid}/documents">Go to documents</a>`)}</div>`);
  });
}

/* ================================================================ observations register */
on(/^#\/observations(?:\?.*)?$/, async (token) => {
  const qs = projectsQuery();
  const box = page("observations", pageHeader("Observations", "Findings of the latest analysis of every project you can see. AI findings stay separate from officer-confirmed ones.") +
    `<div class="card"><div class="filters" id="oFilters">
      <input id="oQ" type="search" placeholder="Search title, ID or check" aria-label="Search observations" value="${esc(qs.get("q") || "")}">
      <select id="oProject" aria-label="Project"><option value="">All projects</option></select>
      <select id="oSev" aria-label="Severity"><option value="">All severities</option>${SEVS.map((s) => `<option ${qs.get("severity") === s ? "selected" : ""}>${s}</option>`).join("")}</select>
      <select id="oStatus" aria-label="Review status"><option value="">All statuses</option>${["Pending officer review", "Accepted", "Modified", "Rejected", "Uncertain", "Resolved"].map((s) => `<option value="${s}" ${qs.get("status") === s ? "selected" : ""}>${s === "Accepted" ? "Confirmed" : s === "Modified" ? "Confirmed (edited)" : s}</option>`).join("")}</select>
      <select id="oOrigin" aria-label="Origin"><option value="">AI and officer</option><option value="open" ${qs.get("origin") === "open" ? "selected" : ""}>All except rejected</option><option value="ai" ${qs.get("origin") === "ai" ? "selected" : ""}>AI findings (unconfirmed)</option><option value="confirmed" ${qs.get("origin") === "confirmed" ? "selected" : ""}>Officer-confirmed</option></select>
      <select id="oArea" aria-label="Review area"><option value="">All areas</option></select>
      <select id="oDoc" aria-label="Document"><option value="">All documents</option></select>
    </div><div id="oList">${UI.loading()}</div></div>`);
  const sel = { project: qs.get("project_id") || "", area: qs.get("area") || "", document: qs.get("document") || "" };
  const load = async () => {
    const params = new URLSearchParams();
    const put = (k, v) => v && params.set(k, v);
    put("q", $("#oQ").value.trim()); put("project_id", $("#oProject").value || sel.project); put("severity", $("#oSev").value); put("status", $("#oStatus").value);
    put("origin", $("#oOrigin").value); put("area", $("#oArea").value || sel.area); put("document", $("#oDoc").value || sel.document);
    history.replaceState(null, "", "#/observations" + (params.toString() ? "?" + params : ""));
    $("#oList").innerHTML = UI.loading();
    let r;
    try { r = await api("/api/observations?" + params.toString()); } catch (e) { if (alive(token)) $("#oList").innerHTML = UI.error(e.message); return; }
    if (!alive(token)) return;
    const fill = (id, list, cur, val = (x) => x, lab = (x) => x) => { $(id).innerHTML = $(id).options[0].outerHTML + list.map((x) => `<option value="${esc(val(x))}" ${String(val(x)) === String(cur) ? "selected" : ""}>${esc(lab(x))}</option>`).join(""); };
    fill("#oProject", r.facets.projects, params.get("project_id") || "", (x) => x.id, (x) => x.code);
    fill("#oArea", r.facets.areas, params.get("area") || "");
    fill("#oDoc", r.facets.documents, params.get("document") || "", (x) => x, (x) => shortDoc(x));
    sel.project = sel.area = sel.document = "";
    const items = r.items;
    $("#oList").innerHTML = `<div class="muted small" style="margin-bottom:8px">${plural(items.length, "observation")}</div>` + (items.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>ID</th><th>Severity</th><th>Observation</th><th>Project</th><th>Area</th><th>Document</th><th>Origin</th><th>Status</th></tr></thead><tbody>
      ${items.map((o) => `<tr><td><a href="#/runs/${o.run_id}/${o.id}">${esc(o.id)}</a></td><td>${UI.sevBadge(o.severity)}</td><td>${esc(o.title)}${o.officer_note ? `<div class="small muted">Remarks: ${esc(o.officer_note)}</div>` : ""}</td>
        <td class="small"><a href="#/projects/${o.project_id}">${esc(o.project_code)}</a></td><td class="small">${esc(o.area)}</td><td class="small">${esc(shortDoc(o.document))}${o.page ? ` p.${o.page}` : ""}</td>
        <td>${UI.origin(o.status)}</td><td>${UI.statusTag(o.status)}${o.reviewed_by ? `<div class="small muted">${esc(o.reviewed_by)}</div>` : ""}</td></tr>`).join("")}</tbody></table></div>`
      : UI.empty("📋", "No observations match", params.toString() ? "Change or clear the filters." : "Run an analysis to create observations."));
  };
  let t;
  $("#oQ").oninput = () => { clearTimeout(t); t = setTimeout(load, 300); };
  $$("#oFilters select").forEach((s) => (s.onchange = load));
  load();
});

/* reference library: see refs.js */

/* ================================================================ reports */
const REPORT_DESC = {
  consolidated: "All 15 sections: project, summary, documents, method, severity, validation, cross-document, detailed observations, clauses, actions, limitations and sign-off.",
  summary: "Executive overview, severity profile, critical and major findings and review status.",
  consistency: "Cross-document comparison results with the consistency observations.",
  technical: "Each design parameter against the rule library, with clause citations.",
  boq: "Cost-estimate workbook arithmetic and BOQ observations.",
  discrepancy: "Every open observation in one table with evidence.",
};
on(/^#\/reports$/, async (token) => {
  const pid = needProject("reports", "Reports", token);
  if (!pid) return;
  const box = page("reports", pageHeader("Reports", "Generated only from the analysis, the officer's decisions and the reference library. Use “Print / Save as PDF” in the report.") + UI.loading());
  let runs;
  try { runs = (await api(`/api/runs?project_id=${pid}`)).filter((r) => r.status === "done"); } catch (e) { if (alive(token)) box.innerHTML = UI.error(e.message); return; }
  if (!alive(token)) return;
  const p = App.project(pid);
  if (!runs.length) {
    box.innerHTML = pageHeader("Reports", esc(p?.code || "")) + `<div class="card">${UI.empty("🖨️", "No completed analysis for this project", "Reports need an analysis. Choose another project at the top, or analyse this one.", `<a class="btn primary small" href="#/projects/${pid}/documents">Go to documents</a>`)}</div>`;
    return;
  }
  box.innerHTML = pageHeader("Reports", `${esc(p.code)} – ${esc(p.name)}`) + `<div class="card"><div class="fld" style="max-width:520px"><label for="repRun">Analysis</label>
    <select id="repRun">${runs.map((r) => `<option value="${r.id}">${fmtDate(r.created_at)} · ${r.total} findings · ${r.reviewed} reviewed</option>`).join("")}</select></div>
    <div class="disc-note mt">Confirmed findings are those an officer accepted or modified. Pending AI findings are printed separately and marked as machine observations.</div></div>
    <div id="repCards"></div>`;
  const draw = () => {
    const rid = $("#repRun").value, r = runs.find((x) => x.id === rid);
    $("#repCards").innerHTML = `<h2 class="section-h">Printable reports (PDF)</h2><div class="report-grid">${REPORT_LINKS.map(([k, l]) => `<div class="report-card"><b>🖨️ ${esc(l)}</b><p>${esc(REPORT_DESC[k])}</p>
      <a class="btn secondary small" href="/api/runs/${rid}/report.html?kind=${k}" target="_blank" rel="noopener">Open report ↗</a></div>`).join("")}</div>
      <h2 class="section-h" style="margin-top:22px">Spreadsheets and letters</h2><div class="report-grid">
      <div class="report-card"><b>📊 Observation register (Excel)</b><p>Every observation with evidence, requirement, action, confidence and officer remarks.</p><a class="btn secondary small" href="/api/runs/${rid}/report.xlsx">Download .xlsx</a></div>
      <div class="report-card"><b>✅ Confirmed observations (Excel)</b><p>Only the observations an officer accepted or modified (${r.reviewed} reviewed so far).</p><a class="btn secondary small" href="/api/runs/${rid}/report.xlsx?only=Accepted">Download .xlsx</a></div>
      <div class="report-card"><b>✉️ Letter to the DPR consultant</b><p>Draft letter listing the confirmed observations, signed with your name and designation.</p><a class="btn secondary small" href="/api/runs/${rid}/letter.html" target="_blank" rel="noopener">Open draft ↗</a></div>
      ${runs.length >= 2 ? `<div class="report-card"><b>⇄ Revision register (Excel)</b><p>Compare this analysis with the previous one: fixed, still open and new findings.</p><a class="btn secondary small" href="/api/compare.xlsx?a=${runs[runs.indexOf(r) + 1]?.id || runs[1].id}&b=${rid}">Download .xlsx</a></div>` : ""}</div>`;
  };
  $("#repRun").onchange = draw;
  draw();
});

/* ================================================================ analysis history */
on(/^#\/history$/, async (token) => {
  const box = page("history", pageHeader("Analysis history", "Every analysis of every project you can see.") + `<div class="card"><div class="filters">
    <select id="hProj" aria-label="Project"><option value="">All projects</option>${App.projects.map((p) => `<option value="${p.id}">${esc(p.code)}</option>`).join("")}</select>
    <select id="hSt" aria-label="Status"><option value="">All statuses</option><option value="done">Completed</option><option value="running">Running</option><option value="error">Failed</option></select></div><div id="hList">${UI.loading()}</div></div>`);
  const load = async () => {
    let runs;
    try { runs = await api("/api/runs" + ($("#hProj").value ? `?project_id=${$("#hProj").value}` : "")); } catch (e) { if (alive(token)) $("#hList").innerHTML = UI.error(e.message); return; }
    if (!alive(token)) return;
    const st = $("#hSt").value, list = runs.filter((r) => !st || r.status === st);
    $("#hList").innerHTML = list.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Started</th><th>Project</th><th>Status</th><th class="num">Docs</th><th class="num">Findings</th><th class="num">Critical</th><th class="num">Reviewed</th><th>By</th><th></th></tr></thead><tbody>
      ${list.map((r) => `<tr><td>${fmtDate(r.created_at)}</td><td><a href="#/projects/${r.project_id}">${esc(r.project_code || "–")}</a></td>
        <td>${UI.statusTag(r.status)}${r.status === "running" ? ` <span class="small">${r.progress ?? 0}%</span>` : ""}${r.status === "error" ? `<div class="small muted">${esc(r.message)}</div>` : ""}</td>
        <td class="num">${r.doc_count}</td><td class="num">${r.total ?? "–"}</td><td class="num">${r.critical ?? "–"}</td><td class="num">${r.status === "done" ? `${r.reviewed}/${r.total}` : "–"}</td>
        <td class="small">${esc(r.by_name || "–")}</td><td>${r.status !== "error" ? `<a class="btn ghost small" href="#/runs/${r.id}">Open</a>` : ""}</td></tr>`).join("")}</tbody></table></div>`
      : UI.empty("🕘", "No analyses", "Analyses appear here once a project's documents are checked.");
    if (list.some((r) => r.status === "running")) App.pollers.add(setTimeout(() => alive(token) && load(), 3000));
  };
  $("#hProj").onchange = load; $("#hSt").onchange = load;
  load();
});

/* ================================================================ users (administrator) */
on(/^#\/users$/, async (token) => {
  if (!App.isAdmin) return page("users", UI.error("Only administrators can manage users."));
  const box = page("users", pageHeader("Users", "Administrators manage everything · Engineers create projects, upload and analyse · Reviewers review findings in projects assigned to them.",
    `<button class="btn primary" id="uAdd">＋ Add user</button>`) + `<div class="card" id="uList">${UI.loading()}</div>`);
  const load = async () => {
    let us;
    try { us = await api("/api/users"); } catch (e) { if (alive(token)) $("#uList").innerHTML = UI.error(e.message); return; }
    if (!alive(token)) return;
    $("#uList").innerHTML = `<div class="dt-wrap"><table class="dt"><thead><tr><th>Name</th><th>User name</th><th>Role</th><th>Status</th><th class="num">Projects</th><th>Last sign-in</th><th></th></tr></thead><tbody>
      ${us.map((u) => `<tr><td><b>${esc(u.full_name)}</b><div class="small muted">${esc(u.designation || "")}</div></td><td>${esc(u.username)}</td><td>${u.role === "admin" ? `<span class="tag navy">Administrator</span>` : `<span class="tag">${esc(u.role)}</span>`}${u.role !== "admin" && u.can_verify_refs ? ` <span class="tag ok" title="Authorised to verify references and approve clauses">verifies references</span>` : ""}</td>
        <td>${u.active ? `<span class="tag ok">active</span>` : `<span class="tag bad">deactivated</span>`}</td><td class="num">${u.projects}</td><td class="small">${u.last_login ? ago(u.last_login) : "never"}</td>
        <td><button class="btn ghost small" data-ue="${u.id}" aria-label="Edit ${esc(u.full_name)}">✎ Edit</button></td></tr>`).join("")}</tbody></table></div>`;
    $$("[data-ue]").forEach((b) => (b.onclick = () => userForm(us.find((u) => u.id === +b.dataset.ue), load)));
  };
  $("#uAdd").onclick = () => userForm(null, load);
  load();
});
function userForm(u, done) {
  openDialog(u ? `Edit ${u.full_name}` : "Add user", `<form id="uf" novalidate>
    ${u ? "" : `<div class="fld"><label for="u_un" class="req">User name</label><input id="u_un" name="username" maxlength="40" autocomplete="off"><div class="hint">3–40 letters, numbers or . _ - @</div></div>`}
    <div class="fld"><label for="u_fn" class="req">Full name</label><input id="u_fn" name="full_name" maxlength="80" value="${esc(u?.full_name || "")}"></div>
    <div class="fld"><label for="u_d">Designation</label><input id="u_d" name="designation" maxlength="80" value="${esc(u?.designation || "")}"></div>
    <div class="fld"><label for="u_r">Role</label><select id="u_r" name="role">${["reviewer", "engineer", "admin"].map((r) => `<option value="${r}" ${u?.role === r ? "selected" : ""}>${r === "admin" ? "Administrator" : r[0].toUpperCase() + r.slice(1)}</option>`).join("")}</select></div>
    <div class="fld"><label for="u_p" ${u ? "" : `class="req"`}>${u ? "Reset password (leave empty to keep)" : "Initial password"}</label><input id="u_p" name="password" type="password" maxlength="128" autocomplete="new-password"><div class="hint">At least 8 characters with letters and numbers. Share it with the user in person.</div></div>
    <label class="check"><input type="checkbox" name="can_verify_refs" ${u?.can_verify_refs ? "checked" : ""}> May verify references and approve clauses</label>
    <div class="hint">Administrators always may. Grant it to reviewers or engineers who are authorised to confirm technical references.</div>
    ${u ? `<label class="check"><input type="checkbox" name="active" ${u.active ? "checked" : ""}> Account active</label>` : ""}
    <div class="form-actions"><button type="button" class="btn ghost" id="ufCancel">Cancel</button><button class="btn primary" id="ufSave">${u ? "Save" : "Create user"}</button></div></form>`, () => {
    $("#ufCancel").onclick = closeDialog;
    $("#uf").onsubmit = async (e) => {
      e.preventDefault();
      const f = formData($("#uf"));
      if (!f.full_name.trim()) return fieldError($("#uf"), "Full name is required.");
      if (!u && !/^[A-Za-z0-9._@-]{3,40}$/.test(f.username.trim())) return fieldError($("#uf"), "User name: 3–40 letters, numbers or . _ - @");
      if ((!u || f.password) && f.password.length < 8) return fieldError($("#uf"), "Password must have at least 8 characters.");
      const body = u ? { full_name: f.full_name.trim(), designation: f.designation.trim(), role: f.role, active: f.active, can_verify_refs: f.can_verify_refs, ...(f.password ? { password: f.password } : {}) }
        : { username: f.username.trim(), full_name: f.full_name.trim(), designation: f.designation.trim(), role: f.role, password: f.password, can_verify_refs: f.can_verify_refs };
      $("#ufSave").disabled = true;
      try { await api(u ? `/api/users/${u.id}` : "/api/users", { method: u ? "PATCH" : "POST", json: body }); closeDialog(); toast(u ? "User saved" : "User created"); done(); }
      catch (ex) { fieldError($("#uf"), ex.message); $("#ufSave").disabled = false; }
    };
  });
}

/* ================================================================ activity / audit log */
on(/^#\/activity$/, async (token) => {
  const box = page("activity", pageHeader("Activity log", App.isAdmin ? "Audit trail of every action in the system." : "Actions in your projects, reference library changes and your own actions.") +
    `<div class="card"><div class="filters"><select id="aProj" aria-label="Project"><option value="">All projects</option>${App.projects.map((p) => `<option value="${p.id}">${esc(p.code)}</option>`).join("")}</select>
      <select id="aAct" aria-label="Action"><option value="">All actions</option></select></div><div id="aList">${UI.loading()}</div>
      <div class="center mt"><button class="btn ghost small" id="aMore" hidden>Load older entries</button></div></div>`);
  let items = [], first = true;
  const load = async (more) => {
    const params = new URLSearchParams({ limit: 100 });
    if ($("#aProj").value) params.set("project_id", $("#aProj").value);
    if ($("#aAct").value) params.set("action", $("#aAct").value);
    if (more && items.length) params.set("before", items[items.length - 1].id);
    let r;
    try { r = await api("/api/activity?" + params); } catch (e) { if (alive(token)) $("#aList").innerHTML = UI.error(e.message); return; }
    if (!alive(token)) return;
    if (first) { $("#aAct").innerHTML += r.actions.map((a) => `<option>${esc(a)}</option>`).join(""); first = false; }
    items = more ? items.concat(r.items) : r.items;
    $("#aList").innerHTML = items.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>When</th><th>User</th><th>Action</th><th>Project</th><th>Details</th></tr></thead><tbody>
      ${items.map((a) => `<tr><td class="small" style="white-space:nowrap">${fmtDate(a.at)}</td><td class="small">${esc(a.by_name || "System")}</td><td><b>${esc(a.action)}</b></td>
        <td class="small">${a.project_code ? `<a href="#/projects/${a.project_id}">${esc(a.project_code)}</a>` : "–"}</td><td class="small" style="overflow-wrap:anywhere">${esc(a.details)}</td></tr>`).join("")}</tbody></table></div>`
      : UI.empty("🧾", "No activity recorded for this filter");
    $("#aMore").hidden = r.items.length < 100;
  };
  $("#aProj").onchange = () => load(false); $("#aAct").onchange = () => load(false); $("#aMore").onclick = () => load(true);
  load(false);
});

/* ================================================================ settings */
on(/^#\/settings$/, async (token) => {
  const u = App.user, theme = document.documentElement.dataset.theme || "system";
  const box = page("settings", pageHeader("Settings") + `<div class="dash-grid"><div class="stack">
    <div class="card"><h2>Profile</h2><form id="sfP" novalidate><div class="fld"><label for="s_fn" class="req">Full name</label><input id="s_fn" name="full_name" maxlength="80" value="${esc(u.full_name)}"></div>
      <div class="fld"><label for="s_d">Designation</label><input id="s_d" name="designation" maxlength="80" value="${esc(u.designation || "")}"><div class="hint">Printed on reports, letters and in the review history.</div></div>
      <div class="form-actions"><button class="btn primary">Save profile</button></div></form></div>
    <div class="card"><h2>Change password</h2><form id="sfW" novalidate><div class="fld"><label for="s_o">Current password</label><input id="s_o" name="old_password" type="password" autocomplete="current-password" maxlength="128"></div>
      <div class="fld"><label for="s_n">New password</label><input id="s_n" name="new_password" type="password" autocomplete="new-password" maxlength="128"><div class="hint">At least 8 characters with letters and numbers.</div></div>
      <div class="fld"><label for="s_n2">Confirm new password</label><input id="s_n2" name="new2" type="password" autocomplete="new-password" maxlength="128"></div>
      <div class="form-actions"><button class="btn primary">Change password</button></div></form></div></div>
    <div class="stack"><div class="card"><h2>Appearance</h2><div class="row gap wrap" role="radiogroup" aria-label="Theme">
      ${[["light", "☀️ Light"], ["dark", "🌙 Dark"], ["system", "🖥️ Follow system"]].map(([k, l]) => `<label class="check"><input type="radio" name="theme" value="${k}" ${theme === k ? "checked" : ""}> ${l}</label>`).join("")}</div></div>
      ${App.isAdmin ? `<div class="card"><h2>System</h2><div id="sysInfo">${UI.loading()}</div></div>
      <div class="card"><div class="row between wrap gap"><h2>Database backups</h2><button class="btn secondary small" id="bkNew">💾 Create backup now</button></div>
        <p class="muted small">A consistent copy of the database (users, projects, reviews, audit log). Uploaded files stay in <code>data/projects</code>; copy that folder too for a full backup.</p><div id="bkList"></div></div>` : ""}
    </div></div>`);
  $("#sfP").onsubmit = async (e) => {
    e.preventDefault();
    const f = formData($("#sfP"));
    if (!f.full_name.trim()) return fieldError($("#sfP"), "Full name is required.");
    try { const r = await api("/api/auth/profile", { method: "PATCH", json: f }); App.user = { ...App.user, ...r.user }; $("#userName").textContent = r.user.full_name; fieldError($("#sfP"), ""); toast("Profile saved"); }
    catch (ex) { fieldError($("#sfP"), ex.message); }
  };
  $("#sfW").onsubmit = async (e) => {
    e.preventDefault();
    const f = formData($("#sfW"));
    if (f.new_password.length < 8) return fieldError($("#sfW"), "The new password must have at least 8 characters.");
    if (f.new_password !== f.new2) return fieldError($("#sfW"), "The two new passwords do not match.");
    try { await api("/api/auth/password", { method: "POST", json: { old_password: f.old_password, new_password: f.new_password } }); $("#sfW").reset(); fieldError($("#sfW"), ""); toast("Password changed"); }
    catch (ex) { fieldError($("#sfW"), ex.message); }
  };
  $$('input[name="theme"]').forEach((r) => (r.onchange = () => setTheme(r.value)));
  if (!App.isAdmin) return;
  const loadBk = async () => {
    try {
      const [sys, bk] = await Promise.all([api("/api/admin/system"), api("/api/admin/backups")]);
      if (!alive(token)) return;
      $("#sysInfo").innerHTML = `<dl class="kv-grid"><dt>Version</dt><dd>DPR Drishti ${esc(sys.version)}</dd><dt>Python</dt><dd>${esc(sys.python)}</dd><dt>Data folder</dt><dd style="overflow-wrap:anywhere">${esc(sys.data_dir)}</dd>
        <dt>Database</dt><dd>${fmtBytes(sys.db_bytes)}</dd><dt>All data</dt><dd>${fmtBytes(sys.data_bytes)}</dd><dt>NHAI sample</dt><dd>${sys.sample_available ? "available" : "not found"}</dd>
        <dt>Records</dt><dd>${Object.entries(sys.counts).map(([k, v]) => `${v} ${k}`).join(" · ")}</dd></dl>`;
      $("#bkList").innerHTML = bk.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Backup</th><th class="num">Size</th><th>Created</th><th></th></tr></thead><tbody>${bk.map((b) =>
        `<tr><td>${esc(b.name)}</td><td class="num">${fmtBytes(b.bytes)}</td><td class="small">${fmtDate(b.created)}</td><td><a class="btn ghost small" href="/api/admin/backups/${enc(b.name)}">⬇</a></td></tr>`).join("")}</tbody></table></div>`
        : UI.empty("💾", "No backup yet");
    } catch (e) { $("#sysInfo").innerHTML = UI.error(e.message); }
  };
  $("#bkNew").onclick = async (e) => {
    e.currentTarget.disabled = true;
    try { const r = await api("/api/admin/backups", { method: "POST" }); toast(`Backup ${r.name} created`); loadBk(); }
    catch (ex) { toast(ex.message, "error"); } finally { e.currentTarget.disabled = false; }
  };
  loadBk();
});

/* ================================================================ help */
on(/^#\/help$/, () => {
  const box = page("", pageHeader("Help and demo steps") + `<div class="card"><h2>Five-minute demo</h2><ol class="steps-list">
    <li><b>Dashboard → Analyse NHAI sample.</b> The sample project is created and its 509 pages are checked in about 10 seconds.</li>
    <li><b>Findings tab.</b> Pick a finding: what is wrong, where (document, page, value), the requirement and the action. Open the page with the value highlighted.</li>
    <li><b>Cross-document tab.</b> Schedule B and the DPR report side by side, the TCS schedule against Schedule B and the drawings, and the stated counts.</li>
    <li><b>Technical validation tab.</b> Every parameter against the rule library: Pass, Potential Non-Compliance, Unable to Verify or Manual Engineering Review, with the clause cited from the reference library.</li>
    <li><b>Guided review.</b> Confirm, edit or reject each finding (keys A / M / R). Your name and time are recorded.</li>
    <li><b>Reports.</b> Consolidated report (print to PDF), Excel register and the draft letter to the consultant.</li>
    <li><b>Resubmission.</b> Upload the revised files with “These are revised versions”, analyse again and compare the two analyses.</li></ol>
    <p class="disc-note">Findings are machine observations that assist and do not replace the reviewing officer. The prototype reads the PDF text layer; scanned pages need OCR, which is not included.</p></div>
    <div class="card" id="helpFull"></div>`);
  renderHelp($("#helpFull"));
});

/* ---------- start ---------- */
App.boot();
