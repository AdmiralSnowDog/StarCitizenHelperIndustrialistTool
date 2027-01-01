#!/usr/bin/env python3
"""SCHIT: the Star Citizen Helper: Industrialist Toolkit. Serves the page and its JSON API.

    docker compose up -d --build     run it in Docker, then open http://localhost:8770
    python3 service.py               run it directly
"""

import argparse
import functools
import json
import math
import os
import re
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import advise
import guide
import live
import nearby
import refine
import routes
import sync
import trade

HERE = Path(__file__).parent
WEB = HERE / "web"
HALO = json.loads((HERE / "halo.json").read_text())
BANDS = {b["band"]: b for b in HALO["aaron_halo"]["bands"]}
PAGE = 50
KINDS = {"js": "text/javascript", "css": "text/css", "svg": "image/svg+xml", "png": "image/png"}
FILES = {"/": ("index.html", "text/html"), **{f"/{name}": (name, KINDS[name.rsplit(".")[-1]]) for name in (
    "app.js", "live.js", "instruments.js", "money.js", "log.js", "lookup.js", "objective.js", "rocks.js", "maps.js", "starmap.js", "theme.js", "style.css", "icon.svg",
    *(f"logo-{n}.png" for n in ("default", "origin", "rsi", "anvil", "robotech", "genesis", "akira", "bebop", "silentrunning", "bladerunner", "battlebeyond")))}}


