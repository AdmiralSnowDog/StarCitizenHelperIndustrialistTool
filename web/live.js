import { h, api, num, table, link, time, plural } from "/app.js";

/* The page asks for the game's state once a second, and for advice only when something it depends on has changed. */

const share = (n) => `${Math.round(n * 100)}%`;
const send = async (path, body) => {
  const r = await fetch(`/api/live/${path}`, { method: "POST", headers: { "X-SCHIT": "1", "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const data = await r.json().catch(() => ({ error: "The server sent something unreadable." }));
  if (!r.ok) throw new Error(data.error);
  return data;
};

function form(fields, button, done) {
  const note = h("p", { class: "warn", role: "alert" });
  return h("form", { onsubmit: async (e) => {
    e.preventDefault(); note.textContent = "";
    try { await done(Object.fromEntries(new FormData(e.target))); } catch (err) { note.textContent = err.message; }
  } }, h("div", { class: "filters" }, fields, h("button", {}, button)), note);
}

const gauge = (name, value) => (value == null ? null : h("div", { class: "gauge" }, h("span", {}, name), h("strong", {}, share(value)),
  h("meter", { min: 0, max: 1, low: 0.25, high: 0.5, optimum: 1, value, "aria-label": name })));
const fact = (name, value) => (value ? h("div", {}, h("dt", {}, name), h("dd", {}, value)) : null);

function state(s) {
  const n = s.now, ship = n.ship;
  const ends = n.contract?.ends ? Math.round((n.contract.ends - Date.now()) / 60000) * 60 : 0;
  return [
    h("dl", { class: "facts" }, fact("Where", n.where.slice(-2).reverse().join(", ") || "Unknown"), fact("Ship", ship ? ship.name : s.flown ? `On foot. Last flew ${s.flown}` : "On foot"),
      fact("Balance", `${num(n.balance)} aUEC`), fact("CrimeStat", n.crime ? h("span", { class: "warn" }, num(n.crime)) : "None"), fact("Armistice zone", n.armistice ? "Yes" : "No"),
      fact("Speed", ship?.speed != null ? `${num(Math.round(ship.speed))} m/s` : null),
      fact("Quantum travel", ship?.travel ? `${ship.travel.to || "Under way"}${ship.travel.eta ? `, ${time(Math.round(ship.travel.eta))}` : ""}` : null)),
    h("div", { class: "gauges" }, ship ? [gauge("Ship health", ship.health), gauge("Shields", ship.shields), gauge("Hydrogen", ship.hydrogen), gauge("Quantum fuel", ship.quantum)] : null,
      [["Health", "health"], ["Oxygen", "oxygen"], ["Food", "food"], ["Water", "water"]].map(([name, key]) => gauge(name, n.body?.[key]))),
    n.contract && n.contract.title && [h("h2", {}, "Your contract"), h("p", {}, h("strong", {}, n.contract.title), n.contract.giver && `, for ${n.contract.giver}`),
      n.contract.objective && h("p", {}, n.contract.objective),
      h("p", { class: "soft" }, n.contract.total > 0 && `${n.contract.done} of ${plural(n.contract.total, "objective")} done. `, ends > 0 && `${time(ends)} left.`)],
  ];
}

function advice(a) {
  if (!a?.playing) return [];
  const c = a.contract, t = a.trade, spot = (p) => (p.spot ? link("location", p.spot, p.name) : p.name);
  return [
    c && [h("h2", {}, "Blueprints it can award"), c.blueprints.length ? h("ul", {}, c.blueprints.map((b) => h("li", {}, link("blueprint", b.id, b.name), b.chance != null && ` (up to ${+(b.chance * 100).toFixed(1)}%)`))) :
      h("p", {}, "The game data lists none for this contract."),
      h("p", { class: "small soft" }, link("mission", c.id, "Open the mission"), c.versions > 1 && `. It has ${c.versions} versions, and which one you have isn't certain.`)],
    h("h2", {}, "Nearest to you"),
    a.nearest.length ? table([["What", (n) => a.services[n.service]], ["Where", (n) => link("location", n.id, n.name)], ["Around", (n) => n.near],
      ["Distance", (n) => (n.here ? "You're here" : n.distance ? `${num(Math.round(n.distance))} Gm` : "Same area"), 1]], a.nearest) :
      h("p", {}, a.here ? "SCHIT doesn't know how far this place is from others." : "The game hasn't named your location."),
    t && [h("h2", {}, "Best trades from here"),
      t.items.length ? [h("p", { class: "soft" }, `In a ${t.ship.name} (${num(t.ship.scu)} SCU) with your whole balance, loading up ${t.scope === "here" ? "right here" : "nearby"}. Legal goods only.`),
        table([["Cargo", (r) => r.goods], ["Buy at", (r) => spot(r.from)], ["Sell at", (r) => spot(r.to)], ["Load", (r) => `${num(r.scu)} SCU`, 1], ["Cost", (r) => num(r.cost), 1],
          ["Profit per run", (r) => num(r.profit), 1], ["Per hour, about", (r) => h("strong", {}, num(r.hour)), 1]], t.items),
        h("p", { class: "small soft" }, "It can't see what is already in your hold. ", h("a", { href: `#/trade?ship=${t.ship.id}&budget=${t.budget}` }, "Open the full Trade page"))] :
        h("p", {}, !t.ship ? "Sit in your cargo ship once, and routes for it appear here." : !t.scope ? "There's no trade terminal around here." : "Nothing here turns a profit with your balance and ship.")],
  ];
}

const words = { waiting: "Waiting for the game", refused: "The game refused the connection", connected: "In the menus", off: "Not set up yet" };

export async function showLive() {
  const top = h("div", {}), bottom = h("div", {}), line = h("p", { role: "status" }), setup = h("div", {});
  const page = h("div", {}, h("h1", {}, "Live"), line, top, bottom, setup);
  let key = "", asked = 0, setupFor = "";

  const tick = async () => {
    let s;
    try { s = await api("live"); } catch (e) {
      const unpaired = e.message.includes("paired");
      top.replaceChildren(); bottom.replaceChildren(); key = "";
      line.textContent = unpaired ? "This device isn't paired yet. On the computer SCHIT runs on, open Live and press “Show a code”." : e.message;
      if (unpaired && setupFor !== "pair") {
        setupFor = "pair";
        setup.replaceChildren(form(h("label", {}, "Code", h("input", { name: "code", inputmode: "numeric", autocomplete: "one-time-code", maxlength: 7, required: true })), "Pair", async (v) => {
          await send("pair", v); setupFor = ""; setup.replaceChildren(); await tick();
        }));
      }
      return;
    }
    const playing = s.now?.playing;
    line.className = playing ? "good" : "soft";
    line.textContent = playing ? "Connected to the game" : s.problem || words[s.status];
    top.replaceChildren(...(playing ? state(s).flat(9).filter(Boolean) : []));
    const next = playing ? JSON.stringify([s.now.where, s.flown, s.now.balance, s.now.contract?.id, s.now.contract?.title]) : "";
    if (!next) { bottom.replaceChildren(); key = ""; }
    else if (next !== key && Date.now() - asked > 3000) {
      asked = Date.now();
      try { bottom.replaceChildren(...advice(await api("live/nearby")).flat(9).filter(Boolean)); key = next; } catch { /* the next tick tries again */ }
    }
    const want = s.tablet ? "none" : `${s.ready}${s.address}${s.tablets}`;
    if (want !== setupFor && !setup.contains(document.activeElement)) { setupFor = want; setup.replaceChildren(...(s.tablet ? [] : controls(s))); }
  };

  const controls = (s) => {
    const code = h("p", { role: "status" });
    const again = () => { setupFor = ""; document.activeElement?.blur(); return tick(); };
    const connect = [
      h("ol", {}, h("li", {}, "In the game, open Options, then Comms, FOIP, VR & Head Tracking."), h("li", {}, "Set Game Telemetry to Yes. SCHIT doesn't need Game Telemetry Actions, so leave that off."),
        h("li", {}, "Click Game Telemetry Passphrase to copy it, and paste it here.")),
      h("p", {}, "If the game runs on a different computer from SCHIT, also set Local Services Access to External, and enter that computer's address below. That connection isn't encrypted, so only do it on a home network you trust."),
      form([h("label", {}, "Passphrase", h("input", { name: "passphrase", type: "password", autocomplete: "off", placeholder: s.ready ? "Saved" : "" })), h("label", {}, "Game's address", h("input", { name: "address", value: s.address, autocomplete: "off" }))],
        "Connect", async (v) => { await send("settings", v); await again(); }),
      s.ready && h("p", {}, h("button", { onclick: async () => { await send("off"); await again(); } }, "Disconnect and forget the passphrase"))];
    return [
      s.ready ? h("details", {}, h("summary", {}, "Connection to the game"), connect) : [h("h2", {}, "Connect to your game"), h("p", {}, "Star Citizen 5.0 and later can share live data with apps you choose."), connect],
      h("details", {}, h("summary", {}, `Tablets and phones (${s.tablets ? `${s.tablets} paired` : "none paired"})`),
        h("p", {}, "The README says how to let other devices connect. Then open SCHIT on the device, go to Live, and type the code from here."),
        h("p", {}, h("button", { onclick: async () => { const c = await send("code"); code.textContent = `Code: ${c.code}. It works once, for ${c.minutes} minutes.`; } }, "Show a code"), " ",
          s.tablets > 0 && h("button", { onclick: async () => { await send("forget"); await again(); } }, "Unpair every device")), code),
      h("p", { class: "small soft" }, "This page only reads. It can't press anything in your game. Your live data isn't saved, and goes nowhere but your own paired screens."),
    ].flat(9).filter(Boolean);
  };

  await tick();
  const again = async () => { if (page.isConnected) { if (!document.hidden) await tick().catch(() => {}); setTimeout(again, 1000); } };
  setTimeout(again, 1000);
  return page;
}
