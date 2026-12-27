"""What a load of ore is worth at each refinery, and with each refining method.

Station bonuses and prices are UEX's (trade.py downloads them). Yields, fees and times are the measured ones in
refining.json; an ore nobody has measured gets no fee or time until someone types in the terminal's quote.
"""

import json
import math
import time
from pathlib import Path

import trade

FACTS = json.loads((Path(__file__).parent / "refining.json").read_text())
METHODS = {m["name"]: m for m in FACTS["methods"]}
SLOWEST = FACTS["methods"][0]  # Dinyx Solventation: every fee and time is kept as its figure


def refined(ore, scu, method, bonus):
    """SCU out, cut to a hundredth the way the terminal shows it."""
    kept = FACTS["ores"].get(ore, {}).get("kept", 1)
    return math.floor(scu * method["yield"] * kept * (1 + bonus / 100) * 100 + 1e-6) / 100


def job(ore, scu, quoted_fee=None, quoted_minutes=None):
    """Fee and minutes with Dinyx, and how we know: quote, estimate (scaled from a measured load) or None."""
    known, shape = FACTS["ores"].get(ore, {}), FACTS["time_shape"]
    curve = lambda load: shape["fixed"] + shape["per_scu"] * load
    fee, minutes = (quoted_fee, "quote"), (quoted_minutes, "quote")
    if quoted_fee is None:
        fee = (known["fee"] * scu, "estimate") if "fee" in known else (None, None)
    if quoted_minutes is None:
        minutes = (None, None)
        if "quote" in known:
            load, took = known["quote"]
            minutes = took * curve(scu) / curve(load), "estimate"
    return {"fee": fee[0], "fee_from": fee[1], "minutes": minutes[0], "minutes_from": minutes[1]}


def with_method(dinyx, method):
    fee, minutes = dinyx["fee"], dinyx["minutes"]
    return {"fee": None if fee is None else round(fee * method["fee"] / SLOWEST["fee"]),
            "minutes": None if minutes is None else minutes * method["time"] / SLOWEST["time"]}


def buyer(data, goods, station, scu, now):
    """Who pays most for the lot, in the refinery's own system if anyone there buys it."""
    found = []
    for p in data["prices"]:
        t = data["terminals"].get(p["at"])
        if t and p["goods"] == goods and p["sell"] and not p["full"] and now - p["seen"] < trade.TOO_OLD:
            units = min(scu, p["demand"] or scu)
            gap = trade.gap(data, station["orbit"], t["orbit"])
            found.append(((t["system"] == station["system"], units * p["sell"], -(math.inf if gap is None else gap)),
                          {**trade.place(data, p["at"]), "price": p["sell"], "scu": units, "short": units < scu, "value": round(units * p["sell"]), "distance": gap, "seen": p["seen"]}))
    return max(found, key=lambda f: f[0])[1] if found else None


def raw_buyer(data, ore, scu, now):
    found = [p for p in data["raw"] if p["goods"] == ore["id"] and now - p["seen"] < trade.TOO_OLD]
    best = max(found, key=lambda p: p["sell"], default=None)
    return best and {"name": best["name"], "system": best["system"], "price": best["sell"], "value": round(best["sell"] * scu)}


def compare(data, ore, scu, method, system=None, quoted_fee=None, quoted_minutes=None, now=None):
    now, dinyx = now or time.time(), job(ore["name"], scu, quoted_fee, quoted_minutes)
    profit = lambda sale, fee: None if sale is None else sale["value"] - (fee or 0)

    def at(station, m):
        bonus = station["bonus"].get(str(ore["id"]))
        out = refined(ore["name"], scu, m, bonus["value"] if bonus else 0)
        sale, costs = buyer(data, ore["refined"], station, out, now), with_method(dinyx, m)
        return {"scu": out, "sale": sale, **costs, "profit": profit(sale, costs["fee"])}

    def rank(r):  # when the money is the same, the shorter haul to the buyer
        far = r["sale"]["distance"] if r["sale"] else None
        return -math.inf if r["profit"] is None else r["profit"], r["scu"], -math.inf if far is None else -far

    stations = []
    for s in data["refineries"]:
        if not system or s["system"] == system:
            bonus = s["bonus"].get(str(ore["id"]))
            stations.append({"id": s["id"], "name": s["name"], "near": s["near"], "system": s["system"], "spot": s.get("spot"), "bonus": bonus and bonus["value"],
                             "seen": bonus and bonus["seen"], **at(s, METHODS[method])})
    stations.sort(key=rank, reverse=True)
    top = next((s for s in data["refineries"] if stations and s["id"] == stations[0]["id"]), None)
    methods = [{"name": m["name"], "use": m["use"], "yield": m["yield"] * FACTS["ores"].get(ore["name"], {}).get("kept", 1), "times": m["time"], "fees": m["fee"], **at(top, m)}
               for m in FACTS["methods"]] if top else []
    return {"job": {**with_method(dinyx, METHODS[method]), "fee_from": dinyx["fee_from"], "minutes_from": dinyx["minutes_from"]},
            "yield_measured": ore["name"] in FACTS["ores"], "stations": stations, "methods": methods, "raw": raw_buyer(data, ore, scu, now)}
