/* Gunung Nyiut zoning explorer: static client for precomputed zoning scenarios. */

const DATA = "data/";
const SVGNS = "http://www.w3.org/2000/svg";
const $ = (id) => document.getElementById(id);
const pct = (v, d = 0) => `${(v * 100).toFixed(d)}%`;
const fmtHa = (ha) => (ha >= 1e4 ? `${(ha / 1e3).toFixed(0)} kha` : `${Math.round(ha).toLocaleString()} ha`);
const pad2 = (n) => String(n).padStart(2, "0");

const state = { bio: 2, carbon: 2, compat: "central", conn: 1, view: "zoning", layer: "none", group: "main", base: "satellite", opacity: 0.85 };
let D; // loaded data
let map;

async function fetchJSON(name) {
  const r = await fetch(DATA + name);
  if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
  return r.json();
}
async function fetchBin(name) {
  const r = await fetch(DATA + name);
  if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
  return new Uint8Array(await r.arrayBuffer());
}

// remembered between visits; if storage is blocked, choices last for this visit only
const store = {
  get: (k) => { try { return localStorage.getItem(`zoning-explorer-${k}`); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(`zoning-explorer-${k}`, v); } catch { /* blocked */ } },
};

/* ------------------------------------------------------------------ theme */
// index.html sets the initial theme; a click saves a choice, until then the system setting applies
function initTheme() {
  const root = document.documentElement, btn = $("theme-btn");
  const apply = (t) => {
    root.dataset.theme = t;
    btn.title = t === "dark" ? "Switch to light mode" : "Switch to dark mode";
    btn.setAttribute("aria-label", btn.title);
  };
  apply(root.dataset.theme);
  btn.addEventListener("click", () => {
    const t = root.dataset.theme === "dark" ? "light" : "dark";
    store.set("theme", t);
    apply(t);
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => { if (!store.get("theme")) apply(e.matches ? "dark" : "light"); });
}

/* ------------------------------------------------------------------ data */
async function load() {
  const [meta, scen, zones, idxBytes, attrs, aoi, core, roads, places] = await Promise.all([
    fetchJSON("meta.json"), fetchJSON("scenarios.json"), fetchBin("zones.bin"), fetchBin("pu_index.bin"),
    fetchJSON("pu_attrs.json"), fetchJSON("aoi.geojson"), fetchJSON("core.geojson"),
    fetchJSON("roads.geojson"), fetchJSON("places.geojson"),
  ]);
  const n = meta.pu.n;
  const cellOf = new Uint32Array(idxBytes.buffer, idxBytes.byteOffset, n);
  const puOfCell = new Int32Array(meta.pu.width * meta.pu.height).fill(-1);
  cellOf.forEach((c, i) => { puOfCell[c] = i; });
  const byId = new Map(scen.map((s, k) => [s.id, k]));
  const bps = Math.ceil(n / 4);
  // share of all plans that put each PU in protection
  const freq = new Float32Array(n);
  for (let k = 0; k < scen.length; k++) {
    const off = k * bps;
    for (let i = 0; i < n; i++) if (((zones[off + (i >> 2)] >> ((i & 3) * 2)) & 3) === 2) freq[i] += 1;
  }
  for (let i = 0; i < n; i++) freq[i] /= scen.length;
  return { meta, scen, zones, cellOf, puOfCell, byId, bps, freq, attrs, aoi, core, roads, places, n };
}

function zoneOf(k, i) {
  return (D.zones[k * D.bps + (i >> 2)] >> ((i & 3) * 2)) & 3;
}

function scenarioId(carbon = state.carbon) {
  const a = D.meta.axes;
  const b = Math.round(a.biodiversity_target[state.bio] * 100);
  const c = Math.round(a.carbon_target[carbon] * 100);
  return `b${pad2(b)}_c${pad2(c)}_${state.compat}_k${pad2(Math.round(state.conn * 10))}`;
}
const currentIndex = () => D.byId.get(scenarioId());

/* ------------------------------------------------------------------ url hash */
function readHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  const a = D.meta.axes;
  const pick = (arr, v) => { const i = arr.findIndex((x) => Math.round(x * 100) === Number(v)); return i >= 0 ? i : null; };
  if (p.has("b")) state.bio = pick(a.biodiversity_target, p.get("b")) ?? state.bio;
  if (p.has("c")) state.carbon = pick(a.carbon_target, p.get("c")) ?? state.carbon;
  if (a.compat.includes(p.get("k"))) state.compat = p.get("k");
  if (p.has("n")) state.conn = p.get("n") === "off" ? 0 : 1;
  state.layer = D.meta.layers.some((l) => l.id === p.get("layer")) ? p.get("layer") : "none";
  if (state.layer !== "none") state.group = groupOf(state.layer);
  if (["zoning", "frequency", "none"].includes(p.get("view"))) state.view = p.get("view");
  else if (p.has("b")) state.view = "zoning";
}
function writeHash() {
  const a = D.meta.axes;
  const p = new URLSearchParams({
    b: Math.round(a.biodiversity_target[state.bio] * 100), c: Math.round(a.carbon_target[state.carbon] * 100),
    k: state.compat, n: state.conn ? "on" : "off",
  });
  if (state.layer !== "none") p.set("layer", state.layer);
  if (state.view !== "zoning") p.set("view", state.view);
  history.replaceState(null, "", `#${p}`);
}

