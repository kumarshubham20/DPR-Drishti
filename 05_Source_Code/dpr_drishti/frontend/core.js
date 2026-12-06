/* DPR Drishti v2.0 – core: helpers, API client, sign-in, navigation shell, router (vanilla JS, no build step) */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const enc = encodeURIComponent;
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const fmtDate = (s) => (s ? String(s).slice(0, 16).replace("T", " ") : "–");
const fmtDay = (s) => (s ? new Date(String(s).slice(0, 10)).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) : "–");
const fmtBytes = (n) => (n == null ? "–" : n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(0) + " KB" : n < 1073741824 ? (n / 1048576).toFixed(1) + " MB" : (n / 1073741824).toFixed(2) + " GB");
const plural = (n, w, p) => `${n} ${n === 1 ? w : p || w + "s"}`;
function ago(s) {
  if (!s) return "";
  const d = (Date.now() - new Date(s).getTime()) / 1000;
  if (d < 60) return "just now";
  if (d < 3600) return Math.floor(d / 60) + " min ago";
  if (d < 86400) return Math.floor(d / 3600) + " h ago";
  if (d < 86400 * 7) return Math.floor(d / 86400) + " d ago";
  return fmtDay(s);
}

/* ---------- toast ---------- */
function toast(msg, kind) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false; t.dataset.kind = kind || "";
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), kind === "error" ? 5000 : 2800);
}

/* ---------- API ---------- */
class ApiError extends Error { constructor(msg, status) { super(msg); this.status = status; } }
/* bumped on every change to the reference library, so views derived from it (technical validation) reload */
let REF_EPOCH = 0;
const touchesRefs = (url) => /^\/api\/(references|clauses)(\/|$|\?)/.test(url);
async function api(url, opts = {}) {
  const o = { ...opts, headers: { ...(opts.headers || {}) }, credentials: "same-origin" };
  const m = (o.method || "GET").toUpperCase();
  if (m !== "GET") { o.headers["X-DD"] = "1"; if (touchesRefs(url)) REF_EPOCH++; }
  if (o.json !== undefined) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(o.json); delete o.json; }
  let r;
  try { r = await fetch(url, o); }
  catch (e) { throw new ApiError("The server could not be reached. Is DPR Drishti still running?", 0); }
  if (r.status === 401 && !url.startsWith("/api/auth/")) { App.signedOut(); throw new ApiError("Your session has ended. Please sign in again.", 401); }
  if (!r.ok) {
    let msg = r.statusText;
    try { const b = await r.json(); msg = typeof b.detail === "string" ? b.detail : Array.isArray(b.detail) ? b.detail.map((d) => d.msg).join("; ") : msg; } catch (e) {}
    throw new ApiError(msg || "Request failed", r.status);
  }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}
/* multipart upload with progress; returns { promise, abort } */
function uploadXHR(url, fd, onProgress) {
  const xhr = new XMLHttpRequest();
  const promise = new Promise((resolve, reject) => {
    xhr.open("POST", url);
    xhr.setRequestHeader("X-DD", "1");
    if (touchesRefs(url)) REF_EPOCH++;
    xhr.upload.onprogress = (e) => { if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100), e.loaded, e.total); };
    xhr.onload = () => {
      let body = {};
      try { body = JSON.parse(xhr.responseText); } catch (e) {}
      if (xhr.status === 401) App.signedOut();
      xhr.status >= 200 && xhr.status < 300 ? resolve(body) : reject(new ApiError(typeof body.detail === "string" ? body.detail : xhr.statusText || "Upload failed", xhr.status));
    };
    xhr.onerror = () => reject(new ApiError("The server could not be reached. Is DPR Drishti still running?", 0));
    xhr.onabort = () => reject(new ApiError("Cancelled", -1));
    xhr.send(fd);
  });
  return { promise, abort: () => xhr.abort() };
}

