"""Live data from the player's own game: Star Citizen's official Telemetry API (5.0 and later).

Nothing is written down except the address, the passphrase, the player's switches and which tablets are paired, and nothing is
sent anywhere but the player's own screens. With "Enable Send Commands" on, `Game.press` can press one of the few controls in
COMMANDS, once, when the player clicks it. It must never be called for any other reason. CIG's terms require all of this:
https://github.com/cig-oss/starcitizen-sdk/blob/HEAD/LICENSE

The API is gRPC, so this is the one part of SCHIT that needs a package (grpcio). Without it the rest still runs.
"""

import hashlib
import json
import math
import os
import re
import secrets
import struct
import threading
import time
from pathlib import Path

import sync

try:
    import grpc
except ImportError:
    grpc = None

METHOD = "/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream"
PRESS = "/sc.game.telemetry.v1.GameTelemetryService/TriggerGameAction"
# Every control SCHIT may press, and the state each press asks for. Never a toggle, so a late screen can't undo what the player just did.
COMMANDS = {
    "coupled": {"on": "v_ifcs_vector_decoupling_off", "off": "v_ifcs_vector_decoupling_on"},
    "mode": {"SCM": "v_master_mode_set_scm", "Navigation": "v_master_mode_set_nav"},
    "gear": {"down": "v_deploy_landing_system", "up": "v_retract_landing_system"},
    "vtol": {"on": "v_vtol_on", "off": "v_vtol_off"},
    "lights": {"on": "v_lights_on", "off": "v_lights_off"},
    "night": {"on": "v_light_amplification_on", "off": "v_light_amplification_off"},
    "doors": {"open": "v_open_all_doors", "closed": "v_close_all_doors", "unlocked": "v_unlock_all_doors"},
    "gsafe": {"on": "v_ifcs_gsafe_on", "off": "v_ifcs_gsafe_off"},
    "gravity": {"on": "v_ifcs_gravity_compensation_on", "off": "v_ifcs_gravity_compensation_off"},
    "proximity": {"on": "v_ifcs_proximity_assist_on", "off": "v_ifcs_proximity_assist_off"},
    "limiter": {"on": "v_ifcs_speed_limiter_on", "off": "v_ifcs_speed_limiter_off"},
    "stability": {"on": "v_ifcs_stability_on", "off": "v_ifcs_stability_off"},
    "wind": {"on": "v_ifcs_wind_compensation_on", "off": "v_ifcs_wind_compensation_off"},
    "gimbals": {"on": "v_weapon_gimbals_state_set_locked", "off": "v_weapon_gimbals_state_set_unlocked"},
}
ANSWERS = {2: "This version of the game doesn't have that command.", 3: "That control doesn't work from where you are.", 4: "That was too soon after the last press. Try again.",
           5: "The game couldn't do that.", 7: "The game is blocking that right now, for example because a menu is open."}
ADDRESS = os.environ.get("SCHIT_GAME", "127.0.0.1:2942")
FROZEN = 5         # seconds without a new frame before what we have counts as old
AWAY = 3600        # seconds out of the game before the next visit counts as a new session
CHANGES = 300      # how many balance changes are kept, in memory
EVENTS = 500       # lines kept in the session's log, in memory
PAID = 30          # seconds between a mission ending and a payment for the two to be taken as one
STAY = 10          # seconds in a place before the log says so, or passing a border would fill it
SETTLED = 600      # seconds of play before a figure per hour means anything
CODE_LASTS = 300
GUESSES = 5
LOW, VERY_LOW = 25, 10       # percent of fuel, food or water left
JOBS = 20  # contracts kept in the list
SOON, VERY_SOON = 600, 180    # seconds left on the tracked contract

