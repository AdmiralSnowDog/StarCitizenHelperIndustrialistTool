"""Ties what the game says (a place name, a ship, a contract title) to what SCHIT knows about them."""

import functools
import math
import re

import trade

NEAREST = ("refinery", "trade", "refuel", "repair", "medical")


def plain(name):
    return trade.simple(re.sub(r"\(.*?\)", "", name or ""))


def locate(data, path):
    """The game names a place from the outside in: system, planet, moon, spot. Match the innermost name we know."""
    system = next((s for s in ("Stanton", "Pyro", "Nyx") if path and s.lower() in path[0].lower()), None)
    if not system:
        return None
    here = {"system": system, "label": path[-1], "place": None, "orbit": None, "around": [trade.simple(p) for p in path]}
    places = [p for p in data["guide"] if p["system"] == system]
    for name in reversed(path[1:]):
        found = next((p for p in places if name and plain(name) in (plain(p["name"]), plain(p["short"]))), None)
        if found:
            return {**here, "place": {"id": found["id"], "name": found["name"]}, "orbit": found["orbit"]}
        orbit = next((p["orbit"] for p in places if p["orbit"] and plain(name) in [plain(a) for a in p["around"]] and plain(name) != plain(system)), None)
        if orbit:
            return {**here, "orbit": orbit}
    return here


POINTS = {"ArcCorp": "ARC", "Crusader": "CRU", "Hurston": "HUR", "microTech": "MIC"}


def mine_name(name):
    """The game says "ARC-L1 Wide Forest Station" or "ArcCorp Lagrange Point 1" where the mining data says "ARC L1"."""
    long = re.fullmatch(r"(\w+) Lagrange Point (\d)", name)
    if long and long[1] in POINTS:
        return f"{POINTS[long[1]]} L{long[2]}"
    short = re.match(r"([A-Z]{3}\d?)[- ]L(\d)\b", name)
    return f"{short[1]} L{short[2]}" if short else name


def rocks(db, path, method):
    """What can be mined around here with this kind of vehicle. Each rock comes with what else is in it."""
    if not path:
        return None
    system = path[0].split()[0]
    tries = [(mine_name(p), True) for p in reversed(path[1:])]
    if path[-1] == "Stanton":  # open space: the game doesn't say whether that is inside the belt
        tries = [("Aaron Halo", False)]
    for place, sure in tries:
        found = [dict(r) for r in db.execute("""SELECT DISTINCT o.id, o.name, d.rock, d.main, d.share_pct AS share, d.signature, d.cluster_min AS least, d.cluster_max AS most
            FROM deposit d JOIN ore o ON o.id = d.ore WHERE d.place = ? COLLATE NOCASE AND d.system LIKE ? AND d.method = ? ORDER BY d.share_pct DESC, o.name""", (place, system + "%", method))]
        if found:
            items = [{**{k: r[k] for k in ("id", "name", "share", "signature", "least", "most")}, "also": sorted({o["name"] for o in found if o["rock"] == r["rock"] and not o["main"]})} for r in found if r["main"]]
            return {"place": place, "sure": sure, "items": list({(i["id"], i["signature"], i["share"]): i for i in items}.values())}
    return {"place": path[-1], "sure": True, "items": []}


def nearest(data, here):
    """The closest place with each service, in the same system. Within one planet's reach, the same moon comes first."""
    if not here or not here["orbit"]:
        return []
    found = []
    for service in NEAREST:
        best = None
        for p in data["guide"]:
            if p["system"] != here["system"] or service not in p["has"] or not p["orbit"]:
                continue
            gap = trade.gap(data, here["orbit"], p["orbit"])
            if gap is None:
                continue
            at = here["place"] and p["id"] == here["place"]["id"]
            rank = (not at, gap, -sum(trade.simple(a) in here["around"] for a in p["around"]), p["name"])
            if best is None or rank < best[0]:
                best = rank, {"service": service, "id": p["id"], "name": p["name"], "near": (p["around"] or [p["system"]])[0], "distance": gap, "here": bool(at)}
        if best:
            found.append(best[1])
    return found


MOST = 100000  # SCU in one run: far more than any ship holds, it only keeps nonsense out


def load(data, sent):
    """A route picked on the Trade page, with today's prices from our own list rather than the page's word. None if it no longer exists."""
    price = lambda at, side: next((p for p in data["prices"] if p["at"] == at and p["goods"] == sent.get("goods") and p[side]), None)
    a, b, scu = price(sent.get("from"), "buy"), price(sent.get("to"), "sell"), sent.get("scu")
    if not a or not b or a["at"] not in data["terminals"] or b["at"] not in data["terminals"] or type(scu) is not int or not 0 < scu <= MOST:
        return None
    return {"name": a["name"], "from": trade.place(data, a["at"]), "to": trade.place(data, b["at"]), "scu": scu, "buy": a["buy"], "sell": b["sell"], "cost": scu * a["buy"]}