/* ---------- small UI kit ---------- */
const UI = {
  loading: (txt = "Loading…") => `<div class="loading-row"><span class="spin" aria-hidden="true"></span>${esc(txt)}</div>`,
  empty: (ic, title, text = "", action = "") => `<div class="empty"><div class="big-ic" aria-hidden="true">${ic}</div><b>${esc(title)}</b>${text ? `<div>${text}</div>` : ""}${action ? `<div class="mt">${action}</div>` : ""}</div>`,
  error: (msg, retryId) => `<div class="alert error" role="alert">${esc(msg)}${retryId ? ` <button class="btn ghost small" id="${retryId}">Try again</button>` : ""}</div>`,
  sevBadge: (s) => `<span class="badge ${esc(s)}">${esc(s)}</span>`,
  statusTag: (s) => {
    const k = { "Pending officer review": "info", Accepted: "ok", Modified: "ok", Resolved: "navy", Rejected: "bad", Uncertain: "warn", done: "ok", running: "info", error: "bad",
      Active: "ok", Draft: "", "Under Review": "info", Completed: "navy", "On Hold": "warn", current: "ok", superseded: "", withdrawn: "bad" }[s] ?? "";
    const label = { "Pending officer review": "Pending", Accepted: "Confirmed", Modified: "Confirmed (edited)", done: "Completed", running: "Running", error: "Failed" }[s] || s;
    return `<span class="tag ${k}">${esc(label)}</span>`;
  },
  origin: (s) => (["Accepted", "Modified", "Resolved"].includes(s) ? `<span class="origin officer" title="Confirmed by an officer">Officer-confirmed</span>` : s === "Rejected" ? "" : `<span class="origin ai" title="Machine finding, not yet confirmed">AI finding</span>`),
};

/* ---------- dialogs ---------- */
let dlgReturn = null;
function openDialog(title, html, onMount) {
  dlgReturn = document.activeElement;
  $("#dlgTitle").textContent = title;
  $(".modal-box", $("#dlg")).classList.add("narrow");          // wide dialogs remove this in onMount
  $("#dlgBody").innerHTML = html;
  $("#dlg").hidden = false;
  if (onMount) onMount($("#dlgBody"));
  setTimeout(() => ($("#dlgBody").querySelector("input,select,textarea,button") || $("#dlgClose")).focus(), 30);
}
function closeDialog() { $("#dlg").hidden = true; $("#dlgBody").innerHTML = ""; if (dlgReturn && dlgReturn.focus) dlgReturn.focus(); }
$("#dlgClose").onclick = closeDialog;
$("#dlg").addEventListener("mousedown", (e) => { if (e.target.id === "dlg") closeDialog(); });
function confirmDialog(title, text, okLabel = "Confirm", danger = false) {
  return new Promise((resolve) => {
    openDialog(title, `<p class="confirm-text">${text}</p><div class="form-actions"><button class="btn ghost" data-x="0">Cancel</button>
      <button class="btn ${danger ? "danger" : "primary"}" data-x="1">${esc(okLabel)}</button></div>`, (b) => {
      $$("[data-x]", b).forEach((x) => (x.onclick = () => { const v = x.dataset.x === "1"; closeDialog(); resolve(v); }));
    });
    const obs = new MutationObserver(() => { if ($("#dlg").hidden) { obs.disconnect(); resolve(false); } });
    obs.observe($("#dlg"), { attributes: true, attributeFilter: ["hidden"] });
  });
}
/* read a form's named fields */
function formData(form) {
  const o = {};
  $$("[name]", form).forEach((el) => {
    if (el.type === "checkbox") o[el.name] = el.checked;
    else if (el.multiple) o[el.name] = [...el.selectedOptions].map((x) => x.value);
    else o[el.name] = el.value;
  });
  return o;
}
function fieldError(form, msg) {
  let box = $(".form-err", form);
  if (!box) { box = document.createElement("div"); box.className = "alert error form-err"; box.setAttribute("role", "alert"); form.querySelector(".form-actions")?.before(box) || form.append(box); }
  box.textContent = msg; box.hidden = !msg;
}

/* ---------- theme ---------- */
try { const t = localStorage.getItem("theme"); if (t) document.documentElement.dataset.theme = t; } catch (e) {}
function setTheme(next) {
  if (next === "system") { delete document.documentElement.dataset.theme; try { localStorage.removeItem("theme"); } catch (e) {} return; }
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem("theme", next); } catch (e) {}
}
$("#themeBtn").onclick = () => {
  const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  setTheme(cur === "dark" ? "light" : "dark");
};

