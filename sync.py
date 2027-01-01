"""Copies crafting, mission and mining data from the Star Citizen Wiki API into SQLite.

Two stages, so the site is useful within seconds of a first start:
1. blueprints, missions, ores and coordinates go into a new file that replaces the old one;
2. each blueprint's own record adds drop chances and quality effects, over a few minutes.
"""

import json
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import advise

API = os.environ.get("SCHIT_API", "https://api.star-citizen.wiki/api")
DATA = Path(os.environ.get("SCHIT_DATA", Path(__file__).parent / "data"))
DB = DATA / "schit.db"
SCHEMA = 1            # raise when the tables below change; forces a fresh sync
CHECK_EVERY = 24 * 3600
REFRESH_AFTER = 7 * 24 * 3600
WORKERS = 3           # a volunteer-run API: be gentle

TABLES = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE blueprint (id TEXT PRIMARY KEY, key TEXT, name TEXT, type TEXT, type_label TEXT, grade TEXT,
  seconds INTEGER, is_default INTEGER, dismantle TEXT, url TEXT);
CREATE TABLE ingredient (blueprint TEXT, name TEXT, kind TEXT, quantity REAL, scu REAL);
CREATE TABLE detail (blueprint TEXT PRIMARY KEY, parts TEXT, unlocks TEXT);
CREATE TABLE mission (id TEXT PRIMARY KEY, key TEXT, title TEXT, giver TEXT, faction TEXT, description TEXT,
  scope TEXT, legal INTEGER, released INTEGER, systems TEXT, min_rank TEXT, max_rank TEXT, reward_min INTEGER,
  reward_max INTEGER, reputation INTEGER, minutes INTEGER, once INTEGER, shareable INTEGER, url TEXT);
CREATE TABLE reward (mission TEXT, blueprint TEXT, chance REAL, PRIMARY KEY (mission, blueprint));
CREATE TABLE ore (id TEXT PRIMARY KEY, name TEXT, raw_name TEXT, tier TEXT, methods TEXT, instability REAL,
  resistance REAL, description TEXT, url TEXT);
CREATE TABLE deposit (ore TEXT, place TEXT, system TEXT, kind TEXT, parent TEXT, method TEXT, table_name TEXT,
  sites INTEGER, group_pct REAL, share_pct REAL, signature INTEGER, cluster_min INTEGER, cluster_max INTEGER,
  quality_min INTEGER, quality_max INTEGER, rock TEXT, main INTEGER, content_min REAL, content_max REAL);
CREATE TABLE marker (name TEXT, system TEXT, type TEXT, x REAL, y REAL, z REAL, hidden INTEGER, quantum INTEGER);
CREATE TABLE body (name TEXT, system TEXT, radius REAL);
CREATE VIRTUAL TABLE search USING fts5(kind UNINDEXED, id UNINDEXED, title, body, tokenize='unicode61 remove_diacritics 2');
CREATE INDEX i1 ON ingredient(blueprint); CREATE INDEX i2 ON ingredient(name);
CREATE INDEX i3 ON reward(blueprint); CREATE INDEX i4 ON deposit(ore); CREATE INDEX i5 ON deposit(place);
CREATE INDEX i6 ON mission(key);
"""

STATE = {"running": False, "stage": None, "done": 0, "total": 0, "error": None, "checked": None}
_lock = threading.Lock()


def fetch(path, **params):
    url = f"{API}/{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "python-sc-client/1.0"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500 or attempt == 4:
                raise
            wait = e.headers.get("Retry-After", "")
            time.sleep(min(int(wait), 120) if wait.isdigit() else 2 ** attempt * 2)
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
            if attempt == 4:
                raise
            time.sleep(2 ** attempt * 2)


def pages(path, **params):
    number = 1
    while True:
        page = fetch(path, **params, **{"page[size]": 200, "page[number]": number})
        yield from page["data"]
        if number >= page["meta"]["last_page"]:
            return
        number += 1


def connect(path=None):
    db = sqlite3.connect(path or DB, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def plain(text):
    """Game text carries markup such as <EM4> and slots such as [TargetName|Last]; keep the words."""
    text = re.sub(r"</?\w+>|<= \w+ =>", "", text or "").replace("\\n", "\n")
    slot = lambda m: "(" + re.sub(r"(?<=[a-z])(?=[A-Z])", " ", m[1].split("|")[0]).lower() + ")"
    return re.sub(r"\[(\w+(?:\|\w+)?)\]", slot, text).strip()


def mission_title(m):
    """Some contracts get their title from a slot the game fills in, so there is no title to show."""
    title = plain(m["title"])
    if title and not re.fullmatch(r"\([^)]*\)", title):
        return title
    return f"Untitled {(m['reward_scope'] or 'contract').lower()} contract"


def ore_name(raw, refined=None):
    """'Agricium (Ore)', 'Raw Ice' and friends, named the way recipes name them."""
    return refined or re.sub(r"^Raw\s+|\s*\((Ore|Raw|R)\)$", "", raw or "").strip()


def last_id(link):
    return urllib.parse.urlsplit(link or "").path.rstrip("/").rsplit("/", 1)[-1]


def place_name(loc):
    """The Halo's ore table hangs off the star itself; the numbered bases share it but sit elsewhere."""
    if loc["type"] == "Star" and loc["name"] == "Stanton":
        return "Aaron Halo"
    if loc["name"].startswith("Mining Base #"):
        return "Numbered mining bases"
    return loc["name"]


