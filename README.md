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

Without Docker: `python3 service.py` (Python 3.9 or newer, nothing to install).

## What's in it

- **Search** across blueprints, ores, mining places and missions.
- **Blueprints**: ingredients, craft time, best mining places for each ingredient, missions that award it, and drop chances.
- **Missions**: who gives them, rank needed, and every blueprint they can award.
- **Ores**: where each one is, its share of rocks there, and its scan signature.
- **Refinery**: what a load of ore yields and earns at every refinery and with every method, with fees and times where they have been measured
  or you type in a quote. It also suggests a method for your load, and how to set the job up.
- **Locations**: search by service ("refinery", "ground vehicles") or by place, moon or shop, and see what each location has. Filter by
  major stations, planets and moons, or Lagrange points.
- **Trade**: the most profitable cargo runs for your ship, cargo space and budget, per run and per hour.
- **Halo maps**: Aaron Halo (Stanton), Glaciem Ring and Keeger Belt (Nyx), and Akiro Cluster (Pyro).
- **Looks**: a light mode, and nineteen dark styles: Captain Hober (what new visitors get), Origin, RSI, Anvil, Drake, LCARS, Star Wars, Aliens, Outland, 2001 / 2010, Silent Running, The Matrix, Akira, Robotech, Robotech Genesis, Cowboy Bebop, Blade Runner, Terminator and Battle Beyond the Stars. "Set as default" makes the page always open in that look; without one it opens in the last look used. Both are remembered per browser.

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
