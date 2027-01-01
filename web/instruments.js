import { h, num } from "/app.js";

/* The Live page's drawn instruments. Each is built once and then only moved, so its needles and arcs glide between readings.
   All of it is our own drawing: CIG's terms allow no game artwork here. */

export function s(tag, attrs = {}, ...kids) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) el.setAttribute(k, v);
  el.append(...kids.flat(9).filter((x) => x != null && x !== false));
  return el;
}

const percent = (n) => `${Math.round(n * 100)}%`;
const unit = (n) => Math.min(1, Math.max(0, n));
const dashes = (n) => (n > 0.995 ? "100 0" : `${n * 100} 100`); // a full ring has no seam
const level = (n) => (Math.round(n * 100) <= 10 ? "empty" : Math.round(n * 100) <= 25 ? "low" : "fine");
const picture = (box, ...kids) => s("svg", { viewBox: box, role: "img" }, ...kids);
const words = (x, y, text, name) => s("text", { x, y, class: name }, text);

function tile(name, svg, size = "dial") {
  const note = h("figcaption", {});
  const el = h("figure", { class: `tile ${size}` }, svg, h("strong", {}, name), note);
  return { el, note, say: (text, more) => { svg.setAttribute("aria-label", `${name}: ${text}`); note.textContent = more ?? ""; } };
}

const ICONS = {
  Health: "M12 21C5 15 2 12 2 8a5 5 0 0 1 10-2 5 5 0 0 1 10 2c0 4-3 7-10 13z",
  Oxygen: "M8 5a5 5 0 1 0 .1 0zM17 11a3.5 3.5 0 1 0 .1 0zM9 17a2.5 2.5 0 1 0 .1 0z",
  Food: "M6 2v7a3 3 0 0 0 2 2.8V22h2V11.8a3 3 0 0 0 2-2.8V2h-1.5v6h-1V2h-1v6h-1V2zM16 2c-2 2-2.5 6-2.5 11H16v9h2V2z",
  Water: "M12 2c4 6 7 9 7 13a7 7 0 0 1-14 0c0-4 3-7 7-13z",
  Hydrogen: "M4 3h9v18H4zM14.5 8l4 3v7a1.5 1.5 0 0 1-3 0v-4h-1zM6 5v5h5V5z",
  "Quantum fuel": "M12 1l3 8 8 3-8 3-3 8-3-8-8-3 8-3z",
  Body: "M10 4a2 2 0 0 1 4 0v9a5 5 0 1 1-4 0zM11.3 8v7a2.5 2.5 0 1 0 1.4 0V8z",
  Outside: "M7 19a5 5 0 0 1-.5-10A6 6 0 0 1 18 10.5 4.3 4.3 0 0 1 18 19z",
  Radiation: "M8.5 5.9L11 10.3a2 2 0 0 0-1 1.7H5a7 7 0 0 1 3.5-6.1zM15.5 5.9A7 7 0 0 1 19 12h-5a2 2 0 0 0-1-1.7zM8.5 18.1l2.5-4.4a2 2 0 0 0 2 0l2.5 4.4a7 7 0 0 1-7 0zM12 11a1 1 0 1 0 .1 0z",
  Intoxication: "M5.6 18.4a5 5 0 0 1 0-7l5.8-5.8a5 5 0 0 1 7 7l-5.8 5.8a5 5 0 0 1-7 0zM9.5 9.5l5 5 2.5-2.5a3.5 3.5 0 0 0-5-5z",
  Boost: "M13 1L4 14h6l-1 9 10-14h-7z",
};

/* A ring that empties as its reading falls. */
function ring(name) {
  const arc = s("circle", { cx: 50, cy: 50, r: 42, pathLength: 100, class: "arc", transform: "rotate(-90 50 50)" }), text = words(50, 74, "", "reading");
  const t = tile(name, picture("0 0 100 100", s("circle", { cx: 50, cy: 50, r: 42, class: "track" }), arc, s("path", { d: ICONS[name], class: "icon", transform: "translate(36.8 21) scale(1.1)", "fill-rule": "evenodd" }), text), "round");
  return { el: t.el, set(value, more) {
    t.el.hidden = value == null;
    if (value == null) return;
    arc.style.strokeDasharray = dashes(unit(value));
    t.el.dataset.level = level(value);
    text.textContent = percent(value);
    t.say(percent(value), more);
  } };
}

/* A reading that isn't a share of anything: a picture, the figure, and what it is. */
function figure(name) {
  const value = h("strong", {}), note = h("span", { class: "soft" }), el = h("div", { class: "tile" }, s("svg", { viewBox: "0 0 24 24", class: "small", "aria-hidden": "true" }, s("path", { d: ICONS[name], class: "icon", "fill-rule": "evenodd" })), h("div", {}, value, note));
  return { el, set(said, more) {
    el.hidden = said == null;
    value.textContent = said ?? "";
    note.textContent = more ? `${name} · ${more}` : name;
  } };
}

