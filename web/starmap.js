import { h, api, link, num } from "/app.js";
import { SIZE, controls, dot, labeller, s, scaleBar, short, starMap, visible } from "/maps.js";

/* The star map, and plans of waypoints picked on it by hand. A plan travels inside its own link, so nothing is uploaded.
   Nothing here comes from telemetry: keep it that way, because CIG's terms don't let it be shared. */

const MOST = 20, NOTE = 120, TITLE = 60, KEPT = "schit-plan";
const HOME = "http://localhost:8770/"; // where a friend's own SCHIT is, whatever address this page was opened at
const SYSTEMS = ["Stanton", "Pyro", "Nyx"];
const OFFERS = { trade: "Trade", refinery: "Refinery", refuel: "Refuel", repair: "Repair", medical: "Medical" };
const same = (a, b) => a.system === b.system && a.name === b.name;
const blank = () => ({ title: "", stops: [] });

/* ---- plans ---- */

const pack = (plan) => btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify([plan.title, plan.stops.map((p) => [SYSTEMS.indexOf(p.system), p.name, p.note])])))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

/* A link can come from anyone, so everything in it is checked and cut to size. Null if it isn't a plan. */
function unpack(code) {
  try {
    if (typeof code !== "string" || code.length > 16000) return null;
    const raw = atob(code.replace(/-/g, "+").replace(/_/g, "/")), [title, stops] = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(Uint8Array.from(raw, (c) => c.charCodeAt(0))));
    if (!Array.isArray(stops) || !stops.length) return null;
    const text = (x, most) => (typeof x === "string" ? x.replace(/\s+/g, " ").trim().slice(0, most) : "");
    const good = stops.slice(0, MOST).map(([n, name, note]) => ({ system: SYSTEMS[n], name: text(name, 80), note: text(note, NOTE) }));
    return good.every((p) => p.system && p.name) ? { title: text(title, TITLE), stops: good } : null;
  } catch { return null; }
}

const read = () => { try { return unpack(localStorage.getItem(KEPT)); } catch { return null; } };
const keep = (plan) => { try { if (plan.stops.length) localStorage.setItem(KEPT, pack(plan)); else localStorage.removeItem(KEPT); } catch { /* private window: the plan is still in the address */ } };
const address = (plan) => `#/starmap${plan.stops.length ? `?plan=${pack(plan)}` : ""}`;

/* ---- page ---- */

