"use strict";
/* DPR Drishti v3.1 – GIS map engine: a small slippy map (Web Mercator basemap tiles + SVG overlay).
   No external library and no build step. Only positions given to it are drawn: it never derives a position
   from a chainage and never joins points into a line. */
const GM_TILE = 256;
const gmLon2x = (lon, z) => ((lon + 180) / 360) * GM_TILE * 2 ** z;
const gmLat2y = (lat, z) => { const s = Math.sin((lat * Math.PI) / 180); return (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * GM_TILE * 2 ** z; };
const gmX2lon = (x, z) => (x / (GM_TILE * 2 ** z)) * 360 - 180;
const gmY2lat = (y, z) => (180 / Math.PI) * Math.atan(Math.sinh(Math.PI - (2 * Math.PI * y) / (GM_TILE * 2 ** z)));
const GM_SVGNS = "http://www.w3.org/2000/svg";

/* marker shapes, shared with the legend (shape + colour, never colour alone) */
function gmShape(cat, r = 7) {
  switch (cat) {
    case "project_limit": return `<circle r="${r + 3}" class="mk-body"/><circle r="${r - 2}" class="mk-core"/>`;
    case "bridge": return `<rect x="${-r}" y="${-r}" width="${2 * r}" height="${2 * r}" rx="2" class="mk-body"/>`;
    case "culvert": return `<rect x="${-r}" y="${-r}" width="${2 * r}" height="${2 * r}" rx="1.5" transform="rotate(45)" class="mk-body"/>`;
    case "survey": return `<circle r="${r}" class="mk-body"/>`;
    case "structure": return `<path d="M0 ${-r - 2} L${r + 1} ${r} L${-r - 1} ${r} Z" class="mk-body"/>`;
    case "chainage": return `<rect x="-2" y="${-r - 1}" width="4" height="${2 * r + 2}" rx="1" class="mk-body"/>`;
    default: return `<circle r="${r - 1}" class="mk-body hollow"/>`;
  }
}
const gmLegendIcon = (cat, extra = "") => `<svg class="lg-ic" viewBox="-12 -12 24 24" aria-hidden="true"><g class="mk ${cat} ${extra}">${gmShape(cat, 6)}${extra.includes("needs") ? `<circle r="10.5" class="mk-ring"/>` : ""}</g></svg>`;

class GisMap {
  constructor(el, opts) {
    this.el = el;
    this.opts = opts;                  // { base: {url, attribution, attribution_url, max_zoom}, onSelect, onTileFail }
    this.z = 10; this.cx = 0; this.cy = 0;
    this.minZ = 3; this.maxZ = (opts.base && opts.base.max_zoom) || 18;
    this.data = { points: [], lines: [], ref: null, show: {}, filter: null, selected: null };
    this.tiles = new Map(); this.tileOk = 0; this.tileErr = 0; this.failed = false;
    el.classList.add("gm");
    el.tabIndex = 0;
    el.setAttribute("role", "application");
    el.setAttribute("aria-roledescription", "map");
    el.innerHTML = `<div class="gm-tiles" aria-hidden="true"></div><svg class="gm-svg" xmlns="${GM_SVGNS}"></svg>
      <div class="gm-scale" aria-hidden="true"><span></span><i></i></div><div class="gm-north" aria-hidden="true">N<br>↑</div>
      <div class="gm-attr small"></div><div class="gm-msg small" role="status" hidden></div>`;
    this.tileBox = el.querySelector(".gm-tiles"); this.svg = el.querySelector(".gm-svg");
    this.setBase(opts.base);
    this._wire();
    this._ro = new ResizeObserver(() => this.render());
    this._ro.observe(el);
  }

  setBase(base) {
    this.base = base || null;
    this.gen = (this.gen || 0) + 1; this.recent = [];
    this.tileBox.innerHTML = ""; this.tiles.clear(); this.tileOk = 0; this.tileErr = 0; this.failed = false;
    this.el.classList.toggle("gm-notiles", !this.base);
    this.el.classList.toggle("gm-sat", !!(this.base && this.base.kind === "satellite"));
    const a = this.el.querySelector(".gm-attr");
    a.innerHTML = this.base ? (this.base.attribution_url ? `<a href="${esc(this.base.attribution_url)}" target="_blank" rel="noopener">${esc(this.base.attribution)}</a>` : esc(this.base.attribution)) : "No basemap";
    this.maxZ = (this.base && this.base.max_zoom) || 18;
    this.message(this.base ? "" : "Basemap switched off – locations are drawn on a plain grid.");
    this.render();
  }

  message(txt) { const m = this.el.querySelector(".gm-msg"); m.textContent = txt; m.hidden = !txt; }

  setData(d) { Object.assign(this.data, d); this.render(); }

  size() { return [this.el.clientWidth || 600, this.el.clientHeight || 420]; }

  fit(bbox, pad = 48) {
    if (!bbox) { this.z = 5; this.cx = gmLon2x(79, 5); this.cy = gmLat2y(22, 5); this.render(); return; }
    const [la0, lo0, la1, lo1] = bbox, [W, H] = this.size();
    let z = this.maxZ;
    for (; z > this.minZ; z--) {
      const w = gmLon2x(lo1, z) - gmLon2x(lo0, z), h = gmLat2y(la0, z) - gmLat2y(la1, z);
      if (w <= W - 2 * pad && h <= H - 2 * pad) break;
    }
    this.z = Math.min(z, 15);
    this.cx = (gmLon2x(lo0, this.z) + gmLon2x(lo1, this.z)) / 2; this.cy = (gmLat2y(la0, this.z) + gmLat2y(la1, this.z)) / 2;
    this.render();
  }

  centerOn(lat, lon, z) {
    if (z) this.z = Math.max(this.minZ, Math.min(this.maxZ, z));
    this.cx = gmLon2x(lon, this.z); this.cy = gmLat2y(lat, this.z); this.render();
  }

  zoomAt(nz, px, py) {
    nz = Math.max(this.minZ, Math.min(this.maxZ, nz));
    if (nz === this.z) return;
    const [W, H] = this.size();
    if (px == null) { px = W / 2; py = H / 2; }
    const wx = this.cx - W / 2 + px, wy = this.cy - H / 2 + py;
    const lon = gmX2lon(wx, this.z), lat = gmY2lat(wy, this.z);
    this.z = nz;
    this.cx = gmLon2x(lon, nz) - px + W / 2; this.cy = gmLat2y(lat, nz) - py + H / 2;
    this.render();
  }

  pan(dx, dy) { this.cx -= dx; this.cy -= dy; this.render(); }

  project(lat, lon) { const [W, H] = this.size(); return [gmLon2x(lon, this.z) - this.cx + W / 2, gmLat2y(lat, this.z) - this.cy + H / 2]; }

  render() {
    if (this._raf) return;
    this._raf = requestAnimationFrame(() => { this._raf = null; this._draw(); });
  }

  _draw() {
    const [W, H] = this.size();
    const n = 2 ** this.z, world = GM_TILE * n;
    this.cy = Math.max(0, Math.min(world, this.cy));
    /* basemap tiles */
    const want = new Set();
    if (this.base) {
      const x0 = Math.floor((this.cx - W / 2) / GM_TILE), x1 = Math.floor((this.cx + W / 2) / GM_TILE);
      const y0 = Math.max(0, Math.floor((this.cy - H / 2) / GM_TILE)), y1 = Math.min(n - 1, Math.floor((this.cy + H / 2) / GM_TILE));
      for (let tx = x0; tx <= x1; tx++) for (let ty = y0; ty <= y1; ty++) {
        const wx = ((tx % n) + n) % n, id = `${this.z}/${tx}/${ty}`;
        want.add(id);
        let img = this.tiles.get(id);
        if (!img) {
          img = new Image(GM_TILE, GM_TILE);
          img.alt = ""; img.decoding = "async"; img.draggable = false;
          img.referrerPolicy = "strict-origin-when-cross-origin";      // tile services require the referring origin
          const gen = this.gen;                                          // ignore tiles of a basemap no longer shown
          img.onload = () => { if (gen !== this.gen) return; this.tileOk++; this.recent.push(true); if (this.failed) { this.failed = false; this.el.classList.remove("gm-notiles"); this.message(""); } };
          img.onerror = () => { if (gen !== this.gen) return; this.tileErr++; this.recent.push(false); img.style.visibility = "hidden"; this._checkFail(); };
          img.src = this.base.url.replace("{z}", this.z).replace("{x}", wx).replace("{y}", ty).replace("{s}", "abc"[(wx + ty) % 3]);
          this.tileBox.appendChild(img); this.tiles.set(id, img);
        }
        img.style.transform = `translate(${Math.round(tx * GM_TILE - this.cx + W / 2)}px, ${Math.round(ty * GM_TILE - this.cy + H / 2)}px)`;
      }
    }
    for (const [id, img] of this.tiles) if (!want.has(id)) { img.remove(); this.tiles.delete(id); }
    this.el.style.setProperty("--gx", `${Math.round(-this.cx + W / 2)}px`); this.el.style.setProperty("--gy", `${Math.round(-this.cy + H / 2)}px`);
    this._overlay(W, H);
    this._scale(W);
  }

  _checkFail() {
    const last = this.recent.slice(-6);
    const down = (this.tileOk === 0 && this.tileErr >= 3) || (last.length === 6 && last.every((x) => !x));   // never loaded, or lost on the way
    if (this.failed || !down) return;
    this.failed = true;
    this.el.classList.add("gm-notiles");
    this.message("The basemap could not be loaded (no internet connection, or the tile service is unavailable). Locations are drawn on a plain grid; every record stays in the table below.");
    if (this.opts.onTileFail) this.opts.onTileFail();
  }

  _scale(W) {
    const [, H] = this.size();
    const lat = gmY2lat(this.cy, this.z);
    const mpp = (156543.03392 * Math.cos((lat * Math.PI) / 180)) / 2 ** this.z;      // metres per pixel
    const target = Math.min(120, W / 4) * mpp;
    const steps = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 200000, 500000];
    const m = steps.filter((s) => s <= target).pop() || steps[0];
    const s = this.el.querySelector(".gm-scale");
    s.querySelector("span").textContent = m >= 1000 ? `${m / 1000} km` : `${m} m`;
    s.querySelector("i").style.width = `${Math.round(m / mpp)}px`;
    void H;
  }

  _overlay(W, H) {
    const d = this.data, sh = d.show || {}, P = (lat, lon) => this.project(lat, lon);
    const parts = [];
    if (sh.alignment !== false) {
      for (const ln of d.lines || []) {
        for (const part of ln.parts) {
          const pts = part.map(([la, lo]) => P(la, lo).map((v) => v.toFixed(1)).join(",")).join(" ");
          parts.push(`<polyline points="${pts}" class="al-case"/><polyline points="${pts}" class="al-line ${ln.verified ? "verified" : "imported"}"><title>${esc(ln.title)}</title></polyline>`);
        }
      }
    }
    if (d.ref && sh.ref !== false) {
      const [a, b] = [P(d.ref[0].lat, d.ref[0].lon), P(d.ref[1].lat, d.ref[1].lon)];
      parts.push(`<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" class="gm-ref"/>`);
      const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
      parts.push(`<text x="${mx}" y="${my - 8}" class="gm-reflabel" text-anchor="middle">straight reference line – not the road alignment</text>`);
    }
    if (sh.markers !== false) {
      const sel = d.selected;
      const list = (d.points || []).filter((p) => !d.filter || d.filter.has(p.category));
      list.sort((a, b) => (a.key === sel) - (b.key === sel));             // selected marker on top
      for (const p of list) {
        const [x, y] = P(p.lat, p.lon);
        if (x < -40 || y < -40 || x > W + 40 || y > H + 40) continue;
        const cls = ["mk", p.category, p.needs_verification ? "needs" : "", p.coord_status === "Engineer-verified" ? "verified" : "",
          p.coord_status === "Rejected by engineer" ? "rejected" : "", p.key === sel ? "sel" : "", p.source === "imported" ? "imp" : ""].join(" ");
        const lab = sh.labels !== false && p.chainage != null ? `<text x="11" y="-9" class="mk-lab">${esc(kmFmt(p.chainage))}</text>` : "";
        const nm = sh.names && p.category !== "chainage" ? `<text x="11" y="${lab ? 6 : -2}" class="mk-name">${esc(p.short || p.name)}</text>` : "";
        parts.push(`<g class="${cls}" transform="translate(${x.toFixed(1)},${y.toFixed(1)})" data-key="${esc(p.key)}" tabindex="0" role="button"
          aria-label="${esc(p.aria || p.name)}" aria-pressed="${p.key === sel}"><circle r="15" class="mk-hit"/>${p.needs_verification ? `<circle r="12" class="mk-ring"/>` : ""}${gmShape(p.category)}
          ${p.category === "project_limit" ? `<text class="mk-se" text-anchor="middle" dy="3.5">${p.name === "Project end" ? "E" : "S"}</text>` : ""}${lab}${nm}<title>${esc(p.aria || p.name)}</title></g>`);
      }
    }
    this.svg.setAttribute("width", W); this.svg.setAttribute("height", H); this.svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    const focused = document.activeElement && document.activeElement.closest && document.activeElement.closest(".mk") && document.activeElement.dataset.key;
    this.svg.innerHTML = parts.join("");
    if (focused) { const g = this.svg.querySelector(`.mk[data-key="${CSS.escape(focused)}"]`); if (g) g.focus({ preventScroll: true }); }
  }

  _wire() {
    const el = this.el, ptrs = new Map();
    let drag = null, pinch = null, moved = false;
    el.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      ptrs.set(e.pointerId, [e.clientX, e.clientY]);
      el.setPointerCapture(e.pointerId);
      moved = false;
      if (ptrs.size === 2) { const [a, b] = [...ptrs.values()]; pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]) }; drag = null; }
      else drag = { x: e.clientX, y: e.clientY };
    });
    el.addEventListener("pointermove", (e) => {
      if (!ptrs.has(e.pointerId)) return;
      ptrs.set(e.pointerId, [e.clientX, e.clientY]);
      if (pinch && ptrs.size === 2) {
        const [a, b] = [...ptrs.values()], dd = Math.hypot(a[0] - b[0], a[1] - b[1]);
        const r = el.getBoundingClientRect();
        if (dd / pinch.d > 1.5 || dd / pinch.d < 0.67) {
          this.zoomAt(this.z + (dd > pinch.d ? 1 : -1), (a[0] + b[0]) / 2 - r.left, (a[1] + b[1]) / 2 - r.top);
          pinch.d = dd;
        }
        moved = true;
      } else if (drag) {
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
        if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
        if (moved) { this.pan(dx, dy); drag = { x: e.clientX, y: e.clientY }; el.classList.add("gm-drag"); }
      }
    });
    const up = (e) => {
      ptrs.delete(e.pointerId);
      if (ptrs.size < 2) pinch = null;
      el.classList.remove("gm-drag");
      if (!moved && drag && e.type === "pointerup") {
        const g = document.elementFromPoint(e.clientX, e.clientY);
        const mk = g && g.closest && g.closest(".mk");
        if (mk && this.opts.onSelect) this.opts.onSelect(mk.dataset.key);
      }
      drag = null;
    };
    el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
    el.addEventListener("wheel", (e) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      if (this._wheelT && Date.now() - this._wheelT < 180) return;   // one zoom step per wheel gesture tick
      this._wheelT = Date.now();
      this.zoomAt(this.z + (e.deltaY < 0 ? 1 : -1), e.clientX - r.left, e.clientY - r.top);
    }, { passive: false });
    el.addEventListener("dblclick", (e) => { const r = el.getBoundingClientRect(); this.zoomAt(this.z + 1, e.clientX - r.left, e.clientY - r.top); });
    el.addEventListener("keydown", (e) => {
      const mk = e.target.closest && e.target.closest(".mk");
      if (mk && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); this.opts.onSelect && this.opts.onSelect(mk.dataset.key); return; }
      const k = { ArrowLeft: [80, 0], ArrowRight: [-80, 0], ArrowUp: [0, 80], ArrowDown: [0, -80] }[e.key];
      if (k && e.target === el) { e.preventDefault(); this.pan(k[0], k[1]); }
      else if ((e.key === "+" || e.key === "=") && !e.ctrlKey) { e.preventDefault(); this.zoomAt(this.z + 1); }
      else if (e.key === "-" && !e.ctrlKey) { e.preventDefault(); this.zoomAt(this.z - 1); }
    });
  }

  destroy() { this._ro.disconnect(); }
}