class Problem(Exception):
    """A request we can explain: (HTTP status, message)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def match(text):
    """What someone typed, as a full-text query: every word, as a prefix."""
    return " ".join(f'"{w}"*' for w in re.findall(r"\w+", text or ""))


def rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]


def one(db, table, uid):
    found = rows(db, f"SELECT * FROM {table} WHERE id = ?", (uid,))
    if not found:
        raise Problem(404, "Nothing here has that address. It may have changed in a newer game version.")
    return found[0]


def number(q, name, default):
    try:
        return int(q.get(name, default))
    except ValueError:
        raise Problem(400, f"{name} must be a number") from None


def paged(db, select, body, args, order, page):
    total = db.execute(f"SELECT count(*) FROM ({select} {body})", args).fetchone()[0]
    items = rows(db, f"{select} {body} ORDER BY {order} LIMIT {PAGE} OFFSET ?", (*args, PAGE * max(page, 0)))
    return {"total": total, "page": page, "size": PAGE, "items": items}


def status(db, q):
    listed = lambda sql: [r[0] for r in db.execute(sql)]
    return {
        "sync": sync.STATE, "meta": sync.read_meta(),
        "counts": {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("blueprint", "mission", "ore")},
        "types": listed("SELECT DISTINCT type_label FROM blueprint WHERE type_label IS NOT NULL ORDER BY 1"),
        "ingredients": listed("SELECT DISTINCT name FROM ingredient ORDER BY 1"),
        "scopes": listed("SELECT DISTINCT scope FROM mission WHERE scope IS NOT NULL ORDER BY 1"),
    }


def search(db, q):
    terms = match(q.get("q"))
    if not terms:
        return {"groups": []}
    groups = []
    for kind in ("ore", "place", "blueprint", "mission"):
        # Many contracts share a title, so list each title once.
        found = rows(db, """SELECT id, title, body FROM (SELECT id, title, body, bm25(search, 0, 0, 10, 1) AS score FROM search
                            WHERE search MATCH ? AND kind = ? ORDER BY score LIMIT 400) GROUP BY title ORDER BY min(score), title""",
                     (terms, kind))
        if found:
            groups.append({"kind": kind, "total": len(found), "items": found[:8]})
    spots = guide.search(trade.load().get("guide", ()), q["q"])
    if spots:
        groups.append({"kind": "location", "total": len(spots), "items": [{"id": p["id"], "title": p["name"], "body": ", ".join([p["kind"], *p["around"][:1], p["system"]])} for p in spots[:8]]})
    return {"groups": groups}


def blueprints(db, q):
    where, args = ["1"], []
    if match(q.get("q")):
        where.append("b.id IN (SELECT id FROM search WHERE search MATCH ? AND kind = 'blueprint')")
        args.append(match(q["q"]))
    if q.get("type"):
        where.append("b.type_label = ?")
        args.append(q["type"])
    if q.get("ingredient"):
        where.append("b.id IN (SELECT blueprint FROM ingredient WHERE name = ?)")
        args.append(q["ingredient"])
    live = "SELECT r.blueprint FROM reward r JOIN mission m ON m.id = r.mission WHERE m.released"
    source = {"mission": f"b.id IN ({live})", "default": "b.is_default",
              "none": f"NOT b.is_default AND b.id NOT IN ({live})"}.get(q.get("source"))
    if source:
        where.append(source)
    out = paged(db, """SELECT b.id, b.name, b.type_label, b.seconds, b.is_default, (SELECT count(DISTINCT m.title) FROM reward r
                       JOIN mission m ON m.id = r.mission WHERE r.blueprint = b.id AND m.released) AS missions""",
                f"FROM blueprint b WHERE {' AND '.join(where)}", args, "b.name COLLATE NOCASE, b.id", number(q, "page", 0))
    for b in out["items"]:
        b["ingredients"] = rows(db, "SELECT name, quantity, scu FROM ingredient WHERE blueprint = ?", (b["id"],))
    return out


def best_places(db, ore, limit=4):
    """Where the ore is the rock you scan for, likeliest first; one row per kind of place with the same odds."""
    return rows(db, """SELECT place, system, method, share_pct, signature FROM deposit WHERE ore = ? AND main
                       GROUP BY place ORDER BY share_pct DESC, group_pct DESC, kind = 'Star' DESC, place LIMIT ?""", (ore, limit))


def blueprint(db, uid):
    b = one(db, "blueprint", uid)
    b["dismantle"] = json.loads(b["dismantle"])
    b["ingredients"] = rows(db, """SELECT i.name, i.kind, i.quantity, i.scu, o.id AS ore FROM ingredient i
                                   LEFT JOIN ore o ON o.name = i.name WHERE i.blueprint = ?""", (uid,))
    for i in b["ingredients"]:
        i["places"] = best_places(db, i["ore"]) if i["ore"] else []
    detail = db.execute("SELECT parts FROM detail WHERE blueprint = ?", (uid,)).fetchone()
    b["parts"] = json.loads(detail["parts"]) if detail else None
    b["missions"] = rows(db, """SELECT min(m.id) AS id, group_concat(m.id) AS ids, m.title, m.faction, m.scope, m.systems, m.legal, m.released,
        count(*) AS variants, min(r.chance) AS chance_min, max(r.chance) AS chance_max, group_concat(DISTINCT m.min_rank) AS ranks
        FROM reward r JOIN mission m ON m.id = r.mission WHERE r.blueprint = ?
        GROUP BY m.title, m.faction, m.systems, m.released
        ORDER BY m.released DESC, max(r.chance) DESC, m.title""", (uid,))
    known = advice(db, [i for m in b["missions"] for i in m["ids"].split(",")])
    for m in b["missions"]:
        # One row can stand for several versions: go by the hardest, and say when they differ.
        found = sorted((known[i] for i in m.pop("ids").split(",") if i in known), key=lambda a: -1 if a["level"] is None else a["level"])
        m["advice"] = found[-1] if found else None
        m["varies"] = len({a["level"] for a in found if a["level"] is not None}) > 1
    return b


def advice(db, ids):
    """Solo and ship advice for these missions, for as many as are downloaded."""
    if not sync.has_facts(db):
        return {}
    craft, marks = trade.load().get("craft", []), ",".join("?" * len(ids))
    return {r["id"]: advise.advise(json.loads(r["data"]), r["description"], craft)
            for r in rows(db, f"SELECT m.id, m.description, f.data FROM facts f JOIN mission m ON m.id = f.mission WHERE m.id IN ({marks})", ids)}


@functools.lru_cache(4096)
def level(data, text):
    return advise.solo(json.loads(data), text)[0]


class Hardest:
    """For SQL: a row of the mission list can stand for several versions. Gives the hardest one's level and whether they differ, such as "2 1"."""

    def __init__(self):
        self.seen, self.any = set(), False

    def step(self, data, text):
        if data:
            self.any = True
            self.seen.add(level(data, text))

    def finalize(self):
        known = self.seen - {None}
        return f"{max(known, default=-1)} {int(len(known) > 1)}" if self.any else None