# The parts of a frame SCHIT uses, by field number: (name, kind). A dict is a message; a list holds what repeats.
NAME = {1: ("id", "text"), 2: ("name", "text")}
SWITCH = {1: ("enabled", "bool"), 2: ("active", "bool")}
GAUGE = {1: ("current", "float"), 2: ("max", "float")}
LAMPS = ("Power", "Weapons", "Thrusters", "Shields", "Cooling", "Quantum drive", "Radar", "Proximity", "Hit", "Missile")
LAMP = {1: ("ok", False), 2: ("off", False), 3: ("minor", True), 4: ("minor", False), 5: ("major", True), 6: ("major", False)}  # (state, flashing)
GEAR = {1: "up", 2: "lowering", 3: "down", 4: "raising"}
DOORS = {1: "open", 2: "closed"}
DRIVE = {1: "off", 2: "idle", 3: "aligning", 4: "traveling", 5: "cooling"}
LAMP_SHIPS = json.loads((Path(__file__).parent / "lamp.json").read_text())["ships"]
SEEN_LIT = set()  # ships whose LAMP has been on since SCHIT started, in case the list is behind. Only ever in memory
ASSISTS = ("gravity", "gsafe", "proximity")  # said only when off; the limiter and gimbal lock only when on
SYSTEMS = ("Power plant", "Engines", "Weapons", "Coolers", "Life support", None, "Sensors", "Shields")  # a ship may have no gravity generator, and the game doesn't say so
DRUGS = {1: "Mild", 2: "Intoxicated", 3: "Overdosed"}
SHAKING = 0.1  # how hard the stick shaker must be going before we call it a stall warning
SEATS = {6: "scanning", 7: "mining"}  # the operator modes SCHIT has something to say about
GUNNER = 2     # the crew role, though a remote turret's gunner is called ordinary crew
TURRET_GAP = 15  # seconds the turret part may go missing, in the same seat, before we say you've left the turret
MISSILES = 5  # the operator mode for firing them. The game says no more about missiles: no count, type or lock
MODES = {1: "Navigation", 2: "SCM", 3: "Stealth"}
FRAME = {
    1: ("header", {1: ("sequence", "int"), 2: ("clock", "int")}),
    3: ("vehicle", {2: ("state", {
        1: ("name", "text"), 2: ("class", "text"), 4: ("type", "int"), 5: ("lights", "bool"), 11: ("health", "float"),
        8: ("flight", {1: ("state", {1: ("landed", "bool"), 2: ("gear", "int"), 3: ("vtol", "int"), 4: ("shape", "int")}),
            2: ("settings", {1: ("coupled", SWITCH), 3: ("gravity", SWITCH), 4: ("gsafe", SWITCH), 5: ("cruise", SWITCH), 7: ("limiter", SWITCH), 8: ("proximity", SWITCH), 2: ("esp", SWITCH), 9: ("landing", SWITCH), 10: ("stability", SWITCH), 11: ("core", SWITCH), 16: ("wind", SWITCH), 19: ("night", "bool")}), 3: ("instruments", {
            1: ("speed", "float"), 2: ("hydrogen", "float"), 3: ("quantum", "float"), 4: ("g", GAUGE), 5: ("boost", {1: ("engaged", "bool"), 3: ("left", "float"), 4: ("critical", "bool")}),
            6: ("altitude", "float"), 7: ("ground", "float"), 8: ("climb", "float"), 9: ("air", "float"), 10: ("heading", "float")})}),
        6: ("doors", {1: ("open", "int"), 2: ("lock", "int")}), 9: ("power", {n: (str(n), "bool") for n in range(1, 9)}), 7: ("lamps", {n: (name, "int") for n, name in enumerate(LAMPS, 1)}),
        10: ("shields", {1: ("level", "float"), 2: ("faces", "floats")}), 12: ("mode", {1: ("mode", "int"), 2: ("ready", "bool")}),
        13: ("travel", {1: ("state", "int"), 2: ("spool", "float"), 3: ("calibration", "float"), 4: ("to", NAME), 5: ("eta", "float"), 6: ("left", "double")}),
    })}),
    6: ("actor", {
        1: ("vitals", {1: ("health", GAUGE), 2: ("oxygen", GAUGE), 3: ("food", GAUGE), 4: ("water", GAUGE), 5: ("temperature", GAUGE), 7: ("heart", "float"), 8: ("gravity", "float"), 9: ("pressure", "float"), 10: ("drugs", "int")}),
        2: ("state", {
            1: ("moving", "int"), 2: ("role", "int"), 3: ("chair", "text"), 5: ("seat", "int"), 4: ("balance", "int"), 8: ("crime", "int"),
            6: ("location", {1: ("path", [NAME]), 2: ("law", NAME), 3: ("armistice", "bool")}),
            7: ("contract", {1: ("revision", "int"), 2: ("details", {
                1: ("id", "text"), 2: ("title", "text"), 3: ("giver", "text"), 4: ("objective", {1: ("text", "text")}),
                5: ("done", "int"), 6: ("total", "int"), 7: ("ends", "int")})}),
        }),
        3: ("around", {1: ("temperature", "float"), 2: ("radiation", "float"), 3: ("breathable", "bool")}),
    }),
    8: ("turret", {1: ("lamp", "bool")}),
    7: ("feel", {5: ("shaker", "float")}),
    4: ("weapons", {1: ("settings", {8: ("gimbals", "bool")}), 3: ("group", "text"), 4: ("guns", [{1: ("name", "text"), 2: ("power", "bool"), 3: ("ready", "bool"), 4: ("chosen", "bool")}]), 5: ("pods", [{1: ("type", "int"), 2: ("left", "int")}])}),
    9: ("game", {1: ("state", "int"), 2: ("menu", "bool")}),
}
SHIP, SEATED, IN_GAME = 1, 3, 3