/* ------------------------------------------------------------------ controls */
function segmented(el, options, get, set) {
  el.innerHTML = "";
  for (const o of options) {
    const b = document.createElement("button");
    b.type = "button";
    b.setAttribute("role", "radio");
    b.textContent = o.label;
    b.addEventListener("click", () => { set(o.value); render(); });
    b.addEventListener("keydown", (e) => {
      if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
      const i = options.findIndex((x) => x.value === get());
      const j = (i + (e.key === "ArrowRight" ? 1 : -1) + options.length) % options.length;
      set(options[j].value); render(); el.children[j].focus();
    });
    el.appendChild(b);
  }
  el._sync = () => [...el.children].forEach((b, i) => {
    const on = options[i].value === get();
    b.setAttribute("aria-checked", on); b.tabIndex = on ? 0 : -1;
  });
}

const shortTitle = (s) => s.replace(/ \(.*\)/, "");
const layerOf = (f) => (f.id === "carbon" ? "carbon" : `feat_${f.id}`); // each secured feature has a map

// the map cards come in three groups, and the zoning plan is the first card in each
const groupOf = (id) => {
  const f = D.meta.features.find((x) => layerOf(x) === id);
  return { species: "species", ecosystem: "forest" }[f?.group] ?? "main";
};

// one map at a time: "zoning", "frequency" or a data layer (view "zoning" + a layer = zones on top)
const currentMap = () => (state.layer === "none" ? state.view : state.layer);
function selectMap(id) {
  const next = id === currentMap() ? "zoning" : id; // selecting the same map again returns to the plan
  const isResult = next === "zoning" || next === "frequency";
  state.layer = isResult ? "none" : next;
  state.view = isResult ? next : "none";
  if (next !== "zoning") state.group = groupOf(next);
  render();
  if (matchMedia("(max-width: 860px)").matches) $("map").scrollIntoView({ block: "start" });
}

// shown in the legend: what each input map does in the calculation
const MAP_USE = {
  terrain: "Sets the elevation limits of species and where land is flat and low enough to farm.",
  forest_change: "Forest still standing in 2024 counts as habitat. Past loss is shown for context.",
  carbon: "Counts towards the carbon target. Denser forest also scores higher as habitat.",
  condition: "Intact forest counts more towards the four forest-type targets.",
  connectivity: "The share of forest within 2 km. Connected forest scores higher as habitat.",
  travel_time: "Close to villages, livelihood opportunity is higher and habitat scores are lower because of hunting.",
  livelihood: "The plans lose as little of this as possible.",
};
const mapUse = (id) => {
  const f = D.meta.features.find((x) => layerOf(x) === id && x.group !== "carbon");
  if (!f) return MAP_USE[id];
  return f.group === "species" ? "Estimated habitat value. Each plan secures at least the target share of it." : "Intact area of this forest type. Each plan secures at least the target share of it.";
};

