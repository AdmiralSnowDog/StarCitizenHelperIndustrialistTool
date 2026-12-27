"""What each station, city and outpost has, from UEX. trade.py downloads it with the rest of the places.

UEX describes a place twice: ticked boxes on the place, and the terminals inside it. Where a service has a kind of
terminal of its own (refineries, trade, ships), only the terminal counts, because the boxes are wrong in places.
"""

import re

KINDS = {"s": ("space_stations", "id_space_station", "Station"), "c": ("cities", "id_city", "City"),
         "o": ("outposts", "id_outpost", "Outpost"), "p": ("poi", "id_poi", "Point of interest")}
AREAS = {"major": "Major stations", "planet": "Planets and moons", "lagrange": "Lagrange points", "other": "Other stations"}
# key: (name, other words people search for)
SERVICES = {
    "refinery": ("Refinery", "refining refine"),
    "trade": ("Trade terminal", "trades trading commodities cargo goods"),
    "raw": ("Buys raw ore", "sell mining"),
    "ship_buy": ("Ships for sale", "buy dealer"),
    "ship_rent": ("Ships to rent", "rentals rental hire"),
    "ground_buy": ("Ground vehicles for sale", "buy dealer rover"),
    "ground_rent": ("Ground vehicles to rent", "rentals rental hire rover"),
    "parts": ("Ship weapons and parts", "components"),
    "gear": ("Personal weapons and armor", "guns fps armour"),
    "shops": ("Shops", "store stores items"),
    "refuel": ("Refuel", "fuel hydrogen landing"),
    "repair": ("Repair", "repairs"),
    "medical": ("Clinic or hospital", "medical med respawn"),
    "food": ("Food and drink", "restaurant bar"),
    "beds": ("Beds", "habitation hab sleep"),
    "elevator": ("Freight elevator", "cargo lift"),
    "dock": ("Loading dock", "cargo"),
    "port": ("Docking port", "large ship"),
    "center": ("Cargo center", "hauling centre"),
}
TICKED = {"refuel": ("has_refuel", "is_refuel"), "repair": ("has_repair", "is_repair"), "medical": ("has_clinic", "is_medical"), "food": ("has_food", "is_food"),
          "beds": ("has_habitation", "is_habitation"), "elevator": ("has_freight_elevator",) * 2, "dock": ("has_loading_dock",) * 2,
          "port": ("has_docking_port",) * 2, "center": ("has_cargo_center", "is_cargo_center"), "shops": ("has_shops", None),
          "gear": (None, "is_shop_fps"), "parts": (None, "is_shop_vehicle")}
TERMINALS = {"refinery": "refinery", "commodity": "trade", "commodity_raw": "raw", "fuel": "refuel", "item": "shops"}


def spot(terminal):
    """The place a terminal is in, as the address of its page."""
    return next((f"{k}{terminal[column]}" for k, (_, column, _) in KINDS.items() if terminal.get(column)), None)


def areas(kind, place, has):
    """UEX's own Lagrange box misses some of Pyro, so go by the orbit's name. Checkmate is both major and at a Lagrange point."""
    if kind != "s":
        return ["planet"]
    orbit = place["orbit_name"]
    lagrange = "Lagrange Point" in (orbit or "")
    circling = orbit and orbit != place["name"] and not lagrange
    major = "shops" in has and (circling or place["is_jump_point"] or "ship_buy" in has)
    return [a for a, yes in (("major", major), ("lagrange", lagrange)) if yes] or ["other"]


def download(fetch, terminals, vehicles):
    inside, ground = {}, {v["id"]: bool(v["is_ground_vehicle"]) for v in vehicles}
    for t in terminals:
        if t["is_available_live"] and not t["is_player_owned"]:
            inside.setdefault(spot(t), []).append(t)
    offers = {}
    for path, price, how in (("vehicles_purchases_prices_all", "price_buy", "buy"), ("vehicles_rentals_prices_all", "price_rent", "rent")):
        for p in fetch(path):
            if p[price] and p["id_vehicle"] in ground:
                offers.setdefault(p["id_terminal"], []).append({"name": p["vehicle_name"], "price": p[price], "how": how, "ground": ground[p["id_vehicle"]], "seen": p["date_modified"]})
    found = []
    for k, (path, _, kind) in KINDS.items():
        for p in fetch(path):
            uid = f"{k}{p['id']}"
            stops = inside.get(uid, [])
            if not stops and not (p["is_available_live"] and p["is_visible"]):
                continue
            has = {key for key, (box, own) in TICKED.items() if (box and p[box]) or (own and any(t[own] for t in stops))}
            has |= {TERMINALS[t["type"]] for t in stops if t["type"] in TERMINALS}
            deals = [o for t in stops for o in offers.get(t["id"], ())]
            has |= {f"{'ground' if o['ground'] else 'ship'}_{o['how']}" for o in deals}
            if k == "p" and not has:
                continue  # wrecks, caves and view points
            around = [p.get(f) for f in ("city_name", "moon_name", "orbit_name", "planet_name")]
            found.append({"id": uid, "name": p["name"], "kind": kind, "areas": areas(k, p, has), "system": p["star_system_name"], "around": [a for a in dict.fromkeys(around) if a and a != p["name"]],
                          "short": p.get("nickname") or "", "orbit": p["id_orbit"], "has": [s for s in SERVICES if s in has], "pads": [s for s in (p["pad_types"] or "").split(",") if s],
                          "armistice": bool(p["is_armistice"]), "seen": max([p["date_modified"], *(t["date_modified"] for t in stops)]),
                          "shops": sorted(({"id": str(t["id"]), "name": t["name"].removesuffix(f" - {p['name']}"), "type": t["type"]} for t in stops), key=lambda s: s["name"]),
                          "vehicles": sorted(deals, key=lambda o: (o["name"], o["how"], o["price"]))})
    return sorted(found, key=lambda p: p["name"])


def words(text):
    return re.findall(r"\w+", (text or "").lower())


def search(places, text=None, service=None, system=None, area=None):
    """Every word typed has to start a word of the place's name, its surroundings, or something it has. Names first."""
    typed, found = words(text), []
    for p in places:
        if (service and service not in p["has"]) or (system and p["system"] != system) or (area and area not in p["areas"]):
            continue
        name = words(f"{p['name']} {p['short']}")
        rest = words(" ".join([p["kind"], p["system"], *p["around"], *(" ".join(SERVICES[s]) for s in p["has"]), *(s["name"] for s in p["shops"])]))
        starts = lambda w, there: any(t.startswith(w) for t in there)
        if all(starts(w, name) or starts(w, rest) for w in typed):
            found.append((-sum(starts(w, name) for w in typed), -len(p["has"]), p["name"], p))
    return [f[-1] for f in sorted(found, key=lambda f: f[:3])]
