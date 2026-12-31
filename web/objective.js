import { h, num, link, send } from "/app.js";

/* A trade route picked on the Trade page, followed on the Live page. The server works out how far along it is. */
export const loader = (r) => h("button", { type: "button", class: "load", onclick: async (e) => {
  const button = e.currentTarget;
  button.disabled = true;
  try { await send("route", { goods: r.goods_id, from: r.from.id, to: r.to.id, scu: r.scu }); location.hash = "#/live"; }
  catch (err) { button.disabled = false; button.textContent = err.message; }
} }, "Load in Live");

export function objective(refresh) {
  const el = h("section", { class: "run", hidden: true }), wrong = h("p", { class: "warn", role: "alert" });
  let shown = "";
  const button = (text, body) => h("button", { type: "button", onclick: async () => {
    wrong.textContent = "";
    try { await send("route", body); await refresh(); } catch (e) { wrong.textContent = e.message; }
  } }, text);
  const spot = (p) => (p.spot ? link("location", p.spot, p.name) : p.name);
  const away = (r) => (r.here ? h("strong", { class: "good" }, "You're here") : r.distance ? `${num(Math.round(r.distance))} Gm away` : r.distance === 0 ? "In this area" : null);

  return { el, set(r, balance, tablet) {
    const now = JSON.stringify([r, r?.stage === 0 && balance, tablet]);
    if (now === shown) return;
    shown = now;
    el.hidden = !r;
    if (!r) return;
    const income = r.scu * r.sell, afford = Math.floor(balance / r.buy);
    const step = (n, name, ...body) => h("li", { class: r.stage > n ? "done" : r.stage === n ? "now" : "", "aria-current": r.stage === n ? "step" : null }, h("strong", {}, r.stage > n ? `${name}: done` : name), h("div", {}, ...body), r.stage === n && h("div", { class: "soft" }, away(r)));
    const paid = r.spent > 0 && r.got > 0;
    el.replaceChildren(...[
      h("div", { class: "link" }, h("h2", {}, `Trade run: ${r.name}`), !tablet && [r.stage === 0 && button("I've bought it", { stage: 1 }), r.stage === 1 && button("I've sold it", { stage: 2 }), r.stage > 0 && button(r.stage > 1 ? "Run it again" : "Start over", { stage: 0 }), button("Clear", { clear: true })]),
      h("ol", {}, step(0, "Buy", `${num(r.scu)} SCU at `, spot(r.from), `, about ${num(r.cost)} aUEC`), step(1, "Sell", "At ", spot(r.to), `, for about ${num(income)} aUEC`),
        h("li", { class: r.stage > 1 ? "now" : "" }, h("strong", {}, r.stage > 1 ? "Run complete" : "Profit"), h("div", { class: r.stage > 1 ? "good" : null }, paid && r.stage > 1 ? `${r.got >= r.spent ? "+" : "−"}${num(Math.abs(r.got - r.spent))} aUEC` : `About ${num(income - r.cost)} aUEC`),
          paid && r.stage > 1 && h("div", { class: "soft" }, `Paid ${num(r.spent)}, got ${num(r.got)}`))),
      r.stage === 0 && balance > 0 && balance < r.cost && h("p", { class: "warn" }, `You can afford about ${num(afford)} SCU of it right now.`),
      wrong].filter(Boolean));
  } };
}
