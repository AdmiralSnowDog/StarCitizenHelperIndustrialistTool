import json
import os
import re
import sqlite3
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import advise
import guide
import live
import nearby
import refine
import routes
import service
import sync
import trade

V = "9.9.9-LIVE.1"
ARC_L1 = (16729220.0, -19942048.2, 2239.8)  # ARC-L1 Wide Forest Station
CRU_L4 = (-7173768.3, -17750056.5, -2174.8)  # CRU-L4 Shallow Fields Station


def rock(name, percent, material, uid, main_pct=(20, 80), table="HPP_AaronHalo"):
    return {"key": f"Rock_{name}", "label": name, "group_name": "SpaceShip_Mineables", "resource_kind": "mineable",
            "provider_names": [table], "relative_probability_max_percent": percent, "quality_min": 1, "quality_max": 1000,
            "clustering": {"min_size": 2, "max_size": 4},
            "materials": [{"uuid": uid, "is_current": True, "min_percentage": main_pct[0], "max_percentage": main_pct[1], "group_probability_percent": 30}]}


def loc(name, kind, uid, *rocks):
    return {"name": name, "type": kind, "uuid": uid, "system": "Stanton System", "parent_name": None, "resources": list(rocks)}


def mission(uid, title, released=True, **more):
    return {"uuid": uid, "debug_name": f"key_{uid}", "title": title, "mission_giver": "Adagio", "faction": {"name": "Adagio"},
            "description": "Go to <EM4>[Location|Address]</EM4>", "reward_scope": "Salvage", "illegal": False, "released": released,
            "star_systems": ["Pyro"], "min_standing": {"name": "Neutral"}, "max_standing": None, "reward_min": None, "reward_max": None,
            "reputation_amount": 100, "time_to_complete_minutes": 15, "once_only": False, "shareable": True, "web_url": "https://x/m",
            "blueprints": [{"name": "Laser", "link": f"https://x/api/blueprints/bp1?version={V}"}], **more}


BLUEPRINT = {"uuid": "bp1", "key": "BP_1", "output_name": "Omnisky III Cannon", "craft_time_seconds": 540, "is_available_by_default": False,
             "output": {"type": "WeaponGun", "type_label": "Weapon Gun", "grade": "1"}, "web_url": "https://x/b", "dismantle_returns": [],
             "ingredients": [{"name": "Beryl", "kind": "resource", "quantity": None, "quantity_scu": 0.36}]}
BERYL = {"uuid": "ore1", "name": "Beryl (Raw)", "refined_version": {"name": "Beryl"}, "tier": "rare", "instability": 1, "resistance": 0.5,
         "description": "Shiny", "web_url": "https://x/o", "locations": [
             loc("Stanton", "Star", "s", rock("Beryl", 18, "Beryl", "ore1"), rock("Quantainium", 2, "Beryl", "ore1", (5, 10))),
             loc("Mining Base #AAA-111", "Asteroid", "m1", rock("Beryl", 18, "Beryl", "ore1")),
             loc("Mining Base #BBB-222", "Asteroid", "m2", rock("Beryl", 18, "Beryl", "ore1"))]}


def fake_fetch(path, **params):
    page = lambda items: {"data": items, "meta": {"last_page": 1}}
    if path == "game-versions":
        return {"data": [{"code": "old", "is_default": False}, {"code": V, "is_default": True}]}
    if path == "blueprints":
        return page([BLUEPRINT, {**BLUEPRINT, "uuid": "bp2", "key": "BP_2", "output_name": "Starter Knife", "is_available_by_default": True}])
    if path.startswith("blueprints/"):
        uid = path.split("/")[1]
        unlocks = [{"debug_name": "key_m1", "title": "Need Salvagers", "chance": 0.25, "web_url": "https://x/m"}] if uid == "bp1" else []
        return {"data": {**BLUEPRINT, "uuid": uid, "requirement_groups": [], "unlocking_missions": unlocks}}
    if path == "missions":
        return page([mission("m1", "Need Salvagers"), mission("m2", "<= UNINITIALIZED =>"), mission("m3", "Old Job", released=False),
                     {**mission("m4", "Retake Boarded Vessel"), "blueprints": None, "reward_min": 1000, "reward_max": 3000}, {**mission("m5", "Cut Job", released=False), "blueprints": None}])
    if path.startswith("missions/"):
        assert path != "missions/m4", "no request of its own for a mission without blueprints"
        return {"data": {"mission_type": "Salvage"}}
    if path == "vehicles":
        return page([{"class_name": "BIG", "game_name": "Big", "size_class": 6}])
    if path == "commodities":
        return page([BERYL])
    if path == "commodities/ore1":
        return {"data": BERYL}
    if path == "locations/positions":
        spot = lambda n, kind, p: {"name": n, "type": kind, "system": "stanton", "x": p[0] * 1000, "y": p[1] * 1000, "z": p[2] * 1000, "hidden": False, "qt_valid": True}
        return {"data": [spot("ARC-L1 Wide Forest Station", "Manmade_VisibleOnInteraction", ARC_L1), spot("CRU-L4 Shallow Fields Station", "Manmade_VisibleOnInteraction", CRU_L4),
                         spot("Hurston", "Planet", (12850457.0, 0.0, 0.0))]}
    if path == "locations":
        return page([{"name": "Hurston", "system": "Stanton System", "quantum_travel": {"obstruction_radius": 1008900}}] if params["filter[type_name]"] == "Planet" else [])
    if path.startswith("locations/"):
        return {"data": {"resources": [{"resources": [{**rock("Beryl", 18, "Beryl", "ore1"), "signature": 3540}]}]}}
    raise AssertionError(f"unexpected request: {path}")


class Routes(unittest.TestCase):
    band = service.BANDS[5]

    def test_matches_the_published_chart(self):
        # CaptSheppard, 3.16.1: ARC-L1 to CRU-L4, Band 5, leave at 14 292 609 km.
        first = routes.crossings(ARC_L1, CRU_L4, self.band)[0]
        self.assertAlmostEqual(first["exit"], 14292609, delta=5000)
        self.assertAlmostEqual(first["exit"] + first["flight"], 24002000, delta=2000)
        self.assertTrue(first["from"] > first["exit"] > first["until"])
        self.assertTrue(first["reaches_peak"])

    def test_straight_out_and_straight_through(self):
        out = routes.crossings((0, 0, 0), (30e6, 0, 0), self.band)
        self.assertEqual([p["exit"] for p in out], [30000000 - self.band["peak"]])
        self.assertEqual(out[0]["window"], self.band["outer"] - self.band["inner"])
        self.assertEqual(len(routes.crossings((-30e6, 1, 0), (30e6, 1, 0), self.band)), 2)

    def test_misses_and_grazes(self):
        self.assertEqual(routes.crossings((-30e6, 25e6, 0), (30e6, 25e6, 0), self.band), [])
        graze = routes.crossings((-30e6, 20.38e6, 0), (30e6, 20.38e6, 0), self.band)
        self.assertEqual([p["reaches_peak"] for p in graze], [False])
        self.assertEqual(routes.crossings((1, 1, 0), (1, 1, 0), self.band), [])

    def test_a_planet_in_the_way(self):
        body = [{"name": "Rock", "at": (0, 0, 0), "radius": 1000}]
        self.assertEqual(routes.blockers((-9e6, 500, 0), (9e6, 500, 0), body), ["Rock"])
        self.assertEqual(routes.blockers((-9e6, 5000, 0), (9e6, 5000, 0), body), [])
        self.assertEqual(routes.blockers((1200, 0, 0), (9e6, 0, 0), body), [], "leaving orbit is not a blocked route")

    def test_bands_are_in_order(self):
        for a, b in zip(service.HALO["aaron_halo"]["bands"], service.HALO["aaron_halo"]["bands"][1:]):
            self.assertLessEqual(a["outer"], b["inner"])
        for b in service.BANDS.values():
            self.assertTrue(b["inner"] < b["peak"] < b["outer"])


NOW = 1_800_000_000


def price(goods, at, buy=0, sell=0, stock=0, demand=0, full=False, seen=NOW):
    return {"goods": goods, "name": f"Goods {goods}", "at": at, "buy": buy, "sell": sell, "stock": stock, "demand": demand, "full": full, "seen": seen}


def market(*prices):
    stop = lambda name, orbit, system="Stanton": {"name": name, "near": name, "system": system, "orbit": orbit}
    return {"terminals": {"a": stop("A", 1), "b": stop("B", 2), "c": stop("C", 3, "Pyro"), "d": stop("D", 1)}, "gaps": {"1-2": 60.0},
            "ships": [{"id": 7, "name": "Hauler", "scu": 100, "speed": 200e6, "spool": 0}, {"id": 8, "name": "Odd", "scu": 5, "speed": None, "spool": None}],
            "illegal": [9], "prices": list(prices), "raw": [{"goods": 50, "name": "Raw desk", "system": "Stanton", "sell": 3, "seen": NOW}],
            "ores": [{"id": 50, "name": "Beryl", "refined": 1}, {"id": 60, "name": "Gold", "refined": 2}],
            "refineries": [{"id": "r1", "name": "R1", "near": "R1", "system": "Stanton", "orbit": 1, "bonus": {"50": {"value": 8, "seen": NOW}}},
                           {"id": "r2", "name": "R2", "near": "R2", "system": "Pyro", "orbit": 3, "bonus": {"50": {"value": -4, "seen": NOW}}}], "priced": NOW, "placed": NOW, "guide": [], "craft": [], "schema": trade.SCHEMA}


