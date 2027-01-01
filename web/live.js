import { h, api, send, num, table, link, spot, time, plural } from "/app.js";
import { instruments } from "/instruments.js";
import { change, money } from "/money.js";
import { lookup } from "/lookup.js";
import { fold, loader, objective } from "/objective.js";
import { rocks } from "/rocks.js";

/* The page asks for the game's state once a second, or four times while you sit in a ship so its dials move smoothly, and for advice only when something it depends on has changed. */

function form(fields, button, done) {
  const note = h("p", { class: "warn", role: "alert" });
  return h("form", { onsubmit: async (e) => {
    e.preventDefault(); note.textContent = "";
    try { await done(Object.fromEntries(new FormData(e.target))); } catch (err) { note.textContent = err.message; }
  } }, h("div", { class: "filters" }, fields, h("button", {}, button)), note);
}

const fact = (name, value) => (value ? h("div", {}, h("dt", {}, name), h("dd", {}, value)) : null);

const left = (c) => (c.ends ? Math.round((c.ends - Date.now()) / 60000) * 60 : 0); // whole minutes, in seconds

/* Everything `state` draws from. */
const shown = (s) => { const n = s.now; return [n.where, !!n.ship, s.flown, n.balance, s.session?.gained, s.session?.hour, n.crime, n.breathable]; };

function state(s) {
  const n = s.now, ship = n.ship, earned = s.session;
  return [
    h("dl", { class: "facts" }, fact("Where", n.where.slice(-2).reverse().join(", ") || "Unknown"), fact("Ship", ship ? null : s.flown ? `On foot. Last flew ${s.flown}` : "On foot"),
      fact("Balance", `${num(n.balance)} aUEC`), fact("This session", earned && change(earned.gained)), fact("Per hour", earned?.hour != null ? change(earned.hour) : null), fact("CrimeStat", n.crime ? h("span", { class: "warn" }, num(n.crime)) : "None"),
      fact("Air", n.breathable == null ? null : n.breathable ? "Breathable" : h("span", { class: "warn" }, "Not breathable"))),
  ];
}

const warnings = (list, refuel) => (list.length ? [h("ul", { class: "alerts" }, list.map((a) => h("li", { class: a.urgent && "urgent" }, h("strong", {}, a.urgent ? "Urgent: " : "Warning: "), a.text,
  ["quantum", "hydrogen"].includes(a.what) && refuel && (refuel.here ? [". You can refuel here, at ", link("location", refuel.id, refuel.name)] : [". Nearest refuel: ", link("location", refuel.id, refuel.name)]))))] : []);

/* Redraws a part only when it has changed: a screen reader doesn't repeat it every second, and a link in it stays put to be clicked. */
function redraw(part, about, nodes) {
  const now = JSON.stringify(about);
  if (part.shows !== now) { part.shows = now; part.replaceChildren(...nodes().flat(9).filter(Boolean)); }
}

/* One block for each objective, filled when done. */
const steps = (j) => j.total > 0 && h("span", { class: "steps", role: "img", "aria-label": `${j.done} of ${plural(j.total, "objective")} done` },
  j.total <= 8 && Array.from({ length: j.total }, (_, i) => h("i", { class: i < j.done && "done" })), `${j.done}/${j.total}`);