/* The quantum drive while it's doing something. Getting ready, the outer ring is its spool and the inner one its calibration; on the way, the outer ring is the trip. */
const far = (m) => (m >= 1e9 ? `${(m / 1e9).toFixed(1)} Gm` : m >= 1e6 ? `${Math.round(m / 1e6)} Mm` : `${num(Math.round(m / 1000))} km`);
function drive() {
  const circle = (r, name) => s("circle", { cx: 50, cy: 50, r, pathLength: 100, class: name, transform: "rotate(-90 50 50)" });
  const outer = circle(42, "arc"), inner = circle(31, "arc"), within = s("g", {}, circle(31, "track"), inner), text = words(50, 58, "", "reading");
  const t = tile("Quantum drive", picture("0 0 100 100", circle(42, "track"), outer, within, text), "dial round");
  let trip = 0;
  return { el: t.el, set(d) {
    t.el.hidden = !["aligning", "traveling", "cooling"].includes(d?.state);
    if (d?.state !== "traveling") trip = 0;
    if (t.el.hidden) return;
    const fill = (a, b) => { outer.style.strokeDasharray = dashes(unit(a)); inner.style.strokeDasharray = dashes(unit(b)); };
    within.style.visibility = d.state === "aligning" ? "visible" : "hidden";
    if (d.state === "aligning") {
      const ready = Math.min(d.spool, d.calibration) > 0.995;
      fill(d.spool, d.calibration);
      text.textContent = ready ? "GO" : percent(Math.min(d.spool, d.calibration));
      t.say(ready ? "ready" : `spooled ${percent(d.spool)}, calibrated ${percent(d.calibration)}`, ready ? "Ready" : `Spool ${percent(d.spool)} · aim ${percent(d.calibration)}`);
    } else if (d.state === "traveling") {
      trip = Math.max(trip, d.left || 0);
      fill(trip && d.left != null ? 1 - d.left / trip : 0, 0);
      const secs = d.eta == null ? null : Math.max(0, Math.round(d.eta)), said = [d.to && `To ${d.to}`, d.left != null && far(d.left)].filter(Boolean).join(" · ");
      text.textContent = secs == null ? "" : `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
      t.say(`traveling, ${said}`, said || "Traveling");
    } else { fill(0, 0); text.textContent = ""; t.say("cooling down", "Cooling down"); }
  } };
}

const HULL = "M100 42L108 66L112 92L146 124L146 136L114 130L111 146L122 156L122 162L100 157L78 162L78 156L89 146L86 130L54 136L54 124L88 92L92 66Z";
const bow = (from, to, r = 84) => {
  const at = (deg) => `${100 + r * Math.sin(deg * Math.PI / 180)} ${100 - r * Math.cos(deg * Math.PI / 180)}`;
  return `M${at(from)}A${r} ${r} 0 ${to - from > 180 ? 1 : 0} 1 ${at(to)}`;
};
/* The game lists shield faces in this order. One face is a bubble, two are front and back. */
const FACES = { 1: [["All-round", -179.9, 179.9, 100, 34]], 2: [["Front", -84, 84, 100, 34], ["Back", 96, 264, 100, 183]],
  4: [["Front", -39, 39, 100, 34], ["Back", 141, 219, 100, 183], ["Left", 231, 309, 36, 100], ["Right", 51, 129, 164, 100]] };

/* A ship seen from above: its hull fills to its health, and each shield face is an arc that shrinks towards its middle.
   An arrow marks a face that is falling (hits, or power moved away) or rising. The game sends one, two or four faces, and not how many generators feed them. */
const MOVED = 0.01, SHOWN = 2500; // a change worth an arrow, and how long it stays, in ms
const sides = (names, values) => { const least = Math.min(...values); return Math.max(...values) - least >= 0.05 ? `lowest ${names[values.indexOf(least)].toLowerCase()} ${percent(least)}` : "shields even"; };
function shields() {
  const fill = s("rect", { x: 40, width: 120, y: 40, height: 124, class: "hull-fill" }), faces = s("g");
  const t = tile("Hull and shields", picture("0 0 200 200", s("clipPath", { id: "hull" }, s("path", { d: HULL })), faces, s("path", { d: HULL, class: "hull-back" }),
    s("g", { "clip-path": "url(#hull)" }, fill), s("path", { d: HULL, class: "hull" })), "wide");
  let count = -1, arcs = [];
  return { el: t.el, set(ship) {
    const now = ship.faces?.length ? ship.faces : ship.shields == null ? [] : [ship.shields], known = FACES[now.length] || (now.length ? FACES[1] : []);
    const values = FACES[now.length] || !now.length ? now : [ship.shields ?? 0];
    if (known.length !== count) {
      count = known.length;
      arcs = known.map(([, from, to, x, y]) => ({ arc: s("path", { d: bow(from, to, 93), pathLength: 100, class: "arc" }), text: words(x, y, "", "face"), arrow: words(from < -90 || y !== 100 ? x + 36 : x, y === 100 ? y + 20 : y, "", "shift"), was: null, moved: 0, track: s("path", { d: bow(from, to, 93), class: "track" }) }));
      faces.replaceChildren(...arcs.map((a) => s("g", {}, a.track, a.arc, a.text, a.arrow)));
    }
    arcs.forEach((face, i) => {
      const { arc, text, arrow } = face, v = unit(values[i]);
      face.was ??= v;
      if (Math.abs(v - face.was) >= MOVED) { arrow.textContent = v < face.was ? "▼" : "▲"; arrow.dataset.way = v < face.was ? "down" : "up"; face.was = v; face.moved = Date.now(); }
      else if (Date.now() - face.moved > SHOWN) arrow.textContent = "";
      arc.style.strokeDasharray = dashes(v);
      arc.style.strokeDashoffset = v * 50 - 50;
      arc.parentNode.dataset.level = level(v);
      text.textContent = percent(v);
    });
    const health = ship.health == null ? null : unit(ship.health);
    fill.style.transform = `translateY(${(1 - (health ?? 0)) * 124}px)`;
    t.el.dataset.level = health == null ? "fine" : level(health);
    const hull = health == null ? "Hull unknown" : `Hull ${percent(health)}`;
    t.say([hull, ...known.map(([name], i) => `${name} shield ${percent(unit(values[i]))}`)].join(", "), count && ship.unpowered?.includes("Shields") ? `${hull} · shields off` : count > 1 ? `${hull} · ${sides(known.map(([n]) => n), values.map(unit))}` : count ? `${hull} · one shield` : `${hull}, no shields`);
  } };
}

/* G-force, 0 to 10, with a mark at the highest since the game's meter was last reset. */
function force() {
  const turn = (g) => -135 + 27 * Math.min(10, Math.max(0, g));
  const needle = s("path", { d: "M97 100L100 34L103 100Z", class: "needle" }), peak = s("path", { d: "M100 24L94 10L106 10Z", class: "peak" }), text = words(100, 186, "", "reading");
  const marks = Array.from({ length: 11 }, (_, g) => {
    const a = turn(g) * Math.PI / 180;
    return [s("line", { x1: 100, y1: 26, x2: 100, y2: g % 2 ? 32 : 38, class: "mark", transform: `rotate(${turn(g)} 100 100)` }), g % 2 ? null : words(100 + 48 * Math.sin(a), 107 - 48 * Math.cos(a), String(g), "scale")];
  });
  const t = tile("G-force", picture("0 0 200 200", s("path", { d: bow(-135, 135), class: "track thin" }), marks, peak, needle, s("circle", { cx: 100, cy: 100, r: 7, class: "needle" }), text));
  return { el: t.el, set(ship, gravity) {
    t.el.hidden = !ship.g;
    if (!ship.g) return;
    needle.style.transform = `rotate(${turn(ship.g.now)}deg)`;
    peak.style.transform = `rotate(${turn(ship.g.peak)}deg)`;
    text.textContent = `${ship.g.now.toFixed(1)} g`;
    t.say(`${ship.g.now.toFixed(1)} g`, `Peak ${ship.g.peak.toFixed(1)}${gravity == null ? "" : ` · gravity ${gravity.toFixed(2)}`}`);
  } };
}

function compass() {
  let turned = 0;
  const rose = s("g", { class: "turns" }, Array.from({ length: 36 }, (_, i) => s("line", { x1: 100, y1: 20, x2: 100, y2: i % 9 ? 27 : 32, class: "mark", transform: `rotate(${i * 10} 100 100)` })),
    ["N", "E", "S", "W"].map((c, i) => s("text", { x: 100, y: 56, class: `scale${i ? "" : " north"}`, transform: `rotate(${i * 90} 100 100)` }, c)));
  const text = words(100, 111, "", "reading");
  const t = tile("Heading", picture("0 0 200 200", s("circle", { cx: 100, cy: 100, r: 84, class: "track thin" }), rose, s("path", { d: "M100 22L92 4L108 4Z", class: "peak" }), text));
  return { el: t.el, set(ship) {
    t.el.hidden = ship.altitude == null; // it only means something near a planet
    if (ship.altitude == null) return;
    turned += ((-ship.heading - turned) % 360 + 540) % 360 - 180; // the short way round, past north
    rose.style.transform = `rotate(${turned}deg)`;
    text.textContent = `${String(Math.round(ship.heading) % 360).padStart(3, "0")}°`;
    t.say(text.textContent, ship.air >= 0.005 ? `Air ${ship.air.toFixed(2)} kg/m³` : "");
  } };
}

/* Height above the ground on a scale that stretches near it, where it matters. */
function height() {
  const TOP = 24, GROUND = 172, up = (m) => GROUND - (GROUND - TOP) * Math.min(1, Math.log10(Math.max(0, m) + 1) / 5);
  const craft = s("g", { class: "slides" }, s("path", { d: "M86 0L112 -11L106 0L112 11Z", class: "needle" }));
  const climb = s("path", { d: "M158 70L174 98L142 98Z", class: "climb" }), rate = words(158, 126, "", "scale");
  const t = tile("Above ground", picture("0 0 200 200", s("path", { d: "M10 172L50 172L68 164L90 174L120 168L150 175L190 170L190 190L10 190Z", class: "ground" }), s("line", { x1: 78, x2: 78, y1: TOP, y2: GROUND, class: "mark" }),
    [[10, "10 m"], [100, "100 m"], [1000, "1 km"], [10000, "10 km"], [100000, "100 km"]].map(([m, name]) => [s("line", { x1: 72, x2: 84, y1: up(m), y2: up(m), class: "mark" }), s("text", { x: 66, y: up(m) + 6, class: "scale end" }, name)]), craft, climb, rate));
  const metres = (m) => (Math.abs(m) >= 10000 ? `${(m / 1000).toFixed(1)} km` : `${num(Math.round(m))} m`);
  return { el: t.el, set(ship) {
    t.el.hidden = ship.altitude == null;
    if (ship.altitude == null) return;
    craft.style.transform = `translateY(${up(ship.ground)}px)`;
    const moving = Math.abs(ship.climb) >= 0.5;
    climb.style.visibility = moving ? "visible" : "hidden";
    climb.style.transform = ship.climb < 0 ? "rotate(180deg)" : "none";
    rate.textContent = moving ? `${num(Math.round(Math.abs(ship.climb)))} m/s` : "Level";
    t.say(`${metres(ship.ground)}, ${moving ? `${ship.climb < 0 ? "descending" : "climbing"} ${rate.textContent}` : "level"}`, `${metres(ship.ground)} · sea level ${metres(ship.altitude)}`);
  } };
}

/* A pip for each gun: full when it can fire, hollow when it can't yet, faint without power. Then what is left to throw at missiles. */
const DROPS = { decoys: ["Decoys", "M12 1c1 4 5 6 5 11a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 1-3-1-6 1-10zM8 19h8v3H8z"], noise: ["Noise", "M11 1h2v6h-2zM11 17h2v6h-2zM1 11h6v2H1zM17 11h6v2h-6zM4 5.4L5.4 4l4 4L8 9.4zM14.6 16l1.4-1.4 4 4-1.4 1.4zM18.6 4L20 5.4l-4 4L14.6 8zM8 14.6L9.4 16l-4 4L4 18.6z"] };
function arsenal() {
  const el = h("ul", { class: "lamps arms", "aria-label": "Weapons and countermeasures" });
  let shown = "";
  return { el, set(w) {
    const now = JSON.stringify(w);
    if (now === shown) return;
    shown = now;
    const guns = (w?.guns || []).map((g) => { const ready = g.states.filter((x) => x === "ready").length;
      return h("li", { "data-state": ready ? null : "minor" }, h("span", { class: "pips", "aria-hidden": "true" }, g.states.map((x) => h("i", { "data-gun": x }))), h("span", {}, g.name), h("b", {}, `${ready} of ${g.states.length} ready`)); });
    const drops = Object.entries(DROPS).filter(([key]) => w?.[key] != null).map(([key, [name, path]]) => h("li", { "data-state": w[key] ? null : "major" }, s("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, s("path", { d: path })), h("span", {}, name), h("b", { class: "count" }, num(w[key]))));
    el.replaceChildren(...[w?.group && h("li", {}, w.group), ...guns, ...drops].filter(Boolean));
    el.hidden = !el.children.length;
  } };
}

/* What the ship is set to: gear, mode, VTOL, doors, headlights and LAMP (night vision), beside Coupled and Cruise. Each is one drawing whose parts move or change with `data-now`,
   so every state has a shape and words of its own as well as a colour. One the game doesn't send isn't shown. The last list is the states that light up. */
const HOOD = "M18 26H34C52 26 60 38 60 50S52 74 34 74H18Z", LEG = "M36 48L29 76H20V83H42V76H35L42 48Z";
const SETS = {
  gear: [{ up: "Gear up", lowering: "Gear lowering", down: "Gear down", raising: "Gear raising" }, ["lowering", "down", "raising"], () => [
    s("clipPath", { id: "gear-bay" }, s("rect", { x: 0, y: 51, width: 100, height: 49 })),
    s("g", { "clip-path": "url(#gear-bay)" }, s("g", { class: "legs" }, s("path", { d: LEG, class: "solid" }), s("path", { d: LEG, class: "solid", transform: "matrix(-1 0 0 1 100 0)" }))),
    s("path", { d: "M50 12C61 12 67 21 69 30L95 38V44L68 51H32L5 44V38L31 30C33 21 39 12 50 12Z", class: "body" }), s("path", { d: "M41 28Q50 17 59 28Z", class: "solid" }),
    s("path", { d: "M50 90L41 77H59Z", class: "solid only-lowering" }), s("path", { d: "M50 69L41 82H59Z", class: "solid only-raising" })]],
  mode: [{ Navigation: "Navigation", SCM: "SCM", Stealth: "Stealth" }, [], () => [
    s("g", { class: "only-Navigation" }, s("circle", { cx: 66, cy: 34, r: 15, class: "solid" }), s("ellipse", { cx: 66, cy: 34, rx: 28, ry: 7, class: "line", transform: "rotate(-20 66 34)" }),
      s("path", { d: "M22 72C24 58 32 50 44 46", class: "line dashed" }), s("path", { d: "M21 74L31 92L21 87L11 92Z", class: "solid" })),
    s("g", { class: "only-SCM" }, s("circle", { cx: 50, cy: 50, r: 30, class: "line" }), s("path", { d: "M50 8V30M50 70V92M8 50H30M70 50H92", class: "line" }), s("path", { d: "M50 41L59 50L50 59L41 50Z", class: "solid" })),
    s("g", { class: "only-Stealth" }, s("path", { d: "M50 14L80 82L50 68L20 82Z", class: "line dashed" }))]],
  doors: [{ open: "Doors open", closed: "Doors closed", locked: "Doors locked" }, ["open"], () => [
    s("clipPath", { id: "doorway" }, s("rect", { x: 20, y: 12, width: 60, height: 76, rx: 6 })),
    s("g", { "clip-path": "url(#doorway)" }, s("path", { d: "M20 88L38 62H62L80 88Z", class: "solid" }), s("path", { d: "M38 62V28H62V62", class: "line thin" }),
      s("g", { class: "door-left" }, s("rect", { x: 19, y: 11, width: 31, height: 78, class: "body" }), s("rect", { x: 41, y: 43, width: 4, height: 15, class: "solid" })),
      s("g", { class: "door-right" }, s("rect", { x: 50, y: 11, width: 31, height: 78, class: "body" }), s("rect", { x: 55, y: 43, width: 4, height: 15, class: "solid" }))),
    s("rect", { x: 20, y: 12, width: 60, height: 76, rx: 6, class: "line" })]],
  lights: [{ on: "Headlights on", off: "Headlights off" }, ["on"], () => [
    s("path", { d: HOOD, class: "body" }), s("path", { d: HOOD, class: "solid only-on" }),
    s("path", { d: "M68 36L92 26M70 50H96M68 64L92 74", class: "line only-on" }), s("path", { d: "M14 88L74 12", class: "line only-off" })]],
  vtol: [{ up: "VTOL off", lowering: "VTOL starting", down: "VTOL on", raising: "VTOL stopping", none: "VTOL (no reading)" }, ["lowering", "down", "raising"], () => [
    s("path", { d: "M50 8L76 38H60V66H40V38H24ZM16 78H84V89H16Z", class: "solid" }), s("path", { d: "M12 88L88 12", class: "line only-none" })]],
  night: [{ on: "LAMP on", off: "LAMP off", none: "LAMP (NS)" }, ["on"], () => [
    s("path", { d: "M50 20C71 20 88 37 96 50C88 63 71 80 50 80S12 63 4 50C12 37 29 20 50 20Z", class: "line" }), s("circle", { cx: 50, cy: 50, r: 14, class: "solid" }), s("path", { d: "M12 88L88 12", class: "line only-none" })]],
};
const WHY = { night: { none: "Not supported: this ship isn't on the Star Citizen Wiki's list of ships with LAMP" }, vtol: { none: "The game isn't sending a VTOL position right now" } };
function setting(key) {
  const [says, lit, draw] = SETS[key], text = h("span", {}), el = h("li", { "data-key": key }, s("svg", { viewBox: "0 0 100 100", "aria-hidden": "true" }, draw()), text);
  return { el, set(now, more) {
    el.hidden = !says[now];
    const said = el.hidden ? "" : says[now] + (more ? `, ${more}` : "");
    if (text.textContent === said) return;
    text.textContent = said;
    el.dataset.now = now;
    el.title = WHY[key]?.[now] || "";
    el.dataset.busy = Boolean(more);
    el.classList.toggle("lit", lit.includes(now));
  } };
}

/* How the ship is being flown. Each has its own picture and words, so it can be read at a glance. */
const LINK = "M10 7H7a5 5 0 0 0 0 10h3v-2.5H7a2.5 2.5 0 0 1 0-5h3zM14 7h3a5 5 0 0 1 0 10h-3v-2.5h3a2.5 2.5 0 0 0 0-5h-3z";
const FLYING = {
  coupled: { on: ["Coupled", `${LINK}M8 10.8h8v2.4H8z`], off: ["Decoupled", `${LINK}M11 2h2v3.5h-2zM11 18.5h2V22h-2z`, true] },
  cruise: { on: ["Cruise on", "M3 5l8 7-8 7zM12 5l8 7-8 7z", true], off: ["Cruise off", "M3 5l8 7-8 7zM5 9.4v5.2L8 12zM12 5l8 7-8 7zM14 9.4v5.2l3-2.6z"] },
};
/* Said only while it isn't the everyday state, so the row stays short. */
const OFF = "M12 2a10 10 0 1 0 .1 0zM12 5a7 7 0 0 1 5.7 11.1L7.9 6.3A7 7 0 0 1 12 5zM6.3 7.9l9.8 9.8A7 7 0 0 1 6.3 7.9z";
const UNUSUAL = {
  shape: ["Transforming", "M2 12l6-5v10zM22 12l-6-5v10zM10 10.8h4v2.4h-4z"],
  "gsafe-off": ["G-safe off", OFF], "gravity-off": ["Gravity assist off", OFF], "proximity-off": ["Proximity assist off", OFF],
  limiter: ["Speed limited", "M3 3h18v3H3zM12 8l6 7h-4v6h-4v-6H6z"], gimbals: ["Gimbals locked", "M7 10V7a5 5 0 0 1 10 0v3h2v11H5V10zM9.5 10h5V7a2.5 2.5 0 0 0-5 0z"],
};
/* What a click asks for, by what the indicator says now: [the state to ask for, what that does]. One with no entry can't be clicked. */
const turn = (name) => ({ on: ["off", `Turn ${name} off`], off: ["on", `Turn ${name} on`] });
const ASKS = {
  coupled: { on: ["off", "Decouple"], off: ["on", "Couple"] }, mode: { SCM: ["Navigation", "Switch to Navigation"], Navigation: ["SCM", "Switch to SCM"], Stealth: ["SCM", "Switch to SCM"] },
  gear: { up: ["down", "Lower the landing gear"], down: ["up", "Raise the landing gear"] }, vtol: { up: ["on", "Turn VTOL on"], down: ["off", "Turn VTOL off"] },
  lights: turn("the headlights"), night: turn("LAMP"), doors: { open: ["closed", "Close all doors"], closed: ["open", "Open all doors"], locked: ["unlocked", "Unlock all doors"] },
  gsafe: turn("G-safe"), gravity: turn("gravity assist"), stability: turn("stability assist"), wind: turn("wind compensation"), proximity: turn("proximity assist"), limiter: turn("the speed limiter"),
  gimbals: { on: ["off", "Unlock the gimbals"], off: ["on", "Lock the gimbals"] },
};
/* While commands are on, these are shown in their everyday state too, so there is something to click. */
const TICK = "M12 2a10 10 0 1 0 .1 0zM12 5a7 7 0 1 1-.1 0zM10.8 16.2l6-6-1.8-1.8-4.2 4.2-1.8-1.8-1.8 1.8z";
const SWITCHES = {
  gsafe: { on: ["G-safe on", TICK], off: [...UNUSUAL["gsafe-off"], true] }, gravity: { on: ["Gravity assist on", TICK], off: [...UNUSUAL["gravity-off"], true] },
  proximity: { on: ["Proximity assist on", TICK], off: [...UNUSUAL["proximity-off"], true] },
  limiter: { on: [...UNUSUAL.limiter, true], off: ["Speed limiter off", UNUSUAL.limiter[1]] }, gimbals: { on: [...UNUSUAL.gimbals, true], off: ["Gimbals free", UNUSUAL.gimbals[1]] },
};
function chip() {
  const path = s("path", { "fill-rule": "evenodd" }), text = h("span", {}), el = h("li", { hidden: true }, s("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, path), text);
  return { el, set(said) {
    el.hidden = !said;
    if (!said || text.textContent === said[0]) return;
    text.textContent = said[0];
    path.setAttribute("d", said[1]);
    el.classList.toggle("lit", Boolean(said[2]));
  } };
}
/* A button laid over an indicator. It sends one press for one click, then waits for the game to report the change: the indicator never changes by itself. */
const PATIENCE = 4000;
function clicker(key, el, press, tell) {
  let state = null, waiting = 0;
  const button = h("button", { type: "button", hidden: true, onclick: async () => {
    const ask = ASKS[key]?.[state], before = state;
    if (!ask || waiting) return;
    const mine = waiting = Date.now();
    el.dataset.wait = true;
    tell("");
    const done = (problem) => { if (waiting !== mine) return; waiting = 0; delete el.dataset.wait; if (problem) tell(problem); };
    try { await press(key, ask[0]); } catch (e) { return done(e.message); }
    setTimeout(() => done(state === before && `${ask[1]}: sent, but the game hasn't changed it.`), PATIENCE);
  } });
  el.append(button);
  return (now, can) => {
    if (waiting && now !== state) { waiting = 0; delete el.dataset.wait; }
    state = now;
    const ask = can && ASKS[key]?.[now];
    button.hidden = !ask;
    if (ask && button.title !== ask[1]) { button.title = ask[1]; button.setAttribute("aria-label", ask[1]); }
  };
}
function flying(press) {
  const sets = Object.fromEntries(Object.keys(SETS).map((key) => [key, setting(key)])), chips = Object.fromEntries(["coupled", "cruise", "shape", ...Object.keys(SWITCHES)].map((key) => [key, chip()]));
  const all = { ...sets, ...chips }, order = ["coupled", "cruise", "mode", "gear", "vtol", "lights", "night", "doors", "shape", ...Object.keys(SWITCHES)];
  const list = h("ul", { class: "flying", role: "status" }, order.map((key) => all[key].el)), trouble = h("p", { class: "warn", role: "alert" });
  const clicks = Object.fromEntries(Object.keys(ASKS).filter((key) => all[key]).map((key) => [key, clicker(key, all[key].el, press, (text) => { trouble.textContent = text; })]));
  return { el: h("div", { class: "setup" }, list, trouble), tell: (text) => { trouble.textContent = text; }, set(ship, can) {
    const onOff = (value) => (value == null ? null : value ? "on" : "off");
    const now = { coupled: onOff(ship.coupled), mode: ship.switching ? null : ship.mode, gear: ship.gear, vtol: ship.vtol, lights: onOff(ship.lights), night: ship.night, doors: ship.doors, ...ship.assists };
    sets.gear.set(ship.gear); sets.mode.set(ship.mode, ship.switching && "switching"); sets.doors.set(ship.doors); sets.lights.set(now.lights); sets.vtol.set(ship.vtol); sets.night.set(ship.night);
    for (const key of ["coupled", "cruise"]) chips[key].set(ship[key] == null ? null : FLYING[key][onOff(ship[key])]);
    chips.shape.set(ship.unusual?.includes("shape") && [...UNUSUAL.shape, true]);
    for (const [key, says] of Object.entries(SWITCHES)) chips[key].set((can || ship.unusual?.includes(key) || ship.unusual?.includes(`${key}-off`)) && says[now[key]]);
    for (const [key, set] of Object.entries(clicks)) set(now[key], can);
    if (!can) trouble.textContent = "";
  } };
}