/* ---------- application state, auth and shell ---------- */
const App = {
  user: null, projects: [], options: null, routeToken: 0, pollers: new Set(),
  get isAdmin() { return this.user?.role === "admin"; },
  get canEdit() { return ["admin", "engineer"].includes(this.user?.role); },
  get canReview() { return !!this.user; },
  get projectId() { const v = +localStorage.getItem("dd_project") || 0; return this.projects.some((p) => p.id === v) ? v : this.projects[0]?.id || 0; },
  set projectId(v) { try { localStorage.setItem("dd_project", String(v || "")); } catch (e) {} $("#projSel").value = String(v || ""); },
  project(id) { return this.projects.find((p) => p.id === +id); },
  stopPolls() { this.pollers.forEach((t) => clearTimeout(t)); this.pollers.clear(); },

  async boot() {
    let st;
    try { st = await api("/api/auth/state"); }
    catch (e) { document.body.innerHTML = `<div style="padding:40px;font-family:Segoe UI">${esc(e.message)}</div>`; return; }
    if (st.user) return this.signedIn(st.user);
    this.showAuth(st.setup_needed);
  },
  showAuth(setup) {
    this.user = null; this.stopPolls();
    $("#shell").hidden = true; $("#authView").hidden = false;
    $("#setupForm").hidden = !setup; $("#loginForm").hidden = setup;
    setTimeout(() => (setup ? $("#suName") : $("#liUser")).focus(), 30);
  },
  signedOut() {
    if (!this.user) return;
    this.showAuth(false);
    toast("Please sign in again.");
  },
  async signedIn(user) {
    this.user = user;
    $("#authView").hidden = true; $("#shell").hidden = false;
    $("#userName").textContent = user.full_name;
    $("#userRole").textContent = user.role === "admin" ? "Administrator" : user.role;
    $("#userAv").textContent = user.full_name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
    try { localStorage.getItem("dd_side") === "collapsed" && $("#shell").classList.add("collapsed"); } catch (e) {}
    renderNav();
    try { this.options = await api("/api/meta/options"); } catch (e) { this.options = { project_categories: [], project_statuses: [], document_categories: [] }; }
    await this.loadProjects();
    pollNotifications();
    route();
  },
  async loadProjects() {
    try { this.projects = (await api("/api/projects")).projects; } catch (e) { this.projects = []; }
    const sel = $("#projSel"), cur = this.projectId;
    sel.innerHTML = this.projects.length
      ? this.projects.map((p) => `<option value="${p.id}">${esc(p.code)} – ${esc(p.name.length > 48 ? p.name.slice(0, 46) + "…" : p.name)}</option>`).join("")
      : `<option value="">No project yet</option>`;
    sel.value = String(cur || "");
  },
};

$("#loginForm").onsubmit = async (e) => {
  e.preventDefault();
  const u = $("#liUser").value.trim(), p = $("#liPass").value, err = $("#liErr"), btn = $("#liBtn");
  err.hidden = true;
  if (!u || !p) { err.textContent = "Enter your user name and password."; err.hidden = false; return; }
  btn.disabled = true; btn.textContent = "Signing in…";
  try { const r = await api("/api/auth/login", { method: "POST", json: { username: u, password: p } }); $("#liPass").value = ""; App.signedIn(r.user); }
  catch (ex) { err.textContent = ex.message; err.hidden = false; }
  finally { btn.disabled = false; btn.textContent = "Sign in"; }
};
$("#setupForm").onsubmit = async (e) => {
  e.preventDefault();
  const err = $("#suErr"), btn = $("#suBtn");
  err.hidden = true;
  const body = { full_name: $("#suName").value.trim(), designation: $("#suDesig").value.trim(), username: $("#suUser").value.trim(), password: $("#suPass").value };
  const fail = (m) => { err.textContent = m; err.hidden = false; };
  if (!body.full_name) return fail("Full name is required.");
  if (!/^[A-Za-z0-9._@-]{3,40}$/.test(body.username)) return fail("User name: 3–40 letters, numbers or . _ - @ (no spaces).");
  if (body.password.length < 8) return fail("Password must have at least 8 characters.");
  if (body.password !== $("#suPass2").value) return fail("The two passwords do not match.");
  btn.disabled = true; btn.textContent = "Creating…";
  try { const r = await api("/api/auth/setup", { method: "POST", json: body }); App.signedIn(r.user); toast("Administrator account created"); }
  catch (ex) { fail(ex.message); if (ex.status === 409) App.showAuth(false); }
  finally { btn.disabled = false; btn.textContent = "Create account and continue"; }
};
$("#logoutBtn").onclick = async () => {
  try { await api("/api/auth/logout", { method: "POST" }); } catch (e) {}
  App.user = null; location.hash = ""; App.showAuth(false);
};