def missions(db, q):
    where, args, having = ["1"], [], ""
    db.create_aggregate("hardest", 2, Hardest)
    facts = "(SELECT data FROM facts WHERE mission = mission.id)" if sync.has_facts(db) else "NULL"
    if q.get("alone"):
        if q["alone"] not in ("0", "1", "2", "unclear"):
            raise Problem(400, "Pick an answer from the list.")
        having = " HAVING alone LIKE ?"
    if match(q.get("q")):
        # Match the contract itself, or a blueprint it can award.
        where.append("""(id IN (SELECT id FROM search WHERE search MATCH ? AND kind = 'mission') OR id IN
            (SELECT mission FROM reward WHERE blueprint IN (SELECT id FROM search WHERE search MATCH ? AND kind = 'blueprint')))""")
        args += [match(q["q"]), "title : (" + match(q["q"]) + ")"]
    if q.get("system"):
        where.append("systems LIKE ?")
        args.append(f"%{q['system']}%")
    if q.get("scope"):
        where.append("scope = ?")
        args.append(q["scope"])
    if q.get("all") != "1":
        where.append("released")
    if q.get("any") != "1":
        where.append("id IN (SELECT mission FROM reward)")
    if having:
        args.append(f"{'-1' if q['alone'] == 'unclear' else q['alone']} %")
    found = paged(db, f"""SELECT min(id) AS id, title, faction, scope, systems, legal, released, count(*) AS variants, hardest({facts}, description) AS alone,
        group_concat(DISTINCT min_rank) AS ranks, (SELECT count(*) FROM reward WHERE mission = min(mission.id)) AS blueprints""",
                 f"FROM mission WHERE {' AND '.join(where)} GROUP BY title, faction, systems, released{having}", args,
                 "title COLLATE NOCASE, faction", number(q, "page", 0))
    for m in found["items"]:
        hard, varies = map(int, (m["alone"] or "-1 0").split())
        m["advice"] = m.pop("alone") and {"level": None if hard < 0 else hard, "solo": "Not clear" if hard < 0 else advise.LEVELS[hard]}
        m["varies"] = bool(varies)
    return found


def mission(db, uid):
    m = one(db, "mission", uid)
    m["blueprints"] = rows(db, """SELECT b.id, b.name, b.type_label, r.chance FROM reward r JOIN blueprint b ON b.id = r.blueprint
                                  WHERE r.mission = ? ORDER BY r.chance DESC, b.name""", (uid,))
    m["advice"] = advice(db, [uid]).get(uid)
    m["variants"] = rows(db, """SELECT id, min_rank, max_rank, reputation, (SELECT count(*) FROM reward WHERE mission = mission.id)
        AS blueprints FROM mission WHERE title = ? AND faction IS ? AND systems = ? AND released = ? ORDER BY reputation, id""",
                         (m["title"], m["faction"], m["systems"], m["released"]))
    return m


def ores(db, q):
    return {"items": rows(db, """SELECT o.id, o.name, o.tier, o.methods, o.instability, o.resistance,
        (SELECT group_concat(DISTINCT system) FROM deposit WHERE ore = o.id) AS systems,
        (SELECT group_concat(DISTINCT signature) FROM deposit WHERE ore = o.id AND main) AS signatures,
        (SELECT max(share_pct) FROM deposit WHERE ore = o.id AND main) AS best,
        (SELECT count(DISTINCT blueprint) FROM ingredient WHERE name = o.name) AS blueprints
        FROM ore o ORDER BY o.name""")}


def ore(db, uid):
    o = one(db, "ore", uid)
    o["deposits"] = rows(db, "SELECT * FROM deposit WHERE ore = ? ORDER BY main DESC, share_pct DESC, group_pct DESC, place", (uid,))
    o["blueprints"] = db.execute("SELECT count(DISTINCT blueprint) FROM ingredient WHERE name = ?", (o["name"],)).fetchone()[0]
    o["refinable"] = any(r["name"] == o["name"] for r in trade.load().get("ores", ()))
    return o


def place_ores(db, name):
    return rows(db, """SELECT o.id, o.name, o.tier, d.* FROM deposit d JOIN ore o ON o.id = d.ore WHERE d.place = ?
                       ORDER BY d.method, d.main DESC, d.share_pct DESC, o.name""", (name,))


def place(db, name):
    found = place_ores(db, name)
    if not found:
        raise Problem(404, "No mining data for that place.")
    field = next((f["id"] for f in HALO["fields"] if f["place"] == name), None)
    return {"name": name, "system": found[0]["system"], "kind": found[0]["kind"], "parent": found[0]["parent"],
            "sites": max(r["sites"] for r in found), "field": field, "ores": found}


def quantum_stops(db):
    """Stanton starmap destinations a hauler would route between: planets, moons, stations and gateways."""
    return {r["name"]: r for r in rows(db, """SELECT name, type, x, y, z FROM marker WHERE system = 'stanton' AND quantum
        AND NOT hidden AND (type IN ('Planet', 'Moon') OR type LIKE 'Manmade%') AND name NOT LIKE 'Comm Array%'
        AND name NOT LIKE 'Wikelo%' AND name NOT LIKE 'The %' AND name NOT LIKE 'Security Post%' AND name NOT LIKE 'Covalex%'
        ORDER BY name""")}