/* Warning lamps. A fault is spelled out too, so it doesn't rest on colour. */
const FAULTS = { ok: "OK", off: "Off", minor: "Minor", major: "Major" };
function lamps() {
  const el = h("ul", { class: "lamps", "aria-label": "Warning lamps" });
  let shown = "";
  return { el, set(list) {
    const now = JSON.stringify(list);
    el.hidden = !list.length;
    if (now === shown) return;
    shown = now;
    el.replaceChildren(...list.map((l) => h("li", { "data-state": l.state, "data-flash": l.flash }, h("i", { "aria-hidden": "true" }), h("span", {}, l.name), h("b", { class: l.state === "ok" && "unseen" }, FAULTS[l.state]))));
  } };
}

/* The rest of the flight computer's settings, always shown and small. The core and stick precision can't be clicked: switching the core off by a slip
   could lose control of the ship, and the game only offers a toggle for precision and nothing for the landing assist. */
const FINE = { stability: "Stability", wind: "Wind compensation", esp: "Stick precision (ESP)", core: "Flight computer", landing: "Landing proximity" };
function fine(press, tell) {
  const rows = Object.entries(FINE).map(([key, name]) => {
    const text = h("b", {}), el = h("li", {}, h("i", { "aria-hidden": "true" }), h("span", {}, name), text);
    return [key, el, text, ASKS[key] && clicker(key, el, press, tell)];
  });
  const el = h("ul", { class: "lamps fine", "aria-label": "Flight assists" }, h("li", { class: "about", "aria-hidden": "true" }, "Assists"), rows.map(([, li]) => li));
  return { el, set(ship, can) {
    el.hidden = ship.coupled == null; // a ground vehicle has no flight computer
    for (const [key, li, text, click] of rows) {
      const now = ship.assists?.[key] || "none";
      if (li.dataset.now !== now) { li.dataset.now = now; text.textContent = { on: "On", off: "Off", none: "N/A" }[now]; li.title = now === "none" ? "This ship doesn't have it, or it can't be used right now" : ""; }
      click?.(now, can);
    }
  } };
}

