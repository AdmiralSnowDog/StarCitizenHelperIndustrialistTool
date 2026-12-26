import json
import re
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import routes
import service
import sync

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
        return page([mission("m1", "Need Salvagers"), mission("m2", "<= UNINITIALIZED =>"), mission("m3", "Old Job", released=False)])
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

    def test_before_the_first_download(self):
        self.assertEqual(self.early[0], 503)

    def test_sync_worked(self):
        self.assertIsNone(sync.STATE["error"])
        self.assertEqual(self.ok("/api/status")["meta"]["version"], V)

    def test_blueprint_leads_to_mission_and_mine(self):
        b = self.ok("/api/blueprint/bp1")
        self.assertEqual([(m["title"], m["chance_max"]) for m in b["missions"] if m["released"]], [("Need Salvagers", 0.25), ("Untitled salvage contract", None)])
        self.assertEqual([m["title"] for m in b["missions"] if not m["released"]], ["Old Job"])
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
        self.assertEqual(self.ok("/api/missions?q=omnisky")["total"], 2, "missions are found by the blueprint they award")
        self.assertEqual(self.ok("/api/missions?system=Nyx")["total"], 0)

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