/* ---------- navigation ---------- */
const NAV = [
  ["Overview"],
  ["dashboard", "📊", "Dashboard"],
  ["projects", "🛣️", "Projects"],
  ["documents", "📁", "Documents", "project"],
  ["Review"],
  ["analysis", "🔎", "Analysis results", "project"],
  ["comparison", "⇆", "Cross-document comparison", "project"],
  ["validation", "📏", "Technical validation", "project"],
  ["observations", "📋", "Observations"],
  ["references", "📚", "Reference library"],
  ["Engineering intelligence"],
  ["drawings", "📐", "Drawing intelligence", "project"],
  ["boq", "💰", "BOQ & cost audit", "project"],
  ["changes", "🔁", "Change impact analysis", "project"],
  ["gis", "🌐", "GIS highway intelligence", "project"],
  ["trust", "🎯", "AI accuracy & trust"],
  ["Outputs"],
  ["reports", "🖨️", "Reports"],
  ["history", "🕘", "Analysis history"],
  ["Administration"],
  ["users", "👥", "Users", "admin"],
  ["activity", "🧾", "Activity log"],
  ["settings", "⚙️", "Settings"],
];
function renderNav() {
  let html = "", pendingHeader = null;
  for (const it of NAV) {
    if (it.length === 1) { pendingHeader = it[0]; continue; }
    if (it[3] === "admin" && !App.isAdmin) continue;
    if (pendingHeader) { html += `<div class="nav-h">${esc(pendingHeader)}</div>`; pendingHeader = null; }
    html += `<a href="#/${it[0]}" data-nav="${it[0]}" title="${esc(it[2])}"><span class="ni" aria-hidden="true">${it[1]}</span><span class="nl">${esc(it[2])}</span></a>`;
  }
  $("#nav").innerHTML = html;
}
function markNav(key) {
  $$("#nav a").forEach((a) => { const on = a.dataset.nav === key; a.classList.toggle("on", on); on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); });
}
$("#collapseBtn").onclick = () => {
  const c = $("#shell").classList.toggle("collapsed");
  try { localStorage.setItem("dd_side", c ? "collapsed" : ""); } catch (e) {}
};
$("#menuBtn").onclick = () => $("#shell").classList.toggle("mobile-open");
$("#nav").addEventListener("click", () => $("#shell").classList.remove("mobile-open"));
$("#projSel").onchange = () => {
  App.projectId = +$("#projSel").value;
  const m = /^#\/(documents|analysis|comparison|validation|reports|drawings|boq|gis|changes)\b/.exec(location.hash);
  const p = /^#\/projects\/(\d+)/.exec(location.hash);
  if (m) route(); else if (p) location.hash = `#/projects/${App.projectId}`;
};

/* popovers: notifications and user menu */
function togglePop(btn, pop, open) {
  const show = open ?? pop.hidden;
  $$(".pop").forEach((p) => (p.hidden = true));
  $$("[aria-haspopup]").forEach((b) => b.setAttribute("aria-expanded", "false"));
  pop.hidden = !show; btn.setAttribute("aria-expanded", String(show));
}
$("#userBtn").onclick = (e) => { e.stopPropagation(); togglePop($("#userBtn"), $("#userPop")); };
$("#notifBtn").onclick = async (e) => {
  e.stopPropagation();
  const pop = $("#notifPop");
  togglePop($("#notifBtn"), pop);
  if (pop.hidden) return;
  pop.innerHTML = UI.loading();
  try {
    const n = await api("/api/notifications");
    pop.innerHTML = `<div class="row between" style="padding:6px 10px"><b>Notifications</b><span class="muted small">${n.unread} new</span></div>` +
      (n.items.length ? n.items.map((i) => `<div class="ni-row ${i.unread ? "unread" : ""}"><b>${esc(i.action)}</b>${i.project_code ? ` · ${esc(i.project_code)}` : ""}
        <div class="muted small">${esc(i.details || "")}</div><div class="muted small">${esc(i.by_name || "System")} · ${ago(i.at)}</div></div>`).join("")
        : UI.empty("🔕", "No notifications", "Analysis results, reviews and uploads in your projects appear here."));
    if (n.unread) { await api("/api/notifications/seen", { method: "POST" }); $("#notifCount").hidden = true; }
  } catch (err) { pop.innerHTML = UI.error(err.message); }
};
document.addEventListener("click", (e) => {
  if (!e.target.closest(".pop") && !e.target.closest("[aria-haspopup]")) $$(".pop").forEach((p) => (p.hidden = true));
  if (!e.target.closest("#gsearch")) $("#gsPanel").hidden = true;
});
async function pollNotifications() {
  if (!App.user) return;
  try {
    const n = await api("/api/notifications");
    $("#notifCount").hidden = !n.unread; $("#notifCount").textContent = n.unread > 9 ? "9+" : n.unread;
  } catch (e) {}
  clearTimeout(pollNotifications._t);
  pollNotifications._t = setTimeout(pollNotifications, 30000);
}