def scan_signatures(version, ores):
    """Radar signature per (ore table, rock). Only location records carry it, so ask one location per table."""
    sample = {}
    for c in ores:
        for loc in c["locations"]:
            for res in loc.get("resources") or []:
                for table in res.get("provider_names") or []:
                    sample.setdefault(table, loc["uuid"])
    with ThreadPoolExecutor(WORKERS) as pool:
        got = pool.map(lambda i: fetch(f"locations/{i}", version=version, include="resources")["data"], set(sample.values()))
        return {(table, res["key"]): res["signature"] for loc in got for group in loc.get("resources") or []
                for res in group["resources"] for table in res.get("provider_names") or [] if res.get("signature")}


def deposits(ore_id, names, locations, signatures):
    """One row per kind of rock holding the ore. `main` rocks are named after it; the rest carry a little of it."""
    rows = {}
    for loc in locations:
        for res in loc.get("resources") or []:
            if res.get("resource_kind") != "mineable":
                continue
            cluster = res.get("clustering") or {}
            tables = sorted(res.get("provider_names") or [])
            table = ", ".join(tables)
            signature = next((signatures[t, res["key"]] for t in tables if (t, res["key"]) in signatures), None)
            method = {"SpaceShip_Mineables": "Ship", "GroundVehicle_Mineables": "Vehicle",
                      "FPS_Mineables": "Hand"}.get(res.get("group_name"), res.get("group_name"))
            mine = [m for m in res.get("materials") or [] if m.get("is_current")]
            group = max((m.get("group_probability_percent") or 0 for m in mine), default=loc.get("group_probability_percent"))
            key = (place_name(loc), loc["system"], method, signature, res.get("relative_probability_max_percent"),
                   cluster.get("min_size"), cluster.get("max_size"), res.get("label"))
            row = rows.setdefault(key, {"sites": set(), "row": [
                ore_id, place_name(loc), loc["system"].replace(" System", ""), loc["type"], loc.get("parent_name"), method,
                table, 0, group, res.get("relative_probability_max_percent"), signature,
                cluster.get("min_size"), cluster.get("max_size"), res.get("quality_min"), res.get("quality_max"),
                res.get("label"), int(res.get("label") in names), min((m["min_percentage"] for m in mine), default=None),
                max((m["max_percentage"] for m in mine), default=None)]})
            row["sites"].add(loc["uuid"])
    for r in rows.values():
        r["row"][7] = len(r["sites"])
        yield r["row"]


def insert(db, table, rows):
    rows = list(rows)
    if rows:
        db.executemany(f"INSERT OR IGNORE INTO {table} VALUES ({','.join('?' * len(rows[0]))})", rows)
    return len(rows)


