import { h, api, num, table } from "/app.js";

const NS = "http://www.w3.org/2000/svg";
export const SIZE = 640;

export function s(tag, attrs = {}, ...kids) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v != null && v !== false) el.setAttribute(k, v);
  }
  el.append(...kids.flat().filter((x) => x != null && x !== false));
  return el;
}

const million = (km) => `${(km / 1e6).toFixed(2)} million km`;
const shade = (count) => (count < 500 ? 1 : count < 1000 ? 2 : count < 2000 ? 3 : 4);
export const short = (name) => name.replace(/^([A-Z]{3}-L\d) .*/, "$1").replace("People's Service Station", "Service Station");

/* Top-down map. The view is a centre (km) and a scale (km across). It redraws on every move, so lines and labels keep their size. */
export function starMap(draw, label, { least = 2e5, tap } = {}) {
  const svg = s("svg", { class: "map", viewBox: `0 0 ${SIZE} ${SIZE}`, role: "img", "aria-label": label });
  const view = { x: 0, y: 0, span: 1e8 };
  const px = (x, y) => [SIZE / 2 + ((x - view.x) / view.span) * SIZE, SIZE / 2 - ((y - view.y) / view.span) * SIZE];
  const len = (km) => (km / view.span) * SIZE;
  const redraw = () => svg.replaceChildren(...draw({ px, len, view }).flat(9).filter(Boolean));
  const set = (next) => { Object.assign(view, next); view.span = Math.min(2.4e8, Math.max(least, view.span)); redraw(); };
  const spot = (e) => { const r = svg.getBoundingClientRect(); return [((e.clientX - r.left) / r.width - 0.5) * view.span, (0.5 - (e.clientY - r.top) / r.height) * view.span]; };
  svg.addEventListener("wheel", (e) => {
    e.preventDefault();
    const f = Math.exp(Math.max(-60, Math.min(60, e.deltaY)) * 0.006), [dx, dy] = spot(e);
    set({ x: view.x + dx * (1 - f), y: view.y + dy * (1 - f), span: view.span * f });
  }, { passive: false });
  let grab = null;
  svg.addEventListener("pointerdown", (e) => { grab = { at: spot(e), x: view.x, y: view.y, from: [e.clientX, e.clientY] }; svg.setPointerCapture(e.pointerId); });
  svg.addEventListener("pointermove", (e) => { if (grab) { const [x, y] = spot(e); set({ x: grab.x - x + grab.at[0], y: grab.y - y + grab.at[1] }); } });
  if (tap) svg.addEventListener("pointerup", (e) => { // a press that didn't drag
    const r = svg.getBoundingClientRect();
    if (grab && Math.hypot(e.clientX - grab.from[0], e.clientY - grab.from[1]) < 5) tap([((e.clientX - r.left) / r.width) * SIZE, ((e.clientY - r.top) / r.height) * SIZE]);
  });
  for (const end of ["pointerup", "pointercancel"]) svg.addEventListener(end, () => { grab = null; });
  return { svg, set, zoom: (f) => set({ span: view.span * f }), redraw };
}

export const visible = ([x, y], pad = 10) => x > -pad && y > -pad && x < SIZE + pad && y < SIZE + pad;

/* Labels are placed in order of importance; one that would cover another is left out (hover still names it). */
export function labeller() {
  const taken = [];
  return (x, y, text, cls = "") => {
    const w = text.length * 6.6 + 6, left = x + 9 + w > SIZE ? x - 9 - w : x + 9;
    const b = [left, y - 9, left + w, y + 7];
    if (b[0] < 0 || b[1] < 0 || b[3] > SIZE || taken.some((t) => b[0] < t[2] && b[2] > t[0] && b[1] < t[3] && b[3] > t[1])) return null;
    taken.push(b);
    return s("text", { x: left, y: y + 4, class: `halo-text ${cls}` }, text);
  };
}

export const dot = (p, r, cls, name) => visible(p) && s("g", {}, s("circle", { cx: p[0], cy: p[1], r, class: cls }), s("circle", { cx: p[0], cy: p[1], r: 12, fill: "transparent" }), s("title", {}, name));

export function scaleBar(view) {
  const goal = view.span / 4, unit = 10 ** Math.floor(Math.log10(goal)), km = [5, 2, 1].map((n) => n * unit).find((n) => n <= goal);
  const w = (km / view.span) * SIZE;
  return [s("path", { d: `M14 ${SIZE - 22}v6h${w}v-6`, fill: "none", stroke: "currentColor" }),
    s("text", { x: 14, y: SIZE - 28, class: "halo-text" }, km >= 1e6 ? `${km / 1e6} million km` : `${num(km)} km`)];
}

