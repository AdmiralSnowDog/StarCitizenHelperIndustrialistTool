"""Ties what the game says (a place name, a ship, a contract title) to what SCHIT knows about them."""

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


def load(data, sent):
    """A route picked on the Trade page, with today's prices from our own list rather than the page's word. None if it no longer exists."""
    price = lambda at, side: next((p for p in data["prices"] if p["at"] == at and p["goods"] == sent.get("goods") and p[side]), None)
    a, b, scu = price(sent.get("from"), "buy"), price(sent.get("to"), "sell"), sent.get("scu")
    if not a or not b or a["at"] not in data["terminals"] or b["at"] not in data["terminals"] or type(scu) is not int or not 0 < scu <= 100000:
        return None
    return {"name": a["name"], "from": trade.place(data, a["at"]), "to": trade.place(data, b["at"]), "scu": scu, "buy": a["buy"], "sell": b["sell"], "cost": scu * a["buy"]}


def progress(data, route, path, moves, reached):
    """How far along a loaded route is: 0 to buy, 1 to sell, 2 done. The game doesn't show the hold, so it goes by big enough payments at the right place."""
    def at(move, end):
        if "spot" not in move:
            here = locate(data, move["path"])
            move["spot"] = here and here["place"] and here["place"]["id"]
        return move["spot"] is not None and move["spot"] == route[end]["spot"]
    since = [m for m in moves if m["at"] >= route["loaded"]]
    spent = -sum(m["amount"] for m in since if m["amount"] < 0 and at(m, "from"))
    got = sum(m["amount"] for m in since if m["amount"] > 0 and at(m, "to"))
    stage = max(route["marked"], reached)
    if stage < 1 and spent >= route["cost"] / 2:
        stage = 1
    if stage == 1 and got >= route["scu"] * route["sell"] / 2:
        stage = 2
    here, goal = locate(data, path), route["from" if stage < 1 else "to"]
    orbit = data["terminals"].get(goal["id"], {}).get("orbit")
    return {**{k: route[k] for k in ("name", "from", "to", "scu", "buy", "sell", "cost")}, "stage": stage, "spent": spent, "got": got,
            "here": bool(here and here["place"] and here["place"]["id"] == goal["spot"]), "distance": trade.gap(data, here["orbit"], orbit) if here and here["orbit"] and orbit else None}


def sellers(data, here):
    """Trade terminals to load up at: right here, or failing that around the same body."""
    if not here:
        return set(), None
    inside = {i for i, t in data["terminals"].items() if here["place"] and t.get("spot") == here["place"]["id"]}
    if inside:
        return inside, "here"
    around = {i for i, t in data["terminals"].items() if here["orbit"] and t["orbit"] == here["orbit"]}
    return (around, "around") if around else (set(), None)


def ship(data, name):
    """The game says "RSI Aurora Mk I MR", UEX says "Aurora Mk I MR": the longest name that fits."""
    said = trade.simple(name)
    return max((s for s in data["ships"] if trade.simple(s["name"]) in said), key=lambda s: len(s["name"]), default=None)


def same_title(ours, theirs):
    """Ours can have blanks, such as "Wanted: (target name)"."""
    ours, theirs = (" ".join(t.lower().split()) for t in (ours, theirs))
    known = re.split(r"\([a-z ]+\)", ours)
    return len(re.sub(r"\W", "", "".join(known))) > 5 and re.fullmatch(".+".join(map(re.escape, known)), theirs) is not None


def contract(db, tracked):
    """The missions the tracked contract could be, and what blueprints they can award."""
    rows = [dict(r) for r in db.execute("SELECT id, key, title, faction FROM mission WHERE released")]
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
    return {"id": found[0]["id"], "title": found[0]["title"], "versions": len(found), "blueprints": prints}