function initControls() {
  const a = D.meta.axes;
  for (const [key, arr] of [["bio", a.biodiversity_target], ["carbon", a.carbon_target]]) {
    const s = $(`s-${key}`);
    s.max = arr.length - 1;
    s.value = state[key];
    $(`t-${key}`).innerHTML = arr.map((v) => `<span>${Math.round(v * 100)}</span>`).join("");
    s.addEventListener("input", () => { state[key] = Number(s.value); render(); });
  }
  const cap = (s) => s[0].toUpperCase() + s.slice(1);
  segmented($("g-compat"), a.compat.map((v) => ({ label: cap(v), value: v })), () => state.compat, (v) => { state.compat = v; });
  segmented($("g-conn"), [{ label: "Off", value: 0 }, { label: "On", value: 1 }], () => state.conn, (v) => { state.conn = v; });
  segmented($("g-base"), [{ label: "Satellite", value: "satellite" }, { label: "Map", value: "osm" }], () => state.base, (v) => { state.base = v; });

  const short = { carbon: "Carbon", connectivity: "Connected forest", travel_time: "Travel time", livelihood: "Livelihood" };
  const cards = [["zoning", "Zoning plan", ""], ["frequency", "How often protected", zoningImage(0, "frequency")],
    ...D.meta.layers.map((l) => [l.id, short[l.id] ?? shortTitle(l.title), `${DATA}layer_${l.id}.png`, l.title])];
  $("layers").innerHTML = cards.map(([id, label, src, title = label]) =>
    `<button type="button" data-layer="${id}" data-group="${id === "zoning" ? "all" : groupOf(id)}" title="${title}"><img ${src && `src="${src}"`} alt="" loading="lazy"><span>${label}</span></button>`).join("");
  segmented($("g-group"), [{ label: "Plan and inputs", value: "main" }, { label: "Species", value: "species" }, { label: "Forest types", value: "forest" }],
    () => state.group, (v) => { state.group = v; });
  $("overlay").addEventListener("change", (e) => { state.view = e.target.checked ? "zoning" : "none"; render(); });
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-layer]");
    if (!b) return;
    const host = b.closest("#features, #layers");
    selectMap(b.dataset.layer);
    host?.querySelector(`[data-layer="${b.dataset.layer}"]`).focus({ preventScroll: true }); // rows are redrawn
  });

  $("opacity").value = state.opacity;
  $("opacity").addEventListener("input", (e) => { state.opacity = Number(e.target.value); renderMap(); });

  $("n-scen").textContent = D.scen.length;
  const dlg = $("about");
  const open = (e) => {
    dlg.showModal();
    const part = e.currentTarget.dataset.openAbout;
    if (part) $(part).scrollIntoView({ block: "start" }); else dlg.scrollTop = 0;
  };
  $("a-npu").textContent = D.n.toLocaleString("en-GB");
  $("about-btn").addEventListener("click", open);
  document.querySelectorAll("[data-open-about]").forEach((b) => b.addEventListener("click", open));
  const sa = D.meta.study_area;
  $("a-area").textContent = `${(sa.region_area_ha / 1000).toFixed(0)} kha, of which the reserve is ${(sa.core_area_ha / 1000).toFixed(0)} kha`;

  const tip = $("tooltip");
  document.querySelectorAll("[data-tip]").forEach((el) => {
    const show = () => { tip.textContent = el.dataset.tip; tip.hidden = false; const r = el.getBoundingClientRect(); placeTip(r.right + 8, r.top); };
    el.addEventListener("mouseenter", show); el.addEventListener("focus", show);
    el.addEventListener("mouseleave", () => { tip.hidden = true; }); el.addEventListener("blur", () => { tip.hidden = true; });
  });
}

function placeTip(x, y, tip = $("tooltip")) {
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = `${Math.max(8, Math.min(x, innerWidth - w - 8))}px`;
  tip.style.top = `${Math.max(8, Math.min(y, innerHeight - h - 8))}px`;
}

/* ------------------------------------------------------------------ tour */
const TOUR = [
  { target: () => $("maplegend"), under: () => $("map"), title: "The map shows one zoning plan",
    text: () => "Each 25 ha square is assigned to protection, agroforestry or community use. The dashed line is the existing nature reserve." },
  { target: () => $("chart").closest("section"), block: "end", title: "How it compares with the others",
    text: () => `Each dot is one of the ${D.scen.length} plans the model calculated. Further right secures more biodiversity. Higher up keeps more livelihood opportunity. Select a dot to load its plan.` },
  { target: () => $("s-carbon").closest(".control"), title: "Try the carbon target", text: carbonStep },
  { target: () => $("strip"), above: true, title: "See the maps behind it",
    text: () => "Switch between the plan and its inputs, the seven species and the four forest types. The species maps are simple estimates that camera-trap and acoustic data would replace." },
  { target: () => $("about-btn"), below: true, title: "What it can't tell you",
    text: () => "This is a demonstrator built on open data. Species habitat and livelihood opportunity are simple proxies, and deforestation threat is not included. The details are here." },
];

// worked example from the plan on screen, so the numbers always match what the slider will show
function carbonStep() {
  const c = D.meta.axes.carbon_target, top = c.length - 1;
  const from = state.carbon, to = from === top ? 2 : top;
  const kept = (i) => pct(D.scen[D.byId.get(scenarioId(i))].livelihood_retained_share);
  return `Move it from ${pct(c[from])} to ${pct(c[to])}. ${to > from ? "More" : "Less"} land is restricted and the livelihood opportunity kept goes from ${kept(from)} to ${kept(to)}.`;
}

const tour = { step: -1, target: null };