/* Which of the ship's systems are switched on. The game says no more than that, so there's no share of power to show. */
function powered() {
  const el = h("ul", { class: "lamps power-row", "aria-label": "Power" });
  let shown = "";
  return { el, set(list) {
    const now = JSON.stringify(list);
    el.hidden = !list?.length;
    if (now === shown || el.hidden) return;
    shown = now;
    el.replaceChildren(h("li", { class: "about", "aria-hidden": "true" }, "Power"), ...list.map((p) => h("li", { "data-power": p.on ? "on" : "off" }, h("i", { "aria-hidden": "true" }), h("span", {}, p.name), h("b", {}, p.on ? "On" : "Off"))));
  } };
}

/* The turret's own guns, large: a numbered light for each, filled when it's ready. The game doesn't say why one isn't, and sends no ammunition, heat or target. */
function battery() {
  const el = h("div", { class: "battery" });
  let shown = "";
  return { el, set(w) {
    const now = JSON.stringify(w?.guns || []);
    if (now === shown) return;
    shown = now;
    el.replaceChildren(...(w?.guns || []).map((g) => { const ready = g.states.filter((x) => x === "ready").length, all = g.states.length;
      return h("figure", { class: "tile guns" }, h("div", { "aria-hidden": "true" }, g.states.map((x, i) => h("i", { "data-gun": x }, String(i + 1)))), h("strong", {}, g.name),
        h("figcaption", { class: ready < all && "warn" }, ready === all ? "All ready" : ready ? `${ready} of ${all} ready` : g.states.every((x) => x === "off") ? "No power" : "Not ready")); }));
  } };
}