def settle(data, runs, moves, ledger):
    """Follows each loaded route: 0 to buy, 1 to sell, 2 done. The game doesn't show the hold, so it goes by big enough payments at the
    right place. Each payment counts once, for the route it fits best: two cargoes can be bought at one terminal."""
    sides = (("from", "spent"), ("to", "got"))
    for gone in set(ledger) - {r["id"] for r in runs}:
        del ledger[gone]
    for r in runs:
        mine = ledger.setdefault(r["id"], {"spent": 0, "got": 0, "stage": 0})
        mine["stage"] = max(mine["stage"], r["marked"])
    worth = lambda r, side: r["scu"] * r["sell"] if side else r["cost"]

    def advance():
        for r in runs:
            mine = ledger[r["id"]]
            for side, (_, sum_) in enumerate(sides):
                if mine["stage"] == side and worth(r, side) and mine[sum_] >= worth(r, side) / 2:
                    mine["stage"] = side + 1

    advance()
    for m in moves:
        if m.get("counted"):
            continue
        m["counted"] = True
        here, side = locate(data, m["path"]), int(m["amount"] > 0)
        spot, (end, sum_) = here and here["place"] and here["place"]["id"], sides[side]
        fits = []
        for r in runs:
            mine = ledger[r["id"]]
            left = worth(r, side) - mine[sum_]
            waiting = mine["stage"] == side
            if spot and r[end]["spot"] == spot and m["at"] >= r["loaded"] and left > worth(r, side) / 20 and (waiting or mine["stage"] == side + 1 and mine[sum_]):
                fits.append((not waiting, abs(math.log(abs(m["amount"]) / left)), r["id"]))
        if fits:
            ledger[min(fits)[2]][sum_] += abs(m["amount"])
            advance()


def named(p):
    """A place from the guide as the end of a run."""
    return {"id": p["id"], "name": p["name"], "near": (p["around"] or [p["system"]])[0], "system": p["system"], "spot": p["id"]}


def haul(data, sent):
    """Mission cargo typed in by hand. None if a place isn't known. Nothing to pick up means it's aboard already."""
    find = lambda name: next((named(p) for p in data["guide"] if plain(str(name)) in (plain(p["name"]), plain(p["short"]))), None) if name else None
    name, a, b, scu = str(sent.get("mission") or "").strip()[:60], find(sent.get("from")), find(sent.get("to")), sent.get("scu")
    if not name or not b or sent.get("from") and not a or type(scu) is not int or not 0 <= scu <= MOST:
        return None
    return {"kind": "mission", "name": name, "from": a or b, "to": b, "scu": scu, "buy": 0, "sell": 0, "cost": 0, "marked": 0 if a else 1}


def goal(data, contract, system):
    """The stop your tracked contract asks for, if its objective names a place we know. The game sends only that text."""
    if not contract or not contract["objective"] or contract["total"] and contract["done"] >= contract["total"]:
        return None
    words = lambda text: f" {re.sub(r'[^a-z0-9]+', ' ', text.lower()).strip()} "
    said, found = words(contract["objective"]), []
    for p in data["guide"]:
        for name in (p["name"], p["short"] if re.search(r"\d", p["short"] or "") else ""):  # a short name alone could be a person's
            if len(name) > 4 and words(name) in said and system in (None, p["system"]):
                found.append((said.index(words(name)), -len(name), p["id"], p))
    if not found:
        return None
    spot = named(min(found)[3])
    return {"id": "contract", "name": contract["title"], "from": spot, "to": spot, "scu": 0, "buy": 0, "sell": 0, "stage": 1}


STOP = 15  # minutes to land, load and leave: half of what the Trade page allows a trip


def origin(data, runs):
    """Where the cargo aboard was bought, in the shape `locate` gives. The newest run counts."""
    came = next((r["from"]["spot"] for r in reversed(runs) if r["stage"] == 1 and r["from"]["spot"] and r["from"] != r["to"]), None)
    p = next((p for p in data["guide"] if p["id"] == came), None)
    return p and {"place": {"id": p["id"], "name": p["name"]}, "orbit": p["orbit"], "system": p["system"], "label": p["name"]}


def start(here, last):
    """Where to plan from, and its name if that isn't where you are: open space has no name, so it's the last place that had one,
    or else where the cargo aboard came from."""
    if here and here["orbit"]:
        return here, None
    if last:
        return last, last["place"]["name"] if last["place"] else last["label"]
    return None, None