function placeTour() {
  if (!tour.target) return;
  const card = $("tour"), gap = 14, r = tour.target.getBoundingClientRect();
  const box = (tour.target.closest(".panel") ?? tour.target).getBoundingClientRect();
  const right = box.right + gap, left = box.left - gap - card.offsetWidth, mid = r.top + (r.height - card.offsetHeight) / 2;
  const beside = !TOUR[tour.step].below && !TOUR[tour.step].above;
  if (beside && right + card.offsetWidth <= innerWidth - 8) placeTip(right, mid, card);
  else if (beside && left >= 8) placeTip(left, mid, card);
  else { // narrow screens: above the target if it fits, so the results below it stay visible
    const above = r.top - gap - card.offsetHeight, s = TOUR[tour.step];
    const bottom = s.under ? s.under().getBoundingClientRect().bottom : r.bottom;
    placeTip(r.left, above >= 8 && !s.below ? above : bottom + gap, card);
  }
}

function showTour(i) {
  const s = TOUR[i], last = i === TOUR.length - 1;
  tour.target?.classList.remove("tour-target");
  tour.step = i;
  tour.target = s.target();
  tour.target.classList.add("tour-target");
  $("tour-title").textContent = s.title;
  $("tour-text").textContent = s.text();
  $("tour-count").textContent = `${i + 1} of ${TOUR.length}`;
  $("tour-skip").hidden = last;
  $("tour-back").hidden = i === 0;
  $("tour-next").textContent = last ? "Done" : "Next";
  $("tour").hidden = false;
  if (last) document.querySelectorAll(".side, .panel").forEach((p) => { p.scrollTop = 0; });
  tour.target.scrollIntoView({ block: s.block ?? "center" });
  placeTour();
  $("tour").focus({ preventScroll: true });
}

function endTour() {
  if (!tour.target) return;
  tour.target.classList.remove("tour-target");
  tour.target = null;
  $("tour").hidden = true;
  $("tour-btn").focus({ preventScroll: true });
}

// runs once the map is ready; links to a specific plan (with a #hash) open without the tour
function initTour(autoStart) {
  const start = () => { store.set("tour", "seen"); showTour(0); };
  $("tour-btn").disabled = false;
  $("tour-btn").addEventListener("click", start);
  $("tour-skip").addEventListener("click", endTour);
  $("tour-back").addEventListener("click", () => showTour(tour.step - 1));
  $("tour-next").addEventListener("click", () => (tour.step < TOUR.length - 1 ? showTour(tour.step + 1) : endTour()));
  addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("about").open) endTour(); });
  addEventListener("resize", placeTour);
  addEventListener("scroll", placeTour, true);
  if (autoStart && !store.get("tour") && !$("about").open) start();
}

/* ------------------------------------------------------------------ panel */
function renderPanel(s) {
  const a = D.meta.axes;
  $("o-bio").textContent = pct(a.biodiversity_target[state.bio]);
  $("o-carbon").textContent = pct(a.carbon_target[state.carbon]);
  $("s-bio").value = state.bio;
  $("s-carbon").value = state.carbon;
  ["g-compat", "g-conn", "g-base", "g-group"].forEach((id) => $(id)._sync());

  const base = D.meta.baseline;
  $("m-liv").textContent = pct(s.livelihood_retained_share);
  $("m-liv-sub").textContent = `reserve alone: ${pct(base.livelihood_retained_share)}`;
  $("m-carbon").textContent = `${(s.carbon_secured_tC / 1e6).toFixed(1)} Mt C`;
  $("m-carbon-sub").textContent = `${pct(s.carbon_secured_share)} of ${(D.meta.features.at(-1).total / 1e6).toFixed(1)} Mt above-ground`;
  $("m-bio").textContent = pct(s.biodiversity_secured_mean);
  const bioFeats = D.meta.features.filter((f) => f.group !== "carbon");
  const low = bioFeats.reduce((m, f) => (s[`secured_${f.id}`] < s[`secured_${m.id}`] ? f : m), bioFeats[0]);
  $("m-bio-sub").textContent = `mean of 11 features · lowest ${pct(s[`secured_${low.id}`])} (${low.name.split(" (")[0].toLowerCase()})`;
  $("m-conn").textContent = pct(s.secured_largest_patch_share);
  $("m-conn-sub").textContent = `of P+A in one block · ${s.secured_patches} blocks · ${Math.round(s.secured_edge_km)} km edge`;

  renderFeatures(s);
  for (const b of $("layers").children) {
    b.setAttribute("aria-pressed", b.dataset.layer === currentMap());
    b.hidden = !["all", state.group].includes(b.dataset.group);
  }
  document.querySelectorAll("#strip [data-for]").forEach((p) => { p.hidden = p.dataset.for !== state.group; });
  $("overlay-row").hidden = state.layer === "none";
  $("overlay").checked = state.view === "zoning";
  renderChart(s);
}