def build(version):
    """Stage 1: a complete new database, swapped in only once it is whole."""
    new = DATA / "schit.new.db"
    new.unlink(missing_ok=True)
    db = connect(new)
    db.executescript(TABLES)

    STATE.update(stage="Blueprints", done=0, total=5)
    for b in pages("blueprints", version=version):
        out = b.get("output") or {}
        name = b["output_name"] or b["key"]
        insert(db, "blueprint", [(b["uuid"], b["key"], name, out.get("type"), out.get("type_label"), out.get("grade"),
                                  b["craft_time_seconds"], int(bool(b["is_available_by_default"])),
                                  json.dumps([[d["name"], d["quantity_scu"]] for d in b.get("dismantle_returns") or []]),
                                  b["web_url"])])
        insert(db, "ingredient", [(b["uuid"], ore_name(i["name"]), i["kind"], i["quantity"], i["quantity_scu"])
                                  for i in b["ingredients"]])
        insert(db, "search", [("blueprint", b["uuid"], name,
                               " ".join([out.get("type_label") or ""] + [ore_name(i["name"]) for i in b["ingredients"]]))])

    STATE.update(stage="Missions", done=1)
    # Every mission in the game, so the Live page knows the contract you're on; those no longer in it only matter for the blueprints they gave.
    for m in pages("missions", version=version):
        if not m["released"] and not m.get("blueprints"):
            continue
        low, high = m.get("min_standing") or {}, m.get("max_standing") or {}
        title = mission_title(m)
        rank = lambda s: None if "PLACEHOLDER" in (s.get("name") or "") else s.get("name")
        insert(db, "mission", [(m["uuid"], m["debug_name"], title, m["mission_giver"], (m.get("faction") or {}).get("name"),
                                plain(m["description"]), m["reward_scope"], int(not m["illegal"]), int(bool(m["released"])),
                                ", ".join(m["star_systems"] or []), rank(low), rank(high), m["reward_min"], m["reward_max"],
                                m["reputation_amount"], m["time_to_complete_minutes"], int(bool(m["once_only"])),
                                int(bool(m["shareable"])), m["web_url"])])
        insert(db, "reward", [(m["uuid"], last_id(b["link"]), None) for b in m.get("blueprints") or []])
        insert(db, "search", [("mission", m["uuid"], title, " ".join(filter(None, [
            m["mission_giver"], (m.get("faction") or {}).get("name"), m["reward_scope"], *(m["star_systems"] or [])])))])

    STATE.update(stage="Ores", done=2)
    ids = [c["uuid"] for c in pages("commodities", version=version, **{"filter[kind]": "mineable"}) if c["name"]]
    with ThreadPoolExecutor(WORKERS) as pool:
        found = [r["data"] for r in pool.map(lambda i: fetch(f"commodities/{i}", version=version), ids)]
    located = {ore_name(c["name"], (c.get("refined_version") or {}).get("name")) for c in found if c["locations"]}
    signatures = scan_signatures(version, found)
    for c in found:
        name = ore_name(c["name"], (c.get("refined_version") or {}).get("name"))
        if not c["locations"] and name in located:
            continue  # a second record for an ore we already have
        rows = list(deposits(c["uuid"], {name, ore_name(c["name"])}, c["locations"], signatures))
        insert(db, "deposit", rows)
        insert(db, "ore", [(c["uuid"], name, c["name"], c["tier"], ", ".join(sorted({r[5] for r in rows if r[5]})),
                            c["instability"], c["resistance"], plain(c["description"]), c["web_url"])])
        insert(db, "search", [("ore", c["uuid"], name, " ".join(sorted({c["name"]} | {r[1] for r in rows} | {r[2] for r in rows})))])
    for r in db.execute("SELECT DISTINCT place, system FROM deposit").fetchall():
        insert(db, "search", [("place", r["place"], r["place"], r["system"])])

    STATE.update(stage="Star maps", done=3)
    seen = set()
    for p in fetch("locations/positions", version=version)["data"]:
        spot = (p["name"], p["system"], round(p["x"], -3), round(p["y"], -3))
        if spot not in seen and "UNINITIALIZED" not in p["name"]:
            seen.add(spot)
            insert(db, "marker", [(p["name"], p["system"], p["type"], p["x"] / 1000, p["y"] / 1000, p["z"] / 1000,
                                   int(p["hidden"]), int(p["qt_valid"]))])
    for kind in ("Star", "Planet", "Moon"):
        for b in pages("locations", version=version, **{"filter[type_name]": kind}):
            radius = (b.get("quantum_travel") or {}).get("obstruction_radius") or 0
            insert(db, "body", [(b["name"], (b["system"] or "").replace(" System", "").lower(), radius / 1000)])

    counts = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("blueprint", "mission", "ore", "deposit", "marker")}
    if not all(counts.values()):
        raise RuntimeError(f"The API returned an empty list: {counts}")
    insert(db, "meta", [("missions", "all"), ("version", version), ("schema", str(SCHEMA)), ("synced", str(int(time.time())))])
    have = read_meta()
    if have.get("version") == version and have.get("schema") == str(SCHEMA):  # same patch: keep the slow stage's work
        old = connect()
        insert(db, "detail", [tuple(r) for r in old.execute("SELECT * FROM detail")])
        if has_facts(old):
            db.execute("CREATE TABLE facts (mission TEXT PRIMARY KEY, data TEXT)")
            insert(db, "facts", [tuple(r) for r in old.execute("SELECT * FROM facts")])
        old.close()
        for r in db.execute("SELECT * FROM detail").fetchall():
            set_chances(db, r["blueprint"], json.loads(r["unlocks"]))
    db.commit()
    db.close()
    os.replace(new, DB)


def set_chances(db, blueprint, unlocks):
    for u in unlocks:
        db.execute("""INSERT INTO reward SELECT id, ?, ? FROM mission WHERE key = ?
                      ON CONFLICT DO UPDATE SET chance = excluded.chance""", (blueprint, u["chance"], u["key"]))