/* The one turret setting seen to follow the turret itself. Staggered fire never changed when it was switched there, and the game sends nothing on how a turret is oriented. */
function aiming(press) {
  const gimbals = chip(), trouble = h("p", { class: "warn", role: "alert" }), click = clicker("gimbals", gimbals.el, press, (text) => { trouble.textContent = text; });
  return { el: h("div", { class: "setup" }, h("ul", { class: "flying", role: "status" }, gimbals.el), trouble), set(state, can) { gimbals.set(SWITCHES.gimbals[state]); click(state, can); if (!can) trouble.textContent = ""; } };
}

/* All the game says about missiles is whether the seat is in missile mode. The number is the stock load, so it doesn't go down as they're fired. */
function missiles() {
  const mode = h("b", {}), light = h("li", {}, h("i", { "aria-hidden": "true" }), h("span", {}, "Missile mode"), mode), load = h("b", {}), stock = h("li", { title: "What this ship comes with. The game doesn't share how many are left." }, h("span", {}, "Stock load"), load);
  const el = h("ul", { class: "lamps missiles", "aria-label": "Missiles" }, h("li", { class: "about", "aria-hidden": "true" }, "Missiles"), light, stock);
  return { el, set(now, count) {
    el.hidden = !now.missiles && !(now.ship && count > 0);
    const said = now.missiles ? "On" : "Off";
    if (mode.textContent !== said) { mode.textContent = said; light.dataset.now = said.toLowerCase(); }
    stock.hidden = !(count > 0);
    if (count > 0 && load.textContent !== num(count)) load.textContent = num(count);
  } };
}

