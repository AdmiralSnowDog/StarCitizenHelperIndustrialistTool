import { loader } from "/objective.js";
import { showLive } from "/live.js";
import { showMaps } from "/maps.js";
import { showStarmap } from "/starmap.js";
import { showLog } from "/log.js";

const main = document.getElementById("main");
const box = document.getElementById("q");
let info = null;      // the last /api/status
let turn = 0;         // drops answers that arrive after you've moved on

/* Everything shown came from an outside API, so it only ever goes in as text, never as HTML. */
export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else if (v !== false && v != null) el.setAttribute(k, v);
  }
  el.append(...kids.flat(9).filter((x) => x != null && x !== false));
  return el;
}

export async function api(path, params) {
  const query = new URLSearchParams(Object.entries(params || {}).filter(([, v]) => v !== "" && v != null));
  const r = await fetch(`/api/${path}${query.size ? `?${query}` : ""}`);
  const data = await r.json().catch(() => ({ error: "The server sent something unreadable." }));
  if (!r.ok) throw new Error(data.error);
  return data;
}

/* Changes something on the server. Only the computer SCHIT runs on may. */
export const send = async (path, body) => {
  const r = await fetch(`/api/live/${path}`, { method: "POST", headers: { "X-SCHIT": "1", "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const data = await r.json().catch(() => ({ error: "The server sent something unreadable." }));
  if (!r.ok) throw new Error(data.error);
  return data;
};

export const num = (n) => Number(n).toLocaleString("en-US");
const pct = (n) => (n == null ? "Unknown" : `${+Number(n).toFixed(1)}%`);
export const link = (kind, id, text) => h("a", { href: `#/${kind}/${encodeURIComponent(id)}` }, text);
const outside = (url, text) => (String(url).startsWith("https://") ? h("a", { href: url, rel: "noreferrer", target: "_blank" }, text) : null);
const fact = (name, value) => (value == null || value === "" ? null : h("div", {}, h("dt", {}, name), h("dd", {}, value)));
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
export const plural = (n, word) => `${num(n)} ${word}${n === 1 ? "" : "s"}`;

export function time(seconds) {
  if (seconds == null) return "Unknown";
  const hours = Math.floor(seconds / 3600), minutes = Math.floor((seconds % 3600) / 60), rest = seconds % 60;
  return [hours && `${hours} h`, minutes && `${minutes} min`, rest && `${rest} s`].filter(Boolean).join(" ") || "Instant";
}

const amount = (i) => (i.scu != null ? `${+Number(i.scu).toFixed(4)} SCU` : `× ${i.quantity ?? "?"}`);

/* columns: [heading, cell(row), isNumber] */
export function table(columns, items) {
  return h("div", { class: "scroll" }, h("table", {},
    h("thead", {}, h("tr", {}, columns.map(([name, , n]) => h("th", { class: n && "num", scope: "col" }, name)))),
    h("tbody", {}, items.map((r) => h("tr", {}, columns.map(([, cell, n]) => h("td", { class: n && "num" }, cell(r))))))));
}

const join = (nodes) => nodes.flatMap((n, i) => (i ? [", ", n] : [n]));

const NAME = "Star Citizen Helper: Industrialist Toolkit"; // the home page picks out its initials

/* The drawings are in index.html; theme.js swaps them when the style changes. */
function logo(kind = "logo") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), use = document.createElementNS(svg.namespaceURI, "use");
  svg.setAttribute("class", kind); svg.setAttribute("aria-hidden", "true"); use.setAttribute("href", kind === "logo" ? `#logo-${document.documentElement.dataset.theme}` : "#logo-light");
  svg.append(use);
  return svg;
}

/* ---- pages ---- */

async function home(args) {
  const q = args.q || "";
  if (!q.trim()) {
    const c = info?.counts || {};
    return h("div", {},
      h("div", { class: "hero" }, logo(),
        h("div", {}, h("h1", { "aria-label": NAME }, NAME.split(" ").flatMap((w) => [h("span", { class: "word" }, h("b", {}, w[0]), w.slice(1)), " "])),
          h("p", { class: "tagline" }, "Find what to build, and where to dig for it."))),
      h("p", { class: "soft" }, "Search for an item, an ore, a moon or a contract. Every blueprint links to its ingredients, the places that hold them, and the missions that award it."),
      h("div", { class: "results" },
        card("Live", "Your own game, as you play", [["#/live", "Where you are, and what's near"]]),
        card("Locations", "What each place has", [["#/locations?service=refinery", "Refineries"], ["#/locations?service=ground_buy", "Ground vehicles for sale"], ["#/locations?service=trade", "Trade terminals"]]),
        card("Trade", "Routes and earnings", [["#/trade", "Best profit per hour"], ["#/trade?sort=run", "Best profit per run"], ["#/trade?legal=1", "Legal goods only"]]),
        card("Blueprints", c.blueprint && `${num(c.blueprint)} recipes`, [["#/blueprints?source=mission", "Awarded by missions"], ["#/blueprints?source=default", "Unlocked from the start"], ["#/blueprints?type=Weapon+Mining", "Mining lasers"]]),
        card("Ores", c.ore && `${num(c.ore)} minable materials`, [["#/ores", "All ores and scan signatures"], ["#/place/Aaron%20Halo", "What the Aaron Halo holds"]]),
        card("Refinery", "Yield, time and profit by station", [["#/refine", "Quantainium"], ["#/refine?ore=Gold", "Gold"], ["#/refine?ore=Taranite", "Taranite"]]),
        card("Halo maps", "Density bands and quantum exits", [["#/maps/aaron-halo", "Aaron Halo, Stanton"], ["#/maps/glaciem-ring", "Glaciem Ring, Nyx"], ["#/maps/keeger-belt", "Keeger Belt, Nyx"]])));
  }
  const { groups } = await api("search", { q });
  const names = { ore: "Ores", place: "Mining places", blueprint: "Blueprints", mission: "Missions", location: "Locations" };
  const more = { blueprint: "blueprints", mission: "missions", location: "locations" };
  return h("div", {}, h("h1", {}, `Results for “${q}”`),
    groups.length ? h("div", { class: "results" }, groups.map((g) => h("section", {}, h("h3", {}, names[g.kind]),
      h("ul", {}, g.items.map((i) => h("li", {}, h("a", { href: `#/${g.kind}/${encodeURIComponent(i.id)}` }, i.title, h("span", {}, i.body))))),
      g.total > g.items.length && more[g.kind] && h("p", { class: "small" }, h("a", { href: `#/${more[g.kind]}?q=${encodeURIComponent(q)}` }, "See all matches"))))) :
      h("p", {}, "Nothing matches. Try fewer letters, or part of the name."));
}

const card = (title, note, links) => h("section", {}, h("h2", {}, title), note && h("p", { class: "soft small" }, note),
  h("ul", {}, links.map(([href, text]) => h("li", {}, h("a", { href }, text)))));

/* resets: {field: [others to clear when it changes]} */
function filters(route, args, fields, resets = {}) {
  const go = (changes) => {
    for (const key of Object.keys(changes)) for (const other of resets[key] || []) changes[other] = "";
    const next = Object.fromEntries(Object.entries({ ...args, page: "", ...changes }).filter(([, v]) => v));
    location.hash = `#/${route}${Object.keys(next).length ? `?${new URLSearchParams(next)}` : ""}`;
  };
  let wait;
  return h("div", { class: "filters" }, fields.map(([key, label, options]) => {
    if (options === "check") return h("label", { class: "check" }, h("input", { type: "checkbox", id: `f-${key}`, checked: args[key] === "1", onchange: (e) => go({ [key]: e.target.checked ? "1" : "" }) }), label);
    const list = options?.list; // suggestions for what to type
    if (!options || list) return h("label", {}, label, list && h("datalist", { id: `l-${key}` }, list.map((value) => h("option", { value }))), h("input", { type: "search", id: `f-${key}`, list: list && `l-${key}`, value: args[key] || "", oninput: (e) => { clearTimeout(wait); wait = setTimeout(() => go({ [key]: e.target.value }), 250); } }));
    return h("label", {}, label, h("select", { id: `f-${key}`, onchange: (e) => go({ [key]: e.target.value }) },
      options.map(function option([value, text]) { // a list in place of the text is a group of options under that name
        return Array.isArray(text) ? h("optgroup", { label: value }, text.map(option)) : h("option", { value, selected: (args[key] || "") === value }, text);
      })));
  }));
}

function pager(route, args, data) {
  if (data.total <= data.size) return null;
  const to = (page) => () => { location.hash = `#/${route}?${new URLSearchParams({ ...args, page })}`; scrollTo(0, 0); };
  return h("div", { class: "pager" },
    h("button", { onclick: to(data.page - 1), disabled: data.page <= 0 }, "Previous"),
    h("span", { class: "soft" }, `${num(data.page * data.size + 1)} to ${num(Math.min(data.total, (data.page + 1) * data.size))} of ${num(data.total)}`),
    h("button", { onclick: to(data.page + 1), disabled: (data.page + 1) * data.size >= data.total }, "Next"));
}

const any = (list) => [["", "Any"], ...(list || []).map((x) => [x, x])];

async function blueprints(args) {
  const data = await api("blueprints", args);
  return h("div", {}, h("h1", {}, "Blueprints"),
    filters("blueprints", args, [["q", "Name or ingredient"], ["type", "Makes", any(info?.types)], ["ingredient", "Uses", any(info?.ingredients)],
      ["source", "How you get it", [["", "Any"], ["mission", "Awarded by a mission"], ["default", "Unlocked from the start"], ["none", "No known source"]]]]),
    h("p", { class: "soft" }, plural(data.total, "blueprint")),
    data.items.length > 0 && table([
      ["Item", (b) => link("blueprint", b.id, b.name)],
      ["Makes", (b) => b.type_label || "Unknown"],
      ["Ingredients", (b) => b.ingredients.map((i) => `${i.name} ${amount(i)}`).join(", ")],
      ["Craft time", (b) => time(b.seconds), 1],
      ["Missions", (b) => (b.is_default ? "Unlocked" : b.missions || "None known"), 1],
    ], data.items), pager("blueprints", args, data));
}

const chance = (m) => (m.chance_max == null ? "Unknown" : m.chance_min === m.chance_max ? pct(m.chance_max * 100) : `${pct(m.chance_min * 100)} to ${pct(m.chance_max * 100)}`);
const ranks = (m) => (m.ranks ? m.ranks.split(",").join(", ") : "Any");
/* How hard a mission is alone, by SCHIT's own estimate. */
const alone = (m) => (!m.advice ? (m.blueprints === 0 ? "Not checked" : "Not downloaded yet") : h("span", { class: ["good", null, "warn"][m.advice.level] || "soft" }, m.advice.solo, m.varies && h("span", { class: "soft small under" }, "Some versions are easier")));
const legal = (m) => (m.legal ? "Legal" : h("span", { class: "warn" }, "Illegal"));

async function blueprint(id) {
  const b = await api(`blueprint/${encodeURIComponent(id)}`);
  const live = b.missions.filter((m) => m.released), gone = b.missions.filter((m) => !m.released);
  const columns = [
    ["Mission", (m) => link("mission", m.id, m.title)], ["For", (m) => m.faction || "Unknown"], ["System", (m) => m.systems || "Not stated"],
    ["Starting rank", ranks], ["Alone?", alone], ["Ship to bring", (m) => m.advice?.ship || ""], ["Law", legal], ["Drop chance", chance, 1]];
  return h("div", {}, h("h1", {}, b.name),
    h("dl", { class: "facts" }, fact("Makes", b.type_label), fact("Grade", b.grade), fact("Craft time", time(b.seconds)),
      fact("Dismantles into", b.dismantle.map(([n, s]) => `${n} ${amount({ scu: s })}`).join(", ")), fact("Source data", outside(b.url, "Star Citizen Wiki"))),
    h("h2", {}, "How to get the blueprint"),
    b.is_default ? h("p", { class: "good" }, "Unlocked from the start.") : null,
    live.length ? [table(columns, live), h("p", { class: "small soft" }, "Missions with the same title are one row. When the chance is a range, it depends on which version of the mission you get. “Alone?” and “Ship to bring” are SCHIT's estimates; open a mission for the reasons.")] :
      !b.is_default && h("p", {}, "The game data lists no mission for this one yet. It may come from loot, a shop, an event or a later patch."),
    gone.length > 0 && h("details", {}, h("summary", {}, `${plural(gone.length, "mission")} in the game files but not in the game now`), table(columns, gone)),
    h("h2", {}, "What it takes, and where to mine it"),
    table([
      ["Ingredient", (i) => (i.ore ? link("ore", i.ore, i.name) : i.name)], ["Amount", amount, 1],
      ["Best places", (i) => (i.places.length ? join(i.places.map((p) => h("span", {}, link("place", p.place, p.place), ` ${pct(p.share_pct)}`))) :
        i.ore ? "No mining location in the data" : "Not mined")],
      ["Mine by", (i) => i.places[0]?.method || ""],
    ], b.ingredients),
    h("p", { class: "small soft" }, "The percentage is the ore's share of the rocks you can mine that way in that place."),
    b.parts?.some((p) => p.effects.length) ? [h("h2", {}, "What better materials do"),
      table([["Part", (p) => cap(p.name)], ["Made from", (p) => p.needs.map((n) => `${n.name} ${amount(n)}`).join(" or ")],
        ["Effect from lowest to highest quality", (p) => p.effects.map((e) => `${e.label} ${effect(e.low)} to ${effect(e.high)}`).join("; ") || "None"]], b.parts)] : null,
    !b.parts && h("p", { class: "small soft" }, "Quality effects are still downloading."));
}

const effect = (x) => (x == null ? "?" : `${x >= 1 ? "+" : "−"}${+Math.abs((x - 1) * 100).toFixed(1)}%`);

async function missions(args) {
  const data = await api("missions", args);
  return h("div", {}, h("h1", {}, args.any === "1" ? "Missions" : "Missions that award blueprints"),
    filters("missions", args, [["q", "Mission, giver or blueprint"], ["system", "System", any(["Stanton", "Pyro", "Nyx"])], ["scope", "Kind", any(info?.scopes)], ["alone", "Alone?", [["", "Any"], ["0", "Solo"], ["1", "Solo if experienced"], ["2", "Bring a group"], ["unclear", "Not clear"]]], ["any", "Include missions without blueprints", "check"], ["all", "Include missions not in the game now", "check"]]),
    h("p", { class: "soft" }, plural(data.total, "mission")),
    data.items.length > 0 && table([
      ["Mission", (m) => link("mission", m.id, m.title)], ["For", (m) => m.faction || "Unknown"], ["Kind", (m) => m.scope || "Unknown"],
      ["System", (m) => m.systems || "Not stated"], ["Starting rank", ranks], ["Alone?", alone], ["Law", legal], ["Blueprints", (m) => num(m.blueprints), 1],
    ], data.items), pager("missions", args, data),
    h("p", { class: "small soft" }, "“Alone?” is SCHIT's estimate, for the hardest version of each mission. Open one for the reasons. It is only worked out for missions that award blueprints."));
}

async function mission(id) {
  const m = await api(`mission/${encodeURIComponent(id)}`);
  return h("div", {}, h("h1", {}, m.title),
    !m.released && h("p", { class: "warn" }, "In the game files, but not available in the game now."),
    h("dl", { class: "facts" }, fact("Given by", m.giver || m.faction), fact("Kind", m.scope), fact("System", m.systems || "Not stated"), fact("Law", legal(m)),
      fact("Rank needed", m.min_rank && (m.max_rank && m.max_rank !== m.min_rank ? `${m.min_rank} to ${m.max_rank}` : m.min_rank)),
      fact("Reputation", m.reputation && `+${num(m.reputation)}`), fact("Time limit", m.minutes && `${Math.round(m.minutes)} min`),
      fact("Repeatable", m.once ? "Once only" : "Yes"), fact("Shareable", m.shareable ? "Yes" : "No"), fact("Source data", outside(m.url, "Star Citizen Wiki"))),
    m.advice && [h("h2", {}, "Can you do it alone?"),
      h("p", {}, h("strong", { class: ["good", null, "warn"][m.advice.level] }, m.advice.solo), m.advice.level == null && ". The game files don't say what you'd face."),
      m.advice.why.length > 0 && h("ul", {}, m.advice.why.map((w) => h("li", {}, w))),
      h("h2", {}, "Ship to bring"),
      h("p", {}, h("strong", {}, m.advice.ship), m.advice.scu > 0 && ` with room for up to ${num(m.advice.scu)} SCU`, m.advice.box > 0 && `, in boxes of up to ${m.advice.box} SCU`),
      m.advice.examples.length > 0 && table([["Cheapest that fit", (s) => s.name], ["Crew", (s) => s.crew || "Unknown", 1], ["Cargo, SCU", (s) => num(s.scu || 0), 1], ["Price, aUEC", (s) => num(s.price), 1]], m.advice.examples),
      h("p", { class: "small soft" }, "SCHIT works this out from the briefing, the danger rating, the enemies in the game files and the cargo. The game doesn't state it, so treat it as a starting point.", m.advice.box > 0 && " It doesn't check that the biggest boxes fit in the hold.")],
    h("h2", {}, "Blueprints it can award"),
    table([["Blueprint", (b) => link("blueprint", b.id, b.name)], ["Makes", (b) => b.type_label || "Unknown"], ["Drop chance", (b) => pct(b.chance == null ? null : b.chance * 100), 1]], m.blueprints),
    m.variants.length > 1 && [h("h2", {}, "Other versions of this mission"),
      table([["Version", (v) => (v.id === m.id ? "This one" : link("mission", v.id, "Open"))], ["Starting rank", (v) => v.min_rank || "Any"], ["Reputation", (v) => (v.reputation == null ? "Unknown" : num(v.reputation)), 1], ["Blueprints", (v) => num(v.blueprints), 1]], m.variants)],
    m.description && [h("h2", {}, "Briefing"), h("p", { class: "story" }, m.description)]);
}

async function ores() {
  const { items } = await api("ores");
  return h("div", {}, h("h1", {}, "Ores"),
    h("p", { class: "soft" }, "The scan signature is the number your ship shows for a single rock. A cluster shows a multiple of it, so 6,340 is two Quantainium rocks at 3,170."),
    table([
      ["Ore", (o) => link("ore", o.id, o.name)], ["Rarity", (o) => cap(o.tier) || "Not rated"], ["Mine by", (o) => o.methods || "Unknown"],
      ["Scan signature", (o) => (o.signatures ? o.signatures.split(",").map(num).join(" or ") : "Unknown"), 1],
      ["Systems", (o) => (o.systems ? o.systems.split(",").join(", ") : "No location in the data")], ["Best share", (o) => (o.best == null ? "Unknown" : pct(o.best)), 1],
      ["Used in", (o) => (o.blueprints ? h("a", { href: `#/blueprints?ingredient=${encodeURIComponent(o.name)}` }, plural(o.blueprints, "blueprint")) : "Nothing"), 1],
    ], items));
}

const cluster = (d) => (d.cluster_min == null ? "Unknown" : d.cluster_min === d.cluster_max ? `${d.cluster_min}` : `${d.cluster_min} to ${d.cluster_max}`);
const content = (d) => (d.content_min == null ? "Unknown" : `${pct(d.content_min)} to ${pct(d.content_max)}`);

async function ore(id) {
  const o = await api(`ore/${encodeURIComponent(id)}`);
  const own = o.deposits.filter((d) => d.main), trace = o.deposits.filter((d) => !d.main);
  const where = (d) => h("span", {}, link("place", d.place, d.place), d.sites > 1 ? ` (${d.sites} sites)` : "");
  return h("div", {}, h("h1", {}, o.name), h("p", { class: "soft" }, o.description),
    h("dl", { class: "facts" }, fact("Rarity", cap(o.tier)), fact("Mine by", o.methods), fact("Instability", o.instability != null && num(o.instability)), fact("Resistance", o.resistance != null && pct(o.resistance * 100)),
      fact("Used in", o.blueprints ? h("a", { href: `#/blueprints?ingredient=${encodeURIComponent(o.name)}` }, plural(o.blueprints, "blueprint")) : "No blueprints"), o.refinable && fact("Refining", h("a", { href: `#/refine?ore=${encodeURIComponent(o.name)}` }, "Compare refineries")), fact("Source data", outside(o.url, "Star Citizen Wiki"))),
    h("h2", {}, "Where to mine it"),
    own.length ? table([
      ["Place", where], ["System", (d) => d.system], ["Around", (d) => d.parent || ""], ["Mine by", (d) => d.method],
      ["Share of rocks", (d) => pct(d.share_pct), 1], ["Scan signature", (d) => (d.signature ? num(d.signature) : "Unknown"), 1], ["Rocks together", cluster, 1], ["Ore in the rock", content, 1],
    ], own) : h("p", {}, "The game data has no mining location for this material."),
    trace.length > 0 && h("details", {}, h("summary", {}, `Also a minor part of other rocks in ${plural(new Set(trace.map((d) => d.place)).size, "place")}`),
      table([["Place", where], ["System", (d) => d.system], ["Rock", (d) => d.rock], ["Share of rocks", (d) => pct(d.share_pct), 1], ["Ore in the rock", content, 1]], trace)));
}

async function place(name) {
  const p = await api(`place/${encodeURIComponent(name)}`);
  const own = p.ores.filter((d) => d.main), trace = p.ores.filter((d) => !d.main);
  return h("div", {}, h("h1", {}, p.name),
    h("p", { class: "soft" }, [p.system, p.parent && p.parent !== p.system ? `near ${p.parent}` : null, p.sites > 1 && `${p.sites} sites`].filter(Boolean).join(", ")),
    p.field && h("p", {}, h("a", { href: `#/maps/${p.field}` }, "Open the map and directions")),
    p.name === "Numbered mining bases" && h("p", {}, "These asteroid bases use the same ore table as the Aaron Halo, but they sit near the planets' orbits, not in the belt."),
    ["Ship", "Vehicle", "Hand"].filter((m) => own.some((d) => d.method === m)).map((method) => [
      h("h2", {}, { Ship: "Ship mining", Vehicle: "Vehicle mining", Hand: "Hand mining" }[method]),
      table([["Ore", (d) => link("ore", d.ore, d.name)], ["Rarity", (d) => cap(d.tier) || "Not rated"], ["Share of rocks", (d) => pct(d.share_pct), 1],
        ["Scan signature", (d) => (d.signature ? num(d.signature) : "Unknown"), 1], ["Rocks together", cluster, 1], ["Ore in the rock", content, 1]], own.filter((d) => d.method === method))]),
    trace.length > 0 && h("details", {}, h("summary", {}, "Smaller amounts inside other rocks"),
      table([["Ore", (d) => link("ore", d.ore, d.name)], ["Rock", (d) => d.rock], ["Ore in the rock", content, 1]], trace)));
}


function ago(seconds) {
  const hours = (Date.now() / 1000 - seconds) / 3600;
  return hours < 1 ? "Under an hour" : hours < 48 ? plural(Math.round(hours), "hour") : plural(Math.round(hours / 24), "day");
}

async function trade({ system, ...args }) {
  if (system) args = { from: `system:${system}`, to: `system:${system}`, ...args }; // links saved from before "Sell at" replaced "Stay in"
  const t = await api("trade", args);
  const ends = (c) => [["", "Anywhere"], ["Solar systems", c.systems.map((s) => [`system:${s}`, `All of ${s}`])], ["Planets, with their moons and stations", c.planets.map((p) => [p.id, `${p.system}: around ${p.name}`])],
    ...c.systems.map((s) => [`Places in ${s}`, c.places.filter((p) => p.system === s).map((p) => [p.id, p.name])])];
  const stop = (s) => h("span", {}, spot(s), h("span", { class: "soft small under" }, `${num(s.price)} each, ${s.near === s.name ? s.system : `${s.near}, ${s.system}`}`));
  const why = { ship: "Ship is full", stock: "All they stock", demand: "All they'll take", budget: "All you can afford" };
  return h("div", {}, h("h1", {}, "Trade routes and earnings"),
    filters("trade", args, [
      ["cargo", "Cargo, by name or type", { list: t.cargo }],
      ["ship", "Ship", [["", "Any ship"], ...t.ships.map((s) => [String(s.id), `${s.name} (${num(s.scu)} SCU)`])]], ["scu", "Cargo space, SCU"], ["budget", "Budget, aUEC"],
      ["from", "Buy at", ends(t.starts)], ["to", "Sell at", ends(t.ends)],
      ["minutes", "Minutes landing and loading"], ["sort", "Best by", [["", "Profit per hour"], ["run", "Profit per run"]]], ["law", "Law", [["", "Anywhere"], ["yes", "Lawful: UEE places"], ["no", "Lawless: no UEE law"]]], ["legal", "Legal goods only", "check"]]),
    h("p", { class: "small soft kinds" }, "Only trade at (tick none for everywhere):"),
    filters("trade", args, [["city", "Cities", "check"], ["lagrange", "Lagrange stations", "check"], ["orbit", "Other stations", "check"], ["surface", "Planet and moon surfaces", "check"]]),
    h("p", { class: "soft" }, `For ${num(t.scu)} SCU, with ${num(t.minutes)} minutes of landing and loading per trip`,
      t.speed_known ? ". " : " and a typical quantum drive. ", t.total > t.items.length ? `The best ${t.items.length} of ${plural(t.total, "route")}.` : `${plural(t.total, "route")}.`),
    t.error && h("p", { class: "warn" }, `The last price update failed, so these are from ${new Date(t.priced * 1000).toLocaleString()}.`),
    t.items.length > 0 ? table([
      ["Cargo", (r) => h("span", {}, r.goods, r.illegal && h("span", { class: "warn small under" }, "Illegal"), loader(r))], ["Buy at", (r) => stop(r.from)], ["Sell at", (r) => stop(r.to)],
      ["Load", (r) => h("span", {}, `${num(r.scu)} SCU`, h("span", { class: "soft small under" }, why[r.limit])), 1], ["Cost", (r) => num(r.cost), 1],
      ["Profit per run", (r) => h("strong", {}, num(r.profit)), 1], ["Profit per hour", (r) => (r.hour == null ? "Unknown" : num(r.hour)), 1],
      ["Distance", (r) => (r.distance == null ? "Unknown" : r.distance ? `${num(r.distance)} Gm` : "Same area"), 1],
      ["Buyer's demand", (r) => (r.demand_known ? "Reported" : "Not reported")], ["Price seen", (r) => `${ago(r.seen)} ago`],
    ], t.items) : h("p", {}, args.cargo && `Nothing profitable matches “${args.cargo}”. `, !args.cargo && "No profitable route fits. ", "Try a bigger budget, a wider area, or fewer limits."),
    h("details", {}, h("summary", {}, "How this is worked out"),
      h("p", {}, "Prices and stock are reported by players, so check the terminal before you spend everything. Prices nobody has confirmed for 30 days are left out."),
      h("p", {}, "Each cargo is listed once per seller, with its best buyer. Search for a cargo to see every buyer."),
      h("p", {}, "Profit per hour counts flying back empty for another load, and assumes the seller has restocked by then. Quantum time uses the ship's standard drive. It leaves out fuel, jump tunnels, refuelling and trouble."),
      h("p", {}, "It doesn't check whether your ship can land there or which container sizes it takes."),
      h("p", {}, "Lawful means UEX lists the place under the United Empire of Earth. That includes the gateways in Pyro, and leaves out outlaw places in Stanton such as Grim HEX.")));
}

export const spot = (s) => (s.spot ? link("location", s.spot, s.name) : s.name);
const ties = (rows) => rows.filter((s) => s.profit === rows[0].profit && s.scu === rows[0].scu).length - 1;
const signed = (n) => (n > 0 ? `+${n}%` : n < 0 ? `\u2212${-n}%` : "0%");
const listed = (names) => names.slice(0, -1).join(", ") + (names.length > 1 ? " and " : "") + names.at(-1);
const roughly = (minutes) => time(Math.max(60, Math.round(minutes) * 60));

/* What the choice of method means for this load, then what holds for any job. */
function advice(r) {
  const [dinyx, , pyro] = r.methods, xcr = r.methods.at(-1), name = (m) => h("strong", {}, m.name);
  const wait = (m) => (m.minutes == null ? "" : ` in about ${roughly(m.minutes)}`);
  const extra = pyro.fee == null ? "six times the fee" : `${num(pyro.fee - dinyx.fee)} aUEC more in fees`;
  const lost = dinyx.sale && xcr.sale ? `, worth ${num(dinyx.sale.value - xcr.sale.value)} aUEC` : "";
  return [h("h2", {}, "Which method to pick"), h("ul", {},
    h("li", {}, "Can leave it: ", name(dinyx), `. It keeps the most ore for the lowest fee${wait(dinyx)}.`),
    h("li", {}, "Want it soon: ", name(pyro), `. You get the same ore in a sixth of the time${pyro.minutes == null ? "" : ` (about ${roughly(pyro.minutes)})`}, for ${extra}.`),
    h("li", {}, "In a real hurry: ", name(xcr), `. It's the fastest${wait(xcr)}, but you give up ${num(+(dinyx.scu - xcr.scu).toFixed(2))} SCU${lost}.`)),
  h("h2", {}, "Setting up the job"), h("ul", {},
    h("li", {}, "Put everything in one order. Each order has a fixed wait built in, so one big one finishes sooner than several small ones. Mixing ores doesn't change the yield or the fee."),
    h("li", {}, "With a mixed load, go where your most valuable ore gets the best bonus."),
    h("li", {}, "Get a quote for two or three methods before you confirm, and go by its time. The game's speed labels mislead: “slightly slow” Kazen Winnowing beats “moderate” Electrostarolysis."),
    h("li", {}, "Don't avoid a busy station. A full one gave the same fee and time."),
    h("li", {}, "Jobs run in real time while you're logged out, so start long ones before you log off."),
    h("li", {}, "Collect at the same station. The ore comes in 4 SCU boxes plus smaller ones for the remainder, so bring a ship with room for them."))];
}

async function refine(args) {
  const r = await api("refine", args), { job } = r, best = r.stations[0];
  const feeKnown = job.fee != null, timeKnown = job.minutes != null, profit = feeKnown ? "Profit" : "Sale, before the fee";
  const from = { quote: "from your quote", estimate: "estimated" };
  const scu = (n) => `${num(n)} SCU`;
  const sold = (s) => (s ? h("span", {}, spot(s), h("span", { class: "soft small under" }, `${num(s.price)} each, ${s.system}${s.distance ? `, ${num(Math.round(s.distance))} Gm away` : ""}`),
    s.short && h("span", { class: "warn small under" }, `They'll take ${scu(s.scu)}`)) : "No recent buyer");
  const money = (x) => (x.profit == null ? "Unknown" : h("strong", {}, num(x.profit)));
  return h("div", {}, h("h1", {}, "Refinery calculator"),
    filters("refine", args, [
      ["ore", "Ore", r.ores.map((o) => [o === "Quantainium" ? "" : o, o])], ["scu", "Raw ore, SCU"],
      ["method", "Method", r.methods.map((m, i) => [i ? m.name : "", m.name])], ["system", "Refine in", any(["Stanton", "Pyro", "Nyx"])],
      ["minutes", "Dinyx quote: minutes"], ["fee", "Dinyx quote: fee, aUEC"]], { ore: ["minutes", "fee"], scu: ["minutes", "fee"] }),
    r.error && h("p", { class: "warn" }, `The last price update failed, so these are from ${new Date(r.priced * 1000).toLocaleString()}.`),
    best && h("p", {}, `Best for ${scu(r.scu)} of raw ${r.ore}: `, h("strong", {}, `${best.name}, ${best.system}`), `. You get ${scu(best.scu)} back`,
      best.sale ? `, worth ${num(best.sale.value)} aUEC at ${best.sale.name}.` : ". Nobody has reported a buyer for it in the last 30 days.",
      ties(r.stations) > 0 && ` ${plural(ties(r.stations), "other station")} would do as well; the shortest haul to the buyer is first.`),
    h("p", { class: "soft" }, `${r.method}: `,
      timeKnown ? `about ${roughly(job.minutes)} (${from[job.minutes_from]})` : "time not measured for this ore", ", ",
      feeKnown ? `fee about ${num(job.fee)} aUEC (${from[job.fee_from]}). ` : "fee not measured for this ore. ",
      (!feeKnown || !timeKnown) && "Get a Dinyx Solventation quote at any refinery terminal and enter it above to fill in the rest."),
    r.raw && h("p", { class: "soft" }, `Sold raw at ${r.raw.name}, ${r.raw.system}, the load would fetch ${num(r.raw.value)} aUEC.`),
    h("h2", {}, "Stations"),
    r.stations.length > 0 && table([
      ["Refinery", (s) => h("span", {}, spot(s), h("span", { class: "soft small under" }, s.near === s.name ? s.system : `${s.near}, ${s.system}`))],
      ["Bonus", (s) => (s.bonus == null ? h("span", { class: "soft" }, "None reported") : h("span", { class: s.bonus > 0 ? "good" : s.bonus < 0 ? "warn" : null }, signed(s.bonus))), 1],
      ["You get", (s) => scu(s.scu), 1], ["Best buyer", (s) => sold(s.sale)], [profit, money, 1],
      ["Bonus seen", (s) => (s.seen ? `${ago(s.seen)} ago` : "")],
    ], r.stations),
    best && [h("h2", {}, `Methods at ${best.name}`),
      table([
        ["Method", (m) => (m.name === r.method ? h("strong", {}, m.name) : m.name)], ["Base yield", (m) => `${+(m.yield * 100).toFixed(2)}%`, 1], ["You get", (m) => scu(m.scu), 1],
        ["Time", (m) => (m.minutes == null ? (m.times === 1 ? "Fastest" : `${m.times}× the fastest`) : roughly(m.minutes)), 1],
        ["Fee", (m) => (m.fee == null ? (m.fees === 1 ? "Cheapest" : `${m.fees}× the cheapest`) : num(m.fee)), 1], [profit, money, 1], ["Good for", (m) => m.use],
      ], r.methods), advice(r)],
    h("details", {}, h("summary", {}, "How this is worked out"),
      h("p", {}, "What you get back is the raw amount × the method's base yield × the station's bonus. The base yields agree in two places: the ", outside(r.sources[1].url, "Star Citizen Wiki"), " and ",
        outside(r.sources[0].url, "Stanton Beacon"), `, who read real quotes in the game (${r.sources[0].measured}). `,
        r.yield_measured ? `${r.ore} was one of the ores they measured.` : `${r.ore} wasn't one of the ores they measured, so check the terminal's quote. One ore they did measure, Pressurized Ice, gave less than the others.`),
      h("p", {}, `Fees were measured for ${listed(r.charged)}, and times for ${listed(r.timed)}. Times for other load sizes are scaled from Aluminum, the only one timed at several sizes, so treat them as rough. Every order has a fixed part, so one big order is quicker than several small ones. How busy the station is made no difference.`),
      h("p", {}, "The buyer is the best price in the refinery's own system, or anywhere if nobody there buys it. Bonuses and prices are reported by players to UEX. Where nobody has reported a bonus, it counts as 0%. Hauling time and fuel aren't included.")));
}

const around = (p) => [...new Set([...p.around, p.system])].join(", ");

async function locations(args) {
  const data = await api("locations", args);
  return h("div", {}, h("h1", {}, "Locations"),
    filters("locations", args, [["q", "Place, moon, shop or service"], ["area", "Kind of place", [["", "Any"], ...Object.entries(data.areas)]], ["service", "Has", [["", "Anything"], ...Object.entries(data.services)]], ["system", "System", any(["Stanton", "Pyro", "Nyx"])]]),
    h("p", { class: "soft" }, plural(data.total, "location")),
    data.items.length ? table([
      ["Location", (p) => h("span", {}, link("location", p.id, p.name), h("span", { class: "soft small under" }, `${p.kind}, ${around(p)}`))],
      ["Has", (p) => p.has.map((s) => data.services[s]).join(", ") || "Nothing reported"],
    ], data.items) : h("p", {}, "Nothing matches. Try fewer words, or part of the name."), pager("locations", args, data));
}

async function location_(id) {
  const p = await api(`location/${encodeURIComponent(id)}`);
  const vehicles = (ground) => {
    const rows = {};
    for (const v of p.vehicles.filter((v) => v.ground === ground)) (rows[v.name] ||= { name: v.name })[v.how] ??= v.price;
    return Object.values(rows);
  };
  const cars = [["Name", (v) => v.name], ["Buy, aUEC", (v) => (v.buy ? num(v.buy) : ""), 1], ["Rent for a day, aUEC", (v) => (v.rent ? num(v.rent) : ""), 1]];
  const lots = (title, rows) => rows.length > 0 && [h("h2", {}, title), table(cars, rows)];
  return h("div", {}, h("h1", {}, p.name),
    h("dl", { class: "facts" }, fact("Kind", p.kind), fact("Where", around(p)), fact("Landing pads", p.pads.join(", ")), fact("Armistice zone", p.armistice ? "Yes" : "Not reported"),
      fact("Last updated", p.seen ? `${ago(p.seen)} ago` : null)),
    h("h2", {}, "What it has"),
    p.has.length ? h("ul", {}, p.has.map((s) => h("li", {}, p.services[s]))) : h("p", {}, "Nobody has reported any services here."),
    p.bonuses.length > 0 && [h("h2", {}, "Refinery bonuses"), table([["Ore", (b) => h("a", { href: `#/refine?ore=${encodeURIComponent(b.ore)}` }, b.ore)], ["Bonus", (b) => signed(b.value), 1]], p.bonuses)],
    lots("Ground vehicles", vehicles(true)), lots("Ships", vehicles(false)),
    p.goods.length > 0 && [h("h2", {}, "Trade goods"), table([["Goods", (g) => g.name], ["You buy at", (g) => (g.buy ? num(g.buy) : ""), 1], ["You sell at", (g) => (g.sell ? num(g.sell) : ""), 1], ["Price seen", (g) => `${ago(g.seen)} ago`]], p.goods)],
    p.shops.length > 0 && [h("h2", {}, "Shops and terminals"), h("ul", {}, p.shops.map((s) => h("li", {}, s.name)))],
    h("p", { class: "small soft" }, "Reported by players to UEX, so something missing here may just not have been reported."));
}

/* ---- routing ---- */

const PAGES = { "": home, search: home, blueprints, blueprint, missions, mission, ores, ore, place, trade, refine, locations, location: location_, live: showLive, log: showLog, maps: showMaps, starmap: showStarmap };

function where() {
  const [path, query] = location.hash.replace(/^#\/?/, "").split("?");
  const [page, ...rest] = path.split("/");
  return { page, id: decodeURIComponent(rest.join("/")), args: Object.fromEntries(new URLSearchParams(query || "")) };
}

/* The Trade tab goes back to your last search, until this browser tab closes. On the Trade page itself it starts a new one. */
const tabs = [...document.querySelectorAll("nav a")].map((a) => [a, a.getAttribute("href")]);
let search = "";
try { search = sessionStorage.getItem("schit-trade") || ""; } catch { /* private window: lasts until the page reloads */ }

async function show() {
  const mine = ++turn, { page, id, args } = where();
  const focus = document.activeElement?.id, at = document.activeElement?.selectionStart;
  const section = { blueprint: "blueprints", mission: "missions", ore: "ores", place: "ores", location: "locations" }[page] || page;
  if (page === "trade") {
    search = location.hash;
    try { sessionStorage.setItem("schit-trade", search); } catch { /* as above */ }
  }
  for (const [a, home] of tabs) {
    if (home === `#/${section}`) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    if (home === "#/trade") a.setAttribute("href", page === "trade" ? home : search || home);
  }
  if (page !== "search" && document.activeElement !== box) box.value = "";
  if (page === "search" && document.activeElement !== box) box.value = args.q || "";
  let view;
  try {
    const run = PAGES[page];
    if (!run) throw new Error("There is no page here.");
    view = await (page === "maps" ? run(id, args) : id ? run(id) : run(args));
  } catch (e) {
    view = h("div", {}, h("h1", {}, "Can’t show this"), h("p", {}, e.message), h("p", {}, h("a", { href: "#/" }, "Back to search")));
  }
  if (mine !== turn) return;
  main.replaceChildren(view);
  const title = view.querySelector("h1")?.textContent;
  document.title = page && title ? `${title} | SCHIT` : `SCHIT | ${NAME}`;
  if (focus?.startsWith("f-")) { // typing in a filter redraws the page, so keep the cursor there
    const el = document.getElementById(focus);
    el?.focus();
    if (at != null) el?.setSelectionRange?.(at, at);
  }
}

let typing;
box.addEventListener("input", () => {
  clearTimeout(typing);
  typing = setTimeout(() => {
    const next = `#/search?q=${encodeURIComponent(box.value)}`;
    if (where().page === "search") { history.replaceState(null, "", next); show(); } else location.hash = next;
  }, 180);
});
document.getElementById("find").addEventListener("submit", (e) => { e.preventDefault(); });
addEventListener("hashchange", () => { if (!document.activeElement?.id) scrollTo(0, 0); show(); });

/* ---- sync state ---- */

async function status() {
  const before = info?.meta?.synced;
  try { info = await api("status"); } catch { setTimeout(status, 10000); return; }
  const { sync, meta } = info, bar = document.getElementById("sync"), first = !meta.version;
  bar.hidden = !sync.running && !sync.error;
  bar.textContent = sync.error ? `The last update failed, ${first ? "so there is no data yet" : "so you are seeing the previous data"}. It will try again within 15 minutes. (${sync.error})` :
    `${first ? "First download of game data" : "Updating game data"}: ${sync.stage || "starting"}${sync.total > 5 ? `, ${num(sync.done)} of ${num(sync.total)}` : ""}.`;
  document.getElementById("foot").replaceChildren(
    h("p", {}, meta.version ? `Game version ${meta.version}, downloaded ${new Date(meta.synced * 1000).toLocaleDateString()}. ` : "",
      h("button", { disabled: sync.running, onclick: async (e) => { e.target.disabled = true; await fetch("/api/sync", { method: "POST", headers: { "X-SCHIT": "1" } }); setTimeout(status, 500); } }, "Update now")),
    h("p", {}, `SCHIT is the ${NAME}.`),
    h("p", {}, "Data from the ", outside("https://api.star-citizen.wiki", "Star Citizen Wiki API"), ". Trade prices and refinery bonuses from ", outside("https://uexcorp.space", "UEX"), ". Refining quotes measured by ", outside("https://stanton-beacon.com/en/calculadora-refino.html", "Stanton Beacon"), ". Belt survey by CaptSheppard at ",
      outside("https://cstone.space/resources/knowledge-base/65-aaron-halo-detailed-shape-and-density-survey", "Cornerstone"),
      "."),
    // The wording RSI's fan site rules ask for, with the link they require. Keep it as easy to see as the rest.
    h("p", {}, "This is an unofficial Star Citizen fan site, not affiliated with the Cloud Imperium group of companies. All content on this site not authored by its host or users are property of their respective owners. The official site is ",
      outside("https://robertsspaceindustries.com", "robertsspaceindustries.com"), "."));
  if (before !== meta.synced) show();
  setTimeout(status, sync.running ? 2500 : 60000);
}

status().then(() => turn || show());
