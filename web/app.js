import { showMaps } from "/maps.js";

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

export const num = (n) => Number(n).toLocaleString("en-US");
const pct = (n) => (n == null ? "Unknown" : `${+Number(n).toFixed(1)}%`);
const link = (kind, id, text) => h("a", { href: `#/${kind}/${encodeURIComponent(id)}` }, text);
const outside = (url, text) => (String(url).startsWith("https://") ? h("a", { href: url, rel: "noreferrer", target: "_blank" }, text) : null);
const fact = (name, value) => (value == null || value === "" ? null : h("div", {}, h("dt", {}, name), h("dd", {}, value)));
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const plural = (n, word) => `${num(n)} ${word}${n === 1 ? "" : "s"}`;

function time(seconds) {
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
        card("Blueprints", c.blueprint && `${num(c.blueprint)} recipes`, [["#/blueprints?source=mission", "Awarded by missions"], ["#/blueprints?source=default", "Unlocked from the start"], ["#/blueprints?type=Weapon+Mining", "Mining lasers"]]),
        card("Ores", c.ore && `${num(c.ore)} minable materials`, [["#/ores", "All ores and scan signatures"], ["#/place/Aaron%20Halo", "What the Aaron Halo holds"]]),
        card("Trade", "Routes and earnings", [["#/trade", "Best profit per hour"], ["#/trade?sort=run", "Best profit per run"], ["#/trade?legal=1", "Legal goods only"]]),
        card("Halo maps", "Density bands and quantum exits", [["#/maps/aaron-halo", "Aaron Halo, Stanton"], ["#/maps/glaciem-ring", "Glaciem Ring, Nyx"], ["#/maps/keeger-belt", "Keeger Belt, Nyx"]])));
  }
  const { groups } = await api("search", { q });
  const names = { ore: "Ores", place: "Mining places", blueprint: "Blueprints", mission: "Missions" };
  const more = { blueprint: "blueprints", mission: "missions" };
  return h("div", {}, h("h1", {}, `Results for “${q}”`),
    groups.length ? h("div", { class: "results" }, groups.map((g) => h("section", {}, h("h3", {}, names[g.kind]),
      h("ul", {}, g.items.map((i) => h("li", {}, h("a", { href: `#/${g.kind}/${encodeURIComponent(i.id)}` }, i.title, h("span", {}, i.body))))),
      g.total > g.items.length && more[g.kind] && h("p", { class: "small" }, h("a", { href: `#/${more[g.kind]}?q=${encodeURIComponent(q)}` }, "See all matches"))))) :
      h("p", {}, "Nothing matches. Try fewer letters, or part of the name."));
}

const card = (title, note, links) => h("section", {}, h("h2", {}, title), note && h("p", { class: "soft small" }, note),
  h("ul", {}, links.map(([href, text]) => h("li", {}, h("a", { href }, text)))));