class Trade(unittest.TestCase):
    def best(self, *prices, scu=100, **kw):
        return trade.best(market(*prices), scu, 200e6, 0, now=NOW, **kw)

    def test_profit_and_hour(self):
        r = self.best(price(1, "a", buy=10, stock=500), price(1, "b", sell=15), minutes=20)[0]
        self.assertEqual((r["scu"], r["cost"], r["profit"], r["limit"]), (100, 1000, 500, "ship"))
        # 60 Gm at 200 Mm/s is 5 minutes each way, plus 20 on the ground: two trips an hour.
        self.assertEqual((r["minutes"], r["hour"], r["demand_known"]), (30, 1000, False))

    def test_the_smallest_limit_wins(self):
        load = lambda stock=500, demand=0, **kw: [(r["scu"], r["limit"]) for r in self.best(price(1, "a", buy=10, stock=stock), price(1, "b", sell=15, demand=demand), **kw)]
        self.assertEqual(load(stock=30), [(30, "stock")])
        self.assertEqual(load(demand=20), [(20, "demand")])
        self.assertEqual(load(budget=99), [(9, "budget")])
        self.assertEqual(load(budget=9), [])

    def test_bad_routes_are_left_out(self):
        good = price(1, "a", buy=10, stock=50)
        for seller, buyer in ((good, price(1, "b", sell=10)), (good, price(1, "b", sell=15, full=True)), (good, price(2, "b", sell=15)), (good, price(1, "gone", sell=15)),
                              (good, price(1, "b", sell=15, seen=NOW - trade.TOO_OLD - 1)), (price(1, "a", buy=10), price(1, "b", sell=15))):
            self.assertEqual(self.best(seller, buyer), [])

    def test_filters(self):
        goods = price(1, "a", buy=10, stock=50), price(1, "b", sell=15), price(1, "c", sell=99), price(9, "b", buy=1, stock=50), price(9, "a", sell=50)
        self.assertEqual(len(self.best(*goods)), 2)
        self.assertEqual([r["goods"] for r in self.best(*goods, legal=True)], ["Goods 1"])
        self.assertEqual([r["from"]["name"] for r in self.best(*goods, start={"b"})], ["B"])
        self.assertEqual({r["to"]["system"] for r in self.best(*goods, system="Stanton")}, {"Stanton"})

    def test_cargo_search(self):
        data = market(price(1, "a", buy=10, stock=50, seen=2e9), price(1, "b", sell=15, seen=2e9), price(1, "d", sell=12, seen=2e9), price(2, "a", buy=10, stock=50, seen=2e9), price(2, "b", sell=11, seen=2e9))
        for p in data["prices"]:
            p["name"] = {1: "Scrap", 2: "Compboard"}[p["goods"]]
        data["types"] = {"1": "Scrap", "2": "Scrap", "3": "Gas"}
        self.assertEqual([trade.cargo(data, t) for t in ("scrap", "Type: Scrap", "scr", "comp", "type:gas", "zzz", "!")], [{1}, {1, 2}, {1, 2}, {2}, set(), set(), set()])
        self.assertEqual(trade.searchable(data), ["Compboard", "Scrap", "Type: Scrap"])
        with mock.patch.object(trade, "_data", data):
            got = lambda **q: sorted((r["goods"], r["to"]["name"]) for r in service.answer("/api/trade", q)["items"])
            self.assertEqual(got(), [("Compboard", "B"), ("Scrap", "B")])
            self.assertEqual(got(cargo="Scrap"), [("Scrap", "B"), ("Scrap", "D")], "every buyer")
            self.assertEqual(got(cargo="zzz"), [])

    def test_areas(self):
        data = market(price(1, "a", buy=10, stock=50, seen=2e9), price(1, "b", sell=15, seen=2e9), price(1, "c", sell=99, seen=2e9), price(1, "d", sell=12, seen=2e9))
        for uid, name, near in (("a", "Babbage", "MicroTech"), ("b", "MIC-L1", "microTech Lagrange Point 1"), ("c", "Megumi", "Pyro VI Lagrange Point 5"), ("d", "Pyro Gateway", "Pyro Gateway (Stanton system)")):
            data["terminals"][uid].update(name=name, near=near)
        micro = "planet:Stanton:microtech"
        self.assertEqual((trade.within(data, micro), trade.within(data, "system:Stanton"), trade.within(data, "c"), trade.within(data, "planet:Pyro:microtech")), ({"a", "b"}, {"a", "b", "d"}, {"c"}, set()))
        got = trade.choices(data, set("abcd"))
        self.assertEqual((got["systems"], [(p["id"], p["name"]) for p in got["planets"]], len(got["places"])), (["Pyro", "Stanton"], [("planet:Pyro:terminus", "Terminus"), (micro, "microTech")], 4))
        with mock.patch.object(trade, "_data", data):
            to = lambda **q: [r["to"]["name"] for r in service.answer("/api/trade", q)["items"]]
            self.assertEqual((to(to=micro), to(**{"from": micro, "to": "system:Pyro"}), to(to="d"), to(**{"from": "system:Pyro"})), (["MIC-L1"], ["Megumi"], ["Pyro Gateway"], []))
            self.assertEqual([c["id"] for c in service.answer("/api/trade", {})["starts"]["places"]], ["a"], "only places that sell cargo")

    def test_kinds_and_law(self):
        spot = lambda kind, *areas: {"kind": kind, "areas": areas}
        self.assertEqual([trade.kind_of(s) for s in (spot("City", "planet"), spot("Station", "major", "lagrange"), spot("Station", "other"), spot("Outpost", "planet"), None)], ["city", "lagrange", "orbit", "surface", None])
        data = market(price(1, "a", buy=10, stock=50, seen=2e9), price(1, "b", sell=15, seen=2e9), price(1, "c", sell=99, seen=2e9))
        for uid, kind, lawful in (("a", "city", True), ("b", "lagrange", True), ("c", "city", False)):
            data["terminals"][uid].update(kind=kind, lawful=lawful)
        with mock.patch.object(trade, "_data", data):
            to = lambda **q: [r["to"]["name"] for r in service.answer("/api/trade", q)["items"]]
            self.assertEqual((to(sort="run"), to(law="yes"), to(law="no"), to(city="1", sort="run"), to(city="1", lagrange="1", law="yes"), to(surface="1")), (["C"], ["B"], [], ["C"], ["B"], []))
            with self.assertRaises(service.Problem):
                to(law="maybe")

    def test_unknown_distance_has_no_hourly_figure(self):
        goods = price(1, "a", buy=10, stock=50), price(1, "b", sell=15), price(1, "c", sell=99)
        self.assertEqual([(r["to"]["name"], r["hour"] is None) for r in self.best(*goods)], [("B", False)])
        self.assertEqual([(r["to"]["name"], r["hour"]) for r in self.best(*goods, sort="run")], [("C", None)])

    def test_the_page_address(self):
        ask = lambda **q: service.answer("/api/trade", q)
        with mock.patch.object(trade, "_data", market(price(1, "a", buy=10, stock=500, seen=2e9), price(1, "b", sell=15, seen=2e9))):
            self.assertEqual((ask()["scu"], ask()["speed_known"], ask()["total"]), (100, False, 1))
            self.assertEqual((ask(ship="8")["scu"], ask(ship="8", scu="40")["scu"], ask(ship="7")["speed_known"]), (5, 40, True))
            self.assertEqual(ask(budget="1,00 0")["items"][0]["cost"], 100 * 10)
            for bad in ({"ship": "99"}, {"scu": "x"}, {"scu": "0"}, {"minutes": "0"}, {"budget": "-5"}, {"from": "nowhere"}, {"to": "system:Nowhere"}, {"to": "planet:"}):
                with self.assertRaises(service.Problem, msg=bad):
                    ask(**bad)

    def test_craft(self):
        wiki = [{"uuid": "u1", "name": "MISC Prospector", "game_name": "MISC Prospector", "manufacturer": {"code": "MISC", "name": "Musashi"}, "crew": {"min": 1, "max": 1}, "health": 900, "shield_face_type": "Quadrant", "speed": {"scm": 200, "max": 1000}, "weaponry": {"pilot_dps": 50.5, "missiles": {"count": 4}}},
                {"uuid": "u2", "name": "Big", "crew": {"min": 2, "max": 5}}, {"uuid": "u3", "name": "Big", "crew": {"min": 2, "max": 5}}]
        sale = lambda name, price, how="buy": {"name": name, "price": price, "how": how}
        spots = [{"id": "c1", "name": "Here", "vehicles": [sale("Prospector", 90), sale("Prospector", 5, "rent")]}, {"id": "c2", "name": "There", "vehicles": [sale("Prospector", 80), sale("Big One", 7)]}]
        big, miner = trade.craft([{"uuid": "u2", "name": "Big One"}, {"uuid": "", "name": "Other"}], wiki, spots)
        self.assertEqual((miner["name"], miner["buy"], miner["rent"]["id"], miner["crew"], miner["guns"], miner["missiles"], miner["scm"]), ("Prospector", {"id": "c2", "place": "There", "price": 80}, "c1", "1", 50.5, 4, 200))
        self.assertEqual((miner["cover"], big["cover"]), ("Quadrant", None))
        self.assertEqual((big["crew"], big["buy"]["price"], big["hull"], big["rent"]), ("2 to 5", 7, None, None), "what nobody listed stays unknown")

    def test_download(self):
        t = lambda i, live=1: {"id": i, "type": "commodity", "is_available_live": live, "displayname": f"T{i}", "name": "", "star_system_name": "Stanton", "id_star_system": 68, "id_orbit": i, "orbit_name": "O", "is_player_owned": 1}
        ship = lambda name, **kw: {"id": 1, "uuid": "none", "name": name, "name_full": f"Drake {name}", "scu": 46, "is_spaceship": 1, "is_ground_vehicle": 0, "is_concept": 0, **kw}
        raw = {"id_commodity": 1, "commodity_name": "Iron", "price_buy": 5, "price_sell": 0, "scu_buy": 0, "scu_buy_avg": 7, "scu_sell": 0, "scu_sell_avg": 0, "status_sell": 0, "date_modified": NOW}
        answers = {"terminals": [t(1), t(2, 0)], "orbits_distances/id_star_system/68": [{"id_orbit_origin": 1, "id_orbit_destination": 2, "distance": "42"}],
                   "vehicles": [ship("Cutlass Black Pirate Edition"), ship("Dream", is_concept=1)], "commodities": [{"id": i, "is_illegal": i == 4, "name": f"G{i}", "id_parent": 0, "is_available_live": 1, "is_refinable": 0} for i in (4, 1)],
                   **{path: [] for path in ("space_stations", "cities", "outposts", "poi", "vehicles_purchases_prices_all", "vehicles_rentals_prices_all")},
                   "refineries_yields": [{"id_commodity": 1, "id_terminal": 1, "value": 1, "date_modified": NOW}],
                   "commodities_raw_prices_all": [{"id_commodity": 1, "id_terminal": 1, "price_sell": 5, "date_modified": NOW}],
                   "commodities_prices_all": [{**raw, "id_terminal": 1, "status_buy": 1}, {**raw, "id_terminal": 2, "status_buy": 4}]}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sync, "DATA", Path(d)), mock.patch.object(trade, "_data", {}), \
                mock.patch.object(sync, "pages", return_value=[{"uuid": "x", "name": "Cutlass Black", "quantum": {"quantum_speed": 3e8, "quantum_spool_time": 5}}]), \
                mock.patch.object(trade, "fetch", side_effect=lambda p: answers[p]) as fetch:
            trade.run()
            got = trade.load()
            self.assertEqual((list(got["terminals"]), got["gaps"], got["illegal"], [s["speed"] for s in got["ships"]]), (["1"], {"1-2": 42.0}, [4], [3e8]))
            self.assertEqual([p["stock"] for p in got["prices"]], [0, 7], "sold out means none, otherwise fall back to the average")
            calls = fetch.call_count
            trade.run()
            self.assertEqual(fetch.call_count, calls, "fresh prices aren't downloaded again")
            fetch.side_effect = OSError("down")
            with mock.patch("builtins.print"):
                trade.run(force=True)
            self.assertIn("down", trade.STATE["error"])
            self.assertEqual(trade.load(), got, "a failed update keeps the prices")
        trade.STATE["error"] = None


class Advise(unittest.TestCase):
    def ask(self, text="", craft=(), **mission):
        return advise.advise(advise.facts(mission, {"BIG": 6, "SMALL": 2}), text, craft)

    def fleet(self, count, ship="SMALL", group="Targets", **spawn):
        return {"summary": {"by_group": [{"group_name": group, "min": 1, "max": count}]}, "spawns": [{"group_name": group, "spawn_kind": "Ship", "ships": [{"class_name": ship}], **spawn}]}

    def test_the_briefing(self):
        for text, level in (("Bring a wingman.", 2), ("It may be prudent to bring some backup along.", 1), ("Bringing a group of trustworthy allies is advised.", 2), ("Do not go this alone.", 2),
                            ("They sometimes roll with friends.", 0), ("The bastards have just ambushed some friends over there.", 0), ("Our research team needs it.", 0)):
            self.assertEqual(self.ask(text, mission_type="Courier")["level"], level, text)

    def test_enemies(self):
        ask = lambda *a, **k: self.ask(has_combat=True, mission_type="Mercenary", combat=self.fleet(*a, **k))
        self.assertEqual([(a["level"], a["ship"]) for a in (ask(2), ask(4), ask(12), ask(3, "BIG"))], [(0, "Light or medium fighter"), (1, "Medium or heavy fighter"), (2, "Heavy fighter or gunship"), (2, "Heavy fighter or gunship")])
        self.assertEqual((ask(1, group="ShipToDefend")["solo"], ask(3, role="neutral")["solo"]), ("Not clear", "Not clear"), "ships that aren't enemies don't count")
        foot = {"summary": {"by_group": [{"group_name": "CQC, Soldier x 4", "min": 1, "max": 2}]}, "spawns": [{"group_name": "CQC, Soldier x 4", "spawn_kind": "Npc", "ships": []}]}
        got = self.ask(combat=foot, has_combat=True, mission_type="Mercenary")
        self.assertEqual((got["level"], got["why"], got["ship"]), (1, ["About 8 enemies on foot."], "Any ship: the fight is on foot"))
        self.assertEqual(self.ask(mission_type="Bounty Hunter", mission_tokens={"Danger": ["Extreme-Risk Target"]})["level"], 2)

    def test_jobs(self):
        craft = [{"name": n, "role": r, "scu": s, "scm": 200, "crew": "1", "buy": {"price": p}} for n, r, s, p in (("Van", "Light Freight", 10, 5), ("Truck", "Medium Freight", 90, 50), ("Digger", "Light Mining", 0, 9))]
        haul = {"mission_type": "Hauling", "hauling_orders": [{"kind": "Resource", "max_scu": 40}, {"kind": "Resource", "min_scu": 8}], "mission_tokens": {"MissionMaxSCUSize": ["16 SCU"]}}
        got = self.ask(craft=craft, **haul)
        self.assertEqual((got["solo"], got["scu"], got["box"], [e["name"] for e in got["examples"]]), ("Solo", 48, 16, ["Truck"]))
        self.assertEqual([e["name"] for e in self.ask(craft=craft, title="Small Purchase Order: Ship Mined Materials")["examples"]], ["Digger"])
        self.assertEqual((self.ask(mission_type="Mercenary")["solo"], self.ask(mission_type="Mercenary")["ship"]), ("Not clear", "Not clear"))


