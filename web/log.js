import { h, api, time } from "/app.js";
import { change } from "/money.js";

/* What happened this session, newest first. It lives in SCHIT's memory and is never saved, so a restart clears it. */

const KINDS = [["", "Everything"], ["money", "Money"], ["mission", "Missions"], ["travel", "Travel"]];
const clock = (ms) => new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const fact = (name, value) => h("div", {}, h("dt", {}, name), h("dd", {}, value));
let kind = "";

const line = (e) => h("li", { class: `${e.kind}${e.amount < 0 ? " out" : ""}${e.finished ? " finished" : ""}` }, h("time", { class: "soft" }, clock(e.at)),
  h("span", { class: "what" }, h("span", {}, e.text), h("span", { class: "small soft" }, [e.detail, e.kind !== "travel" && e.where].filter(Boolean).join(" · "))),
  e.amount != null && h("span", { class: "sum" }, h("strong", {}, change(e.amount)), h("span", { class: "small soft" }, `Balance ${e.balance.toLocaleString()}`)));

export async function showLog() {
  const totals = h("dl", { class: "facts" }), list = h("ol", { class: "log" }), note = h("p", { role: "status", class: "soft" });
  let got = null, shown = "";
  const draw = () => {
    const s = got.session, events = got.events.filter((e) => !kind || e.kind === kind), done = got.events.filter((e) => e.finished).length;
    const now = JSON.stringify([kind, s && [s.earned, s.spent, Math.floor(s.played / 60)], got.events]);
    if (now === shown) return;
    shown = now;
    totals.replaceChildren(...(s ? [fact("Started", clock(s.began)), fact("Time played", s.played < 60 ? "Under a minute" : time(Math.floor(s.played / 60) * 60)), fact("Received", change(s.earned)), fact("Spent", change(-s.spent)), fact("Overall", change(s.gained)),
      fact("Missions probably finished", String(done))] : []));
    list.replaceChildren(...events.map(line));
    note.textContent = !s ? "Nothing yet. The log starts when you're in the game with the Live page connected." : events.length ? "" : "Nothing of this kind yet.";
  };
  const tick = async () => { try { got = await api("live/log"); draw(); } catch (e) { shown = ""; totals.replaceChildren(); list.replaceChildren(); note.textContent = e.message; } };
  const picks = h("div", { class: "picks", role: "group", "aria-label": "Show" }, KINDS.map(([value, name]) => {
    const b = h("button", { type: "button", "aria-pressed": String(value === kind), onclick: () => {
      kind = value;
      for (const other of picks.children) other.setAttribute("aria-pressed", String(other === b));
      if (got) draw();
    } }, name);
    return b;
  }));
  const page = h("div", {}, h("h1", {}, "Log"), totals, picks, note, list,
    h("p", { class: "small soft" }, "This session only: SCHIT keeps it in memory, and restarting SCHIT or an hour away from the game clears it. The game doesn't say what a payment was for or when a mission is finished, so “Probably finished” means a mission ended with every objective done, or within 30 seconds of a payment. Only the mission you're tracking is seen."));
  await tick();
  const timer = setInterval(() => { if (!page.isConnected) clearInterval(timer); else if (!document.hidden) tick(); }, 2000);
  return page;
}