/* Three rows: how the ship is set up (small), what the ship reads (medium), then the player's own condition (in between). */
export function instruments(press) {
  const body = Object.entries({ health: "Health", oxygen: "Oxygen", food: "Food", water: "Water" }).map(([key, name]) => [key, ring(name)]);
  const hull = shields(), g = force(), rose = compass(), above = height(), hydrogen = ring("Hydrogen"), quantum = ring("Quantum fuel"), jump = drive(), boost = ring("Boost"), lights = lamps(), how = flying(press), guns = arsenal(), rack = missiles(), turret = battery(), aim = aiming(press);
  const extras = ["Body", "Outside", "Radiation", "Intoxication"].map(figure), power = powered(), small = fine(press, how.tell);
  const name = h("h2", {}), about = h("p", { class: "soft" });
  const zone = h("span", { role: "status" }, h("strong", { class: "truce", hidden: true })), head = h("div", { class: "craft" }, name, about, zone, how.el, aim.el), reads = h("div", { class: "tiles", role: "group", "aria-label": "Ship" }, [turret, hull, g, rose, above, hydrogen, quantum, boost, jump].map((d) => d.el)), you = h("div", { class: "tiles you", role: "group", "aria-label": "You" }, body.map(([, r]) => r.el), extras.map((f) => f.el));
  const el = h("section", { hidden: true }, head, reads, power.el, small.el, you, guns.el, rack.el, lights.el);
  // In a turret only the guns, the hull and shields, power and your own condition matter.
  for (const part of [how, g, rose, above, hydrogen, quantum, boost, jump, small, rack]) part.el.classList.add("pilot");
  return { el, set(now, can, stock) {
    el.hidden = !now;
    if (!now) return;
    const gunner = Boolean(now.turret);
    el.classList.toggle("gunner", gunner);
    turret.el.hidden = aim.el.hidden = !gunner;
    if (gunner) { turret.set(now.weapons); aim.set(now.ship?.assists?.gimbals, can); }
    for (const [key, r] of body) r.set(now.body?.[key]);
    you.hidden = !now.body || !Object.keys(now.body).length;
    const [warmth, outside, rays, drugs] = extras, p = now.person || {}, degrees = (n) => (n == null ? null : `${n < 0 ? "−" : ""}${Math.abs(n).toFixed(Math.abs(n) < 100 ? 1 : 0)} °C`);
    warmth.set(degrees(p.temperature), p.heart > 0 && `${Math.round(p.heart)} bpm`);
    outside.set(degrees(p.outside), p.pressure != null && `${p.pressure.toFixed(2)} atm`);
    rays.set(p.radiation > 0 ? p.radiation.toFixed(2) : null);
    drugs.set(p.drugs);
    rack.set(now, stock);
    guns.set(gunner && now.weapons ? { ...now.weapons, guns: [] } : now.weapons); // a turret has these without a ship to fly
    const craft = now.ship;
    // Said only when the game names where you are: it leaves out a "no", which would look the same as not knowing.
    const truce = now.where?.length ? Boolean(now.armistice) : null, sign = zone.firstChild, told = truce == null ? "" : truce ? "Armistice" : "Free fire";
    sign.hidden = !told;
    if (sign.textContent !== told) { sign.textContent = told; sign.dataset.on = String(truce); sign.title = truce ? "Armistice zone: weapons are blocked here" : "Not an armistice zone: weapons are not blocked here"; }
    head.hidden = !craft && !told;
    name.hidden = how.el.hidden = !craft;
    if (!craft) about.hidden = true;
    reads.hidden = !craft && !gunner;
    hull.el.hidden = !craft;
    if (!craft) { lights.el.hidden = power.el.hidden = small.el.hidden = true; return; }
    name.textContent = craft.name + (gunner ? ": turret" : "");
    power.set(craft.power); small.set(craft, can);
    about.textContent = [craft.speed == null ? null : `${num(Math.round(craft.speed))} m/s`, craft.landed ? "Landed" : null].filter(Boolean).join(" · ");
    about.hidden = !about.textContent;
    how.set(craft, can); hull.set(craft); g.set(craft, now.gravity); rose.set(craft); above.set(craft); lights.set(craft.lamps);
    hydrogen.set(craft.flies ? craft.hydrogen : null); // a ground vehicle's always reads 0
    quantum.set(craft.quantum); jump.set(craft.drive);
    boost.set(craft.boost?.left, craft.boost?.critical ? "Recharging" : craft.boost?.engaged ? "In use" : null);
  } };
}