class Refine(unittest.TestCase):
    def compare(self, *prices, ore=0, scu=100, method="Dinyx Solventation", **kw):
        data = market(*prices)
        return refine.compare(data, data["ores"][ore], scu, method, now=NOW, **kw)

    def test_yields_match_quotes_read_in_the_game(self):
        dinyx, xcr = refine.METHODS["Dinyx Solventation"], refine.METHODS["XCR Reaction"]
        self.assertEqual(refine.refined("Beryl", 26.28, dinyx, 8), 12.77)
        self.assertEqual((refine.refined("Pressurized Ice", 2.07, dinyx, 10), refine.refined("Pressurized Ice", 2.07, xcr, 10)), (0.79, 0.55))

    def test_fees_and_times_match_quotes_read_in_the_game(self):
        beryl = refine.with_method(refine.job("Beryl", 30.02), refine.METHODS["XCR Reaction"])
        self.assertAlmostEqual(beryl["minutes"] * 60, 137, delta=1)
        self.assertAlmostEqual(refine.job("Beryl", 30.02)["fee"], 1381, delta=1)
        for load, minutes in ((1.89, 94), (26.26, 309), (28.15, 325)):
            self.assertAlmostEqual(refine.job("Aluminum", load)["minutes"], minutes, delta=2)

    def test_stations_are_ranked_by_profit(self):
        got = self.compare(price(1, "a", sell=10), price(1, "b", sell=20), price(1, "c", sell=30))
        self.assertEqual([(s["name"], s["scu"], s["sale"]["name"]) for s in got["stations"]], [("R2", 43.2, "C"), ("R1", 48.6, "B")])
        self.assertEqual(got["stations"][1]["profit"], 48.6 * 20 - 4600)
        self.assertEqual((got["raw"]["value"], len(got["methods"])), (300, 9))
        self.assertEqual([s["name"] for s in self.compare(system="Stanton")["stations"]], ["R1"])

    def test_a_tie_goes_to_the_shorter_haul(self):
        data = market(price(2, "b", sell=10))
        data["refineries"] = [{"id": n, "name": n, "near": n, "system": "Stanton", "orbit": orbit, "bonus": {}} for n, orbit in (("far", 1), ("here", 2))]
        self.assertEqual([s["name"] for s in refine.compare(data, data["ores"][1], 10, "XCR Reaction", now=NOW)["stations"]], ["here", "far"])

    def test_buyers(self):
        sale = lambda *p: self.compare(*p, system="Stanton")["stations"][0]["sale"]
        self.assertEqual(sale(price(1, "c", sell=30))["name"], "C", "another system when nobody here buys it")
        self.assertEqual(sale(price(1, "a", sell=20), price(1, "b", sell=30, demand=1))["name"], "A", "a buyer who takes only one is worth less")
        self.assertIsNone(sale(price(1, "a", sell=20, full=True), price(1, "b", sell=20, seen=NOW - trade.TOO_OLD - 1), price(1, "d", buy=5)))

    def test_unmeasured_ores_need_a_quote(self):
        got = self.compare(price(2, "a", sell=10), ore=1)
        self.assertEqual(got["job"], {"fee": None, "minutes": None, "fee_from": None, "minutes_from": None})
        self.assertEqual((got["stations"][0]["bonus"], got["stations"][0]["profit"]), (None, 450))
        got = self.compare(price(2, "a", sell=10), ore=1, method="XCR Reaction", quoted_fee=100, quoted_minutes=96)
        self.assertEqual((got["job"]["fee"], got["job"]["minutes"], got["job"]["fee_from"]), (600, 1, "quote"))

    def test_the_page_address(self):
        ask = lambda **q: service.answer("/api/refine", {"ore": "Beryl", **q})
        with mock.patch.object(trade, "_data", market(price(1, "a", sell=10, seen=2e9))):
            self.assertEqual((ask()["scu"], ask(scu="1,000.5")["scu"], ask()["method"]), (32, 1000.5, "Dinyx Solventation"))
            for bad in ({"ore": "Cheese"}, {"method": "Magic"}, {"scu": "0"}, {"scu": "x"}, {"scu": "nan"}, {"scu": "inf"}, {"fee": "-1"}):
                with self.assertRaises(service.Problem, msg=bad):
                    ask(**bad)

    def test_download(self):
        ore = lambda i, name, parent=0, refinable=1: {"id": i, "name": name, "id_parent": parent, "is_refinable": refinable, "is_available_live": 1}
        goods = [ore(1, "Iron", refinable=0), ore(2, "Iron (Ore)", 1), ore(3, "Pressurized Ice", refinable=0), ore(4, "Ice (Raw)", refinable=0), ore(5, "Odd (Ore)"), ore(6, "Tin", refinable=0), ore(7, "Tin (Ore)", 6, 0)]
        stops = [{"id": 9, "type": "refinery", "is_available_live": 1, "displayname": "R", "name": "", "orbit_name": "O", "star_system_name": "Nyx", "id_orbit": 3}]
        with mock.patch.object(trade, "fetch", return_value=[{"id_commodity": 4, "id_terminal": 9, "value": 10, "date_modified": NOW}]):
            got = trade.refining(stops, goods)
        self.assertEqual([(o["name"], o["refined"]) for o in got["ores"]], [("Iron", 1), ("Pressurized Ice", 3)])
        self.assertEqual(got["refineries"][0]["bonus"], {"4": {"value": 10, "seen": NOW}})


class Guide(unittest.TestCase):
    def setUp(self):
        boxes = {b: 0 for pair in guide.TICKED.values() for b in pair if b}
        place = lambda i, name, **kw: {**boxes, "id": i, "name": name, "star_system_name": "Nyx", "orbit_name": "Delamar", "pad_types": "S,M", "is_available_live": 1,
                                       "is_visible": 1, "is_armistice": 1, "is_jump_point": 0, "id_orbit": 7, "date_modified": NOW, **kw}
        stop = lambda i, kind, name, **kw: {**boxes, "id": i, "type": kind, "name": name, "is_available_live": 1, "is_player_owned": 0, "date_modified": NOW, **kw}
        lists = {"space_stations": [place(1, "Theta", has_refinery=1, has_repair=1), place(2, "Gone", is_available_live=0)], "cities": [place(1, "Levski")], "outposts": [],
                 "poi": [place(1, "Cave"), place(2, "Diner", has_food=1)],
                 "vehicles_purchases_prices_all": [{"id_vehicle": 5, "id_terminal": 11, "price_buy": 900, "vehicle_name": "Cyclone", "date_modified": NOW}],
                 "vehicles_rentals_prices_all": [{"id_vehicle": 6, "id_terminal": 11, "price_rent": 70, "vehicle_name": "Aurora", "date_modified": NOW}]}
        stops = [stop(10, "refinery", "Refinement Center - Levski", id_city=1), stop(11, "vehicle_buy", "Teach's - Levski", id_city=1), stop(12, "commodity", "Closed", id_city=1, is_available_live=0)]
        self.places = guide.download(lists.__getitem__, stops, [{"id": 5, "is_ground_vehicle": 1}, {"id": 6, "is_ground_vehicle": 0}])

    def test_what_a_place_has(self):
        self.assertEqual({p["id"]: p["has"] for p in self.places}, {"p2": ["food"], "c1": ["refinery", "ship_rent", "ground_buy"], "s1": ["repair"]}, "a ticked box isn't a refinery")
        levski = self.places[1]
        self.assertEqual(([s["name"] for s in levski["shops"]], levski["pads"], levski["around"]), (["Refinement Center", "Teach's"], ["S", "M"], ["Delamar"]))

    def test_search_by_service_or_place(self):
        names = lambda **kw: [p["name"] for p in guide.search(self.places, **kw)]
        for text, found in (("refinery", ["Levski"]), ("ground vehicles", ["Levski"]), ("LEV", ["Levski"]), ("teach", ["Levski"]), ("delamar repair", ["Theta"]), ("delamar", ["Levski", "Diner", "Theta"]), ("vski", [])):
            self.assertEqual(names(text=text), found, text)
        self.assertEqual((names(service="food"), names(system="Pyro")), (["Diner"], []))

    def test_kinds_of_place(self):
        kinds = lambda orbit, *has, kind="s", jump=0: guide.areas(kind, {"name": "X", "orbit_name": orbit, "is_jump_point": jump}, has)
        self.assertEqual((kinds("Hurston", "shops"), kinds("Gate", "shops", jump=1)), (["major"], ["major"]))
        self.assertEqual((kinds("Hurston Lagrange Point 1", "shops"), kinds("Monox Lagrange Point 4", "shops", "ship_buy")), (["lagrange"], ["major", "lagrange"]))
        self.assertEqual((kinds("X", "shops"), kinds(None), kinds("Hurston", kind="o")), (["other"], ["other"], ["planet"]))
        self.assertEqual([p["name"] for p in guide.search(self.places, area="planet")], ["Levski", "Diner"])

    def test_the_page_addresses(self):
        data = {**market(price(1, "11", buy=5, seen=2e9), price(1, "a", buy=6, seen=2e9)), "guide": self.places}
        with mock.patch.object(trade, "_data", data):
            self.assertEqual(service.answer("/api/locations", {"service": "refinery"})["total"], 1)
            self.assertEqual([g["buy"] for g in service.answer("/api/location/c1", {})["goods"]], [5])
            for path, q in (("/api/location/c9", {}), ("/api/locations", {"service": "magic"}), ("/api/locations", {"area": "magic"})):
                with self.assertRaises(service.Problem):
                    service.answer(path, q)


def pb(*fields):
    """A Protocol Buffers message from (field number, value): str, bytes (a message), float, int or bool."""
    def varint(n):
        n &= (1 << 64) - 1
        out = b""
        while n > 127:
            out, n = out + bytes([n & 127 | 128]), n >> 7
        return out + bytes([n])
    out = b""
    for number, value in fields:
        if isinstance(value, float):
            out += varint(number << 3 | 5) + struct.pack("<f", value)
        elif isinstance(value, int):
            out += varint(number << 3) + varint(int(value))
        else:
            value = value.encode() if isinstance(value, str) else value
            out += varint(number << 3 | 2) + varint(len(value)) + value
    return out


def frame(sequence=1, path=("Stanton", "Hurston", "Everus Harbor"), balance=5000, contract=None, ship="RSI Hauler", state=3, vitals=(), around=None, crime=0, fuel=(0.5,), kind=1, clock=0, dials=(), more=(), settings=None, weapons=None, seat=0, shaker=0.0, chair="", role=0, truce=True):
    where = pb(*[(1, pb((1, "x"), (2, p))) for p in path], *([(3, True)] if truce else []))
    actor = pb((1, pb((1, pb((1, 50.0), (2, 100.0))), *vitals)), (2, pb((1, 3), (4, balance), (5, seat), (2, role), (3, chair), (6, where), (8, crime), *([(7, contract)] if contract else []))), *([(3, around)] if around is not None else []))
    vehicle = pb((2, pb((1, ship or ""), (4, kind), (8, pb((3, pb((1, 120.0), *enumerate(fuel, 2), *dials)), (1, pb((1, False), (2, 3))), *([(2, settings)] if settings else []))), (10, pb((1, 0.25))), *more, (99, "new in a later version"))))
    return pb((1, pb((1, sequence), (2, clock))), (9, pb((1, state))), (6, actor), *([(3, vehicle)] if ship else []), *([(4, weapons)] if weapons else []), *([(7, pb((5, shaker)))] if shaker else []))