function basics(system, { px, len }, label, skip = new Set()) {
  const [cx, cy] = px(0, 0);
  const planets = system.planets.map((p) => ({ ...p, at: px(p.x, p.y) }));
  const stops = system.stops.filter((p) => !skip.has(p.name)).map((p) => ({ ...p, at: px(p.x, p.y) }));
  return {
    under: [...system.planets.map((p) => s("circle", { cx, cy, r: len(Math.hypot(p.x, p.y)), class: "orbit" })),
      visible([cx, cy]) && s("circle", { cx, cy, r: 6, class: "sun" })],
    over: [...stops.map((p) => dot(p.at, 3.5, "stop", p.name)), ...planets.map((p) => dot(p.at, 6, "planet", p.name)),
      ...planets.map((p) => visible(p.at, -2) && label(p.at[0] + 2, p.at[1] - 11, p.name)), ...stops.map((p) => visible(p.at, -2) && label(...p.at, short(p.name), "dim"))],
  };
}

export function controls(map, views) {
  return h("div", { class: "bar" }, views.map(([name, go]) => h("button", { type: "button", onclick: go }, name)),
    h("button", { type: "button", "aria-label": "Zoom in", onclick: () => map.zoom(0.6) }, "+"), h("button", { type: "button", "aria-label": "Zoom out", onclick: () => map.zoom(1.67) }, "−"));
}

/* ---- Aaron Halo ---- */

function densityChart(bands, chosen, pick) {
  const W = 1130, H = 250, top = 26, base = 196, lo = 19.6e6, hi = 21.36e6, max = 3500;
  const x = (km) => 46 + ((km - lo) / (hi - lo)) * (W - 56), y = (n) => base - (n / max) * (base - top);
  return s("svg", { viewBox: `0 0 ${W} ${H}`, class: "density", role: "group", "aria-label": "Asteroid density of the ten bands by distance from Stanton" },
    [0, 1000, 2000, 3000].map((n) => [s("line", { x1: 46, x2: W - 10, y1: y(n), y2: y(n), class: "axis" }), s("text", { x: 40, y: y(n) + 4, "text-anchor": "end", class: "dim" }, num(n))]).flat(),
    [19.6, 19.8, 20, 20.2, 20.4, 20.6, 20.8, 21, 21.2].map((g) => s("text", { x: x(g * 1e6), y: base + 38, "text-anchor": "middle", class: "dim" }, g.toFixed(1))),
    s("text", { x: W - 10, y: H - 2, "text-anchor": "end", class: "dim" }, "million km from the Stanton marker"),
    bands.map((b) => {
      const on = b.band === chosen, l = x(b.inner) + 1, w = x(b.outer) - x(b.inner) - 2, mid = l + w / 2;
      const choose = () => pick(b.band);
      return s("g", { class: "col", role: "button", tabindex: 0, "aria-pressed": String(on), "aria-label": `Band ${b.band}, ${num(b.count)} asteroids at its peak`, onclick: choose, onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(); } } },
        s("title", {}, `Band ${b.band}: ${num(b.inner)} to ${num(b.outer)} km, densest at ${num(b.peak)} km`),
        s("rect", { class: "hit", x: mid - Math.max(w, 26) / 2, y: top - 20, width: Math.max(w, 26), height: base - top + 42 }),
        s("rect", { class: "bar", x: l, y: y(b.count), width: w, height: base - y(b.count), rx: 3 }),
        s("text", { x: mid, y: y(b.count) - 6, "text-anchor": "middle", class: "halo-text" }, num(b.count)),
        s("text", { x: mid, y: base + 18, "text-anchor": "middle" }, String(b.band)));
    }));
}