def starmap(db, q):
    """Every place with a name and a position that the game itself shows, and what we know about each. The ones it hides stay hidden, apart from the jump points."""
    plain = lambda name: re.sub(r"\W|station$", "", re.sub(r" \(.*\)$", "", name.lower()))
    guide = {(p["system"], plain(p["name"])): p for p in trade.load().get("guide", [])}
    ores = {(r["system"], r["place"]) for r in rows(db, "SELECT DISTINCT system, place FROM deposit")}
    found = rows(db, """SELECT m.name, m.system, m.type, m.x, m.y, m.z, b.radius FROM marker m LEFT JOIN body b ON b.name = m.name AND b.system = m.system AND m.type IN ('Planet', 'Moon')
        WHERE m.type NOT IN ('Star', 'unknown') AND (NOT m.hidden OR m.type = 'JumpPoint' AND m.name LIKE '%Jump Point') GROUP BY m.system, m.name ORDER BY m.name""")
    out = []
    for p in found:
        system, far = p["system"].capitalize(), lambda b: math.dist((p["x"], p["y"], p["z"]), (b["x"], b["y"], b["z"]))
        known = guide.get((system, plain(p["name"])))
        orbit = re.match(r"([A-Z]{3})-L(\d) ", p["name"])
        mined = next((n for n in (p["name"], orbit and f"{orbit[1]} L{orbit[2]}") if (system, n) in ores), None)
        near = None
        if p["type"] != "Planet":
            body = min((b for b in found if b["radius"] and b["system"] == p["system"] and b is not p and (p["type"] != "Moon" or b["type"] == "Planet")), key=far, default=None)
            if body and (p["type"] == "Moon" or far(body) < body["radius"] * 10):
                near = {"name": body["name"], "radius": body["radius"], "on": far(body) < body["radius"] * 1.03}
        # 0 always shows, 1 from nearby, 2 from closer still
        rank = 0 if p["type"] in ("Planet", "JumpPoint") or known and known["kind"] in ("City", "Station") else 1 if p["type"] == "Moon" else 2
        out.append({**p, "system": system, "x": round(p["x"]), "y": round(p["y"]), "z": round(p["z"]), "rank": rank, "near": near,
                    "guide": known and known["id"], "has": known["has"] if known else [], "ores": mined})
    return {"places": out}


def halo(db, q):
    fields = []
    for f in HALO["fields"]:
        fields.append({**f, "ores": [o for o in place_ores(db, f["place"]) if o["main"]]})
    systems = {}
    for system in ("stanton", "nyx", "pyro"):
        systems[system] = {
            "planets": rows(db, "SELECT name, x, y FROM marker WHERE system = ? AND type = 'Planet'", (system,)),
            "stops": rows(db, """SELECT DISTINCT name, x, y FROM marker WHERE system = ? AND NOT hidden AND quantum
                AND (name LIKE '%Gateway' OR name LIKE '__R-L_ %' OR name LIKE '___-L_ %' OR name IN ('Levski', 'Checkmate', 'Ruin Station')
                     OR name LIKE 'Transit Point%' OR name LIKE 'People''s Service%')""", (system,)),
            "rocks": rows(db, """SELECT DISTINCT round(x) AS x, round(y) AS y FROM marker WHERE system = ?
                AND type LIKE 'Asteroid%' AND name NOT LIKE '%Base%' AND name NOT LIKE '%Station%'""", (system,)),
        }
    return {"halo": HALO["aaron_halo"], "fields": fields, "systems": systems, "stops": list(quantum_stops(db))}


def halo_routes(db, q):
    stops = quantum_stops(db)
    band = BANDS.get(number(q, "band", 5))
    if q.get("from") not in stops or not band:
        raise Problem(400, "Pick a starting point and a band from 1 to 10.")
    at = lambda r: (r["x"], r["y"], r["z"])
    bodies = [{"name": b["name"], "radius": b["radius"], "at": (b["x"], b["y"], b["z"])} for b in rows(db, """
        SELECT b.name, b.radius, m.x, m.y, m.z FROM body b JOIN marker m ON m.name = b.name AND m.system = b.system
        AND m.type IN ('Star', 'Planet', 'Moon') WHERE b.system = 'stanton'""")]
    start, found = stops[q["from"]], []
    for name, dest in stops.items():
        if name == q["from"]:
            continue
        passes = routes.crossings(at(start), at(dest), band)
        if passes:
            found.append({"to": name, "type": dest["type"], "at": at(dest), "passes": passes,
                          "blocked": routes.blockers(at(start), at(dest), bodies)})
    # Clear routes to the densest line first, then the ones that forgive a late exit.
    found.sort(key=lambda r: (bool(r["blocked"]), not r["passes"][0]["reaches_peak"], -r["passes"][0]["window"]))
    return {"from": {"name": q["from"], "at": at(start)}, "band": band, "routes": found}


def prices():
    data = trade.load()
    if not data:
        raise Problem(503, "Trade prices haven't downloaded yet. Try again in a minute." + (f" ({trade.STATE['error']})" if trade.STATE["error"] else ""))
    return data


