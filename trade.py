"""Trade routes and what they earn, from UEX's player-reported prices.

Kept apart from schit.db because prices change all day while game data changes with a patch. Everything lives in one
JSON file, held in memory: a few thousand prices is small enough to search on every request.
"""

import json
import os
import re
import statistics
import threading
import time
import urllib.request

import guide
import sync

API = os.environ.get("SCHIT_TRADE_API", "https://api.uexcorp.uk/2.0")
SCHEMA = 9                     # raise when the shape of the file changes
PRICES_EVERY = 3600
PLACES_EVERY = 7 * 24 * 3600   # terminals, distances, ships, refinery bonuses and the location guide
TOO_OLD = 30 * 24 * 3600       # a price nobody has confirmed for this long isn't worth flying for
SHOWN = 50
STATE = {"error": None}
_lock = threading.Lock()
_data, _tried = {}, None


def fetch(path):
    req = urllib.request.Request(f"{API}/{path}", headers={"Accept": "application/json", "User-Agent": "SCHIT"})
    with urllib.request.urlopen(req, timeout=60) as r:
        got = json.load(r)
    if got.get("status") != "ok" or not got.get("data"):
        raise RuntimeError(f"UEX answered {got.get('status')!r} for {path}")
    return got["data"]


def simple(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def ships(vehicles, wiki):
    """UEX has the cargo sizes, the wiki has the quantum speeds (metres a second, with the stock drive)."""
    speeds = {}
    for v in wiki:
        q = v.get("quantum") or {}
        if q.get("quantum_speed"):
            speeds[v["uuid"]] = speeds[simple(v["name"])] = (q["quantum_speed"], q.get("quantum_spool_time") or 0)
    found = []
    for v in vehicles:
        if v["is_spaceship"] and not v["is_concept"] and (v["scu"] or 0) > 0:
            words = v["name"].split()  # "Caterpillar Pirate Edition" flies like a Caterpillar
            shorter = (speeds.get(simple(" ".join(words[:n]))) for n in range(len(words), 0, -1))
            speed, spool = speeds.get(v["uuid"]) or speeds.get(simple(v["name_full"])) or next(filter(None, shorter), (None, None))
            found.append({"id": v["id"], "name": v["name"], "scu": v["scu"], "speed": speed, "spool": spool})
    return sorted(found, key=lambda s: s["name"])


def craft(vehicles, wiki, spots):
    """Every ship and vehicle in the game files, as it comes from the maker, with the cheapest place to buy and rent it."""
    offers = {}
    for p in spots:
        for o in p["vehicles"]:
            best = offers.setdefault(simple(o["name"]), {})
            if o["how"] not in best or o["price"] < best[o["how"]]["price"]:
                best[o["how"]] = {"id": p["id"], "place": p["name"], "price": o["price"]}
    known = {v["uuid"]: v["name"] for v in vehicles if v.get("uuid")}
    found = {}
    for v in wiki:
        maker, crew, speed, arms = (v.get(k) or {} for k in ("manufacturer", "crew", "speed", "weaponry"))
        name = v["name"].removeprefix(f"{maker.get('code')} ")
        sold = offers.get(simple(known.get(v["uuid"]))) or offers.get(simple(name)) or {}
        least, most = crew.get("min"), crew.get("max")
        one = {"name": name, "game": v.get("game_name") or "", "maker": maker.get("name") or "", "role": v.get("role") or v.get("career") or "",
               "crew": f"{least} to {most}" if least and most and least < most else str(most or least or ""), "length": (v.get("dimension") or {}).get("length"),
               "hull": v.get("health"), "shield": v.get("shield_hp"), "cover": v.get("shield_face_type"), "guns": arms.get("pilot_dps"), "missiles": (arms.get("missiles") or {}).get("count") or 0,
               "scm": speed.get("scm"), "top": speed.get("max"), "scu": v.get("cargo_capacity"), "buy": sold.get("buy"), "rent": sold.get("rent")}
        if name not in found or (one["buy"] and not found[name]["buy"]):  # the wiki lists a few twice
            found[name] = {"id": v["uuid"], **one}
    return sorted(found.values(), key=lambda s: s["name"])


def refining(terminals, commodities):
    """Ores under the name of what they refine into (the wiki's name for them too), and each refinery's bonus for them."""
    names, by_id, ores = {c["name"]: c for c in commodities}, {c["id"]: c for c in commodities}, []
    yields = fetch("refineries_yields")
    listed = {y["id_commodity"] for y in yields}
    for c in commodities:
        plain = re.fullmatch(r"(.+) \((?:Ore|Raw)\)", c["name"])
        if plain and c["is_available_live"] and (c["is_refinable"] or c["id"] in listed):
            into = by_id.get(c["id_parent"]) or names.get(plain[1]) or names.get(f"Pressurized {plain[1]}")
            if into:
                ores.append({"id": c["id"], "name": into["name"], "refined": into["id"]})
    refineries = []
    for t in terminals:
        if t["type"] == "refinery" and t["is_available_live"]:
            refineries.append({"id": str(t["id"]), "name": t["displayname"] or t["name"], "near": t["orbit_name"], "system": t["star_system_name"], "orbit": t["id_orbit"], "spot": guide.spot(t),
                               "bonus": {str(y["id_commodity"]): {"value": y["value"], "seen": y["date_modified"]} for y in yields if y["id_terminal"] == t["id"]}})
    return {"ores": sorted(ores, key=lambda o: o["name"]), "refineries": refineries,
            "raw_places": {str(t["id"]): {"name": t["displayname"] or t["name"], "system": t["star_system_name"]} for t in terminals if t["is_available_live"]}}


def places():
    listed, commodities, vehicles = fetch("terminals"), fetch("commodities"), fetch("vehicles")
    terminals = {str(t["id"]): {"name": t["displayname"] or t["name"], "system": t["star_system_name"], "orbit": t["id_orbit"],
                                "near": t["orbit_name"], "spot": guide.spot(t), "system_id": t["id_star_system"],
                                "lawful": t.get("faction_name") == "United Empire of Earth"}
                 for t in listed if t["type"] == "commodity" and t["is_available_live"]}
    gaps = {}
    for system in sorted({t["system_id"] for t in terminals.values()}):
        for d in fetch(f"orbits_distances/id_star_system/{system}"):
            gaps[f"{d['id_orbit_origin']}-{d['id_orbit_destination']}"] = float(d["distance"])
    wiki, spots = list(sync.pages("vehicles")), guide.download(fetch, listed, vehicles)
    known = {p["id"]: p for p in spots}
    for t in terminals.values():
        t["kind"] = kind_of(known.get(t["spot"]))
    return {"terminals": terminals, "gaps": gaps, "ships": ships(vehicles, wiki), "craft": craft(vehicles, wiki, spots),
            "illegal": [c["id"] for c in commodities if c["is_illegal"]], "types": {str(c["id"]): c["kind"].capitalize() for c in commodities if c.get("kind")}, **refining(listed, commodities), "guide": spots, "placed": int(time.time())}


def prices():
    return [{"goods": p["id_commodity"], "name": p["commodity_name"], "at": str(p["id_terminal"]), "buy": p["price_buy"], "sell": p["price_sell"],
             "stock": p["scu_buy"] or (0 if p["status_buy"] == 1 else p["scu_buy_avg"]), "demand": p["scu_sell"] or p["scu_sell_avg"],
             "full": p["status_sell"] == 7, "seen": p["date_modified"]} for p in fetch("commodities_prices_all")]


def raw_prices(where):
    return [{"goods": p["id_commodity"], **where[str(p["id_terminal"])], "sell": p["price_sell"], "seen": p["date_modified"]}
            for p in fetch("commodities_raw_prices_all") if p["price_sell"] and str(p["id_terminal"]) in where]


def load():
    global _data, _tried
    path = sync.DATA / "trade.json"
    if not _data and path.exists() and _tried != (saved := path.stat().st_mtime_ns):
        try:
            found = json.loads(path.read_text())
            if found.get("schema") == SCHEMA:
                _data = found
        except ValueError:  # cut off half way through a write: download it again
            pass
        _tried = saved  # an unusable file is read once, not on every request. Set last, or a request meanwhile would find nothing
    return _data


def run(force=False):
    global _data
    with _lock:
        try:
            have, now = load(), time.time()
            fresh = have if have and not force and now - have["placed"] < PLACES_EVERY else places()
            if force or fresh is not have or now - have["priced"] >= PRICES_EVERY:
                sync.DATA.mkdir(parents=True, exist_ok=True)
                new = {**fresh, "prices": prices(), "raw": raw_prices(fresh["raw_places"]), "priced": int(time.time()), "schema": SCHEMA}
                part = sync.DATA / "trade.new"
                part.write_text(json.dumps(new))
                os.replace(part, sync.DATA / "trade.json")
                _data = new
            STATE["error"] = None
        except Exception as e:  # keep the prices we have
            STATE["error"] = f"{type(e).__name__}: {e}"
            print("Trade prices failed:", STATE["error"], flush=True)


def forever():
    while True:
        run()
        time.sleep(PRICES_EVERY if not STATE["error"] else 900)


def distance(data, a, b):
    """Gm between two terminals: 0 around the same body, None when UEX has no figure."""
    return gap(data, data["terminals"][a]["orbit"], data["terminals"][b]["orbit"])


def gap(data, a, b):
    return 0 if a == b else data["gaps"].get(f"{a}-{b}", data["gaps"].get(f"{b}-{a}"))


def cargo(data, text):
    """The goods a search means: one by its full name, a whole type as "Type: Metal", or else any whose name or type has the text in it."""
    names, types = {p["goods"]: p["name"] for p in data["prices"]}, data.get("types", {})
    kind = re.match(r"\s*type:(.*)", text, re.I)
    if kind:
        return {g for g in names if simple(types.get(str(g))) == simple(kind[1])}
    said = simple(text)
    return {g for g, n in names.items() if simple(n) == said} or {g for g, n in names.items() if said and (said in simple(n) or said in simple(types.get(str(g))))}


def searchable(data):
    goods = {p["goods"]: p["name"] for p in data["prices"]}
    return sorted(set(goods.values())) + sorted({f"Type: {data['types'][str(g)]}" for g in goods if str(g) in data.get("types", {})})


KINDS = ("city", "lagrange", "orbit", "surface")


def kind_of(spot):
    """City, station at a Lagrange point, any other station, or somewhere on the ground outside a city."""
    if not spot:
        return None
    return "city" if spot["kind"] == "City" else "lagrange" if "lagrange" in spot["areas"] else "orbit" if spot["kind"] == "Station" else "surface"


def planet(t):
    """The planet a terminal belongs with: on it, on its moons, in its orbit or at its Lagrange points. None for gateways and lone stations."""
    around = re.sub(r" Lagrange Point \d+$", "", t["near"] or "")
    if not around or "Gateway" in around or around == t["name"]:
        return None
    return "Terminus" if around == "Pyro VI" else around  # UEX uses both names


def choices(data, inside):
    """What can be picked as one end of a route, from these terminals: solar systems, planets, and the places themselves."""
    listed = [(i, t) for i, t in data["terminals"].items() if i in inside]
    planets = {}
    for _, t in listed:
        name = planet(t)
        if name:  # UEX writes both MicroTech and microTech
            uid = f"planet:{t['system']}:{name.lower()}"
            planets[uid] = {"id": uid, "system": t["system"], "name": max(name, planets.get(uid, {}).get("name", ""))}
    order = lambda found: sorted(found, key=lambda c: (c["system"], c["name"]))
    return {"systems": sorted({t["system"] for _, t in listed}), "planets": order(planets.values()),
            "places": order({"id": i, "name": t["name"], "system": t["system"]} for i, t in listed)}


def within(data, picked):
    """The terminals a choice stands for, or an empty set when there's no such choice."""
    kind, _, rest = picked.partition(":")
    if kind == "system":
        return {i for i, t in data["terminals"].items() if t["system"] == rest}
    if kind == "planet":
        return {i for i, t in data["terminals"].items() if planet(t) and f"{t['system']}:{planet(t).lower()}" == rest}
    return {picked} & set(data["terminals"])


def best(data, scu, speed, spool, budget=None, start=None, system=None, legal=False, minutes=30, sort="hour", now=None, end=None, only=None, goods=None):
    """The best buyer for each cargo at each terminal. `start`, `end` and `only` (for both ends) are sets of terminals.
    With `goods`, a set of cargoes, every buyer is listed rather than the best one.
    An hour is as many there-and-back trips as fit, returning empty."""
    now, illegal = now or time.time(), set(data["illegal"])
    live = [p for p in data["prices"] if p["at"] in data["terminals"] and now - p["seen"] < TOO_OLD and (only is None or p["at"] in only) and (goods is None or p["goods"] in goods) and not (legal and p["goods"] in illegal)
            and (not system or data["terminals"][p["at"]]["system"] == system)]
    buyers = {}
    for p in live:
        if p["sell"] and not p["full"] and (not end or p["at"] in end):
            buyers.setdefault(p["goods"], []).append(p)
    found = {}
    for a in live:
        if not a["buy"] or not a["stock"] or (start and a["at"] not in start):
            continue
        for b in buyers.get(a["goods"], ()):
            if b["at"] == a["at"] or b["sell"] <= a["buy"]:
                continue
            limits = {"ship": scu, "stock": a["stock"]}
            if b["demand"]:
                limits["demand"] = b["demand"]
            if budget is not None:
                limits["budget"] = int(budget // a["buy"])
            limit = min(limits, key=limits.get)
            units = int(limits[limit])
            if units < 1:
                continue
            gap, profit = distance(data, a["at"], b["at"]), units * (b["sell"] - a["buy"])
            trip = None if gap is None else minutes + 2 * ((gap * 1e9 / speed + spool) / 60 if gap else 0)
            hour = None if trip is None else round(profit * 60 / trip)
            rank = (hour or 0, profit) if sort == "hour" else (profit, hour or 0)
            key = a["goods"], a["at"], goods is not None and b["at"]
            if key not in found or rank > found[key][0]:
                found[key] = rank, a, b, {"scu": units, "limit": limit, "cost": units * a["buy"], "profit": profit, "distance": gap, "minutes": trip, "hour": hour}
    return [{"goods": a["name"], "goods_id": a["goods"], "illegal": a["goods"] in illegal, "from": {**place(data, a["at"]), "price": a["buy"]}, "to": {**place(data, b["at"]), "price": b["sell"]},
             "demand_known": bool(b["demand"]), "seen": min(a["seen"], b["seen"]), **sums} for _, a, b, sums in sorted(found.values(), key=lambda f: f[0], reverse=True)]


def place(data, uid):
    t = data["terminals"][uid]
    return {"id": uid, "name": t["name"], "near": t["near"], "system": t["system"], "spot": t.get("spot")}


def brief(ship):
    return {k: ship[k] for k in ("id", "name", "scu")}


def speed(data, ship):
    """Quantum speed and spool time. A typical drive if the wiki has none for this ship, or no ship is picked."""
    if ship and ship["speed"]:
        return ship["speed"], ship["spool"]
    known = [s for s in data["ships"] if s["speed"]]
    return (statistics.median(s["speed"] for s in known), statistics.median(s["spool"] for s in known)) if known else (3e8, 5)