function haloPage(data, args) {
  const { halo, systems, stops } = data;
  const root = h("div"), state = { from: stops.includes(args.from) ? args.from : "ARC-L1 Wide Forest Station", band: Math.min(10, Math.max(1, +args.band || 5)), to: args.to, routes: [], at: null };
  const band = () => halo.bands.find((b) => b.band === state.band);
  const route = () => state.routes.find((r) => r.to === state.to) || state.routes[0];

  const map = starMap((v) => {
    const label = labeller(), r = route(), [cx, cy] = v.px(0, 0), out = [];
    const ends = r ? new Set([state.from, r.to]) : new Set();
    const line = [];
    if (r) { // the route's own labels win
      const a = v.px(...state.at), b = v.px(...r.at), d = v.px(...r.passes[0].point);
      line.push(s("line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], class: "line" }), dot(d, 6, "drop", `Leave quantum here for Band ${state.band}`),
        visible(d, -2) && label(d[0], d[1] - 14, "Exit here"), dot(a, 5, "end", state.from), dot(b, 5, "end", r.to), visible(a, -2) && label(a[0], a[1] + 13, short(state.from)), visible(b, -2) && label(b[0], b[1] + 13, short(r.to)));
    }
    const base = basics(systems.stanton, v, label, ends);
    out.push(base.under, halo.bands.map((b) => s("circle", { cx, cy, r: v.len((b.inner + b.outer) / 2), class: `band b${shade(b.count)}`, "stroke-width": Math.max(0.6, v.len(b.outer - b.inner)) }, s("title", {}, `Band ${b.band}`))),
      s("circle", { cx, cy, r: v.len(band().inner), class: "chosen" }), s("circle", { cx, cy, r: v.len(band().outer), class: "chosen" }), base.over, line, scaleBar(v.view));
    if (r && v.view.span < 6e6) { // close in, name the bands along the route's side of the exit
      const p = r.passes[0].point, angle = Math.atan2(p[1], p[0]) + (v.view.span * 0.33) / 2.03e7;
      out.push(halo.bands.map((b) => { const q = v.px(Math.cos(angle) * b.peak, Math.sin(angle) * b.peak); return visible(q, -12) && s("text", { x: q[0], y: q[1] + 4, "text-anchor": "middle", class: "halo-text" }, `Band ${b.band}`); }));
    }
    return out;
  }, "Map of the Stanton system with the Aaron Halo and the chosen route");
  const whole = () => map.set({ x: 0, y: 0, span: 1.0e8 });
  const near = () => { const r = route(); if (r) map.set({ x: r.passes[0].point[0], y: r.passes[0].point[1], span: 2.6e6 }); };

  const chart = h("div", { class: "scroll panel" }), answer = h("div"), list = h("div");

  function paint() {
    chart.replaceChildren(densityChart(halo.bands, state.band, (n) => { state.band = n; load(); }));
    const r = route(), b = band();
    if (!r) {
      answer.replaceChildren(h("p", {}, `No direct route from ${state.from} crosses Band ${state.band}. Pick another starting point.`));
      list.replaceChildren();
    } else {
      const p = r.passes[0];
      answer.replaceChildren(h("div", {}, h("div", { class: "callout" }, h("span", {}, `Set quantum to ${r.to}. Leave when the distance left reads`), h("strong", {}, `${num(p.exit)} km`),
        h("span", { class: "soft" }, `You are inside Band ${state.band} from ${num(p.from)} down to ${num(p.until)} km, a ${num(p.window)} km window.`)),
        r.blocked.length > 0 && h("p", { class: "warn" }, `${r.blocked.join(" and ")} may block this line. If the drive will not lock on, pick another destination.`),
        !p.reaches_peak && h("p", { class: "warn" }, "This route only clips the band. It never reaches the densest part."),
        r.passes[1] && h("p", { class: "small soft" }, `The route crosses the band again at ${num(r.passes[1].exit)} km left.`)));
      list.replaceChildren(h("div", { class: "scroll tall" }, h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "Set quantum to"), h("th", { class: "num" }, "Flight to exit, km"), h("th", { class: "num" }, "Leave at, km left"), h("th", { class: "num" }, "Window, km"))),
        h("tbody", {}, state.routes.map((x) => h("tr", { class: "pick", "aria-selected": String(x === r), onclick: () => { state.to = x.to; paint(); } },
          h("td", {}, h("button", { type: "button" }, x.to), x.blocked.length ? h("div", { class: "warn small" }, `Past ${x.blocked.join(", ")}`) : ""),
          h("td", { class: "num" }, num(x.passes[0].flight)), h("td", { class: "num" }, num(x.passes[0].exit)), h("td", { class: "num" }, num(x.passes[0].window))))))));
    }
    detail.replaceChildren(`Band ${b.band} runs from ${num(b.inner)} to ${num(b.outer)} km and is densest at ${num(b.peak)} km. It is about ${num(b.above + b.below)} km tall.${b.core ? ` The thickest part is roughly ${num(b.core[0])} to ${num(b.core[1])} km.` : ""}`);
    history.replaceState(null, "", `#/maps/aaron-halo?${new URLSearchParams({ from: state.from, band: state.band, ...(r ? { to: r.to } : {}) })}`);
    map.redraw();
  }

  let ask = 0;
  async function load() {
    const mine = ++ask;
    const got = await api("routes", { from: state.from, band: state.band });
    if (mine !== ask) return;
    Object.assign(state, { routes: got.routes, at: got.from.at });
    if (!state.routes.some((r) => r.to === state.to)) state.to = state.routes[0]?.to;
    paint();
  }

  const detail = h("p", { class: "soft under" });
  root.append(
    h("h2", {}, "Density bands"),
    h("p", {}, "Band 5 holds nearly three times as many asteroids as any other. Pick a band to plan a route to it."), chart, detail,
    h("h2", {}, "Where to leave quantum"),
    h("div", { class: "filters" },
      h("label", {}, "Start from", h("select", { onchange: (e) => { state.from = e.target.value; load(); } }, stops.map((n) => h("option", { selected: n === state.from }, n)))),
      h("label", {}, "Band", h("select", { id: "band", onchange: (e) => { state.band = +e.target.value; load(); } }, halo.bands.map((b) => h("option", { value: b.band, selected: b.band === state.band }, b.band))))),
    answer,
    h("div", { class: "mapgrid" },
      h("div", { class: "panel" }, controls(map, [["Whole system", whole], ["Exit point", near]]), map.svg,
        h("div", { class: "legend" }, [["l1", "Under 500 asteroids"], ["l2", "500 to 999"], ["l3", "1,000 to 1,999"], ["l4", "2,000 or more"]].map(([c, t]) => h("span", {}, h("i", { class: c }), t)))),
      list),
    h("p", { class: "small soft" }, "Routes are straight lines between current map positions, so they only hold when your starmap plots no detour. The list starts with the widest window, which forgives a late exit. Start slowing early: at full speed a band goes by in a few seconds."),
    h("p", { class: "small soft" }, `Band survey: ${halo.source.label}, ${halo.surveyed}. ${halo.density_note} Later patches may have changed the belt.`));
  const pickBand = root.querySelector("#band");
  chart.addEventListener("click", () => { pickBand.value = state.band; });
  chart.addEventListener("keydown", () => { pickBand.value = state.band; });
  whole();
  return load().then(() => root);
}