function renderFeatures(s) {
  const groups = [["ecosystem", "Forest types"], ["species", "Indicator species"], ["carbon", "Carbon"]];
  let html = "";
  for (const [g, title] of groups) {
    html += `<div class="fgroup">${title}</div>`;
    if (g === "species") html += `<p class="hint">Simple habitat estimates for now. Camera-trap and acoustic data would replace them.</p>`;
    for (const f of D.meta.features.filter((x) => x.group === g)) {
      const v = s[`secured_${f.id}`], t = s[`target_${f.id}`], b = D.meta.baseline.features[f.id];
      const label = f.scientific ? `${f.name} <small>${f.iucn}</small>` : shortTitle(f.name);
      html += `<button type="button" class="frow" data-layer="${layerOf(f)}" aria-pressed="${state.layer === layerOf(f)}" title="${f.name}: ${pct(v, 1)} secured (target ${pct(t)}, reserve alone ${pct(b)})">
        <span class="name">${label}</span>
        <span class="track"><span class="fill" style="width:${Math.min(v, 1) * 100}%"></span>
          <span class="tick base" style="left:calc(${b * 100}% - 1px)"></span>
          <span class="tick" style="left:calc(${t * 100}% - 1px)"></span></span>
        <span class="v">${pct(v)}</span></button>`;
    }
  }
  $("features").innerHTML = html;
}

/* ------------------------------------------------------------------ chart */
function el(tag, attrs = {}, parent) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}

