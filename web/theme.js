/* Loaded before the page draws, so the saved look is there from the first frame. */
(() => {
  const root = document.documentElement, system = matchMedia("(prefers-color-scheme: dark)");
  const DARK = ["default", "origin", "rsi", "anvil", "drake", "lcars", "starwars",
    "aliens", "outland", "odyssey", "silentrunning", "matrix", "akira", "robotech", "genesis", "bebop", "bladerunner", "terminator", "battlebeyond"];
  const read = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
  const save = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private window: lasts until the tab closes */ } };
  let mode = read("mode"), style = DARK.includes(read("style")) ? read("style") : "default";
  if (mode !== "light" && mode !== "dark") mode = null; // nothing picked yet: follow the computer
  // A saved default ("light" or a dark style) wins over whatever was looked at last.
  let kept = read("keep");
  if (kept === "light") mode = "light";
  else if (DARK.includes(kept)) { mode = "dark"; style = kept; }
  else kept = null;

  function apply() {
    const dark = mode ? mode === "dark" : system.matches;
    root.dataset.theme = dark ? style : "light";
    document.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String((b.dataset.mode === "dark") === dark)));
    const pick = document.getElementById("style");
    if (pick) pick.value = style;
    const keep = document.getElementById("keep"), isKept = kept === root.dataset.theme;
    if (keep) { keep.disabled = isKept; keep.textContent = isKept ? "Your default" : "Set as default"; }
    // The Live page uses the game's telemetry, and CIG's terms for that license no game logos: show our dragon there.
    const ours = location.hash.startsWith("#/live") && ["origin", "rsi", "anvil"].includes(root.dataset.theme);
    document.querySelectorAll(".logo use").forEach((u) => u.setAttribute("href", `#logo-${ours ? "light" : root.dataset.theme}`));
  }

  apply();
  system.addEventListener("change", apply);
  addEventListener("hashchange", apply);
  document.addEventListener("DOMContentLoaded", () => {
    apply();
    document.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => { mode = b.dataset.mode; save("mode", mode); apply(); }));
    document.getElementById("keep").addEventListener("click", () => { kept = root.dataset.theme; save("keep", kept); apply(); });
    // Choosing a dark style means you want to see it.
    document.getElementById("style").addEventListener("change", (e) => { style = e.target.value; mode = "dark"; save("style", style); save("mode", mode); apply(); });
  });
})();