function filters(route, args, fields) {
  const go = (changes) => {
    const next = Object.fromEntries(Object.entries({ ...args, page: "", ...changes }).filter(([, v]) => v));
    location.hash = `#/${route}${Object.keys(next).length ? `?${new URLSearchParams(next)}` : ""}`;
  };
  let wait;
  return h("div", { class: "filters" }, fields.map(([key, label, options]) => {
    if (options === "check") return h("label", { class: "check" }, h("input", { type: "checkbox", id: `f-${key}`, checked: args[key] === "1", onchange: (e) => go({ [key]: e.target.checked ? "1" : "" }) }), label);
    if (!options) return h("label", {}, label, h("input", { type: "search", id: `f-${key}`, value: args[key] || "", oninput: (e) => { clearTimeout(wait); wait = setTimeout(() => go({ [key]: e.target.value }), 250); } }));
    return h("label", {}, label, h("select", { id: `f-${key}`, onchange: (e) => go({ [key]: e.target.value }) },
      options.map(([value, text]) => h("option", { value, selected: (args[key] || "") === value }, text))));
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
const legal = (m) => (m.legal ? "Legal" : h("span", { class: "warn" }, "Illegal"));

async function blueprint(id) {
  const b = await api(`blueprint/${encodeURIComponent(id)}`);
  const live = b.missions.filter((m) => m.released), gone = b.missions.filter((m) => !m.released);
  const columns = [
    ["Mission", (m) => link("mission", m.id, m.title)], ["For", (m) => m.faction || "Unknown"], ["System", (m) => m.systems || "Not stated"],
    ["Starting rank", ranks], ["Law", legal], ["Drop chance", chance, 1]];
  return h("div", {}, h("h1", {}, b.name),
    h("dl", { class: "facts" }, fact("Makes", b.type_label), fact("Grade", b.grade), fact("Craft time", time(b.seconds)),
      fact("Dismantles into", b.dismantle.map(([n, s]) => `${n} ${amount({ scu: s })}`).join(", ")), fact("Source data", outside(b.url, "Star Citizen Wiki"))),
    h("h2", {}, "How to get the blueprint"),
    b.is_default ? h("p", { class: "good" }, "Unlocked from the start.") : null,
    live.length ? [table(columns, live), h("p", { class: "small soft" }, "Missions with the same title are one row. When the chance is a range, it depends on which version of the mission you get.")] :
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
  return h("div", {}, h("h1", {}, "Missions that award blueprints"),
    filters("missions", args, [["q", "Mission, giver or blueprint"], ["system", "System", any(["Stanton", "Pyro", "Nyx"])], ["scope", "Kind", any(info?.scopes)], ["all", "Include missions not in the game now", "check"]]),
    h("p", { class: "soft" }, plural(data.total, "mission")),
    data.items.length > 0 && table([
      ["Mission", (m) => link("mission", m.id, m.title)], ["For", (m) => m.faction || "Unknown"], ["Kind", (m) => m.scope || "Unknown"],
      ["System", (m) => m.systems || "Not stated"], ["Starting rank", ranks], ["Law", legal], ["Blueprints", (m) => num(m.blueprints), 1],
    ], data.items), pager("missions", args, data));
}

async function mission(id) {
  const m = await api(`mission/${encodeURIComponent(id)}`);
  return h("div", {}, h("h1", {}, m.title),
    !m.released && h("p", { class: "warn" }, "In the game files, but not available in the game now."),
    h("dl", { class: "facts" }, fact("Given by", m.giver || m.faction), fact("Kind", m.scope), fact("System", m.systems || "Not stated"), fact("Law", legal(m)),
      fact("Rank needed", m.min_rank && (m.max_rank && m.max_rank !== m.min_rank ? `${m.min_rank} to ${m.max_rank}` : m.min_rank)),
      fact("Reputation", m.reputation && `+${num(m.reputation)}`), fact("Time limit", m.minutes && `${Math.round(m.minutes)} min`),
      fact("Repeatable", m.once ? "Once only" : "Yes"), fact("Shareable", m.shareable ? "Yes" : "No"), fact("Source data", outside(m.url, "Star Citizen Wiki"))),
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
      fact("Used in", o.blueprints ? h("a", { href: `#/blueprints?ingredient=${encodeURIComponent(o.name)}` }, plural(o.blueprints, "blueprint")) : "No blueprints"), fact("Source data", outside(o.url, "Star Citizen Wiki"))),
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

async function trade(args) {
  const t = await api("trade", args);
  const stop = (s) => h("span", {}, s.name, h("span", { class: "soft small under" }, `${num(s.price)} each, ${s.near === s.name ? s.system : `${s.near}, ${s.system}`}`));
  const why = { ship: "Ship is full", stock: "All they stock", demand: "All they'll take", budget: "All you can afford" };
  return h("div", {}, h("h1", {}, "Trade routes and earnings"),
    filters("trade", args, [
      ["ship", "Ship", [["", "Any ship"], ...t.ships.map((s) => [String(s.id), `${s.name} (${num(s.scu)} SCU)`])]], ["scu", "Cargo space, SCU"], ["budget", "Budget, aUEC"],
      ["from", "Start at", [["", "Anywhere"], ...t.terminals.map((s) => [s.id, `${s.system}: ${s.name}`])]], ["system", "Stay in", any(["Stanton", "Pyro", "Nyx"])],
      ["minutes", "Minutes landing and loading"], ["sort", "Best by", [["", "Profit per hour"], ["run", "Profit per run"]]], ["legal", "Legal goods only", "check"]]),
    h("p", { class: "soft" }, `For ${num(t.scu)} SCU, with ${num(t.minutes)} minutes of landing and loading per trip`,
      t.speed_known ? ". " : " and a typical quantum drive. ", t.total > t.items.length ? `The best ${t.items.length} of ${plural(t.total, "route")}.` : `${plural(t.total, "route")}.`),
    t.error && h("p", { class: "warn" }, `The last price update failed, so these are from ${new Date(t.priced * 1000).toLocaleString()}.`),
    t.items.length > 0 ? table([
      ["Cargo", (r) => (r.illegal ? h("span", {}, r.goods, h("span", { class: "warn small under" }, "Illegal")) : r.goods)], ["Buy at", (r) => stop(r.from)], ["Sell at", (r) => stop(r.to)],
      ["Load", (r) => h("span", {}, `${num(r.scu)} SCU`, h("span", { class: "soft small under" }, why[r.limit])), 1], ["Cost", (r) => num(r.cost), 1],
      ["Profit per run", (r) => h("strong", {}, num(r.profit)), 1], ["Profit per hour", (r) => (r.hour == null ? "Unknown" : num(r.hour)), 1],
      ["Distance", (r) => (r.distance == null ? "Unknown" : r.distance ? `${num(r.distance)} Gm` : "Same area"), 1],
      ["Buyer's demand", (r) => (r.demand_known ? "Reported" : "Not reported")], ["Price seen", (r) => `${ago(r.seen)} ago`],
    ], t.items) : h("p", {}, "No profitable route fits. Try a bigger budget, or fewer limits."),
    h("details", {}, h("summary", {}, "How this is worked out"),
      h("p", {}, "Prices and stock are reported by players, so check the terminal before you spend everything. Prices nobody has confirmed for 30 days are left out."),
      h("p", {}, "Profit per hour counts flying back empty for another load, and assumes the seller has restocked by then. Quantum time uses the ship's standard drive. It leaves out fuel, jump tunnels, refuelling and trouble."),
      h("p", {}, "It doesn't check whether your ship can land there or which container sizes it takes.")));
}

/* ---- routing ---- */

const PAGES = { "": home, search: home, blueprints, blueprint, missions, mission, ores, ore, place, trade, maps: showMaps };

function where() {
  const [path, query] = location.hash.replace(/^#\/?/, "").split("?");
  const [page, ...rest] = path.split("/");
  return { page, id: decodeURIComponent(rest.join("/")), args: Object.fromEntries(new URLSearchParams(query || "")) };
}

async function show() {
  const mine = ++turn, { page, id, args } = where();
  const focus = document.activeElement?.id, at = document.activeElement?.selectionStart;
  const section = { blueprint: "blueprints", mission: "missions", ore: "ores", place: "ores" }[page] || page;
  document.querySelectorAll("nav a").forEach((a) => (a.getAttribute("href") === `#/${section}` ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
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
    h("p", {}, "Data from the ", outside("https://api.star-citizen.wiki", "Star Citizen Wiki API"), ". Trade prices from ", outside("https://uexcorp.space", "UEX"), ". Belt survey by CaptSheppard at ",
      outside("https://cstone.space/resources/knowledge-base/65-aaron-halo-detailed-shape-and-density-survey", "Cornerstone"),
      "."),
    // The wording RSI's fan site rules ask for, with the link they require. Keep it as easy to see as the rest.
    h("p", {}, "This is an unofficial Star Citizen fan site, not affiliated with the Cloud Imperium group of companies. All content on this site not authored by its host or users are property of their respective owners. The official site is ",
      outside("https://robertsspaceindustries.com", "robertsspaceindustries.com"), "."));
  if (before !== meta.synced) show();
  setTimeout(status, sync.running ? 2500 : 60000);
}

status().then(() => turn || show());