/* The missions you've tracked, the tracked one first. The game only sends that one, so the others are as they were when last tracked. */
function board() {
  const hint = h("p", { class: "small soft" }), list = h("div", {}), { el, extra } = fold("jobs", "Missions", list, hint), cards = new Map();
  const note = h("p", { class: "warn", role: "alert" });
  el.append(note);
  el.hidden = true;
  let about = {};
  const card = () => {
    const head = h("summary", {}), body = h("div", {});
    return { head, body, el: h("details", { class: "mission" }, head, body), tracked: null };
  };
  const draw = (c, j, tablet) => {
    const known = about[j.key], where = known && (known.place ? `${known.place.name}, ${known.place.system}` : known.about?.systems ? `${known.about.systems} system` : "Location not given");
    const ends = left(j), ago = j.seen && Math.floor((Date.now() - j.seen) / 60000) * 60;
    if (c.tracked !== j.tracked) { c.tracked = j.tracked; c.el.classList.toggle("tracked", j.tracked); }
    redraw(c.head, [j.title, j.tracked, j.objective, j.done, j.total, ends, ago, where], () => [
      h("span", { class: "row" }, h("strong", {}, j.title), j.tracked && h("span", { class: "tag" }, "Tracked"), h("span", { class: "gap" }), steps(j),
        ends > 0 && h("span", { class: "small" }, `${time(ends)} left`), !j.tracked && h("span", { class: "small soft" }, ago ? `Seen ${time(ago)} ago` : "Seen just now")),
      h("span", { class: "row small" }, where && h("span", { class: "pin" }, where), h("span", { class: "soft" }, j.objective || "No objective shown"))]);
    redraw(c.body, [j.giver, j.tracked, tablet, known], () => [aboutJob(known, j.giver),
      !j.tracked && !tablet && h("p", {}, h("button", { type: "button", onclick: async () => { note.textContent = ""; try { await send("drop", { key: j.key }); c.el.remove(); cards.delete(j.key); } catch (e) { note.textContent = e.message; } } }, "Remove from list"))]);
  };
  return {
    el,
    set(all, tablet) {
      const jobs = all?.filter((j) => j.tracked || !j.over); // the probably finished ones are left to the log, and come back if they're tracked again
      el.hidden = !jobs?.length;
      if (!jobs) return;
      for (const [key, c] of cards) if (!jobs.some((j) => j.key === key)) { c.el.remove(); cards.delete(key); }
      jobs.forEach((j, i) => {
        if (!cards.has(j.key)) cards.set(j.key, card());
        const c = cards.get(j.key);
        draw(c, j, tablet);
        if (list.children[i] !== c.el) list.insertBefore(c.el, list.children[i] || null);
      });
      const now = jobs.find((j) => j.tracked), says = `${num(jobs.length)}${now ? `, tracking ${now.title}` : ", none tracked"}`;
      if (extra.textContent !== says) extra.textContent = says;
      const tip = jobs.some((j) => !j.tracked) ? "Only the tracked mission is live. The others show what was last seen, so remove any that are over." : "The game only shares the mission you're tracking. Track another in your mobiGlas to add it here.";
      if (hint.textContent !== tip) hint.textContent = tip;
    },
    know(more) { about = more; },
  };
}

/* What SCHIT's own game data adds to a contract. The game itself only sends its title, giver, objective and time left. */
function aboutJob(known, giver) {
  if (!known) return [];
  const c = known.about, by = fact("For", giver), at = fact("Where", known.place && link("location", known.place.spot, known.place.name));
  if (!c) return [h("dl", { class: "facts" }, by, at), h("p", { class: "small soft" }, "SCHIT's game data doesn't have this contract, so this is all there is to show.")];
  const tip = c.advice, fall = (name, title, ...body) => h("details", {}, h("summary", {}, title), ...body);
  return [
    h("dl", { class: "facts" }, by, at, fact("System", c.systems), fact("Pay", !c.pay ? "Not listed" : `${c.pay[0] === c.pay[1] ? num(c.pay[0]) : `${num(c.pay[0])} to ${num(c.pay[1])}`} aUEC`),
      fact("Rank needed", c.min_rank && (c.max_rank && c.max_rank !== c.min_rank ? `${c.min_rank} to ${c.max_rank}` : c.min_rank)), fact("Reputation", c.reputation && `+${num(c.reputation)}`),
      fact("Law", c.legal === 0 && h("span", { class: "warn" }, "Illegal")), fact("Shareable", c.shareable != null && (c.shareable ? "Yes" : "No")), fact("Alone?", tip && tip.solo), fact("Ship to bring", tip && tip.ship !== "Not clear" && tip.ship)),
    c.description && fall("briefing", "Briefing", h("p", { class: "story" }, c.description)),
    tip?.why.length > 0 && fall("why", "Why SCHIT says that", h("ul", {}, tip.why.map((w) => h("li", {}, w)))),
    c.briefed && tip?.level == null && h("p", { class: "small soft" }, "SCHIT only downloads enemies and cargo for missions that award blueprints, so for this one go by the briefing."),
    c.blueprints.length > 0 && fall("prints", `Blueprints it can award (${c.blueprints.length})`, h("ul", {}, c.blueprints.map((b) => h("li", {}, link("blueprint", b.id, b.name), b.chance != null && ` (up to ${+(b.chance * 100).toFixed(1)}%)`)))),
    h("p", { class: "small soft" }, link("mission", c.id, "Open the mission"), !c.blueprints.length && ". It awards no blueprints", c.versions > 1 && `. It has ${c.versions} versions, and which one you have isn't certain`, "."),
  ];
}