def varint(data, at):
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, at
        shift += 7


def read(data, shape):
    """One Protocol Buffers message, keeping only the fields in `shape`. A field that isn't sent isn't in the answer."""
    out, at = {}, 0
    while at < len(data):
        tag, at = varint(data, at)
        number, wire = tag >> 3, tag & 7
        if wire == 0:
            value, at = varint(data, at)
        elif wire == 1:
            value, at = data[at:at + 8], at + 8
        elif wire == 2:
            size, at = varint(data, at)
            value, at = data[at:at + size], at + size
            if len(value) != size:
                raise ValueError("The message was cut short")
        elif wire == 5:
            value, at = data[at:at + 4], at + 4
        else:
            raise ValueError(f"Unknown wire type {wire}")
        if number not in shape:
            continue
        name, kind = shape[number]
        if isinstance(kind, list):
            out.setdefault(name, []).append(read(value, kind[0]))
        elif isinstance(kind, dict):
            out[name] = {**out.get(name, {}), **read(value, kind)}
        elif kind == "text":
            out[name] = value.decode("utf-8", "replace")
        elif kind == "floats":  # usually packed into one field, but one at a time is allowed too
            out.setdefault(name, []).extend(n if math.isfinite(n) else 0.0 for n, in struct.iter_unpack("<f", value))
        elif kind in ("float", "double"):
            number = struct.unpack("<f" if kind == "float" else "<d", value)[0]
            out[name] = number if math.isfinite(number) else 0.0
        elif kind == "bool":
            out[name] = bool(value)
        else:
            out[name] = value - (1 << 64) if value >> 63 else value
    return out


def alerts(now, clock):
    """What needs attention, most urgent first. `clock` is the game's time in milliseconds, the one contracts end by."""
    found, ship, body, contract = [], now["ship"], now["body"] or {}, now["contract"]
    gauges = [("food", "Food", body.get("food")), ("water", "Water", body.get("water"))]
    if ship and ship["stalling"]:
        found.append({"what": "stall", "urgent": True, "text": "Stall warning: the ship is close to losing lift or flying dangerously"})
    if ship and ship["flies"]:  # a ground vehicle's hydrogen always reads 0
        gauges = [("quantum", "Quantum fuel", ship["quantum"]), ("hydrogen", "Hydrogen fuel", ship["hydrogen"]), *gauges]
    if now["breathable"] is False:
        found.append({"what": "air", "urgent": True, "text": "No breathable air. Put your helmet on"})
    for what, name, share in gauges:
        if share is not None and round(share * 100) <= LOW:
            found.append({"what": what, "urgent": round(share * 100) <= VERY_LOW, "text": f"{name} is at {round(share * 100)}%"})
    left = (contract["ends"] - clock) / 1000 if contract and contract["ends"] else 0
    if 0 < left <= SOON:
        found.append({"what": "contract", "urgent": left <= VERY_SOON, "text": f"Your contract runs out in {f'{int(left // 60)} min' if left >= 60 else 'less than a minute'}"})
    if now["crime"]:
        found.append({"what": "crime", "urgent": False, "text": f"CrimeStat {now['crime']}{' in ' + now['law'] if now['law'] else ''}"})
    return sorted(found, key=lambda a: not a["urgent"])