def decimal(q, name, default, least=0):
    if not q.get(name):
        return default
    try:
        value = float(re.sub(r"[,\s]", "", q[name]))
    except ValueError:
        value = None
    if value is None or not least <= value <= 1e9:  # also turns away "nan" and "inf"
        raise Problem(400, "Use plain numbers: a load of at least 0.01 SCU, and quotes that aren't negative.")
    return value


def locations(q):
    if q.get("service") and q["service"] not in guide.SERVICES:
        raise Problem(400, "Pick a service from the list.")
    if q.get("area") and q["area"] not in guide.AREAS:
        raise Problem(400, "Pick a kind of place from the list.")
    found, page = guide.search(prices()["guide"], q.get("q"), q.get("service"), q.get("system"), q.get("area")), max(number(q, "page", 0), 0)
    return {"total": len(found), "page": page, "size": PAGE, "items": [{k: p[k] for k in ("id", "name", "kind", "system", "around", "has", "pads")} for p in found[page * PAGE:(page + 1) * PAGE]],
            "areas": guide.AREAS,
            "services": {k: v[0] for k, v in guide.SERVICES.items()}}


def location(uid):
    data = prices()
    p = next((p for p in data["guide"] if p["id"] == uid), None)
    if not p:
        raise Problem(404, "That location isn't in the guide.")
    at = {s["id"] for s in p["shops"]}
    goods = [{"name": g["name"], "buy": g["buy"], "sell": g["sell"], "seen": g["seen"]} for g in data["prices"] if g["at"] in at and (g["buy"] or g["sell"])]
    names = {str(o["id"]): o["name"] for o in data["ores"]}
    bonuses = [{"ore": names[i], "value": b["value"]} for r in data["refineries"] if r["id"] in at for i, b in r["bonus"].items() if i in names]
    return {**p, "goods": sorted(goods, key=lambda g: g["name"]), "bonuses": sorted(bonuses, key=lambda b: (-b["value"], b["ore"])), "services": {k: v[0] for k, v in guide.SERVICES.items()}}


def refining(q):
    data = prices()
    names = [o["name"] for o in data["ores"]]
    ore = next((o for o in data["ores"] if o["name"] == (q.get("ore") or "Quantainium")), None)
    method = q.get("method") or refine.SLOWEST["name"]
    if not ore or method not in refine.METHODS:
        raise Problem(400, "Pick an ore and a method from the lists.")
    scu = decimal(q, "scu", 32, 0.01)
    found = refine.compare(data, ore, scu, method, q.get("system"), decimal(q, "fee", None), decimal(q, "minutes", None))
    return {"ore": ore["name"], "scu": scu, "method": method, "ores": names, "priced": data["priced"], "error": trade.STATE["error"], **found,
            "sources": [refine.FACTS["methods_source"], refine.FACTS["yield_source"]], "timed": [n for n, o in refine.FACTS["ores"].items() if "quote" in o],
            "charged": [n for n, o in refine.FACTS["ores"].items() if "fee" in o]}


def trade_routes(q):
    data = prices()
    ship = next((s for s in data["ships"] if str(s["id"]) == q.get("ship")), None)
    if q.get("ship") and not ship:
        raise Problem(400, "That ship isn't in the list.")
    amounts = {k: number({k: re.sub(r"[,\s]", "", q[k])}, k, d) if q.get(k) else d
               for k, d in (("scu", ship["scu"] if ship else 100), ("budget", None), ("minutes", 30))}
    if amounts["scu"] < 1 or amounts["minutes"] < 1 or (amounts["budget"] or 0) < 0:
        raise Problem(400, "Cargo space and minutes must be at least 1, and the budget can't be negative.")
    speed, spool = trade.speed(data, ship)
    start, end = (trade.within(data, q[k]) if q.get(k) else None for k in ("from", "to"))
    if start == set() or end == set():
        raise Problem(400, "That place isn't in the list.")
    kinds = {k for k in trade.KINDS if q.get(k) == "1"}
    if q.get("law") not in (None, "", "yes", "no"):
        raise Problem(400, "Pick a kind of law from the list.")
    only = {i for i, t in data["terminals"].items() if (not kinds or t.get("kind") in kinds) and (not q.get("law") or bool(t.get("lawful")) == (q["law"] == "yes"))}
    found = trade.best(data, amounts["scu"], speed, spool, amounts["budget"], start, q.get("system"), q.get("legal") == "1",
                       amounts["minutes"], "run" if q.get("sort") == "run" else "hour", end=end, only=only, goods=trade.cargo(data, q["cargo"]) if q.get("cargo") else None)
    return {"scu": amounts["scu"], "minutes": amounts["minutes"], "speed": speed, "speed_known": bool(ship and ship["speed"]), "priced": data["priced"],
            "error": trade.STATE["error"], "total": len(found), "items": found[:trade.SHOWN], "ships": [trade.brief(s) for s in data["ships"]],
            "cargo": trade.searchable(data), "starts": trade.choices(data, {p["at"] for p in data["prices"] if p["buy"]}), "ends": trade.choices(data, {p["at"] for p in data["prices"] if p["sell"]})}


