# SCHIT (Star Citizen Helper: Industrialist Toolkit)

Self-hosted Star Citizen crafting and mining reference. Python standard library only (except `grpcio`, for the Live page), SQLite, plain-JS front end with no
build step. Docker is the main way to run it. See README.md.

```bash
docker compose up -d --build        # http://localhost:8770
python3 service.py --no-sync        # serve what's already in ./data
python3 sync.py --force             # re-download into ./data
python3 -m unittest discover tests  # tests; they never touch the network
```

- `sync.py`: wiki API to SQLite. Builds a new file and swaps it in, then fills `detail` one blueprint at a time.
  Raise `SCHEMA` when a table changes.
- `routes.py`: where a quantum line crosses a band. Checked against CaptSheppard's published ARC-L1 to CRU-L4 figure.
- `trade.py`: UEX prices to `data/trade.json`, held in memory, and the route calculator. Separate from `sync.py` because prices
  change hourly. Only about a third of buyers report demand, so an unknown one is shown as unknown, never guessed.
- `refine.py`: the refinery calculator, using UEX bonuses and prices held by `trade.py`. `refining.json` has the hand-kept yields, fees and times with
  their sources. UEX only rates methods 1 to 3, and other sites' refining times are made-up tiers. Unmeasured fees and times are shown as unknown.
- `guide.py`: the location guide, downloaded by `trade.py`. Terminals beat UEX's ticked boxes for refineries and trade; some boxes are wrong.
- `advise.py`: the solo and ship advice for missions, SCHIT's own estimate from the facts `sync.py` keeps for each. Every verdict carries its reasons,
  and no evidence means "Not clear". Check rule changes against every mission's briefing: many mention friends or teams that aren't advice.
- `live.py`: reads the game's official Telemetry API (gRPC, hand-decoded; field numbers from CIG's `.proto` files) and holds settings and paired tablets.
  `nearby.py` matches what it says to our places, ships and missions. CIG's
  [terms](https://github.com/cig-oss/starcitizen-sdk/blob/HEAD/LICENSE) apply: only a player's own click may press a control (`Game.press`, the fixed `COMMANDS`, off by default, never from a tablet, never set off by telemetry), keep telemetry on the player's own devices, never store,
  log or pool it, and no game logos on the Live page.
- The Live page's mission list is every contract tracked since SCHIT started (`Game.jobs`), because the game only sends the tracked one. It's telemetry, so it stays in memory.
- `lamp.json`: the ships with LAMP, from the Star Citizen Wiki, because the game only says whether it's on. Update it when a patch adds more.
- `service.py`: JSON API and static files. Port 8770 is this computer; 8771 is the same site for tablets, where live data needs pairing and nothing can be changed.
- `halo.json`: hand-kept survey facts, each with its source. Don't add numbers that have no source.
- `web/theme.js` picks the look; each one is a `:root[data-theme]` block in `web/style.css`. Its logo is the matching `#logo-…` symbol in
  `web/index.html`. Captain Hober, Origin, RSI, Anvil, both Robotech styles, Akira, Cowboy Bebop, Silent Running, Blade Runner and Battle Beyond the Stars use pictures
  supplied by the owner (`web/logo-*.png`). The Outland patch
  is redrawn from the screen, at the owner's request. Drake and light mode use our dragon. Draw originals for the rest unless the owner supplies a logo.
- `web/starmap.js` is the star map and its shared waypoint plans. A plan is picked by hand and travels inside its link; never put anything from telemetry in one,
  because CIG's terms don't let it be shared. A link can come from anyone, so `unpack` checks all of it.
- `web/app.js` pages, `web/maps.js` maps, `web/live.js` the Live page and `web/instruments.js` its drawn dials (our own drawings only),
  `web/money.js` its balance graph, `web/log.js` the Log tab (events from `Game.watch`, in memory only), `web/rocks.js` its rock finder and `web/lookup.js` its ship and player lookup, `web/objective.js` the trade routes loaded into it and the order of stops for them, which `nearby.plan` works out (only the picks and what was marked by hand are saved; progress comes from telemetry, so it stays in memory). A player's handle is only ever typed by hand and
  opened on RSI's site in a new tab: never fetch, match or keep anything about other players. API text goes into the page as text only, never as HTML.

RSI's [fan rules](https://support.robertsspaceindustries.com/hc/en-us/articles/360006895793-Star-Citizen-Fankit-and-Fandom-FAQ) require the
fan site notice and official link in the footer, and list donations among prohibited commercial uses.

A new Python or root JSON file has to be added to both `Dockerfile` and `.dockerignore`.

The API is volunteer-run: keep `WORKERS` low, and credit it on the page. Non-commercial use only.

Data quirks worth knowing:
- The Aaron Halo's ore table is on the location named "Stanton" (type Star). The "Mining Base #..." asteroids share the
  table but are not in the belt.
- An ore also appears in other ores' rocks as a minor part. `deposit.main` marks the rocks named after it.
- Scan signatures come from location records; the commodity's own `signature` field is a different number.
