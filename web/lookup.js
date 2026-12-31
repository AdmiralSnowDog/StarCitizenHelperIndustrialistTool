import { h, api, num, link } from "/app.js";

/* Look up a ship by name, next to the one you fly, or open a player's public RSI page. You type both: the game doesn't say who you target,
   and SCHIT neither reads nor keeps anything about other players. */
const HANDLE = /^[A-Za-z0-9_-]{2,60}$/;
const simple = (text) => text.toLowerCase().replace(/[^a-z0-9]/g, "");
const BARS = [["Hull", "hull"], ["Shields", "shield"], ["Pilot's guns", "guns", " damage a second"], ["Combat speed", "scm", " m/s"], ["Top speed", "top", " m/s"], ["Cargo", "scu", " SCU"]];

function compare(ship, own) {
  const bar = (value, most, mine) => { const el = h("i", { class: mine && "mine" }); el.style.width = `${most ? (100 * (value || 0)) / most : 0}%`; return h("span", { class: "bar", "aria-hidden": "true" }, el); };
  const said = (value, unit = "") => (value == null ? "Not listed" : `${num(Math.round(value))}${unit}`);
  return h("dl", { class: "versus" }, BARS.map(([name, key, unit]) => { const most = Math.max(ship[key] || 0, own?.[key] || 0);
    return h("div", {}, h("dt", {}, name), h("dd", {}, h("b", {}, said(ship[key], unit)), own && [bar(ship[key], most), bar(own[key], most, true), h("span", {}, `Yours: ${said(own[key], unit)}`)])); }));
}

/* How the shield is split up. A bubble is one strength for every direction. */
const COVER = { Bubble: "one bubble, the same all round", Quadrant: "four sides: front, back, left and right" };
const cover = (ship) => COVER[ship.cover] || ship.cover;

const deal = (word, d) => d && h("p", {}, `${word} from ${num(d.price)} aUEC at `, link("location", d.id, d.place));

export function lookup() {
  let ships = null, asking = null, flown = "", picked = null;
  const matches = h("div", { class: "matches" }), card = h("div", {}), note = h("p", { role: "status" }), wrong = h("p", { class: "warn", role: "alert" });
  const typed = h("input", { type: "search", autocomplete: "off", placeholder: "Such as Cutlass", oninput: () => { picked = null; find(); }, onfocus: () => load() });
  const player = h("input", { autocomplete: "off", autocapitalize: "off", spellcheck: "false", placeholder: "Exact handle", oninput: () => { wrong.textContent = ""; } });

  const load = () => (asking ||= api("vehicles").then((a) => { ships = a.items; note.textContent = ""; find(); }).catch((e) => { asking = null; note.textContent = e.message; }));
  const show = (ship) => {
    picked = ship; typed.value = ship.name; matches.replaceChildren(); note.textContent = "";
    const own = ships.find((s) => s.game === flown), same = own?.id === ship.id;
    const about = [ship.maker, ship.role, ship.crew && `Crew of ${ship.crew}`, ship.length && `${num(Math.round(ship.length))} m long`, ship.missiles > 0 && `${num(ship.missiles)} missiles`].filter(Boolean);
    card.replaceChildren(...[h("h3", {}, ship.name), h("p", { class: "soft" }, about.join(" · ")), compare(ship, same ? null : own), ship.cover && h("p", {}, h("strong", {}, "Shield type: "), cover(ship), !same && own?.cover && `. Yours: ${cover(own)}`), deal("Buy", ship.buy), deal("Rent", ship.rent),
      h("p", { class: "small soft" }, `Figures are for the stock ship${own && !same ? `, next to a stock ${own.name}` : ""}. The one you meet may be fitted differently.`)].filter(Boolean));
  };
  const find = () => {
    const want = simple(typed.value);
    if (!ships) { if (want) load(); return; }
    if (picked) return;
    card.replaceChildren();
    // Names that start with it first, then the plainest version of a ship before its special editions.
    const found = want ? ships.filter((s) => simple(s.maker + s.name).includes(want) || simple(s.game).includes(want)).sort((a, b) => simple(b.name).startsWith(want) - simple(a.name).startsWith(want) || a.name.length - b.name.length || a.name.localeCompare(b.name)) : [];
    matches.replaceChildren(...found.slice(0, 8).map((s) => h("button", { type: "button", onclick: () => show(s) }, s.name)));
    note.textContent = want && !found.length ? "No ship or vehicle by that name." : found.length > 8 ? `And ${num(found.length - 8)} more. Keep typing to narrow it down.` : "";
  };

  const shipForm = h("form", { class: "filters", onsubmit: (e) => { e.preventDefault(); matches.firstChild?.click(); } }, h("label", {}, "Ship or vehicle", typed));
  const playerForm = h("form", { class: "filters", onsubmit: (e) => {
    e.preventDefault();
    const handle = player.value.trim();
    if (!HANDLE.test(handle)) { wrong.textContent = "A handle has only letters, numbers, hyphens and underscores."; return; }
    wrong.textContent = "";
    window.open(`https://robertsspaceindustries.com/en/citizens/${encodeURIComponent(handle)}`, "_blank", "noopener,noreferrer");
  } }, h("label", {}, "Player's handle", player), h("button", {}, "Open their RSI page"));
  const el = h("section", { class: "lookup" }, h("h2", {}, "Look up a ship or player"), h("div", { class: "asks" }, shipForm, playerForm), wrong, matches, note, card);
  return { el, set(name) { if (name === flown) return; flown = name; if (picked) show(picked); } };
}