def page_version():
    """Changes when an update brings new pages, so an open one knows to load again."""
    return f"{max((WEB / name).stat().st_mtime_ns for name, _ in FILES.values()):x}"


def live_state(tablet, picked=None):
    saved, said = live.settings(), live.GAME.snapshot()
    ship = said["now"] and said["now"]["ship"]
    stock = next((c["missiles"] for c in trade.load().get("craft", []) if c["game"] == ship["name"]), None) if ship else None
    out = {**said, "stock_missiles": stock, "runs": loaded_runs(saved, said, picked), "page": page_version(), "tablet": tablet}
    return out if tablet else {**out, "address": saved["address"], "ready": bool(saved["passphrase"]), "commands": bool(saved.get("commands")), "tablets": len(saved["tablets"])}


RUNS = 6  # loaded at once
_runs = threading.RLock()
_plans = {}  # by ship, the last plan and what it was made for: a page asks up to four times a second, and each can pick its own ship


def saved_runs(saved):
    old = saved.get("route")  # a single one, before they could be stacked
    return saved.get("runs") or ([{**old, "id": old["loaded"]}] if old else [])


def loaded_runs(saved, said, picked=None):
    data, runs = trade.load(), saved_runs(saved)
    if not data:
        return None
    with _runs:
        nearby.settle(data, runs, live.GAME.moves(), live.GAME.runs)
        items = [{**{k: r[k] for k in ("id", "name", "from", "to", "scu", "buy", "sell", "cost")}, "kind": r.get("kind"), **live.GAME.runs[r["id"]]} for r in runs]
        now, ship = said["now"], nearby.ship(data, picked, said["flown"])
        here = nearby.locate(data, now["where"]) if now else None
        if here and here["orbit"]:
            live.GAME.left = here
        here, since = nearby.start(here, live.GAME.left or nearby.origin(data, items))
        tracked = nearby.goal(data, now["contract"], here and here["system"]) if now else None
        about, uid = [tracked, since, [(r["id"], r["scu"], r["stage"]) for r in items], here and [here["place"], here["orbit"]], data["priced"]], ship and ship["id"]
        if uid not in _plans or _plans[uid][0] != about:
            todo = [r for r in items if r["stage"] < 2] + ([tracked] if tracked else [])
            _plans[uid] = about, {**nearby.plan(data, todo, here, ship and ship["scu"], *trade.speed(data, ship), away=bool(since)), "since": since}
        return {"items": items, "plan": _plans[uid][1]}


def change_route(sent):
    with _runs:
        runs = saved_runs(live.settings())
        if "id" in sent:
            runs = change_run(runs, sent)
        elif sent.get("clear"):
            runs = []
        else:
            runs = add_run(runs, sent)
        live.save(runs=runs, route=None)


def change_run(runs, sent):
    run = next((r for r in runs if r["id"] == sent["id"]), None)
    if not run:
        raise Problem(400, "That trade route isn't loaded any more.")
    if sent.get("clear"):
        return [r for r in runs if r is not run]
    if "scu" in sent:
        if type(sent["scu"]) is not int or not 0 < sent["scu"] <= nearby.MOST:
            raise Problem(400, "The amount should be a whole number of SCU, at least 1.")
        run.update(scu=sent["scu"], cost=sent["scu"] * run["buy"])
    elif sent.get("stage") in (1, 2):
        run["marked"] = sent["stage"]
    elif sent.get("stage") == 0:
        # Going back to the start also forgets what was paid before.
        run.update(marked=0, loaded=round(time.time() * 1000))
        live.GAME.runs.pop(run["id"], None)
    else:
        raise Problem(400, "Pick what to change.")
    return runs


def add_run(runs, sent):
    mission = "mission" in sent
    new = (nearby.haul if mission else nearby.load)(prices(), sent)
    if not new:
        raise Problem(400, "Say what it is, and pick the places from the list." if mission else "That route isn't on offer any more.")
    # Loading one again that hasn't started only updates it.
    ends = lambda r: (r["name"], r["from"]["id"], r["to"]["id"])
    begun = lambda r: r["marked"] or live.GAME.runs.get(r["id"], {}).get("stage")
    runs = [r for r in runs if ends(r) != ends(new) or begun(r)]
    if len(runs) >= RUNS:
        raise Problem(400, f"{RUNS} runs are planned already. Remove one on the Live page first.")
    at = round(time.time() * 1000)
    return [*runs, {"marked": 0, **new, "id": max([at, *(r["id"] + 1 for r in runs)]), "loaded": at}]