def add_details(version):
    """Stage 2: one request per blueprint. Safe to stop; the next run carries on."""
    db = connect()
    todo = [r[0] for r in db.execute("SELECT id FROM blueprint WHERE id NOT IN (SELECT blueprint FROM detail)")]
    STATE.update(stage="Drop chances and quality effects", done=0, total=len(todo))
    with ThreadPoolExecutor(WORKERS) as pool:
        for start in range(0, len(todo), 30):
            batch = todo[start:start + 30]
            for uid, got in zip(batch, pool.map(lambda i: fetch(f"blueprints/{i}", version=version), batch)):
                b = got["data"]
                parts = [{"name": g["name"],
                          "needs": [{"name": ore_name(c["name"]), "scu": c.get("quantity_scu"), "quantity": c.get("quantity"),
                                     "min_quality": c.get("min_quality")} for c in g.get("children") or []],
                          "effects": [{"label": m["label"], "better": m["better_when"],
                                       "low": (m.get("modifier_range") or {}).get("at_min_quality"),
                                       "high": (m.get("modifier_range") or {}).get("at_max_quality")}
                                      for m in g.get("modifiers") or []]} for g in b.get("requirement_groups") or []]
                unlocks = [{"key": u["debug_name"], "title": mission_title(u), "chance": u["chance"], "url": u["web_url"]}
                           for u in b.get("unlocking_missions") or []]
                db.execute("INSERT OR REPLACE INTO detail VALUES (?,?,?)", (uid, json.dumps(parts), json.dumps(unlocks)))
                set_chances(db, uid, unlocks)
            db.commit()
            STATE["done"] = start + len(batch)
    db.close()


def has_facts(db):
    """Not there until stage 3 has begun: older data was built without it."""
    return db.execute("SELECT 1 FROM sqlite_master WHERE name = 'facts'").fetchone() is not None


def add_facts(version):
    """Stage 3: one request per mission that awards blueprints, for what advise.py goes by. The rest would be 1,300 more requests, too many for a volunteer-run site. Safe to stop, like the one before."""
    db = connect()
    db.execute("CREATE TABLE IF NOT EXISTS facts (mission TEXT PRIMARY KEY, data TEXT)")
    todo = [r[0] for r in db.execute("SELECT id FROM mission WHERE id IN (SELECT mission FROM reward) AND id NOT IN (SELECT mission FROM facts)")]
    if todo:
        STATE.update(stage="Mission enemies and cargo", done=0, total=len(todo))
        sizes = {key: v.get("size_class") for v in pages("vehicles") for key in (v.get("class_name"), v.get("game_name"))}
        with ThreadPoolExecutor(WORKERS) as pool:
            for start in range(0, len(todo), 30):
                batch = todo[start:start + 30]
                got = pool.map(lambda i: fetch(f"missions/{i}", version=version)["data"], batch)
                db.executemany("INSERT OR REPLACE INTO facts VALUES (?,?)", [(uid, json.dumps(advise.facts(m, sizes))) for uid, m in zip(batch, got)])
                db.commit()
                STATE["done"] = start + len(batch)
    db.close()


def read_meta():
    if not DB.exists():
        return {}
    db = connect()
    try:
        return {r["key"]: r["value"] for r in db.execute("SELECT * FROM meta")}
    except sqlite3.DatabaseError:
        return {}
    finally:
        db.close()


def run(force=False):
    """Bring the data up to date. Returns False if a sync is already going."""
    if not _lock.acquire(blocking=False):
        return False
    try:
        STATE.update(running=True, error=None, stage="Checking the game version", done=0, total=0)
        DATA.mkdir(parents=True, exist_ok=True)
        version = next(v["code"] for v in fetch("game-versions")["data"] if v["is_default"])
        have = read_meta()
        stale = time.time() - int(have.get("synced", 0)) > REFRESH_AFTER
        if force or stale or have.get("version") != version or have.get("schema") != str(SCHEMA) or have.get("missions") != "all":
            build(version)
        add_details(version)
        add_facts(version)
        STATE["checked"] = int(time.time())
    except Exception as e:  # keep serving the data we have, and say what went wrong
        STATE["error"] = f"{type(e).__name__}: {e}"
        print("Sync failed:", STATE["error"], flush=True)
    finally:
        STATE.update(running=False, stage=None)
        _lock.release()
    return True


def forever():
    while True:
        run()
        time.sleep(CHECK_EVERY if not STATE["error"] else 900)


if __name__ == "__main__":
    import sys
    run(force="--force" in sys.argv)
    print(STATE)