function renderChart(s) {
  const W = 360, H = 208, m = { l: 40, r: 12, t: 18, b: 34 };
  const xs = D.scen.map((d) => d.biodiversity_secured_mean), ys = D.scen.map((d) => d.livelihood_retained_share);
  const bx = Object.values(D.meta.baseline.features).slice(0, -1);
  const baseX = bx.reduce((a, b) => a + b, 0) / bx.length, baseY = D.meta.baseline.livelihood_retained_share;
  const x0 = Math.floor(Math.min(...xs, baseX) * 20) / 20, x1 = Math.ceil(Math.max(...xs) * 20) / 20;
  const y0 = Math.floor(Math.min(...ys) * 20) / 20, y1 = Math.ceil(Math.max(...ys, baseY) * 20) / 20;
  const X = (v) => m.l + ((v - x0) / (x1 - x0)) * (W - m.l - m.r);
  const Y = (v) => H - m.b - ((v - y0) / (y1 - y0)) * (H - m.t - m.b);

  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Trade-off between biodiversity secured and livelihood opportunity kept for all plans" });
  const grid = el("g", { class: "grid" }, svg), axis = el("g", { class: "axis" }, svg);
  for (let v = x0; v <= x1 + 1e-9; v += 0.1) {
    el("line", { x1: X(v), x2: X(v), y1: m.t, y2: H - m.b }, grid);
    el("text", { x: X(v), y: H - m.b + 14, "text-anchor": "middle" }, axis).textContent = pct(v);
  }
  for (let v = y0; v <= y1 + 1e-9; v += 0.1) {
    el("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }, grid);
    el("text", { x: m.l - 6, y: Y(v) + 3.5, "text-anchor": "end" }, axis).textContent = pct(v);
  }
  el("text", { class: "axlabel", x: (m.l + W - m.r) / 2, y: H - 4, "text-anchor": "middle" }, svg).textContent = "Biodiversity secured (mean of features) →";
  el("text", { class: "axlabel", x: 10, y: (m.t + H - m.b) / 2, transform: `rotate(-90 10 ${(m.t + H - m.b) / 2})`, "text-anchor": "middle" }, svg).textContent = "Livelihood kept →";

  // reserve-only reference
  el("path", { d: `M${X(baseX)},${Y(baseY) - 6}l6,6l-6,6l-6,-6z`, fill: "none", stroke: "var(--baseline)", "stroke-width": 2 }, svg);
  el("text", { x: X(baseX) + 8, y: Y(baseY) - 6, class: "axlabel" }, svg).textContent = "reserve only";

  const a = D.meta.axes;
  const ci = (d) => a.carbon_target.findIndex((c) => Math.abs(c - d.carbon_target) < 1e-6);
  const same = (d) => d.compat === state.compat && Math.abs(d.connectivity - state.conn) < 1e-6;
  // curve: current carbon target, along the biodiversity axis
  const curve = D.scen.filter((d) => same(d) && ci(d) === state.carbon).sort((p, q) => p.biodiversity_target - q.biodiversity_target);
  el("path", { class: "curve", d: curve.map((d, i) => `${i ? "L" : "M"}${X(d.biodiversity_secured_mean)},${Y(d.livelihood_retained_share)}`).join("") }, svg);

  const dots = el("g", {}, svg);
  const order = D.scen.map((d, k) => k).sort((p, q) => same(D.scen[p]) - same(D.scen[q]));
  for (const k of order) {
    const d = D.scen[k];
    const c = el("circle", {
      cx: X(d.biodiversity_secured_mean), cy: Y(d.livelihood_retained_share), r: same(d) ? 5 : 3.5,
      fill: `var(--seq-${ci(d) + 1})`, stroke: "var(--surface)", "stroke-width": 1.5,
      class: `dot${same(d) ? "" : " dim"}`, tabindex: same(d) ? 0 : -1,
    }, dots);
    const show = (ev) => {
      const tip = $("tooltip");
      tip.innerHTML = `<b>Biodiversity ${pct(d.biodiversity_target)} · carbon ${pct(d.carbon_target)}</b><br>
        <span class="k">compatibility</span> ${d.compat} · <span class="k">connectivity</span> ${d.connectivity ? "on" : "off"}<br>
        <span class="k">livelihood kept</span> ${pct(d.livelihood_retained_share, 1)}<br>
        <span class="k">biodiversity secured</span> ${pct(d.biodiversity_secured_mean, 1)}<br>
        <span class="k">carbon secured</span> ${pct(d.carbon_secured_share, 1)}`;
      tip.hidden = false;
      const r = ev.target.getBoundingClientRect();
      placeTip(r.right + 10, r.top - 10);
    };
    c.addEventListener("mouseenter", show);
    c.addEventListener("focus", show);
    c.addEventListener("mouseleave", () => { $("tooltip").hidden = true; });
    c.addEventListener("blur", () => { $("tooltip").hidden = true; });
    const pick = () => {
      state.bio = a.biodiversity_target.findIndex((v) => Math.abs(v - d.biodiversity_target) < 1e-6);
      state.carbon = ci(d); state.compat = d.compat; state.conn = d.connectivity;
      $("tooltip").hidden = true; render();
    };
    c.addEventListener("click", pick);
    c.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
  }
  el("circle", { class: "current", cx: X(s.biodiversity_secured_mean), cy: Y(s.livelihood_retained_share), r: 9 }, svg);
  $("chart").replaceChildren(svg);

  $("chart-legend").innerHTML = `<span>Carbon target:</span>` + a.carbon_target.map((c, i) => `<span><i style="background:var(--seq-${i + 1})"></i>${pct(c)}</span>`).join("") +
    `<span class="k">· faded: other compatibility/connectivity</span>`;
}

/* ------------------------------------------------------------------ map */
const canvas = document.createElement("canvas");

function hexToRgb(h) { const n = parseInt(h.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
const FREQ_RAMP = ["#f7fcf5", "#c7e9c0", "#74c476", "#31a354", "#006d2c", "#00441b"];

function zoningImage(k, view = state.view) {
  const { width: W, height: H } = D.meta.pu;
  canvas.width = W; canvas.height = H;
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(W, H);
  const zc = D.meta.zones.map((z) => hexToRgb(z.color));
  const alpha = [120, 235, 235];
  const ramp = FREQ_RAMP.map(hexToRgb);
  for (let i = 0; i < D.n; i++) {
    const o = D.cellOf[i] * 4;
    let rgb, al;
    if (view === "frequency") {
      const f = D.freq[i];
      const t = f * (ramp.length - 1), j = Math.min(Math.floor(t), ramp.length - 2), u = t - j;
      rgb = ramp[j].map((c, q) => c + (ramp[j + 1][q] - c) * u);
      al = f > 0 ? 235 : 90;
    } else {
      const z = zoneOf(k, i);
      rgb = zc[z]; al = alpha[z];
    }
    img.data[o] = rgb[0]; img.data[o + 1] = rgb[1]; img.data[o + 2] = rgb[2]; img.data[o + 3] = al;
  }
  ctx.putImageData(img, 0, 0);
  return canvas.toDataURL("image/png");
}

function initMap(onReady) {
  const b = D.meta.study_area.bounds_ll;
  map = new maplibregl.Map({
    container: "map",
    bounds: [[b[0], b[1]], [b[2], b[3]]],
    fitBoundsOptions: { padding: 30 },
    attributionControl: { compact: true },
    style: {
      version: 8,
      glyphs: "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf",
      sources: {
        satellite: {
          type: "raster", tileSize: 256, maxzoom: 15,
          tiles: ["https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2023_3857/default/g/{z}/{y}/{x}.jpg"],
          attribution: '<a href="https://s2maps.eu" target="_blank">Sentinel-2 cloudless 2023</a> by EOX (Copernicus Sentinel data 2023)',
        },
        osm: {
          type: "raster", tileSize: 256, maxzoom: 19,
          tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
          attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a> contributors',
        },
      },
      layers: [
        { id: "bg", type: "background", paint: { "background-color": "#20251f" } },
        { id: "satellite", type: "raster", source: "satellite" },
        { id: "osm", type: "raster", source: "osm", layout: { visibility: "none" } },
      ],
    },
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
  map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-right");

  map.on("load", () => {
    const rc = D.meta.raster_corners;
    shown.layer = state.layer !== "none" ? state.layer : D.meta.layers[0].id;
    map.addSource("datalayer", { type: "image", url: `${DATA}layer_${shown.layer}.png`, coordinates: rc });
    map.addLayer({ id: "datalayer", type: "raster", source: "datalayer", layout: { visibility: "none" }, paint: { "raster-opacity": 0.9, "raster-resampling": "nearest", "raster-fade-duration": 0 } });
    map.addSource("zoning", { type: "image", url: zoningImage(currentIndex()), coordinates: D.meta.pu.corners });
    map.addLayer({ id: "zoning", type: "raster", source: "zoning", paint: { "raster-opacity": state.opacity, "raster-resampling": "nearest", "raster-fade-duration": 0 } });
    map.addSource("roads", { type: "geojson", data: D.roads });
    map.addLayer({ id: "roads", type: "line", source: "roads", minzoom: 9, paint: { "line-color": "#fff7e0", "line-opacity": 0.55, "line-width": ["interpolate", ["linear"], ["zoom"], 9, 0.4, 13, 1.6] } });
    map.addSource("core", { type: "geojson", data: D.core });
    map.addLayer({ id: "core", type: "line", source: "core", paint: { "line-color": "#ffffff", "line-width": 1.6, "line-dasharray": [3, 2] } });
    map.addSource("aoi", { type: "geojson", data: D.aoi });
    map.addLayer({ id: "aoi", type: "line", source: "aoi", paint: { "line-color": "#ffffff", "line-width": 2.2 } });
    map.addSource("places", { type: "geojson", data: D.places });
    map.addLayer({ id: "places", type: "circle", source: "places", minzoom: 9, paint: { "circle-radius": 3, "circle-color": "#ffffff", "circle-stroke-color": "#222", "circle-stroke-width": 1 } });
    map.addLayer({ id: "place-labels", type: "symbol", source: "places", minzoom: 10.5,
      layout: { "text-field": ["get", "name"], "text-font": ["Open Sans Semibold"], "text-size": 11, "text-offset": [0, 0.9], "text-anchor": "top" },
      paint: { "text-color": "#ffffff", "text-halo-color": "#1b1b19", "text-halo-width": 1.2 } });
    map.on("click", onMapClick);
    shown.zoning = zoningKey();
    $("loading").hidden = true;
    map.resize();
    map.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: 30, duration: 0 });
    renderMap();
    onReady();
  });
}

function puAt(lngLat) {
  const [tl, tr, , bl] = D.meta.pu.corners;
  const u = (lngLat.lng - tl[0]) / (tr[0] - tl[0]);
  const v = (tl[1] - lngLat.lat) / (tl[1] - bl[1]);
  const { width: W, height: H } = D.meta.pu;
  const c = Math.floor(u * W), r = Math.floor(v * H);
  if (c < 0 || r < 0 || c >= W || r >= H) return -1;
  return D.puOfCell[r * W + c];
}

function onMapClick(e) {
  const i = puAt(e.lngLat);
  if (i < 0) return;
  const k = currentIndex();
  const z = D.meta.zones[zoneOf(k, i)];
  const A = D.attrs;
  const lock = A.lock[i] === "P" ? "locked: nature reserve" : A.lock[i] === "C" ? "locked: built-up" : "";
  new maplibregl.Popup({ maxWidth: "260px" }).setLngLat(e.lngLat).setHTML(`<div class="popup">
    <i class="swatch" style="background:${z.color}"></i><b>${z.name}</b>${lock ? ` <small>(${lock})</small>` : ""}
    <table>
      <tr><td>protected in</td><td>${pct(D.freq[i])} of plans</td></tr>
      <tr><td>forest 2024</td><td>${pct(A.forest2024[i])}</td></tr>
      <tr><td>carbon</td><td>${Math.round(A.carbon_tC_ha[i])} tC/ha</td></tr>
      <tr><td>livelihood index</td><td>${A.livelihood[i].toFixed(2)} /ha</td></tr>
      <tr><td>travel time</td><td>${A.travel_time_h[i].toFixed(1)} h</td></tr>
      <tr><td>elevation</td><td>${Math.round(A.elev[i])} m</td></tr>
    </table></div>`).addTo(map);
}

function legendHTML() {
  let h = "";
  const l = D.meta.layers.find((x) => x.id === state.layer);
  if (l) {
    h += `<h3>${l.title}</h3>`;
    if (l.note === "categorical") h += l.legend.map(([n, c]) => `<div class="row"><i style="background:${c}"></i>${n}</div>`).join("");
    else {
      const st = l.legend, lo = l.unit ? "" : " low", hi = l.unit ? ` ${l.unit}` : " high";
      h += `<div class="ramp" style="background:linear-gradient(90deg,${st.map((s) => s[1]).join(",")})"></div><div class="rampl"><span>${st[0][0]}${lo}</span><span>${st.at(-1)[0]}${hi}</span></div>`;
    }
    h += `<p class="use">${mapUse(l.id)}</p>`;
  }
  if (state.view === "zoning") {
    const s = D.scen[currentIndex()], ha = (z) => s[`area_${z.id}_ha`];
    const zones = D.meta.zones.slice().reverse(), tot = zones.reduce((a, z) => a + ha(z), 0); // P, A, C
    h += `<h3>Zoning plan</h3><div class="zonebar">${zones.map((z) => `<span style="width:${(ha(z) / tot) * 100}%;background:${z.color}"></span>`).join("")}</div>` +
      zones.map((z) => `<div class="row"><i style="background:${z.color}"></i>${z.name}<span class="v"><span class="ha">${fmtHa(ha(z))} · </span>${pct(ha(z) / tot)}</span></div>`).join("");
  } else if (state.view === "frequency") {
    h += `<h3>How often each square is protected</h3><div class="ramp" style="background:linear-gradient(90deg,${FREQ_RAMP.join(",")})"></div><div class="rampl"><span>0%</span><span>50%</span><span>100% of plans</span></div>
      <p class="use">Dark squares are protected in almost every plan. In between is where choices matter.</p>`;
  }
  h += `<div class="row region"><span><i class="line"></i>Planning region</span><span><i class="line dashed"></i>Nature reserve</span>
    <span><i class="dot"></i>Village or hamlet</span><span><i class="line road"></i>Road or track</span></div>`;
  if (currentMap() !== "zoning") h += `<button type="button" class="back" data-layer="zoning">← Back to the zoning plan</button>`;
  return h;
}

const shown = { zoning: null, layer: null, thumb: null }; // what the image sources currently hold
const zoningKey = () => (state.view === "frequency" ? "frequency" : scenarioId());

function renderMap() {
  if (!map || !map.getSource("zoning")) return;
  map.setLayoutProperty("satellite", "visibility", state.base === "satellite" ? "visible" : "none");
  map.setLayoutProperty("osm", "visibility", state.base === "osm" ? "visible" : "none");
  map.setLayoutProperty("zoning", "visibility", state.view === "none" ? "none" : "visible");
  if (state.view !== "none" && shown.zoning !== zoningKey()) {
    shown.zoning = zoningKey();
    map.getSource("zoning").updateImage({ url: zoningImage(currentIndex()), coordinates: D.meta.pu.corners });
  }
  map.setPaintProperty("zoning", "raster-opacity", state.layer === "none" ? state.opacity : 0.35);
  map.setPaintProperty("datalayer", "raster-opacity", state.opacity);
  if (state.layer === "none") map.setLayoutProperty("datalayer", "visibility", "none");
  else {
    if (shown.layer !== state.layer) {
      shown.layer = state.layer;
      map.getSource("datalayer").updateImage({ url: `${DATA}layer_${state.layer}.png`, coordinates: D.meta.raster_corners });
    }
    map.setLayoutProperty("datalayer", "visibility", "visible");
  }
  $("maplegend").innerHTML = legendHTML();
}

/* ------------------------------------------------------------------ main */
let lastKey = "";
function render() {
  const k = currentIndex();
  if (k === undefined) return;
  const key = JSON.stringify(state);
  renderPanel(D.scen[k]);
  if (shown.thumb !== k) { // the first card always previews the selected plan
    shown.thumb = k;
    $("layers").querySelector('[data-layer="zoning"] img').src = zoningImage(k, "zoning");
  }
  if (key !== lastKey) { renderMap(); lastKey = key; }
  writeHash();
  placeTour();
}

(async () => {
  initTheme();
  try {
    D = await load();
  } catch (err) {
    $("loading").textContent = `Could not load data (${err.message}). Serve the app over HTTP, e.g. python -m http.server.`;
    throw err;
  }
  const deepLink = location.hash.length > 1;
  readHash();
  initControls();
  initMap(() => initTour(!deepLink));
  render();
  addEventListener("hashchange", () => {
    readHash();
    $("opacity").value = state.opacity;
    render();
  });
})();