def about_job(db, data, job):
    """What our own data says about a contract the game sent, and the place it names."""
    found = nearby.contract(db, job)
    if found:
        said = list(advice(db, found.pop("ids")).values())  # the hardest version, when it could be several
        found["briefed"] = not said  # no enemies or cargo downloaded for a mission without blueprints, so only its briefing can say
        said = said or [advise.advise(advise.facts({}, {}), found["description"])]
        found["advice"] = max(said, key=lambda a: -1 if a["level"] is None else a["level"], default=None)
    system = found and found["systems"] if found and "," not in (found["systems"] or ",") else None
    spot = data and (nearby.goal(data, {**job, "total": 0}, system) or nearby.goal(data, {**job, "total": 0, "objective": job["title"]}, system))
    return {"about": found, "place": spot["to"] if spot else None}


def live_nearby(picked=None):
    """What SCHIT can say about where you are, what you can spend, the contract you track, and the ship you picked or else last flew."""
    said = live.GAME.snapshot()
    now = said["now"]
    if not now or not now["playing"]:
        return {"playing": False}
    data, out = trade.load(), {"playing": True, "here": None, "nearest": [], "trade": None, "jobs": {}, "ships": [], "rocks": None, "money": live.GAME.money(), "places": [],
                               "services": {k: v[0] for k, v in guide.SERVICES.items()}}
    if data:
        here = nearby.locate(data, now["where"])
        out["here"] = here and {k: here[k] for k in ("system", "label", "place")}
        out["places"] = sorted({p["name"] for p in data["guide"]})
        out["nearest"] = nearby.nearest(data, here)
        out["ships"] = [trade.brief(s) for s in data["ships"]]
        flown = nearby.ship(data, picked, said["flown"])
        start, scope = nearby.sellers(data, here)
        out["trade"] = {"ship": flown and trade.brief(flown), "scope": scope, "budget": now["balance"], "items": []}
        if flown and start and now["balance"] > 0:
            out["trade"]["items"] = trade.best(data, flown["scu"], *trade.speed(data, flown), now["balance"], start, legal=True)[:5]
    if (said["jobs"] or now["seat"]) and sync.DB.exists():
        db = sync.connect()
        try:
            out["jobs"] = {j["key"]: about_job(db, data, j) for j in said["jobs"]}
            out["rocks"] = nearby.rocks(db, now["where"], "Ship" if now["ship"] is None or now["ship"]["flies"] else "Vehicle") if now["seat"] else None
        finally:
            db.close()
    return out


def change_live(what, sent):
    if what == "settings":
        address = live.good_address(str(sent.get("address") or live.ADDRESS))
        passphrase = str(sent.get("passphrase") or "").strip() or live.settings()["passphrase"]
        if not address:
            raise Problem(400, "The address should look like 192.168.1.20 or 192.168.1.20:2942.")
        if not passphrase or len(passphrase) > 128 or not passphrase.isascii() or not passphrase.isprintable():
            raise Problem(400, "Paste the passphrase from the game's options.")
        live.save(address=address, passphrase=passphrase, paused=False)
        live.GAME.restart()
    elif what == "off":
        live.save(passphrase="", paused=False)
        live.GAME.restart()
    elif what == "pause":
        live.GAME.pause(sent.get("off") is True)
    elif what == "commands":
        live.save(commands=sent.get("on") is True)
    elif what == "press":
        wrong = live.GAME.press(str(sent.get("what")), str(sent.get("to")))
        if wrong:
            raise Problem(409, wrong)
    elif what == "drop":
        live.GAME.drop(sent.get("key"))
    elif what == "route":
        change_route(sent)
    elif what == "code":
        return live.new_code()
    elif what == "forget":
        live.save(tablets=[])
    else:
        raise Problem(404, "No such address.")
    return {"ok": True}


LISTS = {"status": status, "search": search, "blueprints": blueprints, "missions": missions, "ores": ores, "halo": halo, "starmap": starmap,
         "routes": halo_routes}
SINGLE = {"blueprint": blueprint, "mission": mission, "ore": ore, "place": place}


def answer(path, q):
    parts = [unquote(p) for p in path.split("/")[2:]]
    if parts == ["health"]:
        return {"ok": True}
    if parts == ["trade"]:
        return trade_routes(q)
    if parts == ["refine"]:
        return refining(q)
    if parts == ["locations"]:
        return locations(q)
    if parts == ["vehicles"]:
        return {"items": prices()["craft"]}
    if len(parts) == 2 and parts[0] == "location":
        return location(parts[1])
    if not sync.DB.exists():
        if parts == ["status"]:
            return {"sync": sync.STATE, "meta": {}, "counts": {}, "types": [], "ingredients": [], "scopes": []}
        raise Problem(503, "The first download of game data is still running.")
    db = sync.connect()
    try:
        if len(parts) == 1 and parts[0] in LISTS:
            return LISTS[parts[0]](db, q)
        if len(parts) == 2 and parts[0] in SINGLE:
            return SINGLE[parts[0]](db, parts[1])
    finally:
        db.close()
    raise Problem(404, "No such address.")