/* global search */
let gsT = null, gsSeq = 0;
$("#gsInput").addEventListener("input", () => { clearTimeout(gsT); gsT = setTimeout(globalSearch, 300); });
$("#gsInput").addEventListener("keydown", (e) => { if (e.key === "Escape") { $("#gsPanel").hidden = true; e.target.blur(); } });
$("#gsMobile").onclick = () => { $("#gsearch").classList.toggle("open"); $("#gsInput").focus(); };
async function globalSearch() {
  const q = $("#gsInput").value.trim(), panel = $("#gsPanel"), seq = ++gsSeq;
  if (q.length < 2) { panel.hidden = true; return; }
  panel.hidden = false; panel.innerHTML = UI.loading("Searching…");
  try {
    const r = await api(`/api/search?q=${enc(q)}`);
    if (seq !== gsSeq) return;
    const sec = (title, list, fn) => (list.length ? `<div class="gs-h">${title}</div>` + list.map(fn).join("") : "");
    const html = sec("Projects", r.projects, (p) => `<a href="#/projects/${p.id}">🛣️ <b>${esc(p.code)}</b> – ${esc(p.name)}</a>`) +
      sec("Documents", r.documents, (d) => `<a href="#/projects/${d.project_id}/documents">📄 ${esc(d.name)} <span class="muted small">· ${esc(d.project_code)}</span></a>`) +
      sec("Findings", r.observations, (o) => `<a href="#/runs/${o.run_id}/${o.id}">📋 ${esc(o.id)} – ${esc(o.title)} <span class="muted small">· ${esc(o.project_code)}</span></a>`) +
      sec("References", r.references, (x) => `<a href="#/references/${x.id}">📚 ${esc(x.ref_no)} – ${esc(x.title)}</a>`);
    panel.innerHTML = html || UI.empty("🔍", "Nothing found", `No project, document, finding or reference matches “${esc(q)}”.`);
    $$("a", panel).forEach((a) => a.addEventListener("click", () => { panel.hidden = true; $("#gsearch").classList.remove("open"); }));
  } catch (err) { if (seq === gsSeq) panel.innerHTML = UI.error(err.message); }
}

/* ---------- router ---------- */
function show(view) {
  $$(".view").forEach((v) => (v.hidden = v.id !== "view-" + view));
  window.scrollTo(0, 0);
}
const ROUTES = [];
function on(re, fn) { ROUTES.push([re, fn]); }
function page(navKey, html) {
  show("page"); markNav(navKey);
  const box = $("#view-page");
  box.innerHTML = html;
  return box;
}
function pageHeader(title, crumbs = "", actions = "") {
  return `<div class="ph"><div>${crumbs ? `<div class="crumbs">${crumbs}</div>` : ""}<h1>${esc(title)}</h1></div><div class="row gap wrap">${actions}</div></div>`;
}
/* "how this is checked": the real sequence behind a view, in plain words. Collapsible; the choice is remembered. */
function howItWorks(key, title, steps, note = "") {
  let closed = false;
  try { closed = localStorage.getItem("dd_how_" + key) === "closed"; } catch (e) {}
  return `<details class="how" data-how="${esc(key)}" ${closed ? "" : "open"}><summary><span class="how-t">${esc(title)}</span><span class="how-hint">${closed ? "Show the steps" : "Hide the steps"}</span></summary>
    <ol class="how-steps">${steps.map(([t, d], i) => `<li><span class="how-n" aria-hidden="true">${i + 1}</span><b>${esc(t)}</b><small>${esc(d)}</small></li>`).join("")}</ol>
    ${note ? `<p class="how-note">${esc(note)}</p>` : ""}</details>`;
}
document.addEventListener("toggle", (e) => {
  const d = e.target;
  if (!(d instanceof HTMLDetailsElement) || !d.dataset.how) return;
  try { localStorage.setItem("dd_how_" + d.dataset.how, d.open ? "open" : "closed"); } catch (er) {}
  const h = d.querySelector(".how-hint"); if (h) h.textContent = d.open ? "Hide the steps" : "Show the steps";
}, true);
function route() {
  if (!App.user) return;
  App.stopPolls();
  if (typeof stopReviewPolling === "function") stopReviewPolling();
  closeDialog();
  const token = ++App.routeToken;
  const h = location.hash || "#/dashboard";
  for (const [re, fn] of ROUTES) {
    const m = re.exec(h);
    if (m) {
      Promise.resolve(fn(...m.slice(1), token)).catch((e) => {
        if (token !== App.routeToken) return;
        page("", UI.error(e.message || "Something went wrong"));
      });
      return;
    }
  }
  location.replace("#/dashboard");
}
const alive = (token) => token === App.routeToken;
addEventListener("hashchange", route);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("#dlg").hidden) closeDialog();
});
