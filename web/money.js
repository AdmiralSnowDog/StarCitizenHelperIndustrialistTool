import { h, num, plural, table } from "/app.js";
import { s } from "/instruments.js";

/* What the balance did this session: totals, a stepped line and every change. */

export const change = (n) => `${n > 0 ? "+" : n < 0 ? "−" : ""}${num(Math.abs(n))} aUEC`;
const clock = (ms) => new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const HEIGHT = 210, LEFT = 62, RIGHT = 14, TOP = 14, BOTTOM = 28, LATEST = 6;

/* Three to six round numbers that span the readings. */
function steps(low, high) {
  const rough = (high - low) / 4, size = 10 ** Math.floor(Math.log10(rough)), step = [1, 2, 5, 10].map((n) => n * size).find((n) => n >= rough);
  const out = [];
  for (let v = Math.floor(low / step) * step; v < high + step; v += step) out.push(v);
  return out;
}

const short = (n, step) => {
  const [size, letter] = Math.abs(n) >= 1e6 ? [1e6, "M"] : Math.abs(n) >= 1e3 ? [1e3, "K"] : [1, ""];
  return `${(n / size).toFixed(Math.max(0, Math.ceil(Math.log10(size / step) - 1e-9)))}${letter}`;
};

function chart(m) {
  const box = h("div", { class: "plot" }), tip = h("div", { class: "tip", hidden: true });
  // Each point holds until the next one: a balance jumps, it doesn't slope.
  const first = m.changes[0], points = [m.trimmed ? { at: first.at, balance: first.balance - first.amount } : { at: m.began, balance: m.start }, ...m.changes];
  const draw = () => {
    const width = box.clientWidth;
    if (!width) return;
    const start = points[0].at, end = Math.max(Date.now(), points.at(-1).at + 1), all = points.map((p) => p.balance), marks = steps(Math.min(...all), Math.max(...all));
    const low = marks[0], high = marks.at(-1), x = (at) => LEFT + (width - LEFT - RIGHT) * (at - start) / (end - start), y = (v) => TOP + (HEIGHT - TOP - BOTTOM) * (high - v) / (high - low);
    const text = (at, name, anchor) => s("text", { x: x(at), y: HEIGHT - 6, "text-anchor": anchor }, name), last = points.at(-1);
    const cross = s("line", { y1: TOP, y2: HEIGHT - BOTTOM, class: "cross", visibility: "hidden" }), dot = s("circle", { r: 5, class: "dot", visibility: "hidden" });
    const svg = s("svg", { viewBox: `0 0 ${width} ${HEIGHT}`, height: HEIGHT, role: "img", tabindex: 0, "aria-label": `Your balance from ${clock(start)} to now: ${num(points[0].balance)} to ${num(last.balance)} aUEC. The table below lists every change.` },
      marks.map((v) => [s("line", { x1: LEFT, x2: width - RIGHT, y1: y(v), y2: y(v), class: "grid" }), s("text", { x: LEFT - 8, y: y(v) + 4, "text-anchor": "end" }, short(v, marks[1] - marks[0]))]),
      text(start, clock(start), "start"), width > 420 && end - start > 180000 && text((start + end) / 2, clock((start + end) / 2), "middle"), text(end, "Now", "end"),
      s("path", { class: "line", d: `M${x(start)} ${y(points[0].balance)}${points.slice(1).map((p) => `H${x(p.at)}V${y(p.balance)}`).join("")}H${x(end)}` }),
      s("circle", { cx: x(end), cy: y(last.balance), r: 5, class: "dot" }), cross, dot);
    let at = points.length - 1;
    const show = (i, px) => {
      const p = points[at = i];
      px ??= x(p.at);
      for (const [k, v] of [["x1", px], ["x2", px], ["visibility", "visible"]]) cross.setAttribute(k, v);
      for (const [k, v] of [["cx", px], ["cy", y(p.balance)], ["visibility", "visible"]]) dot.setAttribute(k, v);
      tip.replaceChildren(h("strong", {}, `${num(p.balance)} aUEC`), h("span", {}, p.amount == null ? "Start of the session" : `${change(p.amount)} at ${clock(p.at)}`), p.where ? h("span", {}, p.where) : "");
      tip.hidden = false;
      tip.style.left = `${Math.min(Math.max(0, px + 12), width - tip.offsetWidth)}px`;
    };
    const hide = () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); };
    svg.addEventListener("pointermove", (e) => {
      const px = Math.min(width - RIGHT, Math.max(LEFT, e.clientX - svg.getBoundingClientRect().left)), when = start + (px - LEFT) / (width - LEFT - RIGHT) * (end - start);
      show(Math.max(0, points.findLastIndex((p) => p.at <= when)), px);
    });
    svg.addEventListener("pointerleave", hide);
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", (e) => {
      const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (by) { e.preventDefault(); show(Math.min(points.length - 1, Math.max(0, at + by))); }
    });
    hide();
    box.replaceChildren(svg, tip);
  };
  return { box, draw };
}

export function money() {
  const totals = h("dl", { class: "facts money" }), graph = h("div", {}), list = h("div", {});
  const el = h("section", { hidden: true }, h("h2", {}, "Your money this session"), totals, graph, list);
  let plot = null, minute = 0;
  const redraw = () => { minute = Math.floor(Date.now() / 60000); plot?.draw(); };
  new ResizeObserver(redraw).observe(graph);
  const rows = (items) => table([["When", (c) => clock(c.at)], ["Where", (c) => c.where || "Unknown"], ["Change", (c) => h("strong", {}, change(c.amount)), 1], ["Balance", (c) => num(c.balance), 1]], items);
  return { el,
    set(m) {
      el.hidden = !m;
      if (!m) return;
      const open = list.querySelector("details")?.open, newest = [...m.changes].reverse();
      totals.replaceChildren(...[["Earned", change(m.earned)], ["Spent", change(-m.spent)], ["Overall", change(m.earned - m.spent)]].map(([name, value]) => h("div", {}, h("dt", {}, name), h("dd", {}, value))));
      plot = m.changes.length ? chart(m) : null;
      graph.replaceChildren(...(plot ? [plot.box] : []));
      list.replaceChildren(...(plot ? [rows(newest.slice(0, LATEST)), newest.length > LATEST && h("details", { open: open || false }, h("summary", {}, `${plural(newest.length - LATEST, "earlier change")}`), rows(newest.slice(LATEST)))].filter(Boolean) :
        [h("p", { class: "soft" }, "Your balance hasn't changed yet. Each purchase, sale and payment will appear here.")]));
      redraw();
    },
    /* The line runs on to now, so it needs drawing again now and then. */
    pass() { if (plot && !el.hidden && (!plot.box.firstChild || (minute !== Math.floor(Date.now() / 60000) && !el.contains(document.activeElement)))) redraw(); },
  };
}