export async function showStarmap(args) {
  const { places } = await api("starmap"), known = new Map(places.map((p) => [`${p.system}/${p.name}`, p]));
  const find = (p) => known.get(`${p.system}/${p.name}`);
  const sent = args.plan ? unpack(args.plan) : null, mine = read();
  let plan = sent || mine || blank(), visiting = Boolean(sent && mine && pack(sent) !== pack(mine)); // someone else's plan: yours stays saved until you say
  let system = plan.stops[0]?.system || "Stanton", chosen = null, drawn = [];

  const map = starMap((v) => {
    const label = labeller(), here = places.filter((p) => p.system === system), [cx, cy] = v.px(0, 0), at = (p) => v.px(p.x, p.y), span = v.view.span;
    const stops = plan.stops.map((p, i) => ({ n: i + 1, place: find(p), system: p.system })).filter((p) => p.place);
    const on = new Set(stops.map((p) => p.place));
    // Small places crowd around their planet, so they wait until you zoom in.
    drawn = here.filter((p) => p.rank === 0 || on.has(p) || p === chosen || span < (p.rank === 1 ? 1.2e7 : 2.5e6)).map((p) => ({ p, at: at(p) })).filter((d) => visible(d.at, p0(d.p)));
    const size = (p) => Math.max({ Planet: 7, Moon: 4 }[p.type] || 3.5, p.radius ? v.len(p.radius) : 0);
    const legs = stops.slice(1).map((b, i) => [stops[i], b]).filter(([a, b]) => b.n === a.n + 1 && a.system === system && b.system === system).map(([a, b]) => { const [p, q] = [at(a.place), at(b.place)]; return s("line", { x1: p[0], y1: p[1], x2: q[0], y2: q[1], class: "line" }); });
    const pins = stops.filter((p) => p.system === system).map((p) => ({ ...p, at: at(p.place) })).filter((p) => visible(p.at));
    const spots = new Map(); // the same place twice, or two in one spot: one pin with both numbers
    for (const p of pins) { const key = p.at.map(Math.round).join(); spots.set(key, { ...p, n: spots.has(key) ? `${spots.get(key).n}, ${p.n}` : String(p.n) }); }
    const names = [...[...spots.values()].map((p) => label(p.at[0] + 6, p.at[1], short(p.place.name))), chosen && chosen.system === system && !on.has(chosen) && visible(at(chosen)) && label(...at(chosen), short(chosen.name)),
      ...[...drawn].sort((a, b) => (b.p.type === "Planet") - (a.p.type === "Planet") || a.p.rank - b.p.rank).filter((d) => !on.has(d.p) && d.p !== chosen && visible(d.at)).map((d) => label(d.at[0] + (d.p.radius ? 2 : 0), d.at[1] - (d.p.radius ? 11 : 0), short(d.p.name), d.p.type === "Planet" ? "" : "dim"))];
    return [here.filter((p) => p.type === "Planet").map((p) => s("circle", { cx, cy, r: v.len(Math.hypot(p.x, p.y)), class: "orbit" })), visible([cx, cy]) && s("circle", { cx, cy, r: 6, class: "sun" }),
      [...drawn].sort((a, b) => (b.p.radius || 0) - (a.p.radius || 0)).map((d) => s("circle", { cx: d.at[0], cy: d.at[1], r: size(d.p), class: d.p.radius ? `planet${d.p.type === "Moon" ? " moon" : ""}${size(d.p) > 14 ? " big" : ""}` : "stop" }, s("title", {}, d.p.name))),
      legs, chosen?.system === system && visible(at(chosen)) && s("circle", { cx: at(chosen)[0], cy: at(chosen)[1], r: 11, class: "chosen" }),
      [...spots.values()].map((p) => s("g", { class: "pin" }, s("circle", { cx: p.at[0], cy: p.at[1], r: p.n.length > 2 ? 14 : 10 }), s("text", { x: p.at[0], y: p.at[1] + 4, "text-anchor": "middle" }, p.n))), names, scaleBar(v.view)];
  }, "Star map. Search for a place below to pick it without the map.", { least: 500, tap: ([x, y]) => {
    const near = drawn.map((d) => ({ p: d.p, far: Math.hypot(d.at[0] - x, d.at[1] - y) })).filter((d) => d.far < 16).sort((a, b) => a.far - b.far)[0];
    if (near) choose(near.p);
  } });
  const p0 = (p) => (p.radius ? SIZE : 10); // a planet can fill the view with its centre outside it

  const whole = () => { const far = Math.max(...places.filter((p) => p.system === system && p.rank === 0).map((p) => Math.hypot(p.x, p.y))); map.set({ x: 0, y: 0, span: far * 2.3 }); };
  const all = () => { // every stop in this system
    const at = plan.stops.map(find).filter((p) => p?.system === system);
    if (!at.length) return whole();
    const [xs, ys] = [at.map((p) => p.x), at.map((p) => p.y)], mid = (n) => (Math.min(...n) + Math.max(...n)) / 2;
    map.set({ x: mid(xs), y: mid(ys), span: Math.max(2e6, 1.5 * Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys))) });
  };
  const close = (p) => map.set({ x: p.x, y: p.y, span: Math.max(6000, p.radius ? p.radius * 6 : p.near?.radius ? p.near.radius * 4 : 1e6) });

  const tabs = h("div", { class: "tabs", role: "group", "aria-label": "Star system" }, SYSTEMS.map((n) => h("button", { type: "button", onclick: () => { go(n); whole(); } }, n)));
  const go = (n) => { system = n; for (const b of tabs.children) b.setAttribute("aria-pressed", String(b.textContent === n)); };
  const card = h("div", { role: "status" }), list = h("div"), said = h("p", { class: "small", role: "status" }), by_hand = h("textarea", { readonly: true, rows: 5, hidden: true, "aria-label": "Copy this yourself" });

  const where = (p) => [({ Planet: "Planet", Moon: "Moon", JumpPoint: "Jump point" })[p.type], p.near && `${p.near.on ? "on" : "near"} ${p.near.name}`, p.system].filter(Boolean).join(", ").replace(/^./, (c) => c.toUpperCase());
  function choose(p, zoom) {
    chosen = p;
    if (p.system !== system) { go(p.system); whole(); }
    if (zoom) close(p); else map.redraw();
    const full = plan.stops.length >= MOST;
    card.replaceChildren(h("div", { class: "panel spot" }, h("h3", {}, p.name), h("p", { class: "soft" }, where(p)),
      p.has?.length > 0 && h("p", {}, p.has.map((x) => OFFERS[x]).filter(Boolean).join(" · ")),
      (p.guide || p.ores) && h("p", {}, p.guide && link("location", p.guide, "Location guide"), p.guide && p.ores && " · ", p.ores && link("place", p.ores, "Ores here")),
      h("div", { class: "bar" }, h("button", { type: "button", disabled: full, onclick: () => { plan.stops.push({ system: p.system, name: p.name, note: "" }); changed(); } }, full ? `A plan holds ${MOST}` : "Add to plan"), h("button", { type: "button", onclick: () => close(p) }, "Zoom to it"))));
  }

  const results = h("ul", { class: "found" });
  const look = (e) => {
    const words = e.target.value.toLowerCase().split(/\s+/).filter(Boolean);
    const hits = words.length ? places.filter((p) => words.every((w) => `${p.name} ${p.near?.name || ""} ${p.system}`.toLowerCase().includes(w))).sort((a, b) => Number(words.every((w) => b.name.toLowerCase().includes(w))) - Number(words.every((w) => a.name.toLowerCase().includes(w))) || a.rank - b.rank || a.name.localeCompare(b.name)) : [];
    results.replaceChildren(...hits.slice(0, 8).map((p) => h("li", {}, h("button", { type: "button", onclick: () => choose(p, true) }, p.name), h("span", { class: "soft small" }, where(p)))), ...(words.length && !hits.length ? [h("li", { class: "soft" }, "No place by that name.")] : hits.length > 8 ? [h("li", { class: "soft small" }, `${hits.length - 8} more. Type more to narrow it down.`)] : []));
  };

  const store = () => { if (!visiting) keep(plan); history.replaceState(null, "", address(plan)); said.textContent = ""; by_hand.hidden = true; };
  const changed = () => { store(); paint(); map.redraw(); };
  const words = () => [`**${plan.title || "Waypoint plan"}**`, ...plan.stops.map((p, i) => { const at = find(p)?.near; return `${i + 1}. ${p.name} (${[at && `${at.on ? "on" : "near"} ${at.name}`, p.system].filter(Boolean).join(", ")})${p.note ? `: ${p.note}` : ""}`; }), `Open it in your own SCHIT: ${HOME}${address(plan)}`].join("\n");
  async function copy(text, done) {
    try { await navigator.clipboard.writeText(text); said.textContent = done; by_hand.hidden = true; } catch { // a tablet's address isn't secure, so its browser won't copy for us
      by_hand.value = text; by_hand.hidden = false; by_hand.select(); said.textContent = "Your browser wouldn't copy it, so copy it from here:";
    }
  }
  const move = (i, by) => { const [p] = plan.stops.splice(i, 1); plan.stops.splice(i + by, 0, p); changed(); list.querySelectorAll("ol > li")[i + by]?.querySelector(by < 0 ? "[data-up]" : "[data-down]")?.focus(); };
  const leg = (i) => { const [a, b] = [plan.stops[i - 1], plan.stops[i]], [p, q] = [a && find(a), find(b)]; if (!a) return null; if (a.system !== b.system) return `Jump to ${b.system}`; const km = p && q && Math.hypot(p.x - q.x, p.y - q.y, p.z - q.z); return km ? `${km >= 1e6 ? `${(km / 1e6).toFixed(1)} million` : num(Math.round(km))} km in a straight line` : null; };

  function paint() {
    const title = h("input", { type: "text", maxlength: TITLE, value: plan.title, placeholder: "Such as Saturday cargo run", oninput: (e) => { plan.title = e.target.value; store(); } });
    list.replaceChildren(...[
      args.plan && !sent && h("p", { class: "warn" }, "That link doesn't hold a plan SCHIT can read. It may have been cut short when it was copied."),
      visiting && h("div", { class: "panel" }, h("p", {}, "This is a shared plan. Your own plan is still saved."), h("div", { class: "bar" },
        h("button", { type: "button", onclick: () => { visiting = false; changed(); } }, "Keep this one instead"), h("button", { type: "button", onclick: () => { plan = read() || blank(); visiting = false; if (plan.stops[0]) go(plan.stops[0].system); changed(); all(); } }, "Back to mine"))),
      !plan.stops.length && h("p", { class: "soft" }, "Pick a place on the map or search for one, then add it here."),
      plan.stops.length > 0 && h("div", { class: "filters" }, h("label", {}, "Name of the plan", title)),
      plan.stops.length > 0 && h("ol", { class: "waypoints" }, plan.stops.map((p, i) => { const place = find(p); return h("li", {},
        leg(i) && h("p", { class: "small soft" }, leg(i)),
        h("div", { class: "way" }, place ? h("button", { type: "button", class: "name", onclick: () => choose(place, true) }, p.name) : h("strong", {}, p.name), h("span", { class: "bar" },
          h("button", { type: "button", "data-up": "", disabled: !i, "aria-label": `Move ${p.name} up`, onclick: () => move(i, -1) }, "↑"), h("button", { type: "button", "data-down": "", disabled: i === plan.stops.length - 1, "aria-label": `Move ${p.name} down`, onclick: () => move(i, 1) }, "↓"),
          h("button", { type: "button", "aria-label": `Remove ${p.name}`, onclick: () => { plan.stops.splice(i, 1); changed(); } }, "×"))),
        !place && h("p", { class: "small warn" }, "Not in your SCHIT's game data, so it isn't on the map."),
        h("input", { type: "text", maxlength: NOTE, value: p.note, placeholder: "Note, such as Meet here", "aria-label": `Note for ${p.name}`, oninput: (e) => { p.note = e.target.value; store(); } })); })),
      plan.stops.length > 0 && h("div", { class: "bar" }, h("button", { type: "button", onclick: () => copy(HOME + address(plan), "Link copied.") }, "Copy link"), h("button", { type: "button", onclick: () => copy(words(), "Copied, ready to paste.") }, "Copy as text"),
        h("button", { type: "button", onclick: () => { if (confirm("Clear every waypoint in this plan?")) { plan = blank(); changed(); } } }, "Clear")),
    ].filter(Boolean));
  }

  const opener = h("form", { class: "filters", onsubmit: (e) => {
    e.preventDefault();
    const code = /plan=([\w-]+)/.exec(e.target.elements.shared.value)?.[1];
    if (!unpack(code)) { said.textContent = "There's no plan in that. Paste the whole link or message."; return; }
    location.hash = `#/starmap?plan=${code}`;
  } }, h("label", {}, "Open a shared plan", h("input", { name: "shared", type: "text", placeholder: "Paste the link or the message", autocomplete: "off" })), h("button", {}, "Open"));

  go(system); if (plan.stops.length) all(); else whole();
  paint();
  return h("div", {}, h("h1", {}, "Star map"), tabs,
    h("div", { class: "filters" }, h("label", {}, "Find a place", h("input", { type: "search", oninput: look, autocomplete: "off", placeholder: "Such as Port Tressler" }))), results,
    h("div", { class: "mapgrid" }, h("div", { class: "panel" }, controls(map, [["Whole system", whole], ["Plan", all]]), map.svg,
      h("p", { class: "small soft" }, "Seen from above. Zoom in on a planet for its moons and outposts. Planets turn, so a place on the ground may not be on the side shown.")),
    h("div", {}, card, h("h2", {}, "Waypoint plan"), list, said, by_hand, opener,
      h("p", { class: "small soft" }, "The whole plan is inside its link, so nothing is uploaded, and anyone who has the link can read it. SCHIT can't set a route in the game: pick each stop in your starmap."))));
}