def plan(data, runs, here, hold, speed, spool, away=False):
    """The quickest order of stops for these routes from here, each bought before it's sold, never carrying more than fits.
    Each run needs id, name, from, to, scu, buy, sell and stage."""
    key = lambda spot: spot["spot"] or spot["id"]  # a shop and a mission can name the same place
    guide = {p["id"]: p["orbit"] for p in data["guide"]}
    orbits = {key(r[end]): data["terminals"].get(r[end]["id"], {}).get("orbit") or guide.get(r[end]["spot"]) for r in runs for end in ("from", "to")}
    start = here and here["place"] and here["place"]["id"]

    @functools.lru_cache(None)
    def leg(a, b):
        """Gm from one place (None: where you are) to another, None if not known, and the minutes."""
        if a == b or a is None and start == b:
            return 0, 0
        first = orbits[a] if a else here and here["orbit"]
        gap = trade.gap(data, first, orbits[b]) if first and orbits[b] else None
        return gap, STOP + (600 if gap is None and a else 0) + ((gap * 1e9 / speed + spool) / 60 if gap else 0)

    def quickest(limit):
        @functools.lru_cache(None)
        def rest(stages, at):
            if all(s == 2 for s in stages):
                return 0, ()
            load, best = sum(r["scu"] for r, s in zip(runs, stages) if s == 1), None
            for i in sorted((i for i, s in enumerate(stages) if s < 2), key=lambda i: -stages[i]):  # sell before buying
                r, s = runs[i], stages[i]
                if s == 0 and limit and load + r["scu"] > limit:
                    continue
                to = key(r["to" if s else "from"])
                after = rest(stages[:i] + (s + 1,) + stages[i + 1:], to)
                if after and (best is None or leg(at, to)[1] + after[0] < best[0] - 1e-9):
                    best = leg(at, to)[1] + after[0], ((i, s), *after[1])
            return best
        return rest(tuple(r["stage"] for r in runs), None)

    aboard = sum(r["scu"] for r in runs if r["stage"] == 1)
    free = quickest(None)
    fits = quickest(hold) if hold else free
    trips = "over" if not fits or hold and aboard > hold else "extra" if fits[0] > free[0] + 1e-9 else None
    minutes, order = fits or free
    stops, at, load, total = [], None, aboard, 0
    for i, s in order:
        r = runs[i]
        spot = r["to" if s else "from"]
        if not stops or key(spot) != at:
            gap, took = leg(at, key(spot))
            stops.append({**spot, "distance": gap, "here": took == 0 and not away, "actions": []})
            total += gap or 0
        load += -r["scu"] if s else r["scu"]
        stops[-1]["actions"].append({"id": r["id"], "name": r["name"], "buy": not s, "scu": r["scu"], "money": r["scu"] * r["sell" if s else "buy"]})
        stops[-1]["hold"] = load
        at = key(spot)
    return {"stops": stops, "distance": total, "minutes": round(minutes), "hold": hold, "trips": trips}


def sellers(data, here):
    """Trade terminals to load up at: right here, or failing that around the same body."""
    if not here:
        return set(), None
    inside = {i for i, t in data["terminals"].items() if here["place"] and t.get("spot") == here["place"]["id"]}
    if inside:
        return inside, "here"
    around = {i for i, t in data["terminals"].items() if here["orbit"] and t["orbit"] == here["orbit"]}
    return (around, "around") if around else (set(), None)


def ship(data, picked, name):
    """The ship picked on the page, or else the one last flown. The game says "RSI Aurora Mk I MR", UEX says "Aurora Mk I MR": the longest name that fits."""
    chosen = picked and next((s for s in data["ships"] if str(s["id"]) == picked), None)
    if chosen or not name:
        return chosen or None
    said = trade.simple(name)
    return max((s for s in data["ships"] if trade.simple(s["name"]) in said), key=lambda s: len(s["name"]), default=None)


def same_title(ours, theirs):
    """Ours can have blanks, such as "Wanted: (target name)"."""
    ours, theirs = (" ".join(t.lower().split()) for t in (ours, theirs))
    known = re.split(r"\([a-z ]+\)", ours)
    return len(re.sub(r"\W", "", "".join(known))) > 5 and re.fullmatch(".+".join(map(re.escape, known)), theirs) is not None


def contract(db, tracked):
    """The missions the tracked contract could be, what SCHIT knows about them, and what blueprints they can award."""
    rows = [dict(r) for r in db.execute("SELECT * FROM mission WHERE released")]
    found = [r for r in rows if tracked["id"] and tracked["id"].lower() in (r["id"].lower(), (r["key"] or "").lower())]
    if not found and tracked["title"]:
        found = [r for r in rows if same_title(r["title"], tracked["title"])]
        exact = [r for r in found if r["title"].lower() == tracked["title"].lower()]
        by = [r for r in exact or found if r["faction"] and tracked["giver"] and trade.simple(r["faction"]) == trade.simple(tracked["giver"])]
        found = by or exact or found
    if not found:
        return None
    marks = ",".join("?" * len(found))
    prints = [dict(r) for r in db.execute(f"""SELECT b.id, b.name, max(r.chance) AS chance FROM reward r JOIN blueprint b ON b.id = r.blueprint
        WHERE r.mission IN ({marks}) GROUP BY b.id ORDER BY max(r.chance) DESC, b.name""", [r["id"] for r in found])]
    # Only what every version agrees on: which one you have isn't certain.
    sure = {k: found[0][k] if all(r[k] == found[0][k] for r in found) else None for k in ("description", "scope", "legal", "systems", "min_rank", "max_rank", "reputation", "minutes", "once", "shareable")}
    pay = [n for r in found for n in (r["reward_min"], r["reward_max"]) if n]
    return {"id": found[0]["id"], "ids": [r["id"] for r in found], "title": found[0]["title"], "versions": len(found), "blueprints": prints, **sure, "pay": [min(pay), max(pay)] if pay else None}