/* ---- the other fields ---- */

function fieldPage(field, data) {
  const system = data.systems[field.system];
  const span = field.radius ? field.radius * 2.6 : 1.8e8;
  const map = starMap((v) => {
    const label = labeller(), [cx, cy] = v.px(0, 0);
    const own = system.stops.filter((p) => field.markers.includes(p.name));
    const first = own.map((p) => { const at = v.px(p.x, p.y); return [dot(at, 5, "end", p.name), visible(at) && label(...at, short(p.name))]; });
    const base = basics(system, v, label, new Set(field.markers));
    return [base.under, data.fields.filter((f) => f.system === field.system && f.radius).map((f) => s("circle", { cx, cy, r: v.len(f.radius), class: "ring" }, s("title", {}, f.name))),
      system.rocks.map((r) => { const at = v.px(r.x, r.y); return visible(at) && s("circle", { cx: at[0], cy: at[1], r: 1.7, class: "rock" }); }), base.over, first, scaleBar(v.view)];
  }, `Map of the ${field.system} system`);
  map.set({ span });
  return h("div", { class: "mapgrid" },
    h("div", { class: "panel" }, controls(map, [["Reset view", () => map.set({ x: 0, y: 0, span })]]), map.svg,
      h("p", { class: "small soft" }, field.unplaced ? "Small dots are asteroid clusters in the game data. Akiro Cluster itself has no published position." : "Small dots are asteroid clusters in the game data. Large solid dots are the quantum stops on this ring.")),
    h("div", {}, h("h2", {}, "How to get there"), h("ol", { class: "steps" }, field.steps.map((t) => h("li", {}, t))),
      field.radius && h("p", {}, `The ring sits ${million(field.radius)} from the star.`),
      h("h2", {}, "Density"),
      h("p", {}, field.unplaced ? "This is one cluster, not a belt, so it has no bands." : "Nobody has published a density survey for this ring, so there are no bands to show. In the game data its clusters all sit in one thin circle, not in layers like the Aaron Halo.")));
}

export async function showMaps(id, args) {
  const data = await api("halo"), field = data.fields.find((f) => f.id === (id || "aaron-halo"));
  if (!field) throw new Error("There is no map here.");
  const body = field.banded ? await haloPage(data, args) : fieldPage(field, data);
  return h("div", {}, h("h1", {}, field.name),
    h("div", { class: "tabs" }, data.fields.map((f) => h("a", { href: `#/maps/${f.id}`, "aria-current": f === field ? "page" : null }, `${f.name}, ${f.system[0].toUpperCase()}${f.system.slice(1)}`))),
    body, h("h2", {}, "What it holds"),
    table([["Ore", (o) => h("a", { href: `#/ore/${encodeURIComponent(o.ore)}` }, o.name)], ["Rarity", (o) => (o.tier ? o.tier[0].toUpperCase() + o.tier.slice(1) : "Not rated")],
      ["Share of rocks", (o) => `${o.share_pct}%`, 1], ["Scan signature", (o) => (o.signature ? num(o.signature) : "Unknown"), 1], ["Rocks together", (o) => `${o.cluster_min} to ${o.cluster_max}`, 1]],
      [...field.ores].sort((a, b) => b.share_pct - a.share_pct)),
    field.banded && h("p", { class: "small soft" }, "The game uses one ore table for the whole belt, so every band has the same mix. A denser band just gives you more rocks to scan."));
}
