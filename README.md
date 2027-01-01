# SCHIT

Star Citizen Helper: Industrialist Toolkit. A self-hosted site for finding what to craft, which missions award the
blueprint, where to mine the ingredients, and what to haul for profit. It includes a quantum exit planner for the Aaron Halo's density bands.

## Install

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) and Git. While this repo is private, you also
need a GitHub account that has been invited to it.

```bash
git clone https://github.com/AdmiralSnowDog/StarCitizenHelperIndustrialistTool.git
cd StarCitizenHelperIndustrialistTool
docker compose up -d --build
```

Open http://localhost:8770. The first start downloads the game data. The site is usable within about a minute;
drop chances and quality effects fill in over the next few minutes.

To update later: `git pull`, then `docker compose up -d --build` again.

Without Docker: `python3 service.py` (Python 3.9 or newer). Only the Live page needs a package: `pip install grpcio`.

## What's in it

- **Search** across blueprints, ores, mining places and missions.
- **Blueprints**: ingredients, craft time, best mining places for each ingredient, missions that award it, and drop chances.
- **Missions**: who gives them, rank needed, every blueprint they can award (tick a box for the ones that award none), and an estimate of whether you can do it alone and what ship to bring.
- **Ores**: where each one is, its share of rocks there, and its scan signature.
- **Refinery**: what a load of ore yields and earns at every refinery and with every method, with fees and times where they have been measured
  or you type in a quote. It also suggests a method for your load, and how to set the job up.
- **Locations**: search by service ("refinery", "ground vehicles") or by place, moon or shop, and see what each location has. Filter by
  major stations, planets and moons, or Lagrange points.
- **Trade**: the most profitable cargo runs for your ship, cargo space and budget, per run and per hour. Search for a cargo by name or type. Buy and sell anywhere, in one solar system, around one planet, or at one place, and only at cities, Lagrange stations, other stations or surfaces, in lawful or lawless space. Load up to six routes into the Live page: it works out the best order of stops that fits your hold, and follows you from buying to selling. The contract you track joins the plan when its objective names a place, and you can add other mission cargo by hand.
- **Live**: your own game as you play. Where you are, your balance, a list of the missions you've tracked, drawn dials for your ship (hull, each shield,
  landing gear, flight mode, VTOL, doors, headlights, LAMP night vision (and whether the ship has it), which systems have power, the flight assists, missile mode, a turret's guns when you're in one, anything set unusually such as G-safe off, G-force, heading, height, fuel, quantum drive, boost, weapons,
  countermeasures and warning lamps) and your health, temperature and surroundings, with the nearest services, the best
  trades from there. Each mission shows its place, objective and progress, and its pay, rank, reputation, briefing and possible blueprints, when the game data has them. While you scan or mine, it lists the rocks around you and the number each shows on your scanner. A switch at the top turns telemetry off and on without forgetting the passphrase. Look up any ship by name to compare it with yours, including whether its shield is one bubble or four sides, or open a player's public RSI page from their handle. It graphs your balance this session, with what you
  earned and spent, when and where. An hour away from the game, or restarting SCHIT, starts a new session. Pick a ship to see its trades before you call it up. It warns you of a stall, when fuel, food or water is low, when your tracked contract
  is about to run out, and when you have a CrimeStat, and when the air around you isn't breathable. The game
  doesn't share whether your helmet is on. Setup is below.
- **Log**: what happened this session, newest first: money in and out, mission progress, places, ships and CrimeStat. It's never saved, so restarting SCHIT clears it. The game doesn't say when a mission is finished, so SCHIT marks the ones that probably are.
- **Star map**: Stanton, Pyro and Nyx from above, with their stations, moons and outposts. Pick waypoints, add notes and share the plan with friends as a link
  or as text. The plan is inside the link, so nothing is uploaded. SCHIT can't set a route in the game.
- **Halo maps**: Aaron Halo (Stanton), Glaciem Ring and Keeger Belt (Nyx), and Akiro Cluster (Pyro).
- **Looks**: a light mode, and nineteen dark styles: Captain Hober (what new visitors get), Origin, RSI, Anvil, Drake, LCARS, Star Wars, Aliens, Outland, 2001 / 2010, Silent Running, The Matrix, Akira, Robotech, Robotech Genesis, Cowboy Bebop, Blade Runner, Terminator and Battle Beyond the Stars. "Set as default" makes the page always open in that look; without one it opens in the last look used. Both are remembered per browser.

