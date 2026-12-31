import { h, num, link } from "/app.js";

const bar = (share) => { const el = h("i"); el.style.width = `${Math.min(100, share || 0)}%`; return el; }; // the page's security policy refuses style attributes

/* A place can have several rock fields. The same rock in more than one becomes a single card, with its best share. */
function merge(all) {
  const kinds = new Map();
  for (const r of all) {
    const key = `${r.id} ${r.signature}`, k = kinds.get(key);
    if (!k) kinds.set(key, { ...r, fields: 1 });
    else Object.assign(k, { fields: k.fields + 1, share: Math.max(k.share ?? 0, r.share ?? 0), least: Math.min(k.least ?? r.least, r.least ?? k.least), most: Math.max(k.most ?? r.most, r.most ?? k.most), also: [...new Set([...k.also, ...r.also])].sort() });
  }
  return [...kinds.values()].sort((a, b) => (b.share ?? 0) - (a.share ?? 0));
}

/* While you scan or mine: the rocks around you, and the number each one shows on the ship's scanner. */
export function rocks() {
  const title = h("h2", {}), hint = h("p", { class: "soft" }), cards = h("ul", { class: "rocks" }), answer = h("p", { role: "status" });
  const typed = h("input", { inputmode: "numeric", autocomplete: "off", placeholder: "Such as 8,450", oninput: () => match() });
  const search = h("div", { class: "filters" }, h("label", {}, "Number on your scanner", typed), answer);
  const el = h("section", { hidden: true }, title, hint, search, cards);
  let items = [];

  /* A cluster shows its rocks' number times how many there are. */
  const match = () => {
    const seen = Number(typed.value.replace(/\D/g, "")), found = items.map((r) => (seen && r.signature && seen % r.signature === 0 ? seen / r.signature : 0));
    // Several can divide evenly; the ones that come in clusters of that size are likelier.
    const usual = found.map((n, i) => n > 0 && (n === 1 || items[i].most == null || n <= items[i].most)), any = usual.some(Boolean);
    const hits = found.map((n, i) => (any ? usual[i] : n > 0));
    [...cards.children].forEach((card, i) => { card.className = hits[i] ? "hit" : seen && hits.some(Boolean) ? "miss" : ""; });
    answer.textContent = !seen ? "" : hits.some(Boolean) ? items.filter((_, i) => hits[i]).map((r) => { const n = found[items.indexOf(r)]; return `${n} ${r.name} ${n === 1 ? "rock" : "rocks"}`; }).join(", or ") : "No rock here matches that number.";
  };

  return { el, set(found) {
    el.hidden = !found;
    if (!found) return;
    items = merge(found.items);
    title.textContent = items.length ? `Rocks ${found.sure ? "around" : "in"} ${found.place}` : "Rocks around you";
    hint.textContent = !items.length ? "SCHIT has no mining data for this place." : found.sure ? "" : `The game doesn't say whether you're inside ${found.place}. These apply if you are.`;
    hint.hidden = !hint.textContent;
    search.hidden = !items.length;
    cards.replaceChildren(...items.map((r) => h("li", {}, h("strong", {}, link("ore", r.id, r.name)), h("b", {}, r.signature ? num(r.signature) : "Unknown"),
      h("span", { class: "bar", "aria-hidden": "true" }, bar(r.share)),
      h("span", {}, `${r.share == null ? "Unknown share" : `${r.fields > 1 ? "Up to " : ""}${+r.share.toFixed(1)}% of rocks`}${r.least == null ? "" : `, ${r.least === r.most ? r.least : `${r.least} to ${r.most}`} together`}`),
      r.also.length > 0 && h("span", {}, `Also holds ${r.also.join(", ")}`))));
    match();
  } };
}