def gun_name(said):
    """The game may send "KLWE_LaserRepeater_S4_1000000000001": the maker, the gun, its size and a number of its own."""
    parts = re.sub(r"_\d{5,}$", "", said).split("_")
    if len(parts) == 1:
        return said or "Weapon"
    if re.fullmatch(r"[A-Z0-9]{3,5}", parts[0]):
        parts = parts[1:]
    return " ".join(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", p) for p in parts if p)


def arms(said):
    """Guns of a kind together, and what is left in the countermeasure pods (None when the ship has none of that sort)."""
    guns = {}
    for gun in said.get("guns", []):
        kind = guns.setdefault(gun_name(gun.get("name", "")), [])
        kind.append("ready" if gun.get("ready") else "waiting" if gun.get("power") else "off")
    pods = {}
    for p in said.get("pods", []):
        pods[p.get("type")] = pods.get(p.get("type"), 0) + p.get("left", 0)
    return {"group": said.get("group", ""), "guns": [{"name": name, "states": states} for name, states in guns.items()], "decoys": pods.get(1), "noise": pods.get(2)}


def night_vision(ship):
    """LAMP: "on", "off", or "none" on a ship that isn't known to have it. None when there is nothing to say."""
    settings, name = ship.get("flight", {}).get("settings"), ship.get("name") or ship.get("class") or ""
    if settings is None or ship.get("type") != SHIP:
        return None
    if settings.get("night"):
        SEEN_LIT.add(name)
        return "on"
    known = name in SEEN_LIT or any(re.search(rf"(?<![^\W_]){re.escape(s)}(?![^\W_])", name, re.I) for s in LAMP_SHIPS)
    return "off" if known else "none"


def assists(ship, weapons):
    """The switches that can be clicked: "on", "off", or None for one this ship doesn't have or can't use now."""
    switches, found = ship.get("flight", {}).get("settings", {}), {}
    for name in ("gsafe", "gravity", "proximity", "limiter", "stability", "wind", "esp", "core", "landing"):
        s = switches.get(name, {})
        found[name] = "on" if s.get("active") else "off" if s.get("enabled") else None
    return {**found, "gimbals": None if "settings" not in weapons else "on" if weapons["settings"].get("gimbals") else "off"}


def unusual(ship, weapons):
    """Anything about how the ship is set up that isn't its everyday state. An assist the ship doesn't have, or can't use now, isn't "off"."""
    flight = ship.get("flight", {})
    state, switches = flight.get("state", {}), flight.get("settings", {})
    off = lambda name: switches.get(name, {}).get("enabled", False) and not switches[name].get("active", False)
    said = {"shape": state.get("shape") in (2, 4), "limiter": switches.get("limiter", {}).get("active", False),
            "gimbals": weapons.get("settings", {}).get("gimbals", False)}
    return [name for name, on in said.items() if on] + [f"{name}-off" for name in ASSISTS if off(name)]


def simplify(frame, contract):
    """What the page shows. Protocol Buffers leaves out zeros, so a missing number inside a part that is there means 0."""
    actor, ship = frame.get("actor"), frame.get("vehicle", {}).get("state")
    out = {"playing": frame.get("game", {}).get("state") == IN_GAME and actor is not None, "where": [], "ship": None, "body": None, "contract": None, "breathable": None, "alerts": [], "weapons": None, "seat": None, "turret": False}
    if actor is None:
        return out
    state, vitals = actor.get("state", {}), actor.get("vitals", {})
    location = state.get("location", {})
    out.update(where=[p.get("name", "") for p in location.get("path", []) if p.get("name")], law=location.get("law", {}).get("name"),
               armistice=location.get("armistice", False), balance=state.get("balance", 0), crime=state.get("crime", 0), seated=state.get("moving") == SEATED)
    out["body"] = {k: min(1, max(0, g.get("current", 0) / g["max"])) for k in ("health", "oxygen", "food", "water") if (g := vitals.get(k, {})).get("max")}
    out["gravity"] = vitals.get("gravity", 0) if vitals else None
    out["missiles"], out["turret"] = state.get("seat") == MISSILES, "turret" in frame or state.get("role") == GUNNER
    out["seat"], out["weapons"] = SEATS.get(state.get("seat")), arms(frame["weapons"]) if "weapons" in frame else None
    around = actor.get("around")
    out["person"] = {"temperature": vitals["temperature"].get("current", 0) if "temperature" in vitals else None, "heart": vitals.get("heart"), "drugs": DRUGS.get(vitals.get("drugs")),
                     "outside": around.get("temperature", 0) if around is not None else None, "radiation": around.get("radiation", 0) if around is not None else None, "pressure": vitals.get("pressure", 0) if vitals else None}
    if "around" in actor:  # the air where the player stands. The game doesn't say whether the helmet is on.
        out["breathable"] = actor["around"].get("breathable", False)
    if ship is not None:
        flight = ship.get("flight", {})
        dials, travel = flight.get("instruments"), ship.get("travel", {})
        out["ship"] = {"name": ship.get("name") or ship.get("class") or "Unknown", "flies": ship.get("type") == SHIP, "landed": flight.get("state", {}).get("landed", False),
                       "health": ship.get("health"), "shields": ship["shields"].get("level", 0) if "shields" in ship else None,
                       "hydrogen": dials.get("hydrogen", 0) if dials is not None else None, "quantum": dials.get("quantum") if dials is not None else None,
                       "speed": dials.get("speed", 0) if dials is not None else None}
        dials = dials or {}
        near = "altitude" in dials  # only sent near a planet, and the height and heading mean nothing elsewhere
        switches = flight.get("settings") if out["ship"]["flies"] else None
        out["ship"].update(  # a switch that is off and can't be used right now is sent empty: still off
            {k: None if switches is None else switches.get(k, {}).get("active", False) for k in ("coupled", "cruise")},
            faces=ship.get("shields", {}).get("faces", []), gear=GEAR.get(flight.get("state", {}).get("gear")),
            doors="locked" if ship.get("doors") == {"open": 2, "lock": 2} else DOORS.get(ship.get("doors", {}).get("open")),
            mode=MODES.get(ship.get("mode", {}).get("mode")), switching="mode" in ship and not ship["mode"].get("ready", False),
            lights=ship.get("lights", False),  # off isn't sent
            night=night_vision(ship), vtol=GEAR.get(flight.get("state", {}).get("vtol"), "none") if switches is not None else None,
            unusual=unusual(ship, frame.get("weapons", {})), assists=assists(ship, frame.get("weapons", {})), stalling=frame.get("feel", {}).get("shaker", 0) >= SHAKING and not out["ship"]["landed"],
            power=[{"name": name, "on": ship["power"].get(str(n), False)} for n, name in enumerate(SYSTEMS, 1) if name] + [{"name": "Gravity", "on": True}] * ship["power"].get("6", False) if "power" in ship else [],
            unpowered=[name for n, name in enumerate(SYSTEMS, 1) if name and not ship["power"].get(str(n), False)] if "power" in ship else [],
            drive={"state": DRIVE.get(travel.get("state")), "spool": travel.get("spool", 0), "calibration": travel.get("calibration", 0), "to": travel.get("to", {}).get("name"), "eta": travel.get("eta"), "left": travel.get("left")},
            air=dials.get("air", 0), g={"now": dials["g"].get("current", 0), "peak": dials["g"].get("max", 0)} if "g" in dials else None,
            boost={"left": dials["boost"].get("left", 0), "engaged": dials["boost"].get("engaged", False), "critical": dials["boost"].get("critical", False)} if "boost" in dials else None,
            altitude=dials["altitude"] if near else None, ground=dials.get("ground", 0) if near else None, climb=dials.get("climb", 0) if near else None, heading=dials.get("heading", 0) if near else None,
            lamps=[{"name": name, "state": LAMP[lit][0], "flash": LAMP[lit][1]} for name in LAMPS if (lit := ship.get("lamps", {}).get(name)) in LAMP])
    if contract and "contract" in state:
        out["contract"] = {"id": contract.get("id", ""), "title": contract.get("title", ""), "giver": contract.get("giver", ""), "objective": contract.get("objective", {}).get("text", ""),
                           "done": contract.get("done", 0), "total": contract.get("total", 0), "ends": contract.get("ends")}
    if out["playing"]:
        out["alerts"] = alerts(out, frame.get("header", {}).get("clock") or time.time() * 1000)
    return out


class Game:
    """Keeps one connection to the game open, and the last thing it said."""

    def __init__(self):
        self.lock, self.wake = threading.Lock(), threading.Event()
        self.call, self.started, self.paused = None, False, False
        self.pressing = threading.Lock()
        self.numbered = 0
        self.forget()
        self.status, self.problem = "off", None

    def forget(self):
        self.now, self.heard, self.contract, self.revision, self.flown, self.sequence = None, 0, None, None, None, None
        self.session = None
        self.left = None  # the last place we could name, for planning while in open space
        self.gunning = None  # the turret seat, and when the game last said so
        self.events, self.told, self.nearing = [], {}, None  # the log, what it last said of each thing, and a place not stayed in yet
        self.ended = self.paid = None  # the last mission to end and the last payment, until they're matched
        self.jobs = {}  # every contract tracked since SCHIT started, as last seen: the game only ever sends the tracked one
        self.runs = {}  # how far along each loaded trade route is, by its id

    def man_turret(self, now, chair):
        """Hold on to "in a turret" through the gaps in what the game sends, while the player stays in the same seat."""
        now["turret"] = now["turret"] or "turret" in (chair or "").lower()
        if now["turret"]:
            self.gunning = (chair, time.monotonic())
        elif self.gunning and chair and self.gunning[0] == chair and time.monotonic() - self.gunning[1] < TURRET_GAP:
            now["turret"] = True
        else:
            self.gunning = None
        if now["turret"] and now["weapons"] and not now["weapons"]["decoys"] and not now["weapons"]["noise"]:
            now["weapons"].update(decoys=None, noise=None)  # a turret seat lists the pods without an amount, which would read as run out

    def follow(self, contract, clock):
        """Remember the tracked contract, for a list of them. Only ever in memory. Two alike can't be told apart, so they share a place in it."""
        if contract and contract["title"]:
            uid = contract["id"], contract["title"]
            old = self.jobs.pop(uid, None)  # back in at the end: the latest is last
            self.numbered += not old
            self.jobs[uid] = {**contract, "key": old["key"] if old else self.numbered, "seen": round(time.time() * 1000)}
        for uid in [uid for uid, j in self.jobs.items() if j["ends"] and j["ends"] < clock] + list(self.jobs)[:-JOBS]:
            self.jobs.pop(uid, None)

    def followed(self, contract):
        """The latest first, which is the tracked one if there is one."""
        uid = contract and (contract["id"], contract["title"])
        return [{**j, "tracked": k == uid, "seen": None if k == uid else j["seen"]} for k, j in reversed(self.jobs.items())]

    def note(self, kind, text, **more):
        where = self.now["where"] if self.now else []
        event = {"at": round(time.time() * 1000), "kind": kind, "text": text, "where": where[-1] if where else None, **more}
        self.events.append(event)
        del self.events[:-EVENTS]
        return event

    def watch(self, now, at, loading):
        """The session's log. Only ever in memory. `loading` is when a mission is tracked but the game hasn't sent its details yet."""
        if not self.session or not now["playing"]:
            return
        ship, crime, place = now["ship"] and now["ship"]["name"], now.get("crime", 0), now["where"][-1] if now["where"] else None
        if ship and ship != self.told.get("ship"):
            self.note("travel", f"Aboard {ship}")
            self.told["ship"] = ship
        if crime != self.told.setdefault("crime", crime):
            self.note("law", f"CrimeStat is now {crime}" if crime else "CrimeStat cleared")
            self.told["crime"] = crime
        if place == self.told.get("place") or not place:
            self.nearing = None
        elif not self.nearing or self.nearing[0] != place:
            self.nearing = place, at
        elif at - self.nearing[1] >= STAY:
            self.note("travel", f"At {place}")
            self.told["place"], self.nearing = place, None
        if not loading:
            self.watch_job(now["contract"], at)

    def watch_job(self, job, at):
        old = self.told.get("job")
        job = job if job and job["title"] else None
        self.told["job"] = job
        uid = lambda j: j and (j["id"], j["title"])
        same = uid(job) == uid(old)
        if old and (not same or job["done"] < old["done"]):  # gone, swapped for another, or back at the start because it's a new copy
            all_done = 0 < old["total"] <= old["done"]
            text = f"Started over: {old['title']}" if same else f"No longer tracking: {old['title']}"
            self.ended = {"at": at, "uid": uid(old), "title": old["title"], "event": self.note("mission", text)}
            if all_done:
                self.finish()
            self.match(at)
        if job and (not same or job["done"] < old["done"]):
            self.note("mission", f"Tracking: {job['title']}", detail=job["objective"])
        elif job:
            if job["done"] > old["done"]:
                self.note("mission", f"{job['done']} of {job['total']} objectives done: {job['title']}")
            counting = lambda j: re.sub(r"\d+", "", j["objective"])  # "3/5 boxes" isn't a new objective at each box
            if job["objective"] and counting(job) != counting(old):
                self.note("mission", f"New objective: {job['objective']}", detail=job["title"])

    def match(self, at):
        """A payment close to a mission's end suggests it was finished. The game never says so itself."""
        if self.ended and self.paid and abs(self.ended["at"] - self.paid) <= PAID:
            self.finish()
            self.ended = self.paid = None

    def finish(self):
        self.ended["event"].update(text=f"Probably finished: {self.ended['title']}", finished=True)
        if self.ended["uid"] in self.jobs:
            self.jobs[self.ended["uid"]]["over"] = True

    def log(self):
        with self.lock:
            return {"status": self.status, "session": self.earned(), "events": [dict(e) for e in reversed(self.events)]}

    def drop(self, key):
        """Take one off the list, because the player says it's over."""
        with self.lock:
            self.jobs = {uid: j for uid, j in self.jobs.items() if j["key"] != key}

    def count(self, now, at):
        """Every move of the balance this session, and how long was spent playing. Only ever in memory."""
        if not now["playing"] or not now["balance"]:  # it reads 0 until the server has sent it
            return
        s = self.session
        if s is None or at - s["seen"] > AWAY:
            s = self.session = {"start": now["balance"], "balance": now["balance"], "began": round(time.time() * 1000), "played": 0, "earned": 0, "spent": 0, "changes": [], "trimmed": False}
            self.events, self.told, self.nearing, self.ended, self.paid = [], {}, None, None, None
            self.note("session", f"Session started with {now['balance']:,} aUEC")
        elif at - s["seen"] < FROZEN:  # time in the menus or disconnected isn't playing
            s["played"] += at - s["seen"]
        amount = now["balance"] - s["balance"]
        if amount:
            s["earned" if amount > 0 else "spent"] += abs(amount)
            s["changes"].append({"at": round(time.time() * 1000), "amount": amount, "balance": now["balance"], "where": now["where"][-1] if now["where"] else None, "path": now["where"]})
            if len(s["changes"]) > CHANGES:
                s["changes"].pop(0)
                s["trimmed"] = True
            self.note("money", "Received" if amount > 0 else "Spent", amount=amount, balance=now["balance"], where=now["where"][-1] if now["where"] else None)
            if amount > 0:
                self.paid = at
                self.match(at)
        s.update(seen=at, balance=now["balance"])

    def earned(self):
        s = self.session
        gained = s and s["balance"] - s["start"]
        # One purchase would read as a huge loss an hour, so there's only a rate while ahead.
        return s and {"gained": gained, "earned": s["earned"], "spent": s["spent"], "began": s["began"], "played": round(s["played"]),
                      "hour": round(gained * 60 / (s["played"] // 60)) if s["played"] >= SETTLED and gained > 0 else None}

    def money(self):
        with self.lock:
            s = self.session
            return s and {**{k: s[k] for k in ("began", "start", "earned", "spent", "trimmed")}, "changes": [{k: c[k] for k in ("at", "amount", "balance", "where")} for c in s["changes"]]}

    def moves(self):
        """The balance changes themselves, with the whole path to where each happened."""
        with self.lock:
            return list(self.session["changes"]) if self.session else []

    def hear(self, data):
        frame = read(data, FRAME)
        tracked = frame.get("actor", {}).get("state", {}).get("contract")
        with self.lock:
            if tracked is None:
                self.contract = self.revision = None
            elif "details" in tracked:  # sent once for each revision
                self.contract, self.revision = tracked["details"], tracked.get("revision")
            elif tracked.get("revision") != self.revision:
                self.contract = None
            now = simplify(frame, self.contract)
            self.man_turret(now, frame.get("actor", {}).get("state", {}).get("chair"))
            if now["ship"] and now["ship"]["flies"]:
                self.flown = now["ship"]["name"]
            sequence = frame.get("header", {}).get("sequence")
            if sequence != self.sequence or self.now is None:  # the same number again means the stream is stuck
                self.heard, self.sequence = time.monotonic(), sequence
                self.count(now, self.heard)
                self.follow(now["contract"], frame.get("header", {}).get("clock") or time.time() * 1000)
                self.watch(now, self.heard, tracked is not None and self.contract is None)
            if not self.paused:  # switched off while this frame was being read
                self.now, self.status, self.problem = now, "connected", None

    def snapshot(self):
        with self.lock:
            fresh = self.now is not None and time.monotonic() - self.heard < FROZEN
            status = "waiting" if self.status == "connected" and not fresh else self.status
            return {"status": status, "problem": self.problem, "now": self.now if fresh and status == "connected" else None, "flown": self.flown, "session": self.earned(),
                    "jobs": self.followed(self.now["contract"]) if fresh and status == "connected" else []}

    def connect(self, address, passphrase):
        channel = grpc.insecure_channel(address, options=[("grpc.keepalive_time_ms", 30000), ("grpc.enable_http_proxy", 0)])
        try:
            self.call = channel.unary_stream(METHOD, request_serializer=lambda b: b, response_deserializer=lambda b: b)(
                b"", metadata=(("authorization", f"Bearer {passphrase}"),))
            for data in self.call:
                if self.paused:
                    break
                self.hear(data)
            return "waiting", "The game closed the connection."
        except grpc.RpcError as e:
            code = e.code()
            if code == grpc.StatusCode.UNAUTHENTICATED:
                return "refused", "The game didn't accept that passphrase. Copy it again from the game's options."
            if code == grpc.StatusCode.UNIMPLEMENTED:
                return "refused", "Something answered at that address, but it isn't Star Citizen's telemetry."
            return "waiting", None
        finally:
            self.call = None
            channel.close()

    def press(self, what, to):
        """Press one control, because the player just clicked it. Returns what went wrong, or None. It never tries twice: the first may have worked."""
        action, saved = COMMANDS.get(what, {}).get(to), settings()
        if not action:
            return "SCHIT can't press that."
        if not saved.get("commands"):
            return "Turn on Enable Send Commands first."
        now = self.snapshot()["now"]
        if not now or not now["playing"] or not now["ship"]:
            return "You need to be at a ship's controls for that."
        name = action.encode()
        with self.pressing:
            channel = grpc.insecure_channel(saved["address"], options=[("grpc.enable_http_proxy", 0), ("grpc.enable_retries", 0)])
            try:
                said = channel.unary_unary(PRESS, request_serializer=lambda b: b, response_deserializer=lambda b: b)(
                    bytes([10, len(name)]) + name, metadata=(("authorization", f"Bearer {saved['passphrase']}"),), timeout=3)
                status = read(said, {1: ("status", "int")}).get("status")
                return None if status == 1 else ANSWERS.get(status, "The game didn't say whether that worked.")
            except grpc.RpcError as e:
                if e.code() == grpc.StatusCode.PERMISSION_DENIED:
                    return "The game isn't accepting commands. Set Game Telemetry Actions to Yes in its options, under Comms, FOIP, VR & Head Tracking."
                return "The game didn't answer, so check whether that worked before trying again."
            finally:
                channel.close()

    def forever(self):
        while True:
            self.wake.clear()
            saved = settings()
            if self.paused:
                status, problem, wait = "paused", None, None
            elif not grpc or not saved.get("passphrase"):
                status, problem, wait = "off", None if grpc else "This copy of SCHIT is missing the grpcio package.", None
            else:
                try:
                    status, problem = self.connect(saved["address"], saved["passphrase"])
                except Exception as e:  # a frame we can't read: say so, and keep trying
                    status, problem = "waiting", f"The game sent something SCHIT can't read ({type(e).__name__}). A new game version may need a SCHIT update."
                wait = 30 if status == "refused" else 5
            with self.lock:
                self.status, self.problem = status, problem
                self.now = None
            self.wake.wait(wait)

    def start(self):
        if not self.started:
            self.started, self.paused = True, bool(settings().get("paused"))
            threading.Thread(target=self.forever, daemon=True).start()

    def pause(self, off):
        """The player's own switch. It drops the connection, but keeps the passphrase and this session's money count."""
        save(paused=off)
        with self.lock:
            self.paused, self.now, self.contract, self.revision = off, None, None, None
            self.status, self.problem = "paused" if off else "waiting", None
        self.hang_up()

    def restart(self):
        with self.lock:
            self.forget()
            self.paused, self.status, self.problem = False, "waiting", None
        self.hang_up()

    def hang_up(self):
        self.wake.set()
        call = self.call
        if call:
            call.cancel()


GAME = Game()

# ---- settings and tablets ----

_file = threading.Lock()
_code = {}


def settings():
    try:
        return {"address": ADDRESS, "passphrase": "", "tablets": [], **json.loads((sync.DATA / "live.json").read_text())}
    except (OSError, ValueError):
        return {"address": ADDRESS, "passphrase": "", "tablets": []}


def save(**changes):
    with _file:
        sync.DATA.mkdir(parents=True, exist_ok=True)
        part = sync.DATA / "live.new"
        part.unlink(missing_ok=True)
        # Only the account SCHIT runs as may read it: the passphrase is in here.
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(json.dumps({**settings(), **changes}))
        os.replace(part, sync.DATA / "live.json")


def good_address(text):
    found = re.fullmatch(r"([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(?::(\d{2,5}))?", text.strip())
    if not found or (found[2] and not 1024 <= int(found[2]) <= 65535):
        return None
    return f"{found[1]}:{found[2] or 2942}"


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_code():
    _code.update(value=f"{secrets.randbelow(10 ** 6):06}", until=time.monotonic() + CODE_LASTS, left=GUESSES)
    return {"code": _code["value"], "minutes": CODE_LASTS // 60}


def pair(code):
    """A tablet typed the code: give it a token of its own, or None. A code works once, and dies after a few wrong tries."""
    with _file:
        if not _code or time.monotonic() > _code["until"] or _code["left"] < 1:
            return None
        _code["left"] -= 1
        if not secrets.compare_digest(_code["value"].encode(), re.sub(r"\s", "", code).encode()):
            return None
        _code.clear()
    token = secrets.token_urlsafe(32)
    save(tablets=[*settings()["tablets"], digest(token)])
    return token


def paired(token):
    return bool(token) and any(secrets.compare_digest(digest(token), t) for t in settings()["tablets"])