## Live data from your game

Needs Star Citizen 5.0 or later. SCHIT should run on the computer you play on.

1. In the game, open Options, then Comms, FOIP, VR & Head Tracking. Set **Game Telemetry** to Yes. Leave Game Telemetry Actions off.
2. Click **Game Telemetry Passphrase** to copy it.
3. In SCHIT, open **Live**, paste the passphrase and press Connect.

If the game is on another computer, also set Local Services Access to External in the game, and enter that computer's address on the Live page.
That connection isn't encrypted, so only do it on a home network you trust.

### On a tablet or phone

1. Next to `docker-compose.yml`, make a file named `.env` containing `SCHIT_TABLET=0.0.0.0`, then run `docker compose up -d`.
   Your firewall may ask whether to allow it: allow private networks only.
2. On the tablet, on the same Wi-Fi, open `http://` followed by your computer's address and `:8771`, such as `http://192.168.1.20:8771`.
3. Open **Live** there. On the computer, open Live, then Tablets and phones, and press **Show a code**. Type it on the tablet.

In Safari or Chrome, "Add to Home Screen" gives it an icon. The rest of SCHIT opens on the tablet without a code, but live data needs one.
The Wi-Fi connection is plain HTTP, so use it only at home. Never open port 8771 to the internet.

### What it does with your data

It only reads, unless you turn on **Enable Send Commands** on the Live page and set **Game Telemetry Actions** to **Yes** in the game's options. Then
clicking a ship indicator, such as G-safe, gear or doors, presses that control in your game: once for each click, never by itself, and only from this computer. Live data is held in memory, never written down, and goes only to this computer and the devices
you pair. It isn't sent to the author, RSI or your guild. SCHIT saves the passphrase, the game's address and a fingerprint of each paired device,
in its own data folder. "Disconnect and forget the passphrase" and "Unpair every device" on the Live page delete them.
For help or a privacy question, open an issue on this repo.

It can't see your cargo, refinery jobs or mining scans, because the game doesn't share them. The game may change what it shares in any update.
This tool is independent, and is neither endorsed nor supported by RSI or Cloud Imperium Games.

## Where the data comes from

- [Star Citizen Wiki API](https://api.star-citizen.wiki): blueprints, missions, ores and map coordinates. SCHIT checks for a
  new game version once a day and downloads everything again when there is one, or weekly. "Update now" in the footer forces it.
- [UEX](https://uexcorp.space): trade prices, stock, distances, cargo sizes, refinery bonuses and what each location has, reported by players. Prices refresh hourly, the rest weekly.
- [Stanton Beacon](https://stanton-beacon.com/en/calculadora-refino.html): refining yields, fees and times read from quotes in the game (December 2026),
  in `refining.json`. The yields match the [Star Citizen Wiki](https://starcitizen.tools/Refining). If a patch changes refining, edit that file.
- [CaptSheppard's survey](https://cstone.space/resources/knowledge-base/65-aaron-halo-detailed-shape-and-density-survey)
  at Cornerstone (game version 3.16.1, 2022): the ten Aaron Halo bands, in `halo.json`. If the belt changes, edit that file.

## Known limits

- Many blueprints have no mission in the game data. SCHIT says "None known" instead of guessing.
- Trade earnings are estimates. Most buyers have no reported demand, per-hour figures assume the seller restocks between trips,
  and nothing checks whether your ship can land there or which container sizes it takes.
- Refining fees are only measured for five ores and times for three. Other ores need a quote from the terminal, and times for other load sizes are
  rough.
- There is no published density survey for the Nyx rings, so they have no bands.
- The API has no coordinates for Akiro Cluster, so it isn't drawn.

This is an unofficial Star Citizen fan site, not affiliated with the Cloud Imperium group of companies. All content on this site
not authored by its host or users are property of their respective owners. The official site is https://robertsspaceindustries.com.
Non-commercial use only.
