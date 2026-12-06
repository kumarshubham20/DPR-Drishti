/* DPR Drishti v2.0 – analysis results, guided review, page viewer, validation, cross-document and version comparison */
const SEVS = ["Critical", "Major", "Minor", "Advisory"];
const PENDING = "Pending officer review";
const CH_RE = /(\d{1,3})\s?\+\s?(\d{3})/g;

/* plain-language labels */
const SEV = {
  Critical: { plain: "Must fix", hint: "Wrong or risky – fix before approval", color: "#DC5555", w: 8 },
  Major: { plain: "Should fix", hint: "Real mismatch – needs correction", color: "#D9822B", w: 3 },
  Minor: { plain: "Check", hint: "Small difference – confirm it", color: "#B7891F", w: 1 },
  Advisory: { plain: "For info", hint: "Good to know, no error proven", color: "#3B6EA8", w: 0 },
};
const CATS = [
  { id: "cost", ic: "💰", name: "Cost & quantities", test: (c) => /^C02-TCS-WORKBOOK|^C09|^C08-COST/.test(c),
    why: "Errors in the estimate change the project cost and the BOQ that goes into the contract." },
  { id: "sched", ic: "📐", name: "Schedules & cross-sections", test: (c) => /^C01|^C02|^C03|^C05|^C11-DWG-TCS/.test(c),
    why: "Schedules A–D become part of the Concession Agreement. A wrong length or TCS here leads to Change of Scope claims later." },
  { id: "struct", ic: "🌉", name: "Structures", test: (c) => /^C04/.test(c),
    why: "If a structure's location, span or skew differs between documents, the wrong one may get built or priced." },
  { id: "irc", ic: "📏", name: "IRC rules", test: (c) => /^C06|^C11-DWG-(CW|CAMBER)/.test(c),
    why: "Clearances and widths below IRC:SP:84 make the design non-compliant and may be unsafe." },
  { id: "nums", ic: "🔢", name: "Numbers that don't match", test: (c) => /^C07|^C08/.test(c),
    why: "When counts or lengths differ between volumes, nobody knows which one is right – the quantity and cost become uncertain." },
  { id: "missing", ic: "📋", name: "Missing items", test: (c) => /^C10/.test(c),
    why: "Missing documents or chapters mean parts of the DPR cannot be checked at all." },
];
const catOf = (o) => CATS.find((c) => c.test(o.check || "")) || CATS[4];
const GLOSS = {
  TCS: "Typical Cross Section – the standard shape of the road (lanes, shoulders, median) used for a stretch.",
  VUP: "Vehicular Underpass – a structure that lets traffic cross under the highway.",
  LVUP: "Light Vehicular Underpass – a smaller underpass for cars and light vehicles.",
  SVUP: "Small Vehicular Underpass – for two-wheelers, carts and small vehicles.",
  PUP: "Pedestrian Underpass – lets people and cattle cross under the highway.",
  MSA: "Million Standard Axles – the design traffic load the pavement must carry.",
  Chainage: "Distance along the road, written km+metres. 136+310 means 136 km and 310 m from the start point.",
  "RS wall": "Reinforced Soil wall – vertical earth wall used at structure approaches instead of a sloped embankment.",
  "Slip road": "A short road joining the main highway with a service road or a junction.",
  "Service road": "A road running beside the highway for local traffic.",
  BOQ: "Bill of Quantities – the list of items, quantities and rates used for the cost.",
  "Schedule B": "The Concession Agreement schedule that describes what must be built (structures, roads, TCS).",
  IRC: "Indian Roads Congress – publishes the design codes, e.g. IRC:SP:84 for 4-laning.",
  Camber: "The sideways slope of the road surface that drains rain water, e.g. 2.5%.",
  Skew: "The angle at which a structure crosses the road. 0° means square.",
};
const GLOSS_RE = new RegExp("\\b(" + Object.keys(GLOSS).sort((a, b) => b.length - a.length).map((k) => k.replace(/ /g, "\\s")).join("|") + ")\\b", "gi");
function glossify(text) {
  const seen = new Set();
  return esc(text).replace(GLOSS_RE, (m) => {
    const key = Object.keys(GLOSS).find((k) => k.toLowerCase() === m.toLowerCase().replace(/\s/g, " "));
    if (!key || seen.has(key)) return m;
    seen.add(key);
    return `<span class="term" tabindex="0" title="${esc(GLOSS[key])}">${m}</span>`;
  });
}