function advice(a) {
  if (!a?.playing) return [];
  return [
    h("h2", {}, "Nearest to you"),
    a.nearest.length ? table([["What", (n) => a.services[n.service]], ["Where", (n) => link("location", n.id, n.name)], ["Around", (n) => n.near],
      ["Distance", (n) => (n.here ? "You're here" : n.distance ? `${num(Math.round(n.distance))} Gm` : "Same area"), 1]], a.nearest) :
      h("p", {}, a.here ? "SCHIT doesn't know how far this place is from others." : "The game hasn't named your location."),
  ];
}

function trades(t) {
  return [
      t.items.length ? [h("p", { class: "soft" }, `In a ${t.ship.name} (${num(t.ship.scu)} SCU) with your whole balance, loading up ${t.scope === "here" ? "right here" : "nearby"}. Legal goods only.`),
        table([["Cargo", (r) => h("span", {}, r.goods, loader(r))], ["Buy at", (r) => spot(r.from)], ["Sell at", (r) => spot(r.to)], ["Load", (r) => `${num(r.scu)} SCU`, 1], ["Cost", (r) => num(r.cost), 1],
          ["Profit per run", (r) => num(r.profit), 1], ["Per hour, about", (r) => h("strong", {}, num(r.hour)), 1]], t.items),
        h("p", { class: "small soft" }, "It can't see what is already in your hold. ", h("a", { href: `#/trade?ship=${t.ship.id}&budget=${t.budget}` }, "Open the full Trade page"))] :
        h("p", {}, !t.ship ? "Pick your ship above to see its routes. This browser remembers it. Or sit in one and it's used by itself." : !t.scope ? "There's no trade terminal around here." : "Nothing here turns a profit with your balance and ship."),
  ];
}

/* The ship picked for the trade list, remembered by this browser. */
let chosen = null;
const picked = () => { if (chosen == null) { try { chosen = localStorage.getItem("schit-live-ship") || ""; } catch { chosen = ""; } } return chosen; };
const remember = (id) => { chosen = id; try { localStorage.setItem("schit-live-ship", id); } catch { /* private window: lasts until the tab closes */ } };

const words = { waiting: "Waiting for the game", refused: "The game refused the connection", connected: "In the menus", off: "Not set up yet", paused: "Telemetry is off. SCHIT isn't reading anything from your game." };