class Handler(BaseHTTPRequestHandler):
    server_version = "schit"
    tablet = False

    def may_see_live(self):
        """Telemetry is for the player's own screens: this computer, and tablets that were given a code."""
        if self.tablet:
            jar = dict(c.strip().split("=", 1) for c in (self.headers.get("Cookie") or "").split(";") if "=" in c)
            if not live.paired(jar.get("schit")):
                raise Problem(401, "This device isn't paired yet.")
        elif not re.fullmatch(r"(localhost|127\.0\.0\.1|\[::1\])(:\d+)?", self.headers.get("Host") or ""):
            raise Problem(403, "Live data on another device needs the tablet address. The README has the steps.")

    def body(self):
        size = self.headers.get("Content-Length") or "0"
        if not size.isdigit() or int(size) > 4096:
            raise Problem(400, "That is too long.")
        try:
            sent = json.loads(self.rfile.read(int(size)) or b"{}")
        except ValueError:
            sent = None
        if not isinstance(sent, dict):
            raise Problem(400, "The server couldn't read that.")
        return sent

    def reply(self, code, body, kind="application/json", cookie=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        if cookie:
            self.send_header("Set-Cookie", f"schit={cookie}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def handle_safely(self, work):
        try:
            work()
        except Problem as e:
            self.reply(e.code, {"error": str(e)})
        except BrokenPipeError:
            pass
        except Exception:
            traceback.print_exc()
            self.reply(500, {"error": "Something broke on the server. Its log has the details."})

    def do_GET(self):
        self.handle_safely(self.get)

    do_HEAD = do_GET

    def get(self):
        url = urlsplit(self.path)
        if url.path in ("/api/live", "/api/live/nearby", "/api/live/log"):
            self.may_see_live()
            if url.path == "/api/live/log":
                return self.reply(200, live.GAME.log())
            picked = parse_qs(url.query).get("ship", [None])[0]
            return self.reply(200, live_state(self.tablet, picked) if url.path == "/api/live" else live_nearby(picked))
        if url.path.startswith("/api/"):
            return self.reply(200, answer(url.path, {k: v[0] for k, v in parse_qs(url.query).items()}))
        if url.path not in FILES:
            raise Problem(404, "No such page.")
        name, kind = FILES[url.path]
        self.reply(200, (WEB / name).read_bytes(), kind)

    def do_POST(self):
        self.handle_safely(self.post)

    def post(self):
        # The custom header stops other websites from triggering this through a visitor's browser.
        if self.headers.get("X-SCHIT") != "1":
            raise Problem(404, "No such address.")
        if self.tablet:
            if self.path != "/api/live/pair":
                raise Problem(403, "Do that on the computer SCHIT runs on.")
            token = live.pair(str(self.body().get("code") or ""))
            if not token:
                raise Problem(400, "That code didn't work. Get a new one on the computer SCHIT runs on.")
            return self.reply(200, {"ok": True}, cookie=token)
        if self.path.startswith("/api/live/"):
            self.may_see_live()
            return self.reply(200, change_live(self.path.removeprefix("/api/live/"), self.body()))
        if self.path != "/api/sync":
            raise Problem(404, "No such address.")
        if sync.STATE["running"]:
            raise Problem(409, "A sync is already running.")
        threading.Thread(target=sync.run, kwargs={"force": True}, daemon=True).start()
        threading.Thread(target=trade.run, kwargs={"force": True}, daemon=True).start()
        self.reply(202, {"ok": True})

    def log_message(self, *args):
        pass


class Tablet(Handler):
    """The same site on its own port, for other devices at home. Its port is how we know a visitor isn't this computer."""
    tablet = True


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8770)
    p.add_argument("--tablet-host", default=os.environ.get("SCHIT_TABLET", "127.0.0.1"), help="0.0.0.0 lets tablets on your network connect")
    p.add_argument("--tablet-port", type=int, default=8771)
    p.add_argument("--no-sync", action="store_true", help="serve the data already downloaded")
    a = p.parse_args()
    if not a.no_sync:
        threading.Thread(target=sync.forever, daemon=True).start()
        threading.Thread(target=trade.forever, daemon=True).start()
    live.GAME.start()
    threading.Thread(target=ThreadingHTTPServer((a.tablet_host, a.tablet_port), Tablet).serve_forever, daemon=True).start()
    print(f"SCHIT is on http://{a.host}:{a.port}", flush=True)
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