const state = { rid: null, res: null, sel: null, sev: null, cat: null, gi: 0, dataKind: "tcs", zoom: 1, pollT: null };
function stagger(container, sel) { $$(sel, container).forEach((el, i) => { el.style.setProperty("--i", Math.min(i, 14)); el.classList.add("rise"); }); }
function countUp(el, to) {
  to = +to || 0;
  if (REDUCED || to === 0) { el.textContent = to; return; }
  const t0 = performance.now(), dur = 700;
  const step = (t) => { const k = Math.min(1, (t - t0) / dur); el.textContent = Math.round(to * (1 - Math.pow(1 - k, 3))); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}
/* ---------- NHAI problem-statement coverage ---------- */
const NHAI = [
  ["i", "Automated information extraction", "Reads every page of reports, schedules, TCS drawings and every sheet of the Excel estimate. Rebuilds tables and pulls out TCS, structures, roads, counts, design parameters and drawing dimensions.", "🧮 Extracted data"],
  ["ii", "Technical validation (IRC / MoRTH)", "Underpass clearances, service-road widths, design speed, carriageway width and camber on the drawings, checked against an editable IRC:SP:84 rule library.", "📏 IRC rules · 📘 Rule library"],
  ["iii", "Technical schedule validation", "Schedule B ↔ TCS schedule ↔ DPR report ↔ TCS drawings: chainages, lengths, structure details, skew and widths, row by row.", "📐 Schedules · 🌉 Structures"],
  ["iv", "Completeness & consistency", "Missing documents, chapters and drawings; counts, lengths, MSA and cost across volumes; Excel formula errors, totals, duplicates and sheets from another project.", "📋 Missing · 🔢 Numbers · 💰 Cost"],
  ["v", "Automated review observations", "Every finding has evidence (document, chapter, page, value, source text), the clause, a severity and the action. Exports: Excel register, report and a draft letter to the consultant.", "📋 Findings · ⬇ Download"],
];
const TRAITS = [
  ["🔗", "Evidence for every finding", "Document · chapter · page · value · clause · action, one click to the highlighted page"],
  ["🚦", "Severity classes", "Critical / Major / Minor / Advisory, shown as Must fix / Should fix / Check / For info"],
  ["🛡️", "No unsupported text", "Findings are built only from values read in the DPR. No chatbot guessing"],
  ["👤", "Officer decides", "Every finding stays “Not reviewed” until the officer accepts, edits or rejects it, with name and history"],
];
function nhaiHTML() {
  return NHAI.map(([k, t, how, where]) => `<div class="nhai"><div class="nhai-k">${k}</div><div><b>${t}</b><p>${how}</p><span class="chip">${where}</span></div><span class="tick" aria-label="covered">✔</span></div>`).join("") +
    TRAITS.map(([ic, t, d]) => `<div class="nhai trait"><div class="nhai-k">${ic}</div><div><b>${t}</b><p>${d}</p></div><span class="tick" aria-label="covered">✔</span></div>`).join("");
}
const shortDoc = (d) => { const s = String(d || "").replace(/\.(pdf|xlsx|xlsm)$/i, ""); return s.length > 30 ? s.slice(0, 28) + "…" : s; };
const kmOf = (s) => { const m = /(\d{1,3})\s?\+\s?(\d{3})/.exec(s || ""); return m ? +m[1] + m[2] / 1000 : null; };
function firstCh(o) {
  if (catOf(o).id === "cost") return null; // workbook rows may carry another project's chainages
  for (const src of [o.title, ...o.evidence.filter((e) => /\.pdf$/i.test(e.doc)).map((e) => e.value)]) {
    const m = /(\d{1,3})\s?\+\s?(\d{3})/.exec(src || ""); if (m) return `${m[1]}+${m[2]}`;
  }
  return null;
}
const stKey = (s) => (s || PENDING).split(" ")[0];
const stLabel = (s) => ({ Pending: "⏳ Not reviewed", Accepted: "✅ Confirmed", Modified: "✎ Confirmed (edited)", Rejected: "✕ Rejected", Resolved: "✔ Resolved", Uncertain: "? Uncertain" }[stKey(s)]);
function scoreOf(counts) {
  const v = SEVS.reduce((a, k) => a + (counts[k] || 0) * SEV[k].w, 0);
  return Math.max(0, Math.round(100 - v));
}
const scoreLabel = (p) => (p < 50 ? "Needs major revision" : p < 75 ? "Needs revision" : p < 90 ? "Nearly ready" : "Ready for appraisal");
const scoreColor = (p) => (p < 50 ? "var(--crit)" : p < 75 ? "var(--major)" : p < 90 ? "var(--minor)" : "var(--ok)");
function setRing(el, p) { el.style.setProperty("--p", p); el.style.setProperty("--c", scoreColor(p)); el.querySelector("span").textContent = p; }
const OK_EXT = /\.(pdf|xlsx|xlsm)$/i, ZIP_EXT = /\.zip$/i;
async function walkEntry(entry, out) {
  if (entry.isFile) { out.push(await new Promise((res, rej) => entry.file(res, rej))); return; }
  if (!entry.isDirectory) return;
  const reader = entry.createReader();
  for (;;) {                                            // readEntries returns batches until empty
    const batch = await new Promise((res, rej) => reader.readEntries(res, rej));
    if (!batch.length) break;
    for (const en of batch) await walkEntry(en, out);
  }
}

/* what kind of DPR document is this? (same rules as the server, by file name) */
const KEY_DOCS = [
  ["SCHEDULE_B", "Schedule B", "structures, roads, TCS, counts"],
  ["TCS_SCHEDULE", "TCS schedule", "TCS gaps, lengths, match with Schedule B"],
  ["TCS_DRAWINGS", "TCS drawings", "drawing ↔ schedule, carriageway, camber"],
  ["DPR_MAIN", "DPR main report", "structures, counts, length, MSA, chapters"],
  ["COST_ESTIMATE", "Cost estimate (Excel)", "formulas, totals, wrong-project sheets"],
];
const TYPE_LABEL = { SCHEDULE_A: "Schedule A", SCHEDULE_B: "Schedule B", SCHEDULE_C: "Schedule C", SCHEDULE_D: "Schedule D", TCS_SCHEDULE: "TCS schedule",
  TCS_DRAWINGS: "TCS drawings", DPR_MAIN: "DPR main report", PAVEMENT_REPORT: "Pavement report", TRAFFIC_REPORT: "Traffic report",
  COST_ESTIMATE: "Cost estimate", PLAN_PROFILE: "Plan & profile", OTHER: "Other – will still be read" };
function guessType(name) {
  const n = name.toLowerCase().replace(/^.*[\\/]/, "");
  if (/\.xls[xm]?$/.test(n)) return /cost|boq|estimate|abstract/.test(n) ? "COST_ESTIMATE" : "OTHER";
  const s = /schedule[\s_-]*([abcd])\b/.exec(n);
  if (s) return "SCHEDULE_" + s[1].toUpperCase();
  if (n.includes("tcs schedule")) return "TCS_SCHEDULE";
  if (n.includes("tcs") || n.includes("cross section")) return "TCS_DRAWINGS";
  if (n.includes("pavement")) return "PAVEMENT_REPORT";
  if (n.includes("traffic")) return "TRAFFIC_REPORT";
  if (n.includes("main report") || n.includes("dpr")) return "DPR_MAIN";
  if (n.includes("plan") && n.includes("profile")) return "PLAN_PROFILE";
  return "OTHER";
}

/* read the file names inside a .zip without unpacking it (central directory) */
async function zipNames(file) {
  try {
    const tail = Math.min(file.size, 65557);
    const end = new DataView(await file.slice(file.size - tail).arrayBuffer());
    let p = -1;
    for (let i = end.byteLength - 22; i >= 0; i--) if (end.getUint32(i, true) === 0x06054b50) { p = i; break; }
    if (p < 0) return null;
    const cdSize = end.getUint32(p + 12, true), cdOff = end.getUint32(p + 16, true);
    if (cdOff === 0xffffffff || cdOff + cdSize > file.size) return null;       // zip64: contents shown after upload
    const cd = new DataView(await file.slice(cdOff, cdOff + cdSize).arrayBuffer());
    const dec = new TextDecoder("utf-8"), names = [];
    for (let o = 0; o + 46 <= cd.byteLength && cd.getUint32(o, true) === 0x02014b50;) {
      const nl = cd.getUint16(o + 28, true), xl = cd.getUint16(o + 30, true), cl = cd.getUint16(o + 32, true);
      const nm = dec.decode(new Uint8Array(cd.buffer, o + 46, nl));
      if (!nm.endsWith("/") && !nm.includes("__MACOSX")) names.push(nm.replace(/^.*\//, ""));
      o += 46 + nl + xl + cl;
    }
    return names;
  } catch (e) { return null; }
}
/* ---------- progress ---------- */
async function track(id, selId) {
  clearTimeout(state.pollT);
  state.rid = id; state.sel = selId || null; state.sev = null; state.cat = null; state.gi = 0; state.animated = false;
  $("#searchResults").innerHTML = ""; $("#searchInfo").textContent = ""; $("#dprSearch").value = "";
  show("progress"); markNav("analysis");
  $("#progError").hidden = true; $("#progBack").hidden = true; $("#progRole").hidden = false; $("#pipeline").hidden = false;
  $("#progTitle").textContent = "Checking your DPR…"; $("#progMsg").textContent = "Starting";
  const setP = (p) => { $("#progBar").style.width = p + "%"; $("#progRole").setAttribute("aria-valuenow", p); };
  setP(0);
  const fail = (m, httpStatus) => {
    const denied = httpStatus === 403 || /not assigned|not allow/i.test(m || ""), missing = httpStatus === 404;
    $("#progTitle").textContent = denied ? "You cannot open this analysis" : missing ? "Analysis not found" : "The analysis could not be completed";
    $("#progMsg").textContent = denied ? "Ask an administrator to assign you to the project." : missing ? "The link may be old or the analysis was removed." : "Nothing was saved as a result. See the reason below.";
    $("#progRole").hidden = true; $("#pipeline").hidden = true;
    $("#progError").textContent = m; $("#progError").hidden = false; $("#progBack").hidden = false;
  };
  const tick = async () => {
    let r;
    try { r = await api("/api/runs/" + id); } catch (err) { return fail(err.message, err.status); }
    if (state.rid !== id || $("#view-progress").hidden) return;
    if (r.status === "running") {
      setP(r.progress); $("#progMsg").textContent = r.message;
      $$("#pipeline div").forEach((d, i, all) => {
        const at = +d.dataset.at, nxt = all[i + 1] ? +all[i + 1].dataset.at : 101;
        d.className = r.progress >= nxt ? "done" : r.progress >= at ? "now" : "";
      });
      clearTimeout(state.pollT); state.pollT = setTimeout(tick, 700);
    } else if (r.status === "done") {
      setP(100); state.res = r.result; renderResults();
      App.loadProjects();
    } else fail(r.message || "The check could not be completed.");
  };
  tick();
}

/* ---------- results ---------- */
const obsAll = () => state.res.observations;
function openCounts() {
  const c = { Critical: 0, Major: 0, Minor: 0, Advisory: 0 };
  obsAll().forEach((o) => { if (o.status !== "Rejected") c[o.severity]++; });
  return c;
}
function renderResults() {
  const res = state.res, s = res.summary;
  show("results");
  $("#resTitle").textContent = res.project ? res.project.name : (res.meta.project || "DPR check");
  const backTo = res.project ? `#/projects/${res.project.id}` : "#/projects";
  $("#backHome").href = backTo; markNav("analysis");
  if (res.project) App.projectId = res.project.id;
  const nWb = res.documents.filter((d) => d.unit === "sheets").length;
  $("#resSub").textContent = `${res.documents.length} documents · ${s.pages_read} PDF pages${nWb ? ` + ${nWb} Excel workbook${nWb > 1 ? "s" : ""}` : ""} · checked in ${s.seconds}s` +
    (res.extracted.project_limits ? ` · road from ${res.extracted.project_limits}` : "");
  $("#xlsxAll").href = `/api/runs/${state.rid}/report.xlsx`;
  $("#xlsxAcc").href = `/api/runs/${state.rid}/report.xlsx?only=Accepted`;
  $("#repLinks").innerHTML = REPORT_LINKS.map(([k, l]) => `<a href="/api/runs/${state.rid}/report.html?kind=${k}" target="_blank" rel="noopener">🖨️ ${l}</a>`).join("");
  $("#letterBtn").href = `/api/runs/${state.rid}/letter.html`;
  $("#guideBtn").hidden = !App.canReview;
  renderSummary(); renderSevRow(); renderCats(); renderList();
  if (!state.animated) {           // entrance animation once per opened run
    state.animated = true;
    $$("#sevRow .n").forEach((n) => countUp(n, n.textContent));
    countUp($("#scoreNum"), $("#scoreNum").textContent);
    stagger($("#sevRow"), ".sevcard"); stagger($("#cats"), ".cat"); stagger($("#obsList"), ".obs");
  }
  const sel = obsAll().find((o) => o.id === state.sel);
  if (sel) renderDetail(sel); else resetDetail();
  renderDocs(); renderData(); renderHelp($("#helpBox"));
  if (!$("#tab-guide").hidden) renderGuide();
  if (!$("#tab-map").hidden) renderMap();
  if (!$("#tab-val").hidden) renderValidation();
  if (!$("#tab-xdoc").hidden) renderCrossDoc();
  if (!$("#tab-dwg").hidden) renderDrawings();
  if (!$("#tab-boq").hidden) renderBoq();
  if (!$("#tab-gis").hidden) renderGis();
}
function renderSummary() {
  const res = state.res, obs = obsAll(), s = res.summary;
  const p = scoreOf(openCounts());
  setRing($("#scoreRing"), p);
  $("#scoreLabel").textContent = scoreLabel(p); $("#scoreLabel").style.color = scoreColor(p);
  const by = s.by_severity, total = obs.length;
  const counts = CATS.map((c) => [c, obs.filter((o) => catOf(o) === c).length]).sort((a, b) => b[1] - a[1]);
  const parts = SEVS.filter((k) => by[k]).map((k) => `<b style="color:${SEV[k].color}">${by[k]} ${SEV[k].plain.toLowerCase()}</b>`);
  $("#plainSummary").innerHTML = total
    ? `We read <b>${s.pages_read} pages</b> from <b>${res.documents.length} documents</b> and found <b>${total} things to look at</b>: ${parts.join(", ")}. ` +
      `Most are about <b>${esc(counts[0][0].name.toLowerCase())}</b> (${counts[0][1]}). Start with the red ones.`
    : `We read <b>${s.pages_read} pages</b> from <b>${res.documents.length} documents</b> and found <b>no problems</b>. 🎉`;
  const done = obs.filter((o) => o.status && o.status !== PENDING).length, pct = total ? Math.round((done / total) * 100) : 100;
  $("#revText").textContent = `${done} of ${total} reviewed by you`;
  $("#revPct").textContent = pct + "%";
  $("#revBar").style.width = pct + "%";
  $("#guideBtn").textContent = done < total ? (done ? "▶ Continue guided review" : "▶ Start guided review") : "✔ Review complete";
}
function renderSevRow() {
  const by = state.res.summary.by_severity;
  $("#sevRow").innerHTML = SEVS.map((k) => `<button class="sevcard ${k} ${state.sev === k ? "on" : ""}" data-s="${k}" aria-pressed="${state.sev === k}">
    <span class="n">${by[k] || 0}</span><span><span class="l">${SEV[k].plain}</span><small>${SEV[k].hint}</small></span></button>`).join("");
  $$("#sevRow .sevcard").forEach((b) => (b.onclick = () => { state.sev = state.sev === b.dataset.s ? null : b.dataset.s; afterFilter(); }));
}
function renderCats() {
  $("#cats").innerHTML = CATS.map((c) => {
    const n = obsAll().filter((o) => catOf(o) === c).length;
    return `<button class="cat ${state.cat === c.id ? "on" : ""} ${n ? "" : "zero"}" data-c="${c.id}" aria-pressed="${state.cat === c.id}" title="${esc(c.why)}">
      <span class="ic">${c.ic}</span><span><b>${c.name}</b><small>${n ? "click to see" : "nothing found"}</small></span><span class="cnt">${n}</span></button>`;
  }).join("");
  $$("#cats .cat").forEach((b) => (b.onclick = () => { state.cat = state.cat === b.dataset.c ? null : b.dataset.c; afterFilter(); }));
}
function afterFilter() {
  renderSevRow(); renderCats(); renderList();
  selectTab("obs");
}
["input", "change"].forEach((ev) => { $("#search").addEventListener(ev, renderList); $("#statusFilter").addEventListener(ev, renderList); });
$("#groupBy").addEventListener("change", renderList);
$("#clearFilters").onclick = () => { state.sev = null; state.cat = null; $("#search").value = ""; $("#statusFilter").value = ""; afterFilter(); };

function filtered() {
  const q = $("#search").value.trim().toLowerCase().replace(/\s*\+\s*/g, "+"), st = $("#statusFilter").value;
  return obsAll().filter((o) => (!state.sev || o.severity === state.sev) && (!state.cat || catOf(o).id === state.cat) &&
    (!st || (o.status || PENDING) === st) &&
    (!q || JSON.stringify([o.id, o.title, o.description, o.evidence, o.area]).toLowerCase().replace(/\s*\+\s*/g, "+").includes(q)));
}
function cardHTML(o) {
  const ch = firstCh(o);
  const allDocs = [...new Set(o.evidence.map((e) => e.doc))], docs = allDocs.slice(0, 2);
  return `<button class="obs ${o.severity} ${state.sel === o.id ? "sel" : ""} ${o.status && o.status !== PENDING ? "done" : ""}" data-id="${o.id}">
    <div class="top"><span class="badge ${o.severity}">${SEV[o.severity].plain}</span>${ch ? `<span class="chip ch">📍 ${ch}</span>` : ""}
      <span class="chip">${catOf(o).ic} ${esc(catOf(o).name)}</span><span class="st ${stKey(o.status)}">${stLabel(o.status)}</span></div>
    <div class="ttl">${esc(o.title)}</div>
    <div class="sub">📄 ${docs.map((d) => esc(shortDoc(d))).join(" · ")}${allDocs.length > 2 ? ` +${allDocs.length - 2} more` : ""} · ${o.id}</div></button>`;
}
function renderList() {
  const list = filtered(), g = $("#groupBy").value;
  const bits = [];
  if (state.sev) bits.push(SEV[state.sev].plain);
  if (state.cat) bits.push(CATS.find((c) => c.id === state.cat).name);
  if ($("#statusFilter").value) bits.push(stLabel($("#statusFilter").value));
  if ($("#search").value.trim()) bits.push(`“${$("#search").value.trim()}”`);
  $("#activeFilter").hidden = !bits.length;
  $("#activeFilter").textContent = `Showing ${list.length} of ${obsAll().length} findings · ${bits.join(" + ")}`;
  $("#clearFilters").hidden = !bits.length;
  if (!list.length) {
    $("#obsList").innerHTML = `<div class="card empty-state"><div class="big-ic">🔍</div><b>Nothing matches</b><span>Try another word or clear the filters.</span></div>`;
    return;
  }
  let groups;
  if (g === "ch") {
    const sorted = [...list].sort((a, b) => (kmOf(firstCh(a)) ?? 1e9) - (kmOf(firstCh(b)) ?? 1e9));
    groups = [["With a chainage (start → end)", sorted.filter((o) => firstCh(o))], ["Whole-project findings", sorted.filter((o) => !firstCh(o))]];
  } else {
    const key = g === "cat" ? (o) => `${catOf(o).ic} ${catOf(o).name}` : g === "doc" ? (o) => `📄 ${shortDoc(o.evidence[0]?.doc || "General")}`
      : (o) => `${SEV[o.severity].plain} – ${SEV[o.severity].hint}`;
    const m = new Map();
    const order = g === "sev" ? SEVS.flatMap((k) => list.filter((o) => o.severity === k)) : list;
    order.forEach((o) => { const k = key(o); if (!m.has(k)) m.set(k, []); m.get(k).push(o); });
    groups = [...m.entries()];
  }
  $("#obsList").innerHTML = groups.filter(([, l]) => l.length).map(([name, l]) =>
    `<div class="grp">${esc(name)} <span class="chip">${l.length}</span></div>` + l.map(cardHTML).join("")).join("");
  $$("#obsList .obs").forEach((b) => (b.onclick = () => {
    state.sel = b.dataset.id;
    $$("#obsList .obs").forEach((x) => x.classList.toggle("sel", x === b));
    renderDetail(obsAll().find((o) => o.id === state.sel));
    if (innerWidth < 1020) $("#obsDetail").scrollIntoView({ behavior: "smooth" });
  }));
}
function resetDetail() {
  $("#obsDetail").innerHTML = `<div class="empty-state"><div class="big-ic">👈</div><b>Pick a finding from the list</b><span>You will see what is wrong, why it matters, the exact page and what to do.</span></div>`;
}

function highlightTerms(ev) {
  const chs = [...String(ev.value || "").matchAll(CH_RE)].map((m) => `${m[1]}+${m[2]}`);
  if (chs.length) return chs.slice(0, 3);
  const snip = (ev.snippet || "").replace(/[…"“”]/g, "").trim();
  if (!snip) return [];
  return [snip.split(/\s+/).slice(0, 5).join(" ")];
}
const pdfEv = (o) => o.evidence.filter((e) => e.page && /\.pdf$/i.test(e.doc));

/* shared body for detail panel and guided review */
function detailHTML(o, guided) {
  const cat = catOf(o), pe = pdfEv(o);
  const ev = o.evidence.map((e, i) => `
    <div class="ev"><div><span class="doc">📄 ${esc(e.doc)}</span>${e.page ? ` · <b>page ${e.page}</b>` : ""}</div>
      ${e.chapter ? `<div class="chap">📖 ${esc(e.chapter)}</div>` : ""}
      ${e.location ? `<div class="muted small">${esc(e.location)}</div>` : ""}
      ${e.value ? `<div class="val">${esc(e.value)}</div>` : ""}
      ${e.snippet ? `<div class="snip">“${esc(e.snippet.slice(0, 240))}”</div>` : ""}
      ${e.page && /\.pdf$/i.test(e.doc) ? `<div class="ev-actions"><button class="btn secondary small" data-ev="${i}">🔍 Open page with highlight</button></div>` : ""}</div>`).join("");
  const hist = (o.history || []).map((h) => `<div>• ${esc((h.at || "").replace("T", " "))} – ${esc(h.by)}: <b>${esc(h.status)}</b>${h.note ? " – " + esc(h.note) : ""}</div>`).join("");
  const cur = o.status || PENDING;
  return `
    <div class="d-head"><span class="badge ${o.severity}">${SEV[o.severity].plain}</span><span class="chip">${cat.ic} ${esc(cat.name)}</span>
      <span class="chip">${o.id}</span><span class="st ${stKey(cur)}">${stLabel(cur)}</span></div>
    <h2 class="d-title">${esc(o.title)}</h2>
    <div class="block what"><div class="bl">❗ What is wrong</div><p>${glossify(o.description)}</p></div>
    <div class="block why"><div class="bl">💡 Why it matters</div><p>${esc(cat.why)}</p></div>
    <div class="block where"><div class="bl">📍 Where to see it (${o.evidence.length})
      ${pe.length >= 2 ? `<button class="btn primary small" data-compare style="margin-left:auto">⇆ Compare pages side by side</button>` : ""}</div>${ev}</div>
    <div class="block rule"><div class="bl">📘 Rule or reference</div><p>${glossify(o.requirement)}</p></div>
    <div class="block todo"><div class="bl">✅ What to do</div><p>${glossify(o.action)}</p></div>
    ${trustHTML(o)}
    <div class="decide">
      <b>Your decision</b>
      <label class="sr" for="note-${o.id}">Remarks</label>
      <textarea id="note-${o.id}" class="mt" aria-label="Remarks" placeholder="Remarks – required for “Not a problem” and “Uncertain”. E.g. Confirmed from GAD sheet 12; consultant to revise Table 6-8">${esc(o.officer_note || "")}</textarea>
      <div class="decision">
        <button class="btn ok ${cur === "Accepted" ? "cur" : ""}" data-st="Accepted">✔ Yes, it's a problem${guided ? "<kbd>A</kbd>" : ""}</button>
        <button class="btn mod ${cur === "Modified" ? "cur" : ""}" data-st="Modified">✎ Problem, but edit it${guided ? "<kbd>M</kbd>" : ""}</button>
        <button class="btn rej ${cur === "Rejected" ? "cur" : ""}" data-st="Rejected">✕ Not a problem${guided ? "<kbd>R</kbd>" : ""}</button>
        <button class="btn ghost ${cur === "Uncertain" ? "cur" : ""}" data-st="Uncertain" title="Needs more information – add a remark">? Uncertain</button>
      </div>
      ${o.assigned_name ? `<div class="small muted mt">Assigned to ${esc(o.assigned_name)}</div>` : ""}
      <div class="row gap wrap mt">${cur === "Accepted" || cur === "Modified" ? `<button class="btn ghost small" data-st="Resolved">✔ Mark resolved (consultant fixed it)</button>` : ""}${cur !== PENDING ? `<button class="btn ghost small" data-st="${PENDING}">↺ Undo my decision</button>` : ""}<button class="btn ghost small" data-assign>👤 Assign…</button></div>
    </div>
    ${hist ? `<div class="history"><b>History</b>${hist}</div>` : ""}`;
}
function wireDetail(box, o, guided) {
  $$("[data-ev]", box).forEach((b) => (b.onclick = () => openPages([o.evidence[+b.dataset.ev]], o)));
  const cmp = $("[data-compare]", box);
  if (cmp) cmp.onclick = () => openPages(pdfEv(o).slice(0, 2), o);
  $$("[data-st]", box).forEach((b) => (b.onclick = () => decide(o, b.dataset.st, $(`#note-${o.id}`, box).value, guided)));
  const asg = $("[data-assign]", box);
  if (asg) asg.onclick = () => assignDialog(o, guided);
  $$(".term", box).forEach((t) => (t.onclick = () => toast(t.title)));
}
function renderDetail(o) {
  if (!o) return resetDetail();
  const box = $("#obsDetail");
  box.innerHTML = detailHTML(o, false); box.scrollTop = 0;
  box.classList.remove("flash"); void box.offsetWidth; box.classList.add("flash");
  wireDetail(box, o, false);
}

async function decide(o, status, note, guided) {
  if ((status === "Rejected" || status === "Uncertain") && !(note || "").trim()) {
    toast(status === "Rejected" ? "Add a short remark: why is it not a problem?" : "Add a short remark: what is uncertain?");
    const t = $(`#note-${o.id}`); if (t) t.focus();
    return;
  }
  try {
    const r = await api(`/api/runs/${state.rid}/observations/${o.id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status, note }),
    });
    o.status = status; o.officer_note = note; o.history = r.review.history;
    toast(status === PENDING ? `${o.id}: decision undone` : `${o.id}: ${stLabel(status)}`);
    renderSummary(); renderList();
    if (guided) {
      if (status !== PENDING) { const q = guideQueue(); const nxt = q.findIndex((x, i) => i > state.gi && (x.status || PENDING) === PENDING); state.gi = nxt >= 0 ? nxt : state.gi + 1; }
      renderGuide();
    }
    if (state.sel === o.id) renderDetail(o);
  } catch (err) { toast("Could not save: " + err.message); }
}

/* ---------- guided review ---------- */
const guideQueue = () => SEVS.flatMap((k) => obsAll().filter((o) => o.severity === k));
$("#guideBtn").onclick = () => {
  const q = guideQueue(), first = q.findIndex((o) => (o.status || PENDING) === PENDING);
  state.gi = first >= 0 ? first : 0;
  selectTab("guide");
  $(".tabs").scrollIntoView({ behavior: "smooth" });
};
function renderGuide() {
  const box = $("#guideBox"), q = guideQueue();
  if (!q.length) { box.innerHTML = `<div class="card celebrate"><div class="big-ic">🎉</div><h2>No findings to review</h2></div>`; return; }
  const done = q.filter((o) => (o.status || PENDING) !== PENDING).length;
  if (state.gi >= q.length) {
    const acc = q.filter((o) => o.status === "Accepted" || o.status === "Modified").length;
    box.innerHTML = `<div class="guide"><div class="card celebrate"><div class="big-ic">🎉</div><h2>You reviewed ${done} of ${q.length} findings</h2>
      <p class="muted">${acc} confirmed as problems, ${q.filter((o) => o.status === "Rejected").length} rejected.${done < q.length ? ` ${q.length - done} still waiting.` : ""}</p>
      <div class="row gap wrap" style="justify-content:center">
        <a class="btn primary big" href="/api/runs/${state.rid}/report.xlsx?only=Accepted">⬇ Download confirmed findings (Excel)</a>
        <a class="btn secondary big" href="/api/runs/${state.rid}/letter.html" target="_blank" rel="noopener">✉️ Letter to consultant</a>
        <a class="btn secondary big" href="/api/runs/${state.rid}/report.html?kind=consolidated" target="_blank" rel="noopener">🖨️ Consolidated report</a>
        <button class="btn ghost big" id="gRestart">↺ Go through again</button></div></div></div>`;
    $("#gRestart").onclick = () => { state.gi = 0; renderGuide(); };
    return;
  }
  state.gi = Math.max(0, state.gi);
  const o = q[state.gi];
  box.innerHTML = `<div class="guide">
    <div class="guide-top"><b>Finding ${state.gi + 1} of ${q.length}</b><span class="muted small">${done} reviewed</span>
      <div class="bar thin" style="flex-basis:100%"><div style="height:100%;width:${(done / q.length) * 100}%;background:linear-gradient(90deg,var(--brand),var(--brand-2));border-radius:99px"></div></div></div>
    <div class="card" id="gCard">${detailHTML(o, true)}</div>
    <div class="guide-nav"><button class="btn secondary" id="gPrev" ${state.gi === 0 ? "disabled" : ""}>← Previous</button>
      <button class="btn secondary" id="gNext">${state.gi === q.length - 1 ? "Finish →" : "Skip / Next →"}</button></div>
    <div class="keys">Keyboard: <kbd>A</kbd> yes · <kbd>M</kbd> edit · <kbd>R</kbd> not a problem · <kbd>←</kbd> <kbd>→</kbd> move</div></div>`;
  wireDetail($("#gCard"), o, true);
  $("#gPrev").onclick = () => { state.gi--; renderGuide(); };
  $("#gNext").onclick = () => { state.gi++; renderGuide(); };
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") { closeModal("#viewer"); closeModal("#helpModal"); $("#dlMenu").hidden = true; return; }
  if (!$("#viewer").hidden && (e.key === "ArrowLeft" || e.key === "ArrowRight")) { turnPage(e.key === "ArrowLeft" ? -1 : 1); e.preventDefault(); return; }
  if ($("#view-results").hidden || $("#tab-guide").hidden || !$("#viewer").hidden || !$("#helpModal").hidden || !$("#dlg").hidden) return;
  if (/TEXTAREA|INPUT|SELECT/.test(document.activeElement?.tagName) || e.ctrlKey || e.metaKey || e.altKey) return;
  const q = guideQueue(), o = q[state.gi];
  const k = e.key.toLowerCase();
  if (k === "arrowright") { if (state.gi < q.length) { state.gi++; renderGuide(); } }
  else if (k === "arrowleft") { if (state.gi > 0) { state.gi--; renderGuide(); } }
  else if (o && App.canReview && { a: 1, m: 1, r: 1 }[k]) {
    const st = { a: "Accepted", m: "Modified", r: "Rejected" }[k];
    decide(o, st, $(`#note-${o.id}`)?.value || "", true);
  } else return;
  e.preventDefault();
});

/* ---------- page viewer / compare ---------- */
let lastPages = null;
const docPages = (doc) => (state.res?.documents.find((d) => d.name === doc) || {}).pages || 0;
function openPages(evs, o) {
  lastPages = { evs, o, terms: evs.map(highlightTerms) };
  state.zoom = 1;
  drawPages();
  $("#viewer").hidden = false; $("#vClose").focus();
}
function turnPage(delta) {
  if (!lastPages || lastPages.evs.length !== 1) return;
  const ev = lastPages.evs[0], np = ev.page + delta, max = docPages(ev.doc);
  if (np < 1 || (max && np > max)) return;
  lastPages.evs = [{ ...ev, page: np }];
  drawPages();
}
$("#pgPrev").onclick = () => turnPage(-1);
$("#pgNext").onclick = () => turnPage(1);
function drawPages() {
  const { evs, o, terms: tl } = lastPages;
  const single = evs.length === 1;
  $("#vTitle").textContent = single ? `${evs[0].doc} – page ${evs[0].page}` : "Compare pages side by side";
  $("#vSub").textContent = `${o.id}: ${o.title}`;
  $("#pgNav").hidden = !single;
  if (single) {
    const max = docPages(evs[0].doc);
    $("#pgNum").textContent = max ? `${evs[0].page} / ${max}` : `${evs[0].page}`;
    $("#pgPrev").disabled = evs[0].page <= 1; $("#pgNext").disabled = !!max && evs[0].page >= max;
  }
  const body = $("#vBody");
  body.innerHTML = `<div class="pages ${evs.length > 1 ? "two" : ""}">` + evs.map((ev, i) => {
    const terms = tl[i] || [];
    const url = `/api/runs/${state.rid}/page?doc=${encodeURIComponent(ev.doc)}&page=${ev.page}&q=${encodeURIComponent(terms.join("|"))}`;
    return `<div class="pg"><div class="cap">📄 ${esc(ev.doc)} · page ${ev.page}${ev.value ? ` <small>· value: ${esc(ev.value)}</small>` : ""}
      <a class="small" style="float:right" href="/api/runs/${state.rid}/file?doc=${encodeURIComponent(ev.doc)}#page=${ev.page}" target="_blank" rel="noopener">Open full PDF ↗</a></div>
      <div class="imgwrap"><div class="loading" id="pl${i}">Loading page…</div><img alt="${esc(ev.doc)} page ${ev.page}, highlighted" data-i="${i}" hidden src="${url}"></div></div>`;
  }).join("") + `</div>`;
  $$("img", body).forEach((img) => {
    img.onload = () => { $("#pl" + img.dataset.i).hidden = true; img.hidden = false; applyZoom(); };
    img.onerror = () => { $("#pl" + img.dataset.i).textContent = "Could not show this page."; };
  });
}
function applyZoom() { $$("#vBody img").forEach((img) => (img.style.width = state.zoom * 100 + "%")); }
$("#zoomIn").onclick = () => { state.zoom = Math.min(3, state.zoom + 0.25); applyZoom(); };
$("#zoomOut").onclick = () => { state.zoom = Math.max(0.5, state.zoom - 0.25); applyZoom(); };
function closeModal(sel) { $(sel).hidden = true; }
$("#vClose").onclick = () => closeModal("#viewer");
$("#viewer").onclick = (e) => { if (e.target.id === "viewer") closeModal("#viewer"); };
$("#helpClose").onclick = () => closeModal("#helpModal");
$("#helpModal").onclick = (e) => { if (e.target.id === "helpModal") closeModal("#helpModal"); };

/* download menu */
$("#dlBtn").onclick = (e) => {
  e.stopPropagation(); const m = $("#dlMenu"); m.hidden = !m.hidden; $("#dlBtn").setAttribute("aria-expanded", !m.hidden);
  if (m.hidden) return;
  // open towards the side with room: the button sits on the left when the header wraps (narrow windows)
  m.classList.remove("open-left");
  const main = ($("main") || document.body).getBoundingClientRect();
  if (m.getBoundingClientRect().left < main.left + 8) m.classList.add("open-left");
};
document.addEventListener("click", (e) => { if (!e.target.closest(".dropdown")) { $("#dlMenu").hidden = true; $("#dlBtn").setAttribute("aria-expanded", "false"); } });
$("#xlsxAcc").onclick = (e) => {
  if (!obsAll().some((o) => o.status === "Accepted" || o.status === "Modified")) { e.preventDefault(); toast("You haven't accepted any finding yet. Use the guided review first."); }
};

/* ---------- tabs ---------- */
function selectTab(name) {
  $$(".tab").forEach((x) => { const on = x.dataset.tab === name; x.classList.toggle("active", on); x.setAttribute("aria-selected", on); });
  $$(".tabpane").forEach((p) => (p.hidden = p.id !== "tab-" + name));
  if (name === "map") renderMap();
  if (name === "guide") renderGuide();
  if (name === "rules") renderRules();
  if (name === "val") renderValidation();
  if (name === "xdoc") renderCrossDoc();
  if (name === "dwg") renderDrawings();
  if (name === "boq") renderBoq();
  if (name === "gis") renderGis();
  if (name === "search") { renderSearchChips(); setTimeout(() => $("#dprSearch").focus(), 50); }
}
$$(".tab").forEach((t) => (t.onclick = () => {
  selectTab(t.dataset.tab);
  // keep the address in step with the tab (no re-route), so reload, back-links and shared links open the same view
  const tabs = ["val", "xdoc", "guide", "search", "map", "docs", "data", "dwg", "boq", "gis"];
  if (state.rid) history.replaceState(null, "", `#/runs/${state.rid}` + (tabs.includes(t.dataset.tab) ? `/${t.dataset.tab}` : ""));
}));
$("#obsHow").innerHTML = howItWorks("obs", "How findings are produced", [
  ["Read every page", "Text and tables from every PDF page and every Excel cell, with the page or cell kept."],
  ["Run the checks", "Eleven checks: schedules, structures, cross-sections, clearances, quantities, costs and completeness."],
  ["Write each finding with evidence", "What is wrong, the rule, the page where you can see it, and what to do."],
  ["You decide", "Yes it's a problem, edit it, not a problem, or uncertain. Your decision and remark are saved with your name."],
  ["Print the report", "Only your confirmed findings are reported as confirmed; the rest are marked as machine suggestions."],
]);

/* ---------- search the whole DPR (plain text search, no AI) ---------- */
const SEARCH_CHIPS = ["box culvert", "VUP", "136+310", "service road", "MSA", "design speed", "RS wall", "skew"];
function renderSearchChips() {
  $("#searchChips").innerHTML = `<span class="muted small">Try:</span>` + SEARCH_CHIPS.map((c) => `<button class="chip clickable" data-q="${esc(c)}">${esc(c)}</button>`).join("");
  $$("#searchChips [data-q]").forEach((b) => (b.onclick = () => { $("#dprSearch").value = b.dataset.q; runSearch(); }));
}
let searchT = null, searchSeq = 0;
$("#dprSearch").addEventListener("input", () => { clearTimeout(searchT); searchT = setTimeout(runSearch, 350); });
async function runSearch() {
  const q = $("#dprSearch").value.trim(), seq = ++searchSeq, box = $("#searchResults");
  if (q.length < 2) { box.innerHTML = ""; $("#searchInfo").textContent = q ? "Type at least 2 characters" : ""; return; }
  $("#searchInfo").textContent = "Searching…";
  box.innerHTML = `<div class="skeleton"></div><div class="skeleton"></div>`;
  try {
    const r = await api(`/api/runs/${state.rid}/search?q=${encodeURIComponent(q)}`);
    if (seq !== searchSeq) return;
    $("#searchInfo").textContent = r.matches ? `Found ${r.matches} time(s) on ${r.pages}${r.pages >= 150 ? "+" : ""} page(s)` : "";
    if (!r.hits.length) { box.innerHTML = `<div class="empty-state"><div class="big-ic">🔍</div><b>Not found in any document</b><span>Check the spelling, or try a shorter word.</span></div>`; return; }
    const byDoc = new Map();
    r.hits.forEach((h, i) => { h.i = i; if (!byDoc.has(h.doc)) byDoc.set(h.doc, []); byDoc.get(h.doc).push(h); });
    box.innerHTML = [...byDoc.entries()].map(([doc, hs]) => `<div class="grp">📄 ${esc(shortDoc(doc))} <span class="chip">${hs.length} page(s)</span></div>` +
      hs.map((h) => `<button class="hit" data-i="${h.i}"><div class="hit-top"><b>Page ${h.page}</b>${h.chapter ? `<span class="muted small">📖 ${esc(h.chapter)}</span>` : ""}${h.count > 1 ? `<span class="chip">${h.count}×</span>` : ""}</div>
        <div class="hit-snip">…${esc(h.before)}<mark>${esc(h.match)}</mark>${esc(h.after)}…</div></button>`).join("")).join("");
    stagger(box, ".hit");
    $$(".hit", box).forEach((b) => (b.onclick = () => {
      const h = r.hits[+b.dataset.i];
      openPages([{ doc: h.doc, page: h.page, value: "", snippet: h.match }], { id: "Search", title: `“${q}”` });
    }));
  } catch (err) {
    if (seq !== searchSeq) return;
    $("#searchInfo").textContent = "";
    box.innerHTML = `<div class="alert error">Search failed: ${esc(err.message)}</div>`;
  }
}

/* ---------- rule library ---------- */
const RULE_CHECKS = { underpass_clearance: /^C06-CLEARANCE/, service_road_width_m: /^C03-STRETCH-WIDTH/, design_speed_kmph: /^C08-PARAM/,
  tcs_continuity: /^C01/, tcs_drawings: /^C11/, dpr_chapters: /^C10-CHAPTERS/, required_documents: /^C10-DOC/ };
const RULE_NAMES = { underpass_clearance: "Underpass clearances", service_road_width_m: "Service / slip road width", design_speed_kmph: "Design speed",
  tcs_continuity: "TCS for the full length", tcs_drawings: "TCS drawings (carriageway, camber, match with schedule)", chainage_match_tolerance_m: "Chainage tolerance when matching documents",
  approach_tcs_prefixes: "TCS types used at structure approaches", dpr_chapters: "Chapters expected in the DPR report", required_documents: "Documents expected in a DPR package" };
let rulesCache = null;
async function renderRules() {
  const box = $("#rulesBox");
  if (!rulesCache) {
    box.innerHTML = `<div class="skeleton"></div><div class="skeleton"></div>`;
    try { rulesCache = await api("/api/rules"); } catch (err) { box.innerHTML = `<div class="alert error">Could not load the rule library: ${esc(err.message)}</div>`; return; }
  }
  const R = rulesCache, used = (k) => (RULE_CHECKS[k] ? obsAll().filter((o) => RULE_CHECKS[k].test(o.check)).length : null);
  const badge = (k) => { const n = used(k); return n == null ? "" : `<span class="chip ${n ? "hot" : ""}">${n ? `${n} finding${n > 1 ? "s" : ""} in this DPR` : "no finding – complies"}</span>`; };
  const val = (v) => Array.isArray(v) ? (Array.isArray(v[0]) ? `<ul class="rlist">${v.map((x) => `<li>${esc(x[0])}</li>`).join("")}</ul>` : esc(v.join(", ")))
    : typeof v === "object" ? Object.entries(v).filter(([k]) => k !== "ref").map(([k, x]) => `<span class="kv"><small>${esc(k.replace(/_/g, " "))}</small><b>${esc(Array.isArray(x) ? x.join(", ") : x)}</b></span>`).join("") : esc(v);
  let html = `<h3>📘 Rule library – what DPR Drishti checks against</h3>
    <p class="muted small">${esc(R._note || "")} File: <code>backend/engine/rulebook.json</code>. A new IRC / MoRTH circular = edit a value here, no code change.</p><div class="rules">`;
  if (R.underpass_clearance) {
    html += `<div class="rule wide-rule"><div class="rule-h"><b>${RULE_NAMES.underpass_clearance}</b>${badge("underpass_clearance")}</div>
      <div class="rule-table"><table class="table"><thead><tr><th>Structure</th><th>Min. vertical clearance</th><th>Min. horizontal clearance</th><th>Reference</th></tr></thead><tbody>` +
      Object.entries(R.underpass_clearance).map(([k, v]) => `<tr><td><b><span class="term" title="${esc(GLOSS[k] || "")}">${k}</span></b></td><td>${v.min_vertical_m} m</td><td>${v.min_horizontal_m} m</td><td class="muted small">${esc(v.ref)}</td></tr>`).join("") +
      `</tbody></table></div></div>`;
  }
  Object.entries(R).filter(([k]) => k !== "_note" && k !== "underpass_clearance").forEach(([k, v]) => {
    html += `<div class="rule"><div class="rule-h"><b>${esc(RULE_NAMES[k] || k.replace(/_/g, " "))}</b>${badge(k)}</div>
      <div class="rule-v">${val(v)}</div>${v && v.ref ? `<div class="muted small rule-ref">📖 ${esc(v.ref)}</div>` : ""}</div>`;
  });
  box.innerHTML = html + `</div><div id="catBox" class="mt"></div>`;
  stagger(box, ".rule");
  renderCatalogue();
}

const CAT_TAG = { "Verified clause": "ok", "Cited, not verified": "warn", "No external standard": "info" };
let catCache = null;
async function renderCatalogue() {
  const box = $("#catBox");
  if (!box) return;
  if (!catCache) {
    box.innerHTML = UI.loading("Loading the rule catalogue…");
    try { catCache = await api("/api/rules/catalogue"); } catch (e) { box.innerHTML = UI.error("Could not load the rule catalogue: " + e.message); return; }
    if (!$("#catBox")) return;
  }
  const C = catCache;
  $("#catBox").innerHTML = `<h3>📋 Rule catalogue – every automated check</h3>
    <p class="muted small">${Object.entries(C.summary).map(([k, n]) => `<span class="tag ${CAT_TAG[k]}">${n} ${esc(k.toLowerCase())}</span>`).join(" ")}
      A clause is shown as verified only when an approved clause of a verified reference in the library governs the rule. Cited clauses that nobody has verified are labelled so.</p>
    <div class="dt-wrap"><table class="dt"><thead><tr><th>Rule ID</th><th>Parameter</th><th>Standard / clause</th><th>Inputs</th><th>Method</th><th>Raises a finding when</th><th>Result</th><th>Evidence</th><th>Action</th></tr></thead><tbody>
    ${C.rules.map((r) => `<tr><td class="nowrap"><b>${esc(r.id)}</b></td><td class="small">${esc(r.parameter)}</td>
      <td class="small">${esc(r.standard)}<div><span class="tag ${CAT_TAG[r.verification]}">${esc(r.verification)}</span></div>${r.verification === "Cited, not verified" ? `<div class="muted">${esc(r.clause)}</div>` : ""}</td>
      <td class="small">${esc(r.inputs)}</td><td class="small">${esc(r.method)}</td><td class="small">${esc(r.condition)}</td><td class="small">${esc(r.result)}</td><td class="small">${esc(r.evidence)}</td><td class="small">${esc(r.action)}</td></tr>`).join("")}
    </tbody></table></div>`;
}

/* ---------- documents ---------- */
function renderDocs() {
  const res = state.res;
  const n = (name) => obsAll().filter((o) => o.evidence.some((e) => e.doc === name)).length;
  $("#docsBox").innerHTML = `<h3>📁 Files that were checked</h3><p class="muted small">Click “Show findings” to see only the problems found in that file.</p>
    <div class="doc-grid">` + res.documents.map((d) => {
      const k = n(d.name), x = d.unit === "sheets";
      return `<div class="doc-card"><div class="ic">${d.failed ? "⛔" : x ? "📊" : d.scanned ? "🖼️" : "📕"}</div><div style="min-width:0">
        <b>${esc(d.name)}</b><div class="meta">${esc(d.type_label)} · ${d.pages} ${d.unit || "pages"}</div>
        <div class="meta">${d.failed ? `<span class="t-bad">⛔ ${esc(d.error || "Could not be read")} – nothing in this file was checked</span>` : x ? "Values and formulas read" : d.scanned ? "⚠ Scanned – no text layer" + (d.ocr ? " · " + ocrNote(d.ocr) : "") : (d.low_text_pages || []).length ? `✔ Text read · ⚠ ${d.low_text_pages.length} page(s) without a text layer` : "✔ Text read fully"}</div>
        <div class="obsn row gap wrap">${k ? `<button class="btn secondary small" data-doc="${esc(d.name)}">${k} finding${k > 1 ? "s" : ""} – show</button>` : `<span class="chip">No findings</span>`}
        <a class="btn ghost small" href="/api/runs/${state.rid}/file?doc=${encodeURIComponent(d.name)}" target="_blank" rel="noopener">Open ↗</a></div></div></div>`;
    }).join("") + `</div>` +
    (res.skipped && res.skipped.length ? `<p class="muted small mt">Not checked (format not supported): ${esc(res.skipped.join(", "))}</p>` : "") +
    (res.documents.some((d) => d.ocr) ? `<div id="ocrBox" class="mt"></div>` : "");
  $$("[data-doc]", $("#docsBox")).forEach((b) => (b.onclick = () => {
    state.sev = null; state.cat = null; $("#statusFilter").value = ""; $("#search").value = b.dataset.doc; afterFilter();
  }));
  if ($("#ocrBox")) renderOcr();
}

/* ---------- scanned pages / OCR (kept apart from the text layer) ---------- */
const ocrNote = (o) => o.status === "done" ? `OCR by ${o.engine} – needs verification` : o.status === "engine_unavailable" ? "OCR engine not installed – enter values manually" : "";
async function renderOcr(force) {
  const box = $("#ocrBox"), rid = state.rid;
  if (force || state.ocrFor !== rid) {
    box.innerHTML = UI.loading("Loading scanned-page results…");
    try { state.ocr = await api(`/api/runs/${rid}/ocr`); state.ocrFor = rid; }
    catch (e) { box.innerHTML = UI.error("Could not load the scanned-page results: " + e.message); return; }
    if (state.rid !== rid || !$("#ocrBox")) return;
  }
  const O = state.ocr;
  const pages = (list) => list.length > 12 ? list.slice(0, 12).join(", ") + ` … (${list.length})` : list.join(", ");
  const readTag = (r) => !r ? "" : `<span class="tag ${r.startsWith("readable") ? "info" : r.startsWith("low") ? "warn" : "bad"}">${esc(r)}</span>`;
  const lineView = (pg) => (pg.lines || []).length ? `<details class="mt"><summary class="small">All ${pg.lines.length} lines with confidence${pg.low_confidence_words ? ` – ${pg.low_confidence_words} flagged` : ""}</summary>
      <ul class="small ocr-lines">${pg.lines.map((l) => `<li class="${l.flag ? "t-warn" : ""}">${esc(l.text)} <span class="muted">(${Math.round(l.confidence * 100)} %${l.flag ? " – " + esc(l.flag) : ""})</span></li>`).join("")}</ul></details>` : "";
  $("#ocrBox").innerHTML = `<h3>🖼️ Pages without a text layer</h3>
    <p class="muted small">${O.engine_installed ? `OCR engine: ${esc(O.engine_installed)}.` : "No OCR engine is installed on this server, so these pages were not read. The automated checks did not use them; enter any values you need manually."}
      ${O.rules.map(esc).join(" ")}</p>
    ${O.engine_installed && (O.known_limits || []).length ? `<div class="alert warn small"><b>Known OCR limits:</b> ${O.known_limits.map(esc).join(" ")}</div>` : ""}
    ${O.documents.map((d) => `<div class="card"><b>${esc(d.doc)}</b> <span class="tag ${d.status === "done" ? "info" : "warn"}">${esc(d.status === "done" ? "OCR done – needs verification" : d.status === "engine_unavailable" ? "Not read – OCR engine not installed" : d.status)}</span>
      <div class="small muted">Pages: ${esc(pages(d.low_text_pages))}${d.not_processed.length && d.status === "done" ? ` · not processed: ${esc(pages(d.not_processed))}` : ""}</div>
      ${d.pages.length ? `<div class="dt-wrap mt"><table class="dt"><thead><tr><th>Page</th><th>OCR text (not used by checks)</th><th class="num">Engine confidence</th><th class="num">Flagged lines</th><th>Verification</th></tr></thead><tbody>
        ${d.pages.map((pg) => `<tr><td>${pg.page}</td><td class="small">${readTag(pg.readability)}${(pg.flags || []).length ? `<div class="t-warn">${pg.flags.map(esc).join(" ")}</div>` : ""}
          <div class="mt">${pg.error ? `<span class="t-bad">${esc(pg.error)}</span>` : esc((pg.text || "").slice(0, 300)) + ((pg.text || "").length > 300 ? " …" : "") || "<span class='muted'>no text found</span>"}</div>${lineView(pg)}</td>
          <td class="num">${pg.confidence == null ? "–" : Math.round(pg.confidence * 100) + " %"}</td><td class="num">${pg.low_confidence_words ?? "–"}</td>
          <td>${pg.review && pg.review.action ? `<span class="tag ${pg.review.action === "confirmed" ? "ok" : pg.review.action === "uncertain" ? "warn" : "bad"}">${esc(pg.review.action)}</span> <span class="small muted">${esc(pg.review.by_name || "")}</span>` : `<span class="tag warn">Needs human verification</span>`}
            ${O.can_review ? `<div class="mt"><button class="btn ghost small" data-ocr="${esc(d.doc + "|" + pg.page)}">Verify</button></div>` : ""}</td></tr>`).join("")}</tbody></table></div>` : ""}</div>`).join("")}`;
  $$("[data-ocr]", $("#ocrBox")).forEach((b) => (b.onclick = () => itemReviewDialog(state.rid, "ocr", b.dataset.ocr, "OCR text " + b.dataset.ocr.replace("|", " p."),
    [["confirmed", "Confirmed – the OCR text matches the page"], ["rejected", "Rejected – the OCR text is wrong"], ["uncertain", "Uncertain – page hard to read"], ["reopened", "Reopen (clear my decision)"]], () => renderOcr(true))));
}

/* ---------- extracted data ---------- */
const DATA_VIEWS = {
  tcs: ["📐 Cross-sections (TCS)", { from: "From", to: "To", length: "Length (m)", tcs: "TCS", desc: "Description", page: "Page" }],
  structures: ["🌉 Structures", { kind: "Type", chainage: "Chainage", spans: "Spans", clearance: "Clearance", skew: "Skew", width: "Width", doc: "Document", page: "Page" }],
  stretches: ["🛣️ Service / slip roads", { kind: "Type", from: "From", to: "To", lhs: "LHS", rhs: "RHS", width: "Width", total: "Total", tcs: "TCS", page: "Page" }],
  drawings: ["🖼️ TCS drawings", { tcs: "TCS", page: "Sheet", title: "Title on drawing", roads: "Road in title", carriageway: "Carriageway", paved_shoulder: "Paved shoulder", camber: "Camber" }],
};
function renderData() {
  const t = state.res.tables || {};
  $("#dataSwitch").innerHTML = Object.entries(DATA_VIEWS).map(([k, [l]]) =>
    `<button class="btn ${state.dataKind === k ? "primary" : "secondary"} small" data-k="${k}" aria-pressed="${state.dataKind === k}">${l} (${(t[k] || []).length})</button>`).join("");
  $$("#dataSwitch button").forEach((c) => (c.onclick = () => { state.dataKind = c.dataset.k; renderData(); }));
  const cols = DATA_VIEWS[state.dataKind][1], keys = Object.keys(cols);
  const q = $("#dataSearch").value.trim().toLowerCase();
  const rows = (t[state.dataKind] || []).filter((r) => !q || keys.some((c) => String(r[c] ?? "").toLowerCase().includes(q)));
  $("#dataTable").innerHTML = `<thead><tr>${keys.map((c) => `<th>${cols[c]}</th>`).join("")}</tr></thead><tbody>` +
    (rows.length ? rows.map((r) => `<tr>${keys.map((c) => `<td>${esc(r[c] ?? "")}</td>`).join("")}</tr>`).join("")
      : `<tr><td colspan="${keys.length}" class="muted center">Nothing to show.</td></tr>`) + `</tbody>`;
}
$("#dataSearch").addEventListener("input", renderData);

/* ---------- help ---------- */
function renderHelp(box, short) {
  const steps = `<h3>How to use it – 4 steps</h3><ol class="steps-list">
    <li><b>Add files:</b> open a project, go to <b>Documents</b> and upload the DPR PDFs and the Excel cost estimate (files, a folder or .zip), then press <b>Run analysis</b>.</li>
    <li><b>Look at the summary:</b> the score and the coloured cards tell you how much work is needed. Red = must fix.</li>
    <li><b>Review:</b> press <b>Start guided review</b>. For each finding open the page (it is highlighted), then choose <b>Yes</b>, <b>Edit</b> or <b>Not a problem</b>.</li>
    <li><b>Download:</b> get the Excel list of confirmed findings or the printable report and send it to the consultant.</li></ol>`;
  const sev = `<h3>What the colours mean</h3><div class="gloss">` + SEVS.map((k) => `<div><span class="badge ${k}">${SEV[k].plain}</span> ${SEV[k].hint}</div>`).join("") + `</div>`;
  const gl = `<h3>Words used in a DPR</h3><div class="gloss">` + Object.entries(GLOSS).map(([k, v]) => `<div><b>${esc(k)}</b> – ${esc(v)}</div>`).join("") + `</div>`;
  box.innerHTML = short ? steps + sev + `<p class="muted small mt">Tip: words with a dotted underline explain themselves when you point at or tap them.</p>`
    : `<h3>🎯 NHAI problem statement – where each point is covered</h3><div class="nhai-grid">${nhaiHTML()}</div>
       <div class="help-grid mt"><div>${steps}${sev}<p class="muted small mt">The computer only suggests. Every finding stays “Not reviewed” until you decide.</p></div><div>${gl}</div></div>`;
}

/* ---------- chainage map ---------- */
const TCS_COLORS = [
  [/^TCS-(1|2|3|4)$/, "#7aa6d6", "Embankment"],
  [/^TCS-(5|6)/, "#b9a37a", "Cutting"],
  [/^TCS-7/, "#9e9e9e", "Built-up area"],
  [/^TCS-(8|9)/, "#e8a33d", "Approach with RS wall"],
  [/^TCS-(10|11)/, "#6bbf8a", "With service road"],
  [/^TCS-12/, "#a5c48a", "Depressed median"],
  [/^TCS-13/, "#c47ad6", "Flyover"],
];
const SYM = { VUP: "#1565c0", LVUP: "#00897b", PUP: "#6d4c41", FLYOVER: "#8e24aa", FOB: "#455a64", MAJOR_BRIDGE: "#283593", MINOR_BRIDGE: "#5c6bc0" };
function renderMap() {
  const wrap = $("#mapWrap");
  if (!wrap.offsetParent) return;
  const t = state.res.tables;
  if (!t.tcs.length) { wrap.innerHTML = `<div class="empty-state"><div class="big-ic">🗺️</div><b>No map for this DPR</b><span>A TCS schedule is needed to draw the road.</span></div>`; $("#mapLegend").innerHTML = ""; return; }
  const lo = kmOf(t.tcs[0].from), hi = kmOf(t.tcs[t.tcs.length - 1].to);
  const W = Math.max(1100, (hi - lo) * 34), H = 250, pad = 30;
  const x = (km) => pad + ((km - lo) / (hi - lo)) * (W - 2 * pad);
  let svg = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Road map from ${lo} km to ${hi} km with findings" font-family="Plus Jakarta Sans,Segoe UI,Arial" font-size="11">`;
  for (let k = Math.ceil(lo); k <= hi; k++) {
    svg += `<line x1="${x(k)}" x2="${x(k)}" y1="96" y2="${H - 22}" stroke="currentColor" stroke-opacity=".12"/>`;
    if (k % 2 === 0) svg += `<text x="${x(k)}" y="${H - 8}" text-anchor="middle" fill="currentColor" opacity=".7">km ${k}</text>`;
  }
  t.tcs.forEach((s) => {
    const c = (TCS_COLORS.find(([re]) => re.test(s.tcs)) || [0, "#ccc"])[1];
    svg += `<rect x="${x(kmOf(s.from))}" y="120" width="${Math.max(1, x(kmOf(s.to)) - x(kmOf(s.from)))}" height="34" fill="${c}"><title>${esc(s.tcs)} ${s.from}–${s.to}: ${esc(s.desc)}</title></rect>`;
  });
  svg += `<text x="${pad}" y="114" fill="currentColor" opacity=".7">Road (coloured by cross-section)</text>`;
  t.structures.filter((s) => SYM[s.kind] && /Schedule B/.test(s.doc)).forEach((s) => {
    const X = x(kmOf(s.chainage));
    svg += `<path d="M${X - 5} 176 L${X + 5} 176 L${X} 166 Z" fill="${SYM[s.kind]}"><title>${s.kind} at ${s.chainage} ${esc(s.spans)}</title></path>`;
  });
  svg += `<text x="${pad}" y="192" fill="currentColor" opacity=".7">Structures</text>`;
  const placed = [];
  obsAll().forEach((o) => {
    if (catOf(o).id === "cost") return;
    const km = o.evidence.filter((e) => /\.pdf$/i.test(e.doc)).map((e) => kmOf(e.value) ?? kmOf(o.title))
      .find((v) => v != null && v >= lo && v <= hi);
    if (km == null) return;
    const X = x(km);
    let row = 0; while (placed.some((p) => p.r === row && Math.abs(p.x - X) < 18)) row++;
    placed.push({ x: X, r: row });
    const Y = 84 - row * 22, c = SEV[o.severity].color;
    svg += `<g class="pin" data-id="${o.id}" tabindex="0" role="button" aria-label="${esc(o.id + ": " + o.title)}" style="cursor:pointer;${o.status === "Rejected" ? "opacity:.35" : ""}">
      <line x1="${X}" x2="${X}" y1="${Y}" y2="120" stroke="${c}" stroke-width="1.5"/>
      <circle cx="${X}" cy="${Y}" r="9" fill="${c}" stroke="#fff" stroke-width="1.5"/><text x="${X}" y="${Y + 4}" text-anchor="middle" fill="#fff" font-size="9" font-weight="700">${+o.id.slice(4) || ""}</text>
      <title>${SEV[o.severity].plain}: ${esc(o.title)}</title></g>`;
  });
  svg += `</svg>`;
  wrap.innerHTML = svg;
  const go = (id) => { state.sel = id; state.sev = null; state.cat = null; $("#search").value = ""; $("#statusFilter").value = ""; afterFilter(); renderDetail(obsAll().find((o) => o.id === id)); };
  $$(".pin", wrap).forEach((p) => { p.onclick = () => go(p.dataset.id); p.onkeydown = (e) => { if (e.key === "Enter") go(p.dataset.id); }; });
  $("#mapLegend").innerHTML = TCS_COLORS.map(([, c, l]) => `<span><i style="background:${c}"></i>${l}</span>`).join("") +
    Object.entries(SYM).map(([k, c]) => `<span><i style="background:${c};clip-path:polygon(50% 0,100% 100%,0 100%)"></i>${k.replace("_", " ")}</span>`).join("") +
    SEVS.map((k) => `<span><i style="background:${SEV[k].color};border-radius:50%;width:10px"></i>${SEV[k].plain}</span>`).join("");
}
addEventListener("resize", () => { if (!$("#tab-map").hidden && !$("#view-results").hidden) renderMap(); });
/* ---------- compare two versions (earlier A vs revised B) ---------- */
const cmp = { A: { files: [], run: "" }, B: { files: [], run: "" }, data: null, filter: "all", busy: false };
const CMP_KIND = {
  fixed: { label: "Fixed", ic: "✅", cls: "ok", hint: "in A, no longer found in B" },
  still_open: { label: "Still open", ic: "⏳", cls: "open", hint: "found in both versions" },
  new: { label: "New", ic: "🆕", cls: "new", hint: "only in the revised version" },
  not_rechecked: { label: "Not re-checked", ic: "⚪", cls: "nr", hint: "document missing in B" },
};
function waitRun(id, onPct) {
  return new Promise((resolve, reject) => {
    const tick = async () => {
      let r;
      try { r = await api("/api/runs/" + id); } catch (err) { return reject(err); }
      if (r.status === "running") { onPct(r.progress || 0, r.message || ""); setTimeout(tick, 800); }
      else if (r.status === "done") resolve();
      else reject(new Error(r.message || "The check could not be completed"));
    };
    tick();
  });
}
async function openCompare(a, b) {
  clearTimeout(state.pollT);
  state.rid = null;
  show("compare"); markNav("analysis");
  $("#cmpBody").hidden = true; $("#cmpFail").hidden = true; $("#cmpLoading").hidden = false;
  $("#cmpXlsx").href = `/api/compare.xlsx?a=${a}&b=${b}`;
  try { cmp.data = await api(`/api/compare?a=${a}&b=${b}`); }
  catch (err) {
    $("#cmpLoading").hidden = true;
    const msg = /not found/i.test(err.message) ? "One of the two checks could not be found. Go back and choose both versions again." : err.message;
    $("#cmpFail").innerHTML = `${esc(msg)} <button class="btn ghost small" id="cmpRetry">Try again</button>`;
    $("#cmpFail").hidden = false; $("#cmpRetry").onclick = () => openCompare(a, b);
    return;
  }
  cmp.filter = "all";
  $("#cmpBack").href = cmp.data.project_id ? `#/projects/${cmp.data.project_id}/analyses` : "#/projects";
  $("#cmpLoading").hidden = true; $("#cmpBody").hidden = false;
  renderCompare(true);
}
function cmpItemHTML(it, kind) {
  const K = CMP_KIND[kind];
  const rid = kind === "fixed" || kind === "not_rechecked" ? cmp.data.a.id : cmp.data.b.id;
  const was = it.was;
  let extra = "";
  if (kind === "still_open" && it.changed) {
    const sevMove = it.severity_change > 0 ? ` <span class="chip ok-chip">less severe now</span>` : it.severity_change < 0 ? ` <span class="chip warn-chip">more severe now</span>` : "";
    extra += `<div class="cmp-was"><b>In A:</b> ${esc(was.title)}${was.severity !== it.severity ? ` (${SEV[was.severity].plain})` : ""}${sevMove}</div>`;
  }
  const dec = was ? was.status : it.status;
  if (dec && dec !== PENDING) extra += `<div class="cmp-dec">Officer's decision in ${kind === "new" ? "B" : "A"}: <span class="st ${stKey(dec)}">${stLabel(dec)}</span>${(was ? was.note : it.note) ? ` – ${esc(was ? was.note : it.note)}` : ""}</div>`;
  if (kind === "not_rechecked") extra += `<div class="cmp-dec">This document was not in the revised package, so the finding could not be re-checked.</div>`;
  return `<div class="cmp-item ${K.cls}">
    <div class="top"><span class="cmp-k ${K.cls}">${K.ic} ${K.label}</span><span class="badge ${it.severity}">${SEV[it.severity].plain}</span>
      ${it.changed ? `<span class="chip">✎ values changed</span>` : ""}<span class="chip">${esc(it.check)}</span>
      <button class="btn ghost small cmp-open" data-rid="${esc(rid)}" data-oid="${esc(it.id)}" aria-label="Open this finding in version ${rid === cmp.data.a.id ? "A" : "B"}">Open in ${rid === cmp.data.a.id ? "A" : "B"} →</button></div>
    <div class="ttl">${esc(it.title)}</div>
    <div class="sub">📄 ${esc(shortDoc(it.doc))}${it.page ? ` p.${it.page}` : ""}</div>${extra}</div>`;
}
function renderCompare(first) {
  const d = cmp.data, c = d.counts;
  $("#cmpSub").innerHTML = `<b>A</b> ${esc(d.a.project)} · ${esc((d.a.created || "").replace("T", " "))} &nbsp;→&nbsp; <b>B</b> ${esc(d.b.project)} · ${esc((d.b.created || "").replace("T", " "))}`;
  const pa = scoreOf(d.a.by_severity), pb = scoreOf(d.b.by_severity);
  setRing($("#cmpRingA"), pa); setRing($("#cmpRingB"), pb);
  const dl = pb - pa;
  $("#cmpDelta").innerHTML = `<span class="${dl > 0 ? "t-ok" : dl < 0 ? "t-new" : "muted"}">${dl > 0 ? "▲ +" + dl : dl < 0 ? "▼ " + dl : "no change"}</span><small>→</small>`;
  const kinds = ["fixed", "still_open", "new"].concat(c.not_rechecked ? ["not_rechecked"] : []);
  $("#cmpTiles").innerHTML = kinds.map((k) => `<button class="cmp-tile ${CMP_KIND[k].cls} ${cmp.filter === k ? "on" : ""}" data-f="${k}">
      <span class="n">${c[k]}</span><span><b>${CMP_KIND[k].ic} ${CMP_KIND[k].label}</b><small>${k === "still_open" && c.changed ? `${c.changed} with changed values · ` : ""}${CMP_KIND[k].hint}</small></span></button>`).join("");
  $("#cmpFilters").innerHTML = [["all", "All"]].concat(kinds.map((k) => [k, CMP_KIND[k].label])).map(([k, l]) =>
    `<button class="chip clickable ${cmp.filter === k ? "hot" : ""}" data-f="${k}" aria-pressed="${cmp.filter === k}">${l}${k === "all" ? "" : ` (${c[k]})`}</button>`).join("");
  $$("#cmpTiles [data-f], #cmpFilters [data-f]").forEach((b) => (b.onclick = () => { cmp.filter = cmp.filter === b.dataset.f && b.classList.contains("cmp-tile") ? "all" : b.dataset.f; renderCompare(); }));
  const show = cmp.filter === "all" ? ["fixed", "new", "still_open", "not_rechecked"].filter((k) => kinds.includes(k)) : [cmp.filter];
  $("#cmpListTitle").textContent = cmp.filter === "all" ? "All findings, A → B" : `${CMP_KIND[cmp.filter].ic} ${CMP_KIND[cmp.filter].label}`;
  const LIMIT = 5;               // in "All", show only the first few still-open findings
  const html = show.map((k) => {
    const cut = cmp.filter === "all" && k === "still_open" && d[k].length > LIMIT;
    return d[k].slice(0, cut ? LIMIT : undefined).map((it) => cmpItemHTML(it, k)).join("") +
      (cut ? `<button class="btn secondary small cmp-more">Show all ${d[k].length} still-open findings ↓</button>` : "");
  }).join("");
  const nothing = !c.fixed && !c.new && !c.changed && !c.not_rechecked;
  $("#cmpItems").innerHTML = html
    ? (nothing && cmp.filter === "all" ? `<div class="alert info-alert">No difference found: every finding of A is still in B with the same values. Was the right revised file uploaded?</div>` : "") + html
    : `<div class="empty-state"><div class="big-ic">${cmp.filter === "fixed" ? "🤔" : "🎉"}</div><b>${cmp.filter === "fixed" ? "Nothing fixed yet" : cmp.filter === "new" ? "No new findings" : "Nothing here"}</b>${cmp.filter === "new" ? "The revision did not introduce new problems." : ""}</div>`;
  $$("#cmpItems .cmp-open").forEach((b) => (b.onclick = () => (location.hash = `#/runs/${b.dataset.rid}/${b.dataset.oid}`)));
  $$("#cmpItems .cmp-more").forEach((b) => (b.onclick = () => { cmp.filter = "still_open"; renderCompare(); }));
  $("#cmpValues").innerHTML = d.values.length
    ? `<div class="rule-table"><table class="table"><tr><th>What</th><th>A · earlier</th><th>B · revised</th></tr>${d.values.map((v) =>
        `<tr><td>${esc(v.what)}</td><td>${esc(v.a)}</td><td><b>${esc(v.b)}</b></td></tr>`).join("")}</table></div>`
    : `<div class="empty-state"><div class="big-ic">🟰</div><b>No key numbers changed</b>Structure counts, TCS stretches and project limits are the same in both versions.</div>`;
  const ST = { unchanged: ["no change", ""], renamed: ["renamed, same content", ""], revised: ["changed", "ok-chip"], added: ["added in B", "ok-chip"], removed: ["missing in B", "warn-chip"] };
  $("#cmpDocs").innerHTML = `<div class="rule-table"><table class="table"><tr><th>Document</th><th>Status</th><th>File in B</th></tr>${d.documents.rows.map((r) =>
    `<tr><td>${esc(r.type)}</td><td><span class="chip ${ST[r.state][1]}">${ST[r.state][0]}</span></td><td class="small">${esc(r.b.join(", ") || "–")}${(r.state === "revised" || r.state === "renamed") && r.a.join() !== r.b.join() ? `<div class="muted">was: ${esc(r.a.join(", "))}</div>` : ""}</td></tr>`).join("")}</table></div>`;
  if (first) {
    $$("#cmpTiles .n").forEach((n) => countUp(n, n.textContent));
    stagger($("#cmpTiles"), ".cmp-tile"); stagger($("#cmpItems"), ".cmp-item");
  }
}

/* =================================================================== v2.0 additions */
const REPORT_LINKS = [["consolidated", "Consolidated review report"], ["summary", "Project review summary"], ["consistency", "Document consistency report"],
  ["technical", "Technical validation report"], ["boq", "BOQ / cost estimate report"], ["discrepancy", "Discrepancy register"], ["intelligence", "Engineering intelligence report"]];
function stopReviewPolling() { clearTimeout(state.pollT); }
const evLink = (doc, page, value) => (doc && page && /\.pdf$/i.test(doc)
  ? `<button class="btn ghost small" data-open="${esc(doc)}" data-page="${page}" data-val="${esc(value ?? "")}" aria-label="Open ${esc(doc)} page ${page}">p.${page} ↗</button>`
  : page ? `p.${page}` : "");
function wireEvLinks(box) {
  $$("[data-open]", box).forEach((b) => (b.onclick = () => openPages([{ doc: b.dataset.open, page: +b.dataset.page, value: b.dataset.val, snippet: "" }],
    { id: "Evidence", title: b.dataset.open })));
}

/* ---------- technical validation ---------- */
const VAL_ORDER = ["Potential Non-Compliance", "Manual Engineering Review Required", "Unable to Verify", "Pass"];
const valKey = (s) => s.split(" ")[0];
state.valFilter = "";
async function renderValidation() {
  const box = $("#valBox"), rid = state.rid;
  // reload when the run changed, the reference library was changed here, or the copy is over a minute old (changes by others)
  const valKeyNow = `${rid}:${REF_EPOCH}`;
  if (state.valFor !== valKeyNow || Date.now() - (state.valAt || 0) > 60000) {
    box.innerHTML = `<div class="card">${UI.loading("Checking parameters against the rule library…")}</div>`;
    try { state.val = await api(`/api/runs/${rid}/validation`); state.valFor = valKeyNow; state.valAt = Date.now(); }
    catch (err) { box.innerHTML = `<div class="card">${UI.error("Could not load technical validation: " + err.message, "valRetry")}</div>`; $("#valRetry") && ($("#valRetry").onclick = renderValidation); return; }
    if (state.rid !== rid) return;
  }
  const v = state.val, f = state.valFilter;
  box.innerHTML = howItWorks("val", "How design values are checked", [
    ["Read the design values", "Clearances, widths, design speed, cross-section and pavement values are taken from the schedules and the report."],
    ["Find the governing clause", "The limit comes from a verified clause in the reference library, or from the built-in rule book where none is verified yet."],
    ["Compare with the limit", "Each value is compared with its limit and the result is shown item by item."],
    ["Give a clear status", "Pass, potential non-compliance, or manual engineering review when the rule needs judgement."],
  ]) + `<div class="card">
    <div class="row between wrap gap"><div><h3>📏 Technical validation – every extracted parameter, item by item</h3>
      <p class="muted small" style="margin:0">Limits come from the rule library; each check cites the clause held in the reference library. Statuses are machine results for the officer to confirm.</p></div>
      <a class="btn secondary small" href="/api/runs/${rid}/report.html?kind=technical" target="_blank" rel="noopener">🖨️ Technical report</a></div>
    <div class="statline" role="group" aria-label="Filter by status">
      <button class="chip clickable ${!f ? "hot" : ""}" data-vf="">All (${Object.values(v.summary).reduce((a, b) => a + b, 0)})</button>
      ${VAL_ORDER.map((s) => `<button class="chip clickable ${f === s ? "hot" : ""}" data-vf="${esc(s)}"><span class="val-st ${valKey(s)}">${esc(s)}</span> (${v.summary[s]})</button>`).join("")}
    </div></div>` +
    v.groups.map((g) => {
      const rows = g.rows.filter((r) => !f || r.status === f);
      const ref = g.reference || {};
      return `<div class="card xd-sec"><div class="row between wrap gap"><h3 style="margin:0">${esc(g.title)}</h3>
        <span class="row gap wrap">${VAL_ORDER.filter((s) => g.summary[s]).map((s) => `<span class="val-st ${valKey(s)}">${g.summary[s]} ${esc(s)}</span>`).join(" · ")}</span></div>
        <div class="muted small" style="margin:6px 0 10px">📖 ${esc(ref.text || "")} ${ref.in_library ? (ref.verified ? `<span class="tag ok">verified</span>` : `<span class="tag warn">citation not verified</span>`) : `<span class="tag warn">not in reference library – rulebook text shown</span>`}
          ${ref.ref_id ? ` <a href="#/references/${ref.ref_id}">open reference</a>` : ""}
          <div class="limits-basis ${ref.limits_source === "reference" ? "ref" : ""}">${ref.limits_source === "reference" && (ref.applied || []).length
            ? `Limits applied from this verified clause: ${ref.applied.map((a) => `${esc(a.label)} <b>${esc(Array.isArray(a.value) ? a.value.join(", ") : a.value)} ${esc(a.unit)}</b>`).join(" · ")}${ref.verified_by ? ` – verified by ${esc(ref.verified_by)}` : ""}`
            : `Limits: built-in rule book.${ref.note ? " " + esc(ref.note) : ""}`}</div></div>
        ${rows.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Element</th><th>Parameter</th><th>Value found</th><th>Requirement</th><th>Status</th><th>Source</th><th>Method</th></tr></thead><tbody>
          ${rows.map((r) => `<tr><td>${esc(r.element)}</td><td>${esc(r.parameter)}</td><td><b>${esc(r.value)}</b></td><td>${esc(r.requirement)}</td>
            <td><span class="val-st ${valKey(r.status)}">${esc(r.status)}</span>${r.note ? `<div class="muted small">${esc(r.note)}</div>` : ""}</td>
            <td class="small">${esc(shortDoc(r.doc))} ${evLink(r.doc, r.page, r.value)}</td><td class="small muted">${esc(r.method)}</td></tr>`).join("")}</tbody></table></div>`
          : `<div class="muted small">${g.rows.length ? "No item with this status." : "No values were extracted for this check."}</div>`}</div>`;
    }).join("");
  $$("[data-vf]", box).forEach((b) => (b.onclick = () => { state.valFilter = b.dataset.vf; renderValidation(); }));
  wireEvLinks(box);
}

/* ---------- cross-document comparison (side by side) ---------- */
const XD_CLS = { Match: "", Different: "diff", "Chainage differs": "chd", "Missing in A": "miss", "Missing in B": "miss", Uncertain: "chd" };
const XD_TAG = { Match: "ok", Different: "bad", "Chainage differs": "warn", "Missing in A": "bad", "Missing in B": "bad", Uncertain: "warn" };
state.xdOnlyDiff = true;
async function renderCrossDoc() {
  const box = $("#xdocBox"), rid = state.rid;
  if (state.xdFor !== rid) {
    box.innerHTML = `<div class="card">${UI.loading("Comparing the documents…")}</div>`;
    try { state.xd = await api(`/api/runs/${rid}/crossdoc`); state.xdFor = rid; }
    catch (err) { box.innerHTML = `<div class="card">${UI.error("Could not compare the documents: " + err.message, "xdRetry")}</div>`; $("#xdRetry") && ($("#xdRetry").onclick = renderCrossDoc); return; }
    if (state.rid !== rid) return;
  }
  const only = state.xdOnlyDiff;
  const cell = (x, f) => (f === "skew" && x && x.skew_text === "-" ? "– <span class=\"muted small\">(dash, read as 0°)</span>"
    : x && x[f] != null && x[f] !== "" ? esc(x[f]) : "–");
  const side = (x, fields) => (x ? fields.map(([f, l]) => `<div><span class="muted small">${l}:</span> ${cell(x, f)}</div>`).join("") + `<div class="small muted">${esc(shortDoc(x.doc))} ${evLink(x.doc, x.page, x.chainage || x.from)}</div>` : `<span class="muted">not found</span>`);
  const sections = state.xd.sections.map((s) => {
    const head = `<div class="row between wrap gap"><h3 style="margin:0">${esc(s.title)}</h3><span class="row gap wrap">${Object.entries(s.summary || {}).map(([k, n]) => `<span class="tag ${XD_TAG[k] || ""}">${n} ${esc(k)}</span>`).join("")}</span></div>`;
    if (!s.available) return `<div class="card xd-sec">${head}<p class="muted small">Not compared: ${esc(s.reason || "")}</p></div>`;
    let body = "";
    if (s.key === "structures" || s.key === "tcs") {
      const F = s.key === "structures" ? [["chainage", "Chainage"], ["spans", "Spans"], ["skew", "Skew"], ["width", "Width"], ["clearance", "Clearance"]]
        : [["from", "From"], ["to", "To"], ["tcs", "TCS"], ["length", "Length (m)"]];
      const rows = s.rows.filter((r) => !only || r.status !== "Match");
      body = rows.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Item</th><th>Status</th><th>${esc(s.a)}</th><th>${esc(s.b)}</th><th>Difference</th></tr></thead><tbody>${rows.map((r) =>
        `<tr class="xd-row ${XD_CLS[r.status]}"><td><b>${esc(r.entity)}</b></td><td><span class="tag ${XD_TAG[r.status]}">${esc(r.status)}</span></td>
          <td>${side(r.a, F)}</td><td>${side(r.b, F)}</td>
          <td>${r.diffs.length ? r.diffs.map((d) => `<div><b>${esc(d.field)}</b>: <span class="diffcell">${esc(d.a)}</span> vs <span class="diffcell">${esc(d.b)}</span></div>`).join("") : esc(r.note || "")}</td></tr>`).join("")}</tbody></table></div>`
        : `<p class="muted small">All ${s.rows.length} matched items agree${s.match_window_m ? ` (matched by type and chainage within ${s.match_window_m} m)` : ""}.</p>`;
    } else if (s.key === "drawings") {
      const rows = s.rows.filter((r) => !only || r.status !== "Match");
      body = rows.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>TCS</th><th>Status</th><th>${esc(s.a)}</th><th>${esc(s.b)}</th><th>Note</th></tr></thead><tbody>${rows.map((r) =>
        `<tr class="xd-row ${XD_CLS[r.status]}"><td><b>${esc(r.entity)}</b></td><td><span class="tag ${XD_TAG[r.status]}">${esc(r.status)}</span></td>
          <td class="small">${esc(r.a.desc)}<div class="muted">${esc(shortDoc(r.a.doc))} ${evLink(r.a.doc, r.a.page, r.entity)}</div></td>
          <td class="small">${r.b ? r.b.sheets.map((sh) => `<div>${esc(sh.title || "sheet")} ${evLink(sh.doc, sh.page, r.entity)}</div>`).join("") : `<span class="muted">no sheet found</span>`}</td>
          <td class="small">${esc(r.note)}</td></tr>`).join("")}</tbody></table></div>` : `<p class="muted small">Every TCS type in the schedule has a matching drawing sheet.</p>`;
    } else if (s.key === "counts") {
      const rows = s.rows.filter((r) => !only || r.status !== "Match");
      body = rows.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Item</th><th>Status</th><th>Values stated (document, page)</th></tr></thead><tbody>${rows.map((r) =>
        `<tr class="xd-row ${XD_CLS[r.status]}"><td><b>${esc(r.entity)}</b></td><td><span class="tag ${XD_TAG[r.status]}">${esc(r.status)}</span></td>
          <td>${r.values.map((v) => `<div><b class="${r.distinct.length > 1 ? "diffcell" : ""}">${v.count}</b> – ${esc(shortDoc(v.source))} ${evLink(v.source, v.page, String(v.count))}${v.location ? ` <span class="muted small">${esc(v.location)}</span>` : ""}</div>`).join("")}</td></tr>`).join("")}</tbody></table></div>`
        : `<p class="muted small">All stated counts agree.</p>`;
    } else if (s.key === "boq") {
      body = `${s.workbooks.length ? `<div class="dt-wrap"><table class="dt"><thead><tr><th>Workbook</th><th class="num">Sheets</th><th class="num">Rows recomputed</th><th class="num">Error cells</th></tr></thead><tbody>${s.workbooks.map((w) =>
        `<tr><td>${esc(w.doc)}</td><td class="num">${w.sheets ?? "–"}</td><td class="num">${w.rows_checked ?? "–"}</td><td class="num">${w.error_cells ?? "–"}</td></tr>`).join("")}</tbody></table></div>` : ""}
        ${s.observations.length ? `<div class="mt">${s.observations.map((o) => `<div class="row gap" style="margin:4px 0">${UI.sevBadge(o.severity)} <a href="#/runs/${rid}/${o.id}">${esc(o.id)}</a> ${esc(o.title)}</div>`).join("")}</div>` : ""}
        <p class="muted small mt">Not supported in this version: ${esc(s.not_supported.join("; "))}.</p>`;
    } else if (s.key === "completeness") {
      body = `<div class="dt-wrap"><table class="dt"><thead><tr><th>Expected document</th><th>Status</th><th>Files</th></tr></thead><tbody>${s.rows.map((r) =>
        `<tr class="xd-row ${r.status === "Match" ? "" : "miss"}"><td>${esc(r.entity)}</td><td>${r.status === "Match" ? `<span class="tag ok">Present</span>` : `<span class="tag bad">Not found</span>`}</td><td class="small">${esc(r.documents.join(", ") || "–")}</td></tr>`).join("")}</tbody></table></div>
        ${s.chapter_findings.map((c) => `<div class="disc-note mt"><b>${esc(c.id)}</b> ${esc(c.title)}</div>`).join("")}`;
    }
    return `<div class="card xd-sec">${head}<div class="mt">${body}</div></div>`;
  }).join("");
  box.innerHTML = howItWorks("xdoc", "How the documents are compared", [
    ["Read the tables in each document", "Structure lists, cross-section schedules, summary tables and cost sheets are rebuilt from the PDF and Excel files."],
    ["Match the same item", "The same structure or stretch is found in each document by its type and chainage."],
    ["Compare the values", "Chainage, spans, skew, lengths, counts and costs are compared, allowing for rounding."],
    ["Show both pages", "Every difference links to the page in each document, so you can check it yourself."],
  ]) + `<div class="card"><div class="row between wrap gap"><div><h3>⇆ Cross-document comparison</h3>
      <p class="muted small" style="margin:0">Entities are matched by identifier and chainage, never by position. No document is assumed correct: both values and both page references are shown.</p></div>
      <div class="row gap wrap"><label class="check"><input type="checkbox" id="xdOnly" ${only ? "checked" : ""}> Show differences only</label>
      <a class="btn secondary small" href="/api/runs/${rid}/report.html?kind=consistency" target="_blank" rel="noopener">🖨️ Consistency report</a></div></div></div>` + sections;
  $("#xdOnly").onchange = (e) => { state.xdOnlyDiff = e.target.checked; renderCrossDoc(); };
  wireEvLinks(box);
}

/* ---------- routes for results and version comparison ---------- */
function openRun(rid, oid, tab) {
  if (state.rid !== rid || $("#view-results").hidden) {
    $("#searchResults").innerHTML = ""; $("#searchInfo").textContent = ""; $("#dprSearch").value = "";
    $("#search").value = ""; $("#statusFilter").value = "";
    const t = tab || "obs";            // switch the tab without rendering it: the run is not loaded yet
    $$(".tab").forEach((x) => { const on = x.dataset.tab === t; x.classList.toggle("active", on); x.setAttribute("aria-selected", on); });
    $$(".tabpane").forEach((p) => (p.hidden = p.id !== "tab-" + t));
    track(rid, oid);
  } else {
    const want = tab || "obs", cur = $(".tab.active")?.dataset.tab;
    if (want !== cur) selectTab(want);     // a link to a finding (or to the run) shows the findings list
    if (oid) { const o = obsAll().find((x) => x.id === oid); state.sel = oid; renderList(); renderDetail(o); }
  }
}
on(/^#\/runs\/([a-f0-9]{12})(?:\/(OBS-\d{3}))?$/, (rid, oid) => openRun(rid, oid));
on(/^#\/runs\/([a-f0-9]{12})\/(val|xdoc|guide|search|map|docs|data|dwg|boq|gis)$/, (rid, tab) => openRun(rid, null, tab));
on(/^#\/compare\/([a-f0-9]{12})\/([a-f0-9]{12})$/, (a, b) => openCompare(a, b));
/* legacy links from v1 */
on(/^#run=([a-f0-9]{12})$/, (rid) => location.replace(`#/runs/${rid}`));
on(/^#compare=([a-f0-9]{12}),([a-f0-9]{12})$/, (a, b) => location.replace(`#/compare/${a}/${b}`));