export async function showLive() {
  const top = h("div", {}), jobs = board(), bottom = h("div", {}), line = h("p", { role: "status" }), setup = h("div", {}), alarm = h("div", { role: "status" });
  // The ship list stays put while the rest is redrawn, or it would close as you choose.
  const ship = h("select", { onchange: () => { remember(ship.value); asked = 0; tick(); } }), routes = h("div", {});
  const market = fold("trades", "Best trades from here", h("div", { class: "filters" }, h("label", {}, "Ship", ship)), routes).el;
  market.hidden = true;
  const showTrades = (a) => {
    market.hidden = !a?.trade;
    if (market.hidden) return;
    if (!ship.options.length) {
      ship.append(...[["", "The ship I last flew"], ...a.ships.map((s) => [s.id, `${s.name} (${num(s.scu)} SCU)`])].map(([value, name]) => h("option", { value }, name)));
      ship.value = picked();
      if (ship.selectedIndex < 0) ship.value = "";
    }
    routes.replaceChildren(...trades(a.trade).flat(9).filter(Boolean));
  };
  const dials = instruments((what, to) => send("press", { what, to })), purse = money(), stones = rocks(), finder = lookup(), run = objective(() => tick());
  const power = h("button", { type: "button", class: "power", role: "switch", hidden: true, onclick: async () => {
    power.disabled = true;
    try { await send("pause", { off: power.getAttribute("aria-checked") === "true" }); await tick(); } catch (e) { line.textContent = e.message; }
    power.disabled = false;
  } }, "Telemetry");
  const commands = h("button", { type: "button", class: "power", role: "switch", hidden: true, onclick: async () => {
    commands.disabled = true;
    try { await send("commands", { on: commands.getAttribute("aria-checked") !== "true" }); await tick(); } catch (e) { line.textContent = e.message; }
    commands.disabled = false;
  } }, "Enable Send Commands");
  const page = h("div", {}, h("h1", {}, "Live"), h("div", { class: "link" }, line, power, commands, run.add), alarm, top, jobs.el, run.el, dials.el, stones.el, market, finder.el, purse.el, bottom, setup);
  let version = "", key = "", seated = false, can = false, stock = null, asked = 0, setupFor = "", refuel = null;
  const warn = (now) => { dials.set(now, can, stock); redraw(alarm, now && [now.alerts, refuel], () => warnings(now?.alerts || [], refuel)); };

  const tick = async () => {
    let s;
    try { s = await api("live", { ship: picked() }); } catch (e) {
      const unpaired = e.message.includes("paired");
      power.hidden = commands.hidden = true; can = false; run.set(null);
      redraw(top, false, () => []); jobs.set(null); bottom.replaceChildren(); showTrades(null); purse.set(null); stones.set(null); key = ""; refuel = null; warn(null);
      line.textContent = unpaired ? "This device isn't paired yet. On the computer SCHIT runs on, open Live and press “Show a code”." : e.message;
      if (unpaired && setupFor !== "pair") {
        setupFor = "pair";
        setup.replaceChildren(form(h("label", {}, "Code", h("input", { name: "code", inputmode: "numeric", autocomplete: "one-time-code", maxlength: 7, required: true })), "Pair", async (v) => {
          await send("pair", v); setupFor = ""; setup.replaceChildren(); await tick();
        }));
      }
      return;
    }
    // SCHIT was updated while this page was open: load the new one, unless you're typing.
    version ||= s.page;
    if (version !== s.page && !["INPUT", "SELECT"].includes(document.activeElement?.tagName)) return location.reload();
    const playing = s.now?.playing;
    power.hidden = s.tablet || !s.ready;
    power.setAttribute("aria-checked", String(s.status !== "paused"));
    commands.hidden = power.hidden || s.status === "paused";
    can = !commands.hidden && s.commands;
    stock = s.stock_missiles;
    commands.setAttribute("aria-checked", String(s.commands));
    line.className = playing ? "good" : "soft";
    line.textContent = playing ? "Connected to the game" : s.problem || words[s.status];
    seated = Boolean(playing && s.now.ship);
    warn(playing ? s.now : null);
    run.set(s.runs, playing ? s.now : null, s.tablet);
    finder.set((playing && (s.now.ship?.name || s.flown)) || "");
    redraw(top, playing && shown(s), () => (playing ? state(s) : []));
    jobs.set(playing ? s.jobs : null, s.tablet);
    const next = playing ? JSON.stringify([s.now.where, s.now.seat, s.now.ship?.flies, s.flown, s.now.balance, s.jobs.map((j) => [j.key, j.objective]), picked(), s.session?.began, s.session?.earned, s.session?.spent]) : "";
    purse.pass();
    if (!next) { bottom.replaceChildren(); showTrades(null); purse.set(null); stones.set(null); key = ""; refuel = null; }
    else if (next !== key && Date.now() - asked > 3000) {
      const mine = asked = Date.now();
      try { const a = await api("live/nearby", { ship: picked() });
        if (asked !== mine) return; // another ship was picked meanwhile
        jobs.know(a.jobs); jobs.set(s.jobs, s.tablet);
        bottom.replaceChildren(...advice(a).flat(9).filter(Boolean)); showTrades(a); run.places(a.places); purse.set(a.money); stones.set(a.rocks); key = next; refuel = a.nearest?.find((n) => n.service === "refuel"); warn(s.now); } catch { /* the next tick tries again */ }
    }
    const want = s.tablet ? "none" : `${s.ready}${s.address}${s.tablets}`;
    if (want !== setupFor && !setup.contains(document.activeElement)) { setupFor = want; setup.replaceChildren(...(s.tablet ? [] : controls(s))); }
  };

  const controls = (s) => {
    const code = h("p", { role: "status" });
    const again = () => { setupFor = ""; document.activeElement?.blur(); return tick(); };
    const connect = [
      h("ol", {}, h("li", {}, "In the game, open Options, then Comms, FOIP, VR & Head Tracking."), h("li", {}, "Set Game Telemetry to Yes. Leave Game Telemetry Actions off, unless you want to click SCHIT's ship indicators to change them in the game."),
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
      h("p", { class: "small soft" }, s.commands ? "Enable Send Commands is on: clicking a ship indicator presses that control in your game. The game needs Game Telemetry Actions set to Yes. " : "This page only reads your game while Enable Send Commands is off. ", "Your live data isn't saved, and goes nowhere but your own paired screens."),
    ].flat(9).filter(Boolean);
  };

  await tick();
  const again = async () => { if (page.isConnected) { if (!document.hidden) await tick().catch(() => {}); setTimeout(again, seated ? 250 : 1000); } };
  setTimeout(again, 1000);
  return page;
}