class Live(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patch in (mock.patch.object(sync, "DATA", Path(folder.name)), mock.patch.object(live, "GAME", live.Game()), mock.patch.dict(live._code, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.game = live.GAME

    def test_reading_a_frame(self):
        self.game.hear(frame())
        now = self.game.snapshot()["now"]
        self.assertEqual((now["playing"], now["where"], now["balance"], now["armistice"], now["seated"]), (True, ["Stanton", "Hurston", "Everus Harbor"], 5000, True, True))
        self.assertEqual((now["body"], now["ship"]["shields"], now["ship"]["hydrogen"], now["ship"]["quantum"], now["ship"]["health"]), ({"health": 0.5}, 0.25, 0.5, None, None))
        self.game.hear(frame(2, ship=None, balance=-3))
        self.assertEqual((self.game.snapshot()["now"]["ship"], self.game.snapshot()["now"]["balance"], self.game.snapshot()["flown"]), (None, -3, "RSI Hauler"))
        with self.assertRaises(ValueError):
            live.read(frame()[:-3], live.FRAME)

    def alerts(self, **said):
        self.game.hear(frame(**said))
        return [(a["what"], a["urgent"], a["text"]) for a in self.game.snapshot()["now"]["alerts"]]

    def test_alerts(self):
        gauge = lambda now: pb((1, now), (2, 100.0))
        self.assertEqual(self.alerts(), [])
        self.assertEqual(self.alerts(fuel=(0.26, 0.26), vitals=[(3, gauge(26.0)), (4, gauge(26.0))]), [])
        self.assertEqual(self.alerts(fuel=(0.25, 0.1)), [("quantum", True, "Quantum fuel is at 10%"), ("hydrogen", False, "Hydrogen fuel is at 25%")])
        self.assertEqual(self.alerts(vitals=[(3, gauge(20.0)), (4, pb((2, 100.0)))]), [("water", True, "Water is at 0%"), ("food", False, "Food is at 20%")], "a zero isn't sent")
        self.assertEqual(self.alerts(fuel=(0.0,), kind=2), [], "a ground vehicle has no hydrogen")
        self.assertEqual(self.alerts(crime=2), [("crime", False, "CrimeStat 2")])
        self.assertEqual(self.alerts(crime=2, state=1), [], "in the menus")

    def test_a_contract_running_out(self):
        clock = 1_800_000_000_000  # the game's own clock counts, not this computer's
        ends = lambda seconds: self.alerts(clock=clock, contract=pb((1, seconds + 5000), (2, pb((2, "Haul"), (7, clock + seconds * 1000)))))
        self.assertEqual((ends(601), ends(0), ends(-60)), ([], [], []))
        self.assertEqual(ends(600), [("contract", False, "Your contract runs out in 10 min")])
        self.assertEqual(ends(180), [("contract", True, "Your contract runs out in 3 min")])
        self.assertEqual(ends(59), [("contract", True, "Your contract runs out in less than a minute")])
        self.assertEqual(self.alerts(clock=clock, contract=pb((1, 1), (2, pb((2, "No limit"))))), [])

    def test_the_ship_s_dials(self):
        self.game.hear(frame())
        ship = self.game.snapshot()["now"]["ship"]
        self.assertEqual([ship[k] for k in ("faces", "g", "boost", "altitude", "ground", "climb", "heading", "doors", "mode", "lamps")], [[], None, None, None, None, None, None, None, None, []])
        faces = (10, pb((2, struct.pack("<4f", 1, 0, 0.5, 0.25))))
        dials = [(4, pb((1, 1.5), (2, 4.0))), (5, pb((3, 0.75), (4, True))), (6, 900.0), (7, 40.0), (8, -2.5)]
        self.game.hear(frame(2, dials=dials, vitals=[(8, 0.5)], more=[faces, (6, pb((1, 1))), (7, pb((1, 1), (6, 2), (10, 5), (3, 77))), (12, pb((1, 2)))]))
        now = self.game.snapshot()["now"]
        ship = now["ship"]
        self.assertEqual((ship["faces"], ship["shields"], now["gravity"], now["body"]), ([1, 0, 0.5, 0.25], 0.25, 0.5, {"health": 0.5}), "faces with a zero among them")
        self.assertEqual((ship["g"], ship["boost"]), ({"now": 1.5, "peak": 4.0}, {"left": 0.75, "engaged": False, "critical": True}))
        self.assertEqual((ship["altitude"], ship["ground"], ship["climb"], ship["heading"]), (900, 40, -2.5, 0), "due north isn't sent")
        self.assertEqual((ship["gear"], ship["doors"], ship["mode"]), ("down", "open", "SCM"))
        self.assertEqual([(l["name"], l["state"], l["flash"]) for l in ship["lamps"]], [("Power", "ok", False), ("Quantum drive", "off", False), ("Missile", "major", True)], "an unknown state is left out")
        self.assertEqual(live.read(pb((2, 1.0), (2, 0.5)), {2: ("faces", "floats")}), {"faces": [1.0, 0.5]})

    def test_gear_mode_and_lights(self):
        def ship(*more, gear=()):
            self.game.hear(frame(more=[*more, *([(8, pb((1, pb((2, gear)))))] if gear else [])]))
            return self.game.snapshot()["now"]["ship"]
        self.assertEqual([ship(gear=n)["gear"] for n in (1, 2, 3, 4, 9)], ["up", "lowering", "down", "raising", None])
        self.assertEqual([ship(*sent)["lights"] for sent in ([(5, True)], [(5, False)], [])], [True, False, False], "off isn't sent")
        self.assertEqual([(s["mode"], s["switching"]) for s in (ship((12, pb((1, 1), (2, True)))), ship((12, pb((1, 2)))), ship())], [("Navigation", False), ("SCM", True), (None, False)])

    def test_coupled_and_cruise(self):
        on, off = pb((1, True), (2, True)), pb((1, True))
        for settings, coupled, cruise in ((None, None, None), (pb((1, on), (5, off)), True, False), (pb((1, off), (5, on)), False, True), (pb((1, b""), (5, on)), False, True), (pb((5, on)), False, True)):
            self.game.hear(frame(settings=settings))
            ship = self.game.snapshot()["now"]["ship"]
            self.assertEqual((ship["coupled"], ship["cruise"]), (coupled, cruise))
        self.game.hear(frame(settings=pb((1, on)), kind=2))
        self.assertIsNone(self.game.snapshot()["now"]["ship"]["coupled"], "a ground vehicle")

    def test_unusual_settings_and_power(self):
        on, off = pb((1, True), (2, True)), pb((1, True))
        def ship(settings=None, state=(), weapons=None, more=(), kind=1):
            self.game.hear(frame(settings=settings and pb(*settings), weapons=weapons, more=[*more, *([(8, pb((1, pb(*state))))] if state else [])], kind=kind))
            return self.game.snapshot()["now"]["ship"]
        self.assertEqual((ship()["unusual"], ship()["unpowered"], ship()["drive"]["state"]), ([], [], None), "nothing sent, nothing claimed")
        self.assertEqual(ship([(3, on), (4, on), (7, off), (8, on)], [(3, 1), (4, 3)])["unusual"], [], "the everyday state")
        self.assertEqual(ship([(3, off), (4, off), (7, on), (8, b""), (19, True)], [(3, 3), (4, 2)], pb((1, pb((8, True)))))["unusual"], ["shape", "limiter", "gimbals", "gravity-off", "gsafe-off"], "an assist that can't be used isn't off")
        self.assertEqual(ship(more=[(9, pb((1, True), (2, True), (4, True), (5, True), (7, True)))])["unpowered"], ["Weapons", "Shields"])
        power = lambda *on: {p["name"]: p["on"] for p in ship(more=[(9, pb(*((n, True) for n in on)))])["power"]}
        self.assertEqual((ship()["power"], power(1, 8)["Shields"], power(1)["Shields"], "Gravity" in power(1), power(1, 6)["Gravity"]), ([], True, False, False, True), "a ship may have no gravity generator")
        self.assertEqual([ship(more=[(6, pb((1, o), (2, 2)))])["doors"] for o in (1, 2)], ["open", "locked"])

    def test_vtol_and_lamp(self):
        def ship(name, night=False, **kw):
            self.game.hear(frame(ship=name, settings=pb((1, pb((1, True))), (19, night)), **kw))
            now = self.game.snapshot()["now"]["ship"]
            return now["vtol"], now["night"]
        self.assertEqual([ship(n)[1] for n in ("RSI Hermes", "Drake Cutlass Black", "RSI Aurora Mk I MR", "RSI Aurora Mk II", "Drake Command Module")], ["none", "off", "off", "none", "none"])
        self.assertEqual([ship("New Ship", lit)[1] for lit in (False, True, False)], ["none", "on", "off"], "the game knows better than the list")
        self.assertEqual([ship("RSI Hermes", more=[(8, pb((1, pb((3, v))), (2, pb((1, pb((1, True)))))))])[0] for v in (1, 2, 3, 4)], ["up", "lowering", "down", "raising"])
        self.assertEqual(ship("RSI Hermes")[0], "none", "not sent isn't off")
        self.assertEqual(ship("Rover", True, kind=2), (None, None), "a ground vehicle")

    def test_the_quantum_drive(self):
        self.game.hear(frame(more=[(13, pb((1, 4), (2, 1.0), (4, pb((1, "x"), (2, "Crusader"))), (5, 90.0)) + bytes([6 << 3 | 1]) + struct.pack("<d", 2.5e10))]))
        self.assertEqual(self.game.snapshot()["now"]["ship"]["drive"], {"state": "traveling", "spool": 1, "calibration": 0, "to": "Crusader", "eta": 90, "left": 2.5e10})

    def test_the_player_and_stalls(self):
        self.game.hear(frame(vitals=[(5, pb((1, 37.0), (2, 42.0))), (7, 82.0), (9, 0.5), (10, 1)], around=pb((1, -40.0), (3, True))))
        now = self.game.snapshot()["now"]
        self.assertEqual((now["person"], now["body"]), ({"temperature": 37, "heart": 82, "drugs": "Mild", "outside": -40, "radiation": 0, "pressure": 0.5}, {"health": 0.5}))
        self.game.hear(frame())
        self.assertEqual([self.game.snapshot()["now"]["person"][k] for k in ("temperature", "heart", "drugs", "outside", "radiation")], [None] * 5)
        self.assertEqual([[a[0] for a in self.alerts(shaker=s)] for s in (0.05, 0.6)], [[], ["stall"]])

    def test_weapons(self):
        gun = lambda name, power, ready: (4, pb((1, name), (2, power), (3, ready), (4, True)))
        self.game.hear(frame(weapons=pb((2, 0), gun("KLWE_LaserRepeater_S4_1000000000001", True, True), gun("KLWE_LaserRepeater_S4_1000000000002", True, False), gun("CF-227 Badger Laser Repeater", False, False), (5, pb((1, 1), (2, 48))), (5, pb((1, 1), (2, 2))), (5, pb((1, 2))))))
        self.assertEqual(self.game.snapshot()["now"]["weapons"], {"group": "", "decoys": 50, "noise": 0, "guns": [{"name": "Laser Repeater S4", "states": ["ready", "waiting"]}, {"name": "CF-227 Badger Laser Repeater", "states": ["off"]}]})
        self.game.hear(frame(2))
        self.assertIsNone(self.game.snapshot()["now"]["weapons"])
        self.assertEqual((live.gun_name(""), live.gun_name("Turret_Main")), ("Weapon", "Turret Main"))

    def test_rocks_while_scanning(self):
        for said, ours in (("ARC-L1 Wide Forest Station", "ARC L1"), ("ArcCorp Lagrange Point 1", "ARC L1"), ("PYR1 L4", "PYR1 L4"), ("Everus Harbor", "Everus Harbor")):
            self.assertEqual(nearby.mine_name(said), ours)
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE ore (id, name)")
        db.execute("CREATE TABLE deposit (ore, place, system, method, share_pct, signature, cluster_min, cluster_max, rock, main)")
        db.executemany("INSERT INTO ore VALUES (?, ?)", [("a", "Gold"), ("b", "Tin")])
        db.executemany("INSERT INTO deposit VALUES (?, ?, ?, ?, ?, ?, 2, 4, ?, ?)", [("a", "Ita", "Stanton", "Ship", 10, 3000, "Gold", 1), ("b", "Ita", "Stanton", "Ship", 10, 3000, "Gold", 0), ("b", "Ita", "Stanton", "Ship", 30, 4000, "Tin", 1),
                       ("b", "Shed", "Stanton", "Hand", 99, 1, "Tin", 1), ("a", "ARC L1", "Stanton", "Ship", 5, 3000, "Gold", 1), ("a", "Aaron Halo", "Stanton", "Ship", 5, 3000, "Gold", 1)])
        at = lambda *path, method="Ship": nearby.rocks(db, list(path), method)
        got = at("Stanton System", "Stanton", "Hurston", "Ita", "Shed")
        self.assertEqual((got["place"], [(i["name"], i["signature"], i["also"]) for i in got["items"]]), ("Ita", [("Tin", 4000, []), ("Gold", 3000, ["Tin"])]), "an outpost's hand mining doesn't hide the moon's rocks")
        self.assertEqual((at("Stanton System", "Stanton", "ARC-L1 Wide Forest Station")["place"], at("Stanton System", "Stanton")["sure"]), ("ARC L1", False))
        self.assertEqual((at("Stanton System", "Ita", method="Vehicle")["items"], at("Pyro System", "Ita")["items"], at()), ([], [], None))
        self.game.hear(frame(seat=7))
        self.assertEqual(self.game.snapshot()["now"]["seat"], "mining")
        self.game.hear(frame(2, seat=5))
        now = self.game.snapshot()["now"]
        self.assertEqual((now["missiles"], now["seat"]), (True, None), "missile mode isn't a mining seat")
        with mock.patch.object(live, "GAME", self.game), mock.patch.object(service, "loaded_runs", lambda *_: None), mock.patch.object(trade, "load", lambda: {"craft": [{"game": "RSI Hauler", "missiles": 16}]}):
            self.assertEqual(service.live_state(False)["stock_missiles"], 16)
            self.game.hear(frame(3, ship=None))
            self.assertIsNone(service.live_state(False)["stock_missiles"])

    def test_session_earnings(self):
        clock, n = [1000.0], [0]

        def play(seconds, balance, **said):
            for _ in range(max(1, seconds)):
                clock[0], n[0] = clock[0] + bool(seconds), n[0] + 1
                self.game.hear(frame(n[0], balance=balance, **said))
            got = self.game.snapshot()["session"]
            return got and (got["gained"], got["played"], got["hour"])

        with mock.patch.object(live.time, "monotonic", side_effect=lambda: clock[0]):
            self.assertIsNone(play(3, 0), "the balance hasn't arrived")
            self.assertEqual(play(0, 5000), (0, 0, None))
            self.assertEqual(play(300, 4000), (-1000, 300, None), "too early for a figure per hour")
            got = self.game.money()
            self.assertEqual((got["start"], got["earned"], got["spent"], [(c["amount"], c["balance"], c["where"]) for c in got["changes"]]), (5000, 0, 1000, [(-1000, 4000, "Everus Harbor")]))
            self.assertEqual(play(5, 0), (-1000, 300, None), "a missing balance isn't a loss")
            self.assertEqual(play(900, 8000, state=1), (-1000, 300, None), "the menus don't count as playing")
            self.assertEqual(play(301, 8000), (3000, 600, 18000))
            self.assertEqual(play(59, 8000), (3000, 659, 18000), "it holds still for a minute at a time")
            self.assertEqual((self.game.money()["earned"], self.game.money()["spent"]), (4000, 1000))
            self.assertEqual(play(1, 3000), (-2000, 660, None), "no rate while behind")
            with mock.patch.object(live, "CHANGES", 2):
                play(1, 3500), play(1, 3600)
            got = self.game.money()
            self.assertEqual((got["trimmed"], got["earned"], got["spent"], sum(c["amount"] for c in got["changes"][-2:])), (True, 4600, 6000, 600), "totals outlive the oldest changes")
            clock[0] += live.AWAY + 1
            self.assertEqual(play(0, 9000), (0, 0, None), "a new session")
            self.game.forget()
            self.assertIsNone(self.game.snapshot()["session"])

    def test_a_loaded_route(self):
        data = market(price(1, "a", buy=10, stock=500, seen=2e9), price(1, "b", sell=15, seen=2e9))
        spot = lambda uid, name, orbit: {"id": uid, "name": name, "short": "", "system": "Stanton", "around": [], "orbit": orbit, "has": []}
        data["guide"] = [spot("s1", "Here", 1), spot("s2", "There", 2)]
        data["terminals"]["a"]["spot"], data["terminals"]["b"]["spot"] = "s1", "s2"
        n = [0]

        def play(balance, place):
            n[0] += 1
            self.game.hear(frame(n[0], balance=balance, path=("Stanton System", "Stanton", place)))
            r = service.live_state(False)["runs"]
            return r and ([(i["stage"], i["spent"], i["got"]) for i in r["items"]] or None)

        with mock.patch.object(trade, "_data", data):
            pick = {"goods": 1, "from": "a", "to": "b", "scu": 100}
            first = lambda: service.saved_runs(service.live.settings())[0]["id"]
            self.assertIsNone(play(5000, "Here"))
            for bad in ({}, {**pick, "goods": 2}, {**pick, "to": "a"}, {**pick, "scu": 0}, {**pick, "scu": "9"}, {"id": 1, "stage": 1}):
                with self.assertRaises(service.Problem, msg=bad):
                    service.change_live("route", bad)
            service.change_live("route", {**pick, "scu": 50})
            service.change_live("route", pick)
            self.assertEqual(play(5000, "There"), [(0, 0, 0)], "loading it again only updates it")
            self.assertEqual(play(4900, "Here"), [(0, 100, 0)], "a small purchase isn't the cargo")
            self.assertEqual(play(4000, "Here"), [(1, 1000, 0)])
            self.assertEqual(play(5500, "Here")[0][0], 1, "money from elsewhere isn't the sale")
            self.assertEqual(play(7000, "There"), [(2, 1000, 1500)])
            self.assertEqual(service.live_state(False)["runs"]["plan"]["stops"], [])
            self.assertNotIn("path", self.game.money()["changes"][0])
            service.change_live("route", {"id": first(), "stage": 0})
            self.assertEqual(play(7000, "Here"), [(0, 0, 0)], "starting over forgets the last run")
            service.change_live("route", {"id": first(), "stage": 1})
            self.assertEqual(play(7000, "Here")[0][0], 1)
            for bad in ({"id": first(), "scu": 0}, {"id": first(), "stage": 3}, {"id": first()}):
                with self.assertRaises(service.Problem, msg=bad):
                    service.change_live("route", bad)
            service.change_live("route", {"id": first(), "clear": True})
            self.assertIsNone(play(7000, "Here"))

            # Two cargoes from one terminal: each payment goes to the one it fits.
            data["prices"] += [price(2, "a", buy=100, stock=500, seen=2e9), price(2, "b", sell=150, seen=2e9)]
            service.change_live("route", pick)
            service.change_live("route", {**pick, "goods": 2, "scu": 90})
            self.assertEqual(play(6000, "Here"), [(1, 1000, 0), (0, 0, 0)])
            service.change_live("route", {"id": service.saved_runs(service.live.settings())[1]["id"], "scu": 10})
            self.assertEqual(play(5000, "Here"), [(1, 1000, 0), (1, 1000, 0)])
            self.assertEqual(play(6500, "There"), [(2, 1000, 1500), (1, 1000, 0)])
            self.assertEqual(play(8000, "There"), [(2, 1000, 1500), (2, 1000, 1500)])
            service.change_live("route", {"clear": True})
            self.assertIsNone(play(8000, "Here"))
            service.live.save(route={**service.nearby.load(data, pick), "loaded": 5, "marked": 1})
            self.assertEqual(play(8000, "Here"), [(1, 0, 0)], "a route saved before they could be stacked")
            service.change_live("route", {"clear": True})

    def test_missions_in_the_plan(self):
        data = market(price(1, "a", buy=10, stock=500, seen=2e9), price(1, "b", sell=15, seen=2e9))
        spot = lambda uid, name, orbit, short="": {"id": uid, "name": name, "short": short, "system": "Stanton", "around": [], "orbit": orbit, "has": []}
        data["guide"] = [spot("s1", "Here Station", 1), spot("s2", "There Outpost", 2, "Bob"), spot("s3", "ARC-L9 Long Name", 2, "ARC-L9")]
        data["terminals"]["a"]["spot"], data["terminals"]["b"]["spot"] = "s1", "s2"
        said = lambda text, done=0: {"title": "Haul", "objective": text, "done": done, "total": 2}
        goal = lambda *a: (service.nearby.goal(data, said(*a), "Stanton") or {}).get("to", {}).get("id")
        self.assertEqual([goal("Deliver 0/8 SCU to There Outpost."), goal("Take it from ARC-L9 to Here Station"), goal("Kill Bob"), goal("There Outposts"), goal("Go to Here Station", 2)], ["s2", "s3", None, None, None])
        contract = pb((1, 7), (2, pb((2, "Haul"), (4, pb((1, "Deliver 0/8 SCU to There Outpost"))), (6, 2))))
        with mock.patch.object(trade, "_data", data):
            self.game.hear(frame(1, path=("Stanton System", "Stanton", "Here Station"), contract=contract))
            stops = lambda **kw: [(s["name"], [(a["id"] if a["id"] == "contract" else a["name"], a["buy"]) for a in s["actions"]]) for s in service.live_state(False, **kw)["runs"]["plan"]["stops"]]
            self.assertEqual(stops(), [("There Outpost", [("contract", False)])], "only the contract")
            for bad in ({"mission": ""}, {"mission": "X", "to": "Nowhere", "scu": 1}, {"mission": "X", "from": "Nowhere", "to": "Here Station", "scu": 1}, {"mission": "X", "to": "Here Station", "scu": -1}):
                with self.assertRaises(service.Problem, msg=bad):
                    service.change_live("route", bad)
            service.change_live("route", {"goods": 1, "from": "a", "to": "b", "scu": 60})
            service.change_live("route", {"mission": "Crates", "from": "here station", "to": "There Outpost", "scu": 40})
            got = stops(picked="7")
            self.assertEqual([(n, len(a)) for n, a in got], [("A", 2), ("B", 3)], "a terminal and a mission share a stop")
            self.assertEqual(service.live_state(False, "7")["runs"]["plan"]["hold"], 100)
            self.game.hear(frame(2, path=("Stanton System",)))
            p = service.live_state(False, "7")["runs"]["plan"]
            self.assertEqual((p["since"], p["stops"][0]["name"], p["stops"][0]["here"]), ("Here Station", "A", False), "open space keeps the plan")
            self.game.left = None
            self.assertIsNone(service.live_state(False)["runs"]["plan"]["since"])
            for r in service.live_state(False)["runs"]["items"]:
                service.change_live("route", {"id": r["id"], "stage": 1})
            self.assertEqual(service.live_state(False)["runs"]["plan"]["since"], "Here Station", "where the cargo came from")
            service.change_live("route", {"clear": True})
            service.change_live("route", {"mission": "Aboard", "to": "ARC-L9", "scu": 0})
            self.assertEqual(service.live_state(False)["runs"]["items"][0]["stage"], 1)
            service.change_live("route", {"clear": True})

    def test_the_order_of_stops(self):
        data = market()
        for t, orbit in (("a", 1), ("b", 2), ("d", 2), ("e", 4)):
            data["terminals"][t] = {"name": t, "near": t, "system": "Stanton", "orbit": orbit, "spot": t}
        data["gaps"] = {"1-2": 10.0, "1-4": 50.0, "2-4": 45.0}
        run = lambda uid, a, b, scu=10, stage=0: {"id": uid, "name": f"G{uid}", "from": trade.place(data, a), "to": trade.place(data, b), "scu": scu, "buy": 1, "sell": 2, "stage": stage}
        here = {"place": {"id": "a"}, "orbit": 1}

        def order(*runs, hold=None):
            p = service.nearby.plan(data, list(runs), here, hold, 200e6, 0)
            return [(s["name"], [("buy" if a["buy"] else "sell", a["id"]) for a in s["actions"]], s["hold"]) for s in p["stops"]], p["distance"], p["trips"]

        both = [("a", [("buy", 1), ("buy", 2)], 20), ("b", [("sell", 1)], 10), ("d", [("sell", 2)], 0)]
        stops, far, trips = order(run(1, "a", "b"), run(2, "a", "d"), hold=20)
        self.assertEqual((sorted(s[0] for s in stops), stops[0], far, trips), (["a", "b", "d"], both[0], 10.0, None), "one pickup, then two drops around one body")
        self.assertEqual(order(run(1, "a", "b"), run(2, "b", "e"), hold=10)[0], [("a", [("buy", 1)], 10), ("b", [("sell", 1), ("buy", 2)], 10), ("e", [("sell", 2)], 0)], "it sells before it buys")
        stops, far, trips = order(run(1, "a", "b"), run(2, "a", "d"), hold=15)
        self.assertEqual((len(stops), far, trips), (4, 30.0, "extra"))
        self.assertTrue(all(s[2] <= 15 for s in stops))
        self.assertEqual(order(run(1, "a", "b", 30), hold=15)[2], "over")
        self.assertEqual(order(run(1, "a", "b", stage=1), run(2, "e", "a", stage=1))[0][0][:2], ("a", [("sell", 2)]), "sell here first")
        self.assertEqual(order(), ([], 0, None))

    def test_breathable_air(self):
        for around, breathable in ((None, None), (pb((3, True)), True), (pb((1, -60.0)), False), (b"", False)):
            self.game.hear(frame(around=around))
            now = self.game.snapshot()["now"]
            self.assertIs(now["breathable"], breathable)
            self.assertEqual([a["what"] for a in now["alerts"]], ["air"] if breathable is False else [])

    def test_a_contract_is_sent_once_for_each_revision(self):
        title = lambda: (self.game.snapshot()["now"]["contract"] or {}).get("title")
        self.game.hear(frame(1, contract=pb((1, 7), (2, pb((2, "Wanted: Bob"))))))
        self.game.hear(frame(2, contract=pb((1, 7))))
        self.assertEqual(title(), "Wanted: Bob")
        self.game.hear(frame(3, contract=pb((1, 8))))
        self.assertIsNone(title())
        self.game.hear(frame(4))
        self.assertIsNone(title())

    def test_the_session_log(self):
        now = [1000.0]
        patch = mock.patch.object(live.time, "monotonic", side_effect=lambda: now[0])
        patch.start()
        self.addCleanup(patch.stop)
        n = [0]

        def hear(title=None, done=0, total=2, text="Go", wait=1, raw=None, **kw):
            n[0] += 1
            now[0] += wait
            self.game.hear(frame(n[0], contract=raw or (title and pb((1, n[0]), (2, pb((2, title), (4, pb((1, text))), (5, done), (6, total))))), **kw))
            return [e["text"] for e in self.game.log()["events"]][::-1]

        self.assertEqual(hear("Haul"), ["Session started with 5,000 aUEC", "Aboard RSI Hauler", "Tracking: Haul"])
        seen = len(hear("Haul", text="Go"))
        self.assertEqual(hear("Haul", 1, text="Drop 1/5")[seen:], ["1 of 2 objectives done: Haul", "New objective: Drop 1/5"])
        self.assertEqual(hear("Haul", 1, text="Drop 2/5")[seen + 2:], [], "a count going up isn't news")
        self.assertEqual(hear(raw=pb((1, 999)))[seen + 2:], [], "its details are on the way")
        self.assertEqual(hear("Haul", 0)[seen + 2:], ["Started over: Haul", "Tracking: Haul"])
        self.assertEqual([t for t in hear("Haul", 0, balance=6000, wait=29)[seen + 2:] if not t.startswith("At ")], ["Probably finished: Haul", "Tracking: Haul", "Received"])
        log = self.game.log()["events"]
        self.assertEqual([(e["amount"], e["balance"]) for e in log if e["kind"] == "money"], [(1000, 6000)])
        self.assertEqual([e["text"] for e in log if e.get("finished")], ["Probably finished: Haul"])
        seen = len(hear("Haul", 0, balance=6000, wait=60))
        self.assertEqual(hear("Other", balance=6000)[seen:], ["No longer tracking: Haul", "Tracking: Other"], "one payment counts once")
        self.assertEqual(hear("Other", balance=5000, crime=2)[seen + 2:], ["Spent", "CrimeStat is now 2"])
        hear("Other", 2, balance=5000, crime=2)
        self.assertEqual(hear(balance=5000, crime=2)[-1], "Probably finished: Other", "every objective was done")
        self.assertTrue(next(j for j in self.game.snapshot()["jobs"] if j["title"] == "Other")["over"])
        self.assertIn("At Everus Harbor", hear(balance=5000, crime=2))
        places = lambda: [e["text"] for e in self.game.log()["events"] if e["text"].startswith("At ")]
        for spot in ("Moon", "Border", "Moon"):
            hear(balance=5000, crime=2, path=("Stanton", spot))
        self.assertEqual(places(), ["At Everus Harbor"], "only passing by")
        hear(balance=5000, crime=2, path=("Stanton", "Moon"), wait=11)
        self.assertEqual(places(), ["At Moon", "At Everus Harbor"])
        for i in range(live.EVENTS + 5):
            hear(balance=5000 + i % 2 + 1, crime=2)
        self.assertEqual(len(self.game.log()["events"]), live.EVENTS)
        hear(balance=5000, wait=live.AWAY + 1)
        self.assertEqual(self.game.log()["events"][-1]["text"], "Session started with 5,000 aUEC", "a new session, a new log")
        self.game.forget()
        self.assertEqual(self.game.log()["events"], [])

    def test_the_list_of_contracts_tracked(self):
        job = lambda title, *more: pb((1, len(title)), (2, pb((1, title[:2]), (2, title), *more)))
        hear = lambda n, contract=None, clock=0: (self.game.hear(frame(n, contract=contract, clock=clock)), [(j["title"], j["tracked"], j["objective"], j["done"]) for j in self.game.snapshot()["jobs"]])[1]
        self.assertEqual(hear(1), [])
        hear(2, job("Haul", (4, pb((1, "Load at Everus Harbor"))), (5, 1), (6, 2)))
        self.assertEqual(hear(3, job("Bounty")), [("Bounty", True, "", 0), ("Haul", False, "Load at Everus Harbor", 1)], "the one before is kept as last seen")
        self.assertEqual([t[:2] for t in hear(4, job("Haul", (5, 2), (6, 2)))], [("Haul", True), ("Bounty", False)], "the tracked one comes first, and isn't listed twice")
        self.assertEqual([t[:2] for t in hear(5)], [("Haul", False), ("Bounty", False)])
        self.game.drop(self.game.snapshot()["jobs"][0]["key"])
        self.assertEqual([t[0] for t in hear(6)], ["Bounty"])
        hear(7, job("Timed", (7, 9000)), 5000)
        self.assertEqual([t[0] for t in hear(8, clock=9001)], ["Bounty"], "run out")
        for n in range(30):
            hear(10 + n, job(f"Job {n}"))
        self.assertEqual(len(self.game.snapshot()["jobs"]), live.JOBS)
        self.game.pause(True)
        self.assertEqual(self.game.snapshot()["jobs"], [])
        self.game.forget()
        self.assertEqual(hear(50), [])

    def test_a_frozen_stream_is_not_shown_as_live(self):
        with mock.patch.object(live.time, "monotonic", side_effect=[100, 104, 111]):
            self.game.hear(frame(5))
            self.assertEqual(self.game.snapshot()["status"], "connected")
            self.game.hear(frame(5))
            self.assertEqual((self.game.snapshot()["status"], self.game.now is None), ("waiting", False))

    @unittest.skipUnless(live.grpc, "needs grpcio")
    def test_against_a_stand_in_game(self):
        from concurrent import futures
        grpc, seen, stop = live.grpc, [], threading.Event()

        def stream(request, context):
            seen.append(dict(context.invocation_metadata()).get("authorization"))
            if seen[-1] != "Bearer open sesame":
                context.abort(grpc.StatusCode.UNAUTHENTICATED, "no")
            for n in range(1, 200):
                if stop.wait(0.02):
                    return
                yield frame(n)

        class Service(grpc.GenericRpcHandler):
            def service(self, details):
                return grpc.unary_stream_rpc_method_handler(stream) if details.method == live.METHOD else None

        server = grpc.server(futures.ThreadPoolExecutor(4), handlers=[Service()])
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        self.addCleanup(server.stop, 0)
        self.addCleanup(stop.set)
        self.assertEqual(self.game.connect(f"127.0.0.1:{port}", "wrong")[0], "refused")
        worker = threading.Thread(target=self.game.connect, args=(f"127.0.0.1:{port}", "open sesame"))
        worker.start()
        deadline = time.monotonic() + 5
        while self.game.snapshot()["status"] != "connected" and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.game.snapshot()["now"]["balance"], 5000)
        self.game.call.cancel()
        worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.game.connect("127.0.0.1:1", "x"), ("waiting", None))

    @unittest.skipUnless(live.grpc, "needs grpcio")
    def test_pressing_a_control(self):
        from concurrent import futures
        grpc, pressed, reply = live.grpc, [], [pb((1, 1))]

        def trigger(request, context):
            pressed.append((live.read(request, {1: ("action", "text"), 2: ("hold", "int")}), dict(context.invocation_metadata()).get("authorization")))
            if reply[0] is None:
                context.abort(grpc.StatusCode.PERMISSION_DENIED, "off")
            return reply[0]

        class Service(grpc.GenericRpcHandler):
            def service(self, details):
                return grpc.unary_unary_rpc_method_handler(trigger) if details.method == live.PRESS else None

        server = grpc.server(futures.ThreadPoolExecutor(2), handlers=[Service()])
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        self.addCleanup(server.stop, 0)
        saved = {"address": f"127.0.0.1:{port}", "passphrase": "open sesame", "tablets": [], "commands": False}
        with mock.patch.object(live, "settings", lambda: dict(saved)):
            self.game.hear(frame())
            self.assertIn("Enable Send Commands", self.game.press("gsafe", "off"), "off until the player turns it on")
            saved["commands"] = True
            for bad in (("eject", "on"), ("gear", "sideways"), ("v_self_destruct", ""), ("night", "None")):
                self.assertIn("can't press", self.game.press(*bad))
            self.game.hear(frame(2, ship=None))
            self.assertIn("controls", self.game.press("gsafe", "off"), "on foot")
            self.game.hear(frame(3, state=1))
            self.assertIn("controls", self.game.press("gsafe", "off"), "in the menus")
            self.assertEqual(pressed, [], "none of those reached the game")
            self.game.hear(frame(4))
            self.assertIsNone(self.game.press("gsafe", "off"))
            self.assertEqual(pressed, [({"action": "v_ifcs_gsafe_off"}, "Bearer open sesame")])
            for answer, words in ((pb((1, 7)), "blocking"), (pb((1, 3)), "where you are"), (b"", "didn't say"), (None, "Game Telemetry Actions")):
                reply[0] = answer
                self.assertIn(words, self.game.press("gear", "down"))
            self.assertEqual(len(pressed), 5, "one press each, never a second try")
            server.stop(0).wait()
            self.assertIn("didn't answer", self.game.press("gear", "down"))

    def test_only_safe_commands(self):
        names = [a for to in live.COMMANDS.values() for a in to.values()]
        self.assertFalse([a for a in names if re.search("eject|destruct|exit|jettison|toggle|cycle|emote|power", a)])
        self.assertEqual(len(names), len(set(names)))

    def test_armistice(self):
        self.game.hear(frame(1))
        self.assertTrue(self.game.snapshot()["now"]["armistice"])
        self.game.hear(frame(2, truce=False))
        self.assertFalse(self.game.snapshot()["now"]["armistice"], "the game leaves a no out")

    def test_in_a_turret(self):
        guns = lambda left=(): pb((4, pb((1, "KLWE_LaserRepeater_S5_1000000000001"), (2, True), (3, True))), (5, pb((1, 1), *left)), (5, pb((1, 2))))
        now = lambda: self.game.snapshot()["now"]
        self.game.hear(frame(weapons=guns()))
        self.assertEqual((now()["turret"], now()["weapons"]["decoys"]), (False, 0), "a pilot really has run out")
        hear = lambda n, chair, turret: self.game.hear(frame(n, weapons=guns(), chair=chair) + (pb((8, b"")) if turret else b""))
        hear(2, "co_pilot_1", True)
        self.assertEqual((now()["turret"], now()["weapons"]["decoys"], now()["weapons"]["noise"]), (True, None, None))
        hear(3, "co_pilot_1", False)
        self.assertEqual((now()["turret"], now()["weapons"]["decoys"]), (True, None), "a short gap")
        hear(4, "pilot_1", False)
        self.assertFalse(now()["turret"], "another seat")
        hear(5, "co_pilot_1", True)
        with mock.patch.object(live, "TURRET_GAP", 0):
            hear(6, "co_pilot_1", False)
        self.assertFalse(now()["turret"], "a long gap")
        self.game.hear(frame(7, weapons=guns([(2, 48)])) + pb((8, b"")))
        self.assertEqual(now()["weapons"]["decoys"], 48, "a real number is shown")
        self.game.hear(frame(8, chair="gunner_1", role=2))
        self.assertTrue(now()["turret"], "a manned turret")
        hear(9, "ANVL_Paladin_SCItem_Remote_Turret_Seat_1", False)
        self.assertTrue(now()["turret"], "the seat says so itself")

    def test_switches_that_can_be_clicked(self):
        on, off = pb((1, True), (2, True)), pb((1, True))
        self.game.hear(frame(settings=pb((4, on), (3, off), (8, b""), (10, on), (16, off)), weapons=pb((1, pb((8, True))))))
        self.assertEqual(self.game.snapshot()["now"]["ship"]["assists"], {"gsafe": "on", "gravity": "off", "proximity": None, "limiter": None, "stability": "on", "wind": "off", "esp": None, "core": None, "landing": None, "gimbals": "on"})
        self.game.hear(frame(2))
        self.assertEqual(set(self.game.snapshot()["now"]["ship"]["assists"].values()), {None}, "nothing sent, nothing to click")

    def ask(self, port, path, sent=None, **headers):
        body = None if sent is None else json.dumps(sent).encode()
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", body, {"X-SCHIT": "1", **headers})
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status, json.load(r), r.headers.get("Set-Cookie")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e), None

    def test_who_may_see_it(self):
        ports = []
        for kind in (service.Handler, service.Tablet):
            server = service.ThreadingHTTPServer(("127.0.0.1", 0), kind)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            ports.append(server.server_port)
        here, tablet = ports
        self.assertEqual(self.ask(here, "/api/live")[0], 200)
        self.assertEqual(self.ask(here, "/api/live", Host="evil.example")[0], 403, "another website pointing its name at this computer")
        self.assertEqual(self.ask(here, "/api/live/settings", {"passphrase": "x"}, Host="evil.example")[0], 403)
        self.assertEqual(self.ask(here, "/api/live/settings", {"passphrase": "x"}, **{"X-SCHIT": "0"})[0], 404)
        for path in ("/api/live", "/api/live/nearby", "/api/live/log"):
            self.assertEqual(self.ask(tablet, path)[0], 401)
        for path in ("/api/live/settings", "/api/live/route", "/api/live/drop", "/api/live/pause", "/api/live/commands", "/api/live/press", "/api/live/code", "/api/live/forget", "/api/live/off", "/api/sync"):
            self.assertEqual(self.ask(tablet, path, {})[0], 403, path)
        self.assertEqual(self.ask(tablet, "/api/live/pair", {"code": ""})[0], 400)
        code = self.ask(here, "/api/live/code", {})[1]["code"]
        cookie = self.ask(tablet, "/api/live/pair", {"code": f"{code[:3]} {code[3:]}"})[2].split(";")[0]
        status, seen, _ = self.ask(tablet, "/api/live", Cookie=cookie)
        self.assertEqual((status, "address" in seen, seen["tablet"]), (200, False, True))
        self.assertEqual(self.ask(tablet, "/api/live/pair", {"code": code})[0], 400, "a code works once")
        self.ask(here, "/api/live/forget", {})
        self.assertEqual(self.ask(tablet, "/api/live", Cookie=cookie)[0], 401)

    def test_a_code_dies_after_wrong_guesses(self):
        code = live.new_code()["code"]
        for _ in range(live.GUESSES):
            self.assertIsNone(live.pair("nope"))
        self.assertIsNone(live.pair(code))

    def test_settings(self):
        service.change_live("settings", {"passphrase": " secret ", "address": "192.168.1.20"})
        self.assertEqual((live.settings()["passphrase"], live.settings()["address"]), ("secret", "192.168.1.20:2942"))
        self.assertEqual((sync.DATA / "live.json").stat().st_mode & 0o777, 0o600)
        self.assertNotIn("secret", json.dumps(service.live_state(False)))
        service.change_live("settings", {"address": "pc.local:3000"})
        self.assertEqual((live.settings()["passphrase"], live.settings()["address"]), ("secret", "pc.local:3000"), "a blank passphrase keeps the saved one")
        for bad in ({"address": "http://x/y"}, {"address": "x:80"}, {"passphrase": "a\nb"}, {"passphrase": "x" * 129}):
            with self.assertRaises(service.Problem, msg=bad):
                service.change_live("settings", bad)
        self.game.hear(frame(balance=500))
        service.change_live("pause", {"off": True})
        self.assertEqual((live.settings()["passphrase"], live.settings()["paused"], self.game.snapshot()["status"], self.game.snapshot()["now"]), ("secret", True, "paused", None))
        self.game.hear(frame(2, balance=700))
        self.assertIsNone(self.game.snapshot()["now"], "a frame already on its way isn't shown")
        service.change_live("pause", {"off": False})
        self.game.hear(frame(3, balance=700))
        self.assertEqual((self.game.snapshot()["status"], self.game.snapshot()["session"]["gained"]), ("connected", 200), "the count goes on where it was")
        service.change_live("pause", {"off": True})
        again = live.Game()
        with mock.patch.object(live.threading, "Thread"):
            again.start()
        self.assertTrue(again.paused, "still off after a restart")
        service.change_live("off", {})
        self.assertFalse(self.game.paused)
        self.assertEqual(live.settings()["passphrase"], "")

    def places(self):
        spot = lambda uid, name, orbit, around, has, system="Stanton", short="": {"id": uid, "name": name, "short": short, "system": system, "orbit": orbit, "around": around, "has": has}
        data = market(price(1, "a", buy=10, stock=500, seen=2e9), price(1, "b", sell=15, seen=2e9))
        data["guide"] = [spot("s1", "Everus Harbor", 1, ["Hurston"], ["trade", "repair"]), spot("s2", "ARC-L1 Wide Forest Station", 2, ["ArcCorp Lagrange Point 1", "ArcCorp"], ["refinery"], short="ARC-L1"),
                         spot("o1", "Shed", 1, ["Aberdeen", "Hurston"], ["refuel"]), spot("o2", "Barn", 1, ["Ita", "Hurston"], ["refuel"]), spot("s3", "Pyro Gateway (Stanton)", 4, [], []),
                         spot("s4", "Orbituary", 3, ["Bloom"], ["medical"], "Pyro")]
        data["terminals"]["a"]["spot"] = "s1"
        return data

    def test_finding_your_way(self):
        data = self.places()
        at = lambda *path: nearby.locate(data, list(path))
        self.assertEqual((at("Stanton", "Hurston", "Everus Harbor")["place"]["id"], at("Stanton System", "ArcCorp", "ARC-L1")["place"]["id"], at("Stanton", "Pyro Gateway")["place"]["id"]), ("s1", "s2", "s3"))
        self.assertEqual((at("Stanton", "Hurston", "Ita", "Some cave")["orbit"], at("Stanton", "Hurston", "Ita", "Some cave")["place"]), (1, None))
        self.assertEqual((at(), at("Terra"), at("Stanton")["orbit"]), (None, None, None))
        near = {n["service"]: (n["name"], n["distance"], n["here"]) for n in nearby.nearest(data, at("Stanton", "Hurston", "Ita", "Some cave"))}
        self.assertEqual(near, {"trade": ("Everus Harbor", 0, False), "repair": ("Everus Harbor", 0, False), "refuel": ("Barn", 0, False), "refinery": ("ARC-L1 Wide Forest Station", 60.0, False)})
        self.assertEqual((nearby.sellers(data, at("Stanton", "Hurston", "Everus Harbor")), nearby.sellers(data, at("Stanton", "Hurston"))), (({"a"}, "here"), ({"a", "d"}, "around")))

    def test_ships(self):
        data = {"ships": [{"name": n} for n in ("Cutlass Black", "Aurora Mk I MR", "Constellation Mk IV Taurus", "Mustang Alpha", "Mustang Alpha Vindicator")]}
        name = lambda said: (nearby.ship(data, None, said) or {}).get("name")
        self.assertEqual((name("RSI Aurora Mk I MR"), name("Consolidated Outland Mustang Alpha Vindicator"), name("Greycat PTV")), ("Aurora Mk I MR", "Mustang Alpha Vindicator", None))

    def test_picked_ship(self):
        data = {"ships": [{"id": 1, "name": "Cutlass Black"}, {"id": 2, "name": "Aurora Mk I MR"}]}
        name = lambda picked, flown: (nearby.ship(data, picked, flown) or {}).get("name")
        self.assertEqual((name("1", "RSI Aurora Mk I MR"), name("", "RSI Aurora Mk I MR"), name("9", None), name(None, None)), ("Cutlass Black", "Aurora Mk I MR", None, None))

    def test_unusable_prices_are_read_once(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(sync, "DATA", Path(folder)), mock.patch.object(trade, "_data", {}), mock.patch.object(trade, "_tried", None):
            file = Path(folder) / "trade.json"
            file.write_text('{"schema": 1}')
            with mock.patch.object(trade.json, "loads", wraps=json.loads) as reads:
                self.assertEqual((trade.load(), trade.load(), reads.call_count), ({}, {}, 1))
            good = {"schema": trade.SCHEMA}
            file.write_text(json.dumps(good))
            os.utime(file, (1, 1))
            self.assertEqual(trade.load(), good)

    def test_contract_titles(self):
        for ours, theirs, same in (("Wanted: (target name)", "Wanted: Bob  Smith", True), ("Defend (location) from Outlaws", "Defend Shady Glen From Outlaws", True), ("Defend (location) from Outlaws", "Defend Shady Glen", False),
                                   ("(location)", "Anything", False), ("Death and cargo", "Death and cargo", True)):
            self.assertEqual(nearby.same_title(ours, theirs), same, ours)

    def test_advice(self):
        self.game.hear(frame(ship="RSI Hauler", balance=200))
        with mock.patch.object(trade, "_data", self.places()), mock.patch.object(sync, "DB", Path("/nowhere")):
            got = service.live_nearby()
            self.assertEqual((got["here"]["place"]["name"], got["trade"]["ship"]["name"], got["trade"]["scope"]), ("Everus Harbor", "Hauler", "here"))
            self.assertEqual([(r["scu"], r["limit"], r["profit"]) for r in got["trade"]["items"]], [(20, "budget", 100)])
            self.assertEqual([s["name"] for s in got["ships"]], ["Hauler", "Odd"])
            ship = lambda picked: (service.live_nearby(picked)["trade"]["ship"] or {}).get("name")
            self.assertEqual((ship("8"), ship("99")), ("Odd", "Hauler"), "a picked ship beats the one you flew")
            self.game.forget()
            self.game.hear(frame(ship=None, balance=200))
            self.assertEqual((ship(None), ship("7"), len(service.live_nearby("7")["trade"]["items"])), (None, "Hauler", 1), "routes before you sit in a ship")
            self.game.hear(frame(2, state=1))
            self.assertEqual(service.live_nearby(), {"playing": False})


class Starmap(unittest.TestCase):
    def test_places(self):
        db = sync.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(sync.TABLES)
        spots = [("Hurston", "Planet", 1e7, 0, 0), ("Arial", "Moon", 1e7 + 50000, 0, 0), ("HUR-L1 Green Glade Station", "Manmade_VisibleOnInteraction", 9e6, 0, 0), ("Lonely Mine", "Outpost", 1e7 + 1005, 0, 1),
                 ("Lonely Mine", "Outpost", 1e7 - 1005, 0, 1), ("Secret Base", "Outpost", 1e7, 1, 1), ("Stanton-Pyro Jump Point", "JumpPoint", 0, 1, 0), ("Stanton", "Star", 0, 0, 0), ("jumppointturrets", "unknown", 0, 0, 1)]
        db.executemany("INSERT INTO marker VALUES (?, 'stanton', ?, ?, 0, 0, ?, ?)", spots)
        db.executemany("INSERT INTO body VALUES (?, 'stanton', ?)", [("Hurston", 1000), ("Arial", 300)])
        db.execute("INSERT INTO deposit (ore, place, system) VALUES ('x', 'HUR L1', 'Stanton')")
        places = [{"id": "s9", "name": "HUR-L1 Green Glade Station (Stanton)", "system": "Stanton", "kind": "Station", "has": ["trade"]}]
        with mock.patch.object(trade, "load", lambda: {"guide": places}):
            got = {p["name"]: p for p in service.starmap(db, {})["places"]}
        self.assertEqual(sorted(got), ["Arial", "HUR-L1 Green Glade Station", "Hurston", "Lonely Mine", "Stanton-Pyro Jump Point"], "named once, and nothing the game hides but a jump point")
        station = got["HUR-L1 Green Glade Station"]
        self.assertEqual((station["guide"], station["ores"], station["has"], station["rank"], station["near"]), ("s9", "HUR L1", ["trade"], 0, None))
        self.assertEqual(got["Lonely Mine"]["near"], {"name": "Hurston", "radius": 1000, "on": True})
        self.assertEqual((got["Arial"]["near"]["name"], got["Arial"]["rank"], got["Hurston"]["near"]), ("Hurston", 1, None))
        with mock.patch.object(trade, "load", lambda: {}):
            self.assertEqual(len(service.starmap(db, {})["places"]), 5, "works before the guide has been downloaded")


class Text(unittest.TestCase):
    def test_names(self):
        self.assertEqual([sync.ore_name(n) for n in ("Agricium (Ore)", "Raw Ice", "Hephaestanite (R)", "Hadanite")], ["Agricium", "Ice", "Hephaestanite", "Hadanite"])
        self.assertEqual(sync.last_id("https://x/api/blueprints/abc?version=1"), "abc")

    def test_game_text(self):
        self.assertEqual(sync.plain("Meet <EM4>[TargetName|Last]</EM4>"), "Meet (target name)")
        for title in ("<= UNINITIALIZED =>", "[Contractor|Title]", ""):
            self.assertEqual(sync.mission_title({"title": title, "reward_scope": "Hauling"}), "Untitled hauling contract")

    def test_search_input_is_quoted(self):
        self.assertEqual(service.match('laser" OR (x*'), '"laser"* "OR"* "x"*')
        self.assertEqual(service.match("!!"), "")


class Themes(unittest.TestCase):
    def test_every_look_is_readable(self):
        css = (service.WEB / "style.css").read_text()
        blocks = {name or "light": dict(re.findall(r"--(\w+): (#\w{6})", body))
                  for name, body in re.findall(r':root(?:\[data-theme="(\w+)"\])? \{(.*?)\n\}', css, re.S)}
        self.assertEqual(set(blocks), {"light", "default", "origin", "rsi", "anvil", "drake", "lcars", "starwars",
                                       "aliens", "outland", "odyssey", "silentrunning", "matrix", "akira", "robotech", "genesis", "bebop", "bladerunner", "terminator", "battlebeyond"})

        page = (service.WEB / "index.html").read_text()
        for name in blocks:
            self.assertEqual(page.count(f'<symbol id="logo-{name}"'), 1, f"{name}: needs one logo")
        for path in re.findall(r'<image href="([^"]+)"', page):
            self.assertTrue((service.WEB / service.FILES[path][0]).read_bytes().startswith(b"\x89PNG"), path)

        def light(colour):
            parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
            return 0.2126 * r + 0.7152 * g + 0.0722 * b

        def contrast(a, b):
            hi, lo = sorted((light(a), light(b)), reverse=True)
            return (hi + 0.05) / (lo + 0.05)

        for name, t in blocks.items():
            for ground in ("page", "card", "hover"):
                for text in ("ink", "soft", "blue", "good", "warn"):
                    self.assertGreaterEqual(contrast(t[text], t[ground]), 4.5, f"{name}: {text} on {ground}")
            for mark in ("mark", "route"):
                self.assertGreaterEqual(contrast(t[mark], t["card"]), 3, f"{name}: {mark}")
            ramp = [light(t[f"d{i}"]) for i in (1, 2, 3, 4)]
            self.assertEqual(ramp, sorted(ramp, reverse=name == "light"), f"{name}: density must run one way")


class Service(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.patches = [mock.patch.object(sync, "DATA", Path(cls.dir.name)), mock.patch.object(sync, "DB", Path(cls.dir.name) / "schit.db"),
                       mock.patch.object(sync, "fetch", side_effect=fake_fetch)]
        for p in cls.patches:
            p.start()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), service.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.early = cls.get("/api/ores")
        sync.run()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        for p in cls.patches:
            p.stop()
        cls.dir.cleanup()

    @classmethod
    def get(cls, path, **kw):
        req = urllib.request.Request(f"http://127.0.0.1:{cls.server.server_port}{path}", **kw)
        try:
            with urllib.request.urlopen(req) as r:
                body = r.read()
                return r.status, json.loads(body) if "json" in r.headers["Content-Type"] else body
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def ok(self, path):
        code, body = self.get(path)
        self.assertEqual(code, 200, body)
        return body

    def test_the_contract_you_track(self):
        db = sync.connect()
        self.addCleanup(db.close)
        sent = lambda **kw: nearby.contract(db, {"id": "", "title": "", "giver": "", **kw})
        got = sent(id="M4", title="whatever")
        self.assertEqual((got["title"], got["pay"], got["versions"], got["blueprints"], got["ids"]), ("Retake Boarded Vessel", [1000, 3000], 1, [], ["m4"]))
        self.assertEqual(got["scope"], "Salvage")
        game = live.Game()
        said = lambda title: (game.hear(frame(len(title), contract=pb((1, len(title)), (2, pb((2, title)))))), next(iter(service.live_nearby()["jobs"].values()))["about"])[1]
        with mock.patch.object(live, "GAME", game), mock.patch.object(trade, "_data", {}):
            bare, prints = said("Retake Boarded Vessel"), said("Need Salvagers")
            self.assertEqual((bare["briefed"], prints["briefed"], prints["advice"]["solo"], "ids" in bare), (True, False, "Solo", False))
            self.assertIsNone(said("Nothing like it"))
        self.assertEqual([b["id"] for b in sent(title="Need Salvagers")["blueprints"]], ["bp1"])
        self.assertIsNone(sent(title="Nothing like it"))
        with self.subTest("versions that differ"):
            db.execute("INSERT INTO mission SELECT 'm9', 'k9', title, giver, faction, description, scope, legal, released, systems, 'Other', max_rank, 500, 500, reputation, minutes, once, shareable, url FROM mission WHERE id = 'm4'")
            both = sent(title="Retake Boarded Vessel")
            self.assertEqual((both["versions"], both["min_rank"], both["pay"], both["scope"]), (2, None, [500, 3000], got["scope"]))
            db.rollback()

    def test_before_the_first_download(self):
        self.assertEqual(self.early[0], 503)

    def test_sync_worked(self):
        self.assertIsNone(sync.STATE["error"])
        self.assertEqual(self.ok("/api/status")["meta"]["version"], V)

    def test_blueprint_leads_to_mission_and_mine(self):
        b = self.ok("/api/blueprint/bp1")
        self.assertEqual([(m["title"], m["chance_max"]) for m in b["missions"] if m["released"]], [("Need Salvagers", 0.25), ("Untitled salvage contract", None)])
        self.assertEqual([m["title"] for m in b["missions"] if not m["released"]], ["Old Job"])
        self.assertEqual({(m["advice"]["solo"], m["advice"]["ship"], m["varies"]) for m in b["missions"]}, {("Solo", "Salvage ship", False)})
        self.assertEqual(self.ok("/api/mission/m1")["advice"]["why"], ["The game files list no enemies for it."])
        self.assertEqual(b["ingredients"][0]["places"][0]["place"], "Aaron Halo")

    def test_ore_places(self):
        deposits = self.ok("/api/ore/ore1")["deposits"]
        found = {(d["place"], d["rock"]): d for d in deposits}
        self.assertEqual(len(found), 3)
        self.assertEqual(found["Aaron Halo", "Beryl"]["signature"], 3540)
        self.assertEqual(found["Aaron Halo", "Quantainium"]["main"], 0)
        self.assertEqual(found["Numbered mining bases", "Beryl"]["sites"], 2)

    def test_filters(self):
        names = lambda q: [b["name"] for b in self.ok(f"/api/blueprints?{q}")["items"]]
        self.assertEqual(names("q=omni"), ["Omnisky III Cannon"])
        self.assertEqual(names("source=default"), ["Starter Knife"])
        self.assertEqual(names("source=mission"), ["Omnisky III Cannon"])
        self.assertEqual(names("source=none"), [])
        self.assertEqual(len(names("ingredient=Beryl")), 2)
        self.assertEqual(self.ok("/api/missions")["total"], 2)
        self.assertEqual(self.ok("/api/missions?all=1")["total"], 3)
        self.assertEqual(self.ok("/api/missions?any=1")["total"], 3, "with the ones that award no blueprints")
        self.assertEqual(self.ok("/api/missions?any=1&all=1")["total"], 4, "but not those that are also gone from the game")
        self.assertEqual(self.ok("/api/missions?q=omnisky")["total"], 2, "missions are found by the blueprint they award")
        self.assertEqual(self.ok("/api/missions?system=Nyx")["total"], 0)
        self.assertEqual([self.ok(f"/api/missions?alone={a}")["total"] for a in ("0", "1", "2", "unclear")], [2, 0, 0, 0])
        self.assertEqual({(m["advice"]["solo"], m["varies"]) for m in self.ok("/api/missions")["items"]}, {("Solo", False)})

    def test_the_hardest_version_counts(self):
        easy, hard = ('{"danger": "%s", "ships": [0, 0], "people": 0, "type": "", "fight": true}' % d for d in ("Low", "Extreme"))
        none = easy.replace("Low", "")
        for versions, said in (((easy, hard), "2 1"), ((easy, none), "0 0"), ((none,), "-1 0"), ((None,), None)):
            row = service.Hardest()
            for v in versions:
                row.step(v, "")
            self.assertEqual(row.finalize(), said)

    def test_search(self):
        kinds = lambda q: [g["kind"] for g in self.ok(f"/api/search?q={q}")["groups"]]
        self.assertEqual(kinds("beryl"), ["ore", "blueprint"])
        self.assertEqual(kinds("aaron"), ["ore", "place"])
        self.assertEqual(kinds("%22"), [])

    def test_routes(self):
        got = self.ok("/api/routes?from=ARC-L1%20Wide%20Forest%20Station&band=5")
        self.assertAlmostEqual(next(r for r in got["routes"] if r["to"].startswith("CRU-L4"))["passes"][0]["exit"], 14292609, delta=5000)
        for bad in ("from=Nowhere", "from=Hurston&band=11", "from=Hurston&band=x"):
            self.assertEqual(self.get(f"/api/routes?{bad}")[0], 400)

    def test_missing_things(self):
        for path in ("/api/blueprint/nope", "/api/place/nope", "/api/nope", "/../sync.py", "/sync.py"):
            self.assertEqual(self.get(path)[0], 404)

    def test_sync_needs_the_page_header(self):
        self.assertEqual(self.get("/api/sync", method="POST", data=b"")[0], 404)

    def test_failed_sync_keeps_the_data(self):
        with mock.patch.object(sync, "fetch", side_effect=OSError("down")):
            sync.run(force=True)
        self.assertIn("down", sync.STATE["error"])
        self.assertEqual(self.ok("/api/blueprints")["total"], 2)
        sync.run()
        self.assertIsNone(sync.STATE["error"])

    def test_forced_sync_keeps_chances(self):
        sync.run(force=True)
        self.assertEqual(self.ok("/api/mission/m1")["blueprints"][0]["chance"], 0.25)


if __name__ == "__main__":
    unittest.main()
