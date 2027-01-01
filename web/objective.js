import { h, num, link, send, spot } from "/app.js";

/* Trade routes picked on the Trade page and mission cargo added by hand, followed on the Live page. The server works out how far along each one is and the best order of stops. */
export const loader = (r) => h("button", { type: "button", class: "load", onclick: async (e) => {
  const button = e.currentTarget;
  button.disabled = true;
  try { await send("route", { goods: r.goods_id, from: r.from.id, to: r.to.id, scu: r.scu }); location.hash = "#/live"; }
  catch (err) { button.disabled = false; button.textContent = err.message; }
} }, "Load in Live");

/* A section that folds away. This browser remembers which ones are closed. */
export function fold(name, title, ...body) {
  const key = `schit-fold-${name}`, extra = h("span", { class: "soft" });
  let open = true;
  try { open = localStorage.getItem(key) !== "closed"; } catch { /* private window: starts open */ }
  const el = h("details", { class: "fold", open, ontoggle: () => { try { localStorage.setItem(key, el.open ? "open" : "closed"); } catch { /* lasts until the tab closes */ } } }, h("summary", {}, h("h2", {}, title), extra), ...body);
  return { el, extra };
}

export function objective(refresh) {
  const wrong = h("p", { class: "warn", role: "alert" }), body = h("div", {}), places = h("datalist", { id: "run-places" });
  let shown = "", listed = 0, editing = false, asked = false, last = [];
  const change = async (sent) => {
    wrong.textContent = "";
    try { await send("route", sent); shown = ""; await refresh(); return true; } catch (e) { wrong.textContent = e.message; return false; }
  };
  const field = (name, label, more) => h("label", {}, label, h("input", { name, autocomplete: "off", ...more }));
  const adder = h("details", { class: "adder" }, h("summary", {}, "Add mission cargo"),
    h("form", { class: "filters", onsubmit: async (e) => {
      e.preventDefault();
      const form = e.target, v = Object.fromEntries(new FormData(form));
      if (await change({ mission: v.mission, from: v.from, to: v.to, scu: Number(v.scu) })) { form.reset(); adder.open = asked = false; }
    } }, field("mission", "What", { required: true, maxlength: 60, placeholder: "Such as Quartz for Covalex" }), field("from", "Pick up at (empty if aboard)", { list: "run-places" }), field("to", "Deliver to", { list: "run-places", required: true }),
    field("scu", "SCU", { type: "number", min: 0, max: 100000, value: 0, required: true }), h("button", {}, "Add")),
    h("p", { class: "small soft" }, "The game only shares the contract you're tracking, so add other accepted missions here."), places);
  // Amounts, Remove and the rest stay out of the way until they're wanted: following a plan only needs the next step.
  const editor = (on) => { editing = on; edit.setAttribute("aria-pressed", String(on)); };
  const edit = h("button", { type: "button", "aria-pressed": "false", onclick: () => { editor(!editing); panel.set(...last); } }, "Edit plan");
  // With nothing planned the section stays out of sight, and this brings up its form.
  const add = h("button", { type: "button", class: "small", hidden: true, "aria-pressed": "false", onclick: () => {
    asked = !asked; panel.set(...last);
    if (asked) { el.open = adder.open = true; adder.querySelector("input").focus(); }
  } }, "Add mission cargo");
  const { el, extra } = fold("runs", "Route plan", body, wrong, h("div", { class: "tools" }, edit, adder));
  el.classList.add("run");
  el.hidden = true;

  const button = (text, sent, about) => h("button", { type: "button", "aria-label": about ? `${text}: ${about}` : null, onclick: () => change(sent) }, text);
  const signed = (n) => `${n < 0 ? "−" : "+"}${num(Math.abs(n))} aUEC`;
  const away = (stop, first, since) => (first && since && stop.distance != null ? `${num(Math.round(stop.distance))} Gm from ${since}` : stop.here ? h("strong", { class: "good" }, "You're here") : stop.distance ? `${num(Math.round(stop.distance))} Gm ${first ? "away" : "on"}` : stop.distance === 0 ? "In the same area" : "Distance not known");
  const amount = (a) => h("label", {}, h("input", { type: "number", min: 1, max: 100000, value: a.scu, "aria-label": `SCU of ${a.name}`, onchange: (e) => { const scu = Number(e.target.value); e.target.blur(); change({ id: a.id, scu }); } }), " SCU");

  const panel = { el, add, places(names) {
    if (names && names.length !== listed) { listed = names.length; places.replaceChildren(...names.map((value) => h("option", { value }))); }
  }, set(runs, now, tablet) {
    const balance = now?.balance || 0, contract = now?.contract, state = JSON.stringify([runs, balance, contract?.title, contract?.objective, tablet, editing, asked, !now]);
    last = [runs, now, tablet];
    // Leave the plan alone while an amount is being typed.
    if (state === shown || (body.contains(document.activeElement) && document.activeElement.tagName === "INPUT")) return;
    shown = state;
    const empty = !runs?.items.length && !(now && runs?.plan.stops.length);
    add.hidden = !runs || !now || !empty || tablet;
    if (add.hidden) asked = false;
    add.setAttribute("aria-pressed", String(asked));
    el.hidden = empty && !asked;
    if (el.hidden) return;
    adder.hidden = tablet;
    edit.hidden = tablet || !runs.items.length;
    if (edit.hidden) editor(false);
    const { items, plan } = runs, open = items.filter((r) => r.stage < 2), done = items.filter((r) => r.stage > 1);
    let purse = balance, short = null;
    const act = (a, stop, first) => {
      if (a.id === "contract") return h("div", { class: "act" }, h("span", {}, h("strong", {}, "Your contract: "), contract?.title, contract?.objective && h("span", { class: "soft under" }, contract.objective)));
      const run = items.find((r) => r.id === a.id), taken = run.stage === 1, mission = run.kind === "mission", words = mission ? ["Pick up ", "Deliver ", "Picked up", "Delivered"] : ["Buy ", "Sell ", "Bought", "Sold"];
      purse += a.buy ? -a.money : a.money;
      if (a.buy && balance > 0 && purse < 0 && !short) short = [stop.name, -purse];
      return h("div", { class: "act" }, h("span", {}, h("strong", {}, words[a.buy ? 0 : 1]), a.scu > 0 && (editing ? amount(a) : `${num(a.scu)} SCU`), ` ${a.name}`, mission && h("span", { class: "soft" }, " mission")),
        !tablet && (first || editing) && h("span", { class: "do" }, a.buy ? button(words[2], { id: a.id, stage: 1 }, a.name) : taken && [button(words[3], { id: a.id, stage: 2 }, a.name), editing && run.from.id !== run.to.id && button("Undo", { id: a.id, stage: 0 }, `${a.name} isn't aboard yet`)], editing && (a.buy || taken) && button("Remove", { id: a.id, clear: true }, a.name)));
    };
    const stops = plan.stops.map((stop, i) => {
      const lines = stop.actions.map((a) => act(a, stop, !i)), money = stop.actions.reduce((sum, a) => sum + (a.buy ? -1 : 1) * (a.money || 0), 0);
      return h("li", { class: i ? "" : "now", "aria-current": i ? null : "step" }, h("strong", {}, `${i + 1}. `, spot(stop)), h("div", { class: "small soft" }, stop.near && !stop.near.startsWith(stop.name) && `${stop.near} · `, away(stop, !i, plan.since)), ...lines,
        h("div", { class: "small soft" }, money !== 0 && `About ${signed(money)} · `, stop.hold ? `${num(stop.hold)}${plan.hold ? ` of ${num(plan.hold)}` : ""} SCU aboard` : "Hold empty"));
    });
    const profit = open.reduce((sum, r) => sum + r.scu * r.sell - r.cost, 0), known = plan.stops.every((s) => s.distance !== null);
    extra.textContent = [plan.stops.length > 0 && `Next: ${plan.stops[0].name}`, profit !== 0 && `About ${signed(profit)}`, plan.stops.length > 1 && `${plan.stops.length} stops`, known && plan.distance > 0 && `${num(Math.round(plan.distance))} Gm`].filter(Boolean).join(" · ");
    body.replaceChildren(...[
      plan.trips && h("p", { class: "warn" }, plan.trips === "extra" ? `It doesn't all fit in ${num(plan.hold)} SCU at once, so this makes an extra trip. To do it in one, edit the plan and lower an amount.` : `This is more than your ship's ${num(plan.hold)} SCU. Edit the plan and lower an amount to fit.`),
      short && h("p", { class: "warn" }, `You'd be about ${num(short[1])} aUEC short at ${short[0]}.`),
      stops.length > 0 && h("ol", {}, ...stops),
      !items.length && !stops.length && h("p", { class: "soft" }, "Nothing planned. Press “Load in Live” on a trade route, or add mission cargo."),
      ...done.map((r) => h("div", { class: "link done" }, h("span", {}, h("strong", {}, `${r.name}: done `), r.kind !== "mission" && (r.spent > 0 && r.got > 0 ? h("span", { class: r.got >= r.spent ? "good" : "warn" }, signed(r.got - r.spent)) : h("span", { class: "soft" }, `about ${signed(r.scu * r.sell - r.cost)}`))),
        !tablet && [r.kind !== "mission" && button("Run it again", { id: r.id, stage: 0 }, r.name), button("Remove", { id: r.id, clear: true }, r.name)])),
      editing && items.length > 1 && h("div", { class: "link" }, button("Clear all", { clear: true })),
    ].filter(Boolean));
  } };
  return panel;
}
