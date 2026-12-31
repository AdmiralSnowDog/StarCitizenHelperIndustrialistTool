"""Whether a mission can be done alone and which kind of ship suits it. SCHIT's own estimate: the game says neither.
It goes by the briefing, the danger rating, the enemies the game files list and the cargo, and says so when those are missing."""
import re

LEVELS = ["Solo", "Solo if experienced", "Bring a group"]
PEACEFUL = {"Ship Mining", "Hand Mining", "Salvage", "Refueling", "Delivery", "Courier", "Hauling", "Hauling - Interstellar", "Collection", "Wikelo - Vehicles", "Wikelo - Other Items", "Maintenance"}
DANGER = {"Moderate": 1, "High": 1, "Very High": 2, "Extreme": 2}
NOT_ENEMIES = re.compile(r"recipient|fakeship|escortship|shiptodefend|allies|friendly|salvage|civ", re.I)
HELP = r"back-?up|wingm[ae]n|friends|allies|support ships|buddy|team of|strong group|strike team|mercenary team"
ADVICE = re.compile(rf"\b(?:bring\w*|recruit\w*|arrang\w+|assembl\w+|get|take|use|need|recommends?|looking for|small strike team)\b[^.!?\n]{{0,70}}\b(?:{HELP})\b|put together a team|(?:need|looking for) a team|small strike team|"
                    rf"(?:only be attempted|reach out)[^.!?\n]*back-?up|\bgo (?:this|it) alone|you and your team", re.I)
NOT_ADVICE = re.compile(r"roll with friends|flies alone|joined by a friend|our (?:friends|allies)", re.I)
SOFT = re.compile(r"\b(?:maybe|may be|may want|might want|consider|would be smart|if you got it|if you can|if you've got|i'd bring|i would|up for the challenge)\b", re.I)


def facts(m, sizes):
    """The part of a mission's page that matters here, small enough to keep. `sizes` is the size class of each ship by its file name and its name."""
    fight = m.get("combat") or {}
    spawns = {}
    for s in fight.get("spawns") or []:
        spawns.setdefault(s.get("group_name") or "default", []).append(s)
    ships, people, biggest, friendly = [0, 0], 0, 0, 0
    for g in (fight.get("summary") or {}).get("by_group") or []:
        name = g.get("group_name") or "default"
        kinds = spawns.get(name, [])
        flying = [s for s in kinds if s["spawn_kind"] == "Ship"]
        if NOT_ENEMIES.search(name) or (flying and all(s.get("role") in ("defend_target", "neutral") for s in flying)) or (name == "default" and m.get("mission_type") == "Refueling"):
            friendly += 1  # the ship you refuel, guard or take apart
            continue
        if flying:
            ships = [ships[0] + (g.get("min") or 0), ships[1] + (g.get("max") or 0)]
            biggest = max([biggest, *(sizes.get(x.get("class_name")) or sizes.get(x.get("name")) or 0 for s in flying for x in s.get("ships") or [])])
        elif kinds:  # one group on foot can be several people: "Techie, CQC, Soldier x 2"
            people += (g.get("max") or 0) * (sum(int(n) for n in re.findall(r"x ?(\d+)", name)) or 1)
    orders = [o for o in m.get("hauling_orders") or [] if o.get("kind") == "Resource"]
    tokens = m.get("mission_tokens") or {}
    danger = tokens.get("Danger") or []
    boxes = [int(n) for n in re.findall(r"\d+", " ".join(tokens.get("MissionMaxSCUSize") or []))]
    kind = m.get("mission_type") or ("Ship Mining" if "Ship Mined" in (m.get("title") or "") else "")
    return {"type": kind, "danger": danger[0].replace("-Risk Target", "").strip() if len(danger) == 1 else "",
            "fight": bool(m.get("has_combat")) and not (friendly and not ships[1] and not people), "ships": ships, "biggest": biggest, "people": people, "defend": bool(m.get("has_defend_objective")),
            "scu": sum(o.get("max_scu") or o.get("min_scu") or 0 for o in orders), "box": max(boxes, default=0), "carry": bool(m.get("hauling_orders"))}


def briefing_says(text):
    """The sentence in the briefing that tells you to bring others, if it has one."""
    for line in re.split(r"(?<=[.!?])\s+|\n", text or ""):
        if ADVICE.search(line) and not NOT_ADVICE.search(line):
            return line.strip()
    return None


def solo(f, text):
    """A place in LEVELS, or None when nothing says, and the reasons for it."""
    said, why, level = briefing_says(text), [], 0
    if said:
        level = 1 if SOFT.search(said) else 2
        why.append(f"The briefing says: “{said}”")
    if f["danger"]:
        level = max(level, DANGER.get(f["danger"], 0))
        why.append(f"The game rates the target {f['danger'].lower()} risk.")
    low, high = f["ships"]
    if high:
        level = max(level, 2 if high >= 10 or (f["biggest"] >= 6 and high >= 3) else 1 if high >= 4 or f["biggest"] >= 5 else 0)
        why.append(f"{low if low == high else f'{low} to {high}'} enemy {'ship' if high == 1 else 'ships'}" + {5: ", possibly one as big as a Hammerhead", 6: ", possibly a capital ship"}.get(min(f["biggest"], 6), "") + ".")
    if f["people"]:
        level = max(level, 2 if f["people"] >= 25 else 1 if f["people"] >= 8 else 0)
        why.append(f"About {f['people']} {'enemy' if f['people'] == 1 else 'enemies'} on foot.")
    peaceful = f["type"] in PEACEFUL and not f["fight"]
    if peaceful and not why:
        why.append("The game files list no enemies for it.")
    return (level if why else None), why


JOBS = {"Ship Mining": ("Mining ship", ["Mining"]), "Salvage": ("Salvage ship", ["Salvage"]), "Refueling": ("Refuelling ship", ["Refueling"])}


def ship(f):
    """The kind of ship, the wiki's roles that fit it, and how much it has to hold."""
    low, high = f["ships"]
    if f["type"] in JOBS:
        return {"kind": JOBS[f["type"]][0], "roles": JOBS[f["type"]][1], "scu": 0}
    if f["type"] == "Hand Mining":
        return {"kind": "Any ship, plus a mining multi-tool", "roles": [], "scu": 0}
    if f["scu"] and (f["type"].startswith("Hauling") or high or f["people"]):
        return {"kind": "Armed freighter" if high else "Freighter", "roles": ["Freight"], "scu": f["scu"]}
    if high:
        if high >= 10 or f["biggest"] >= 5:
            return {"kind": "Heavy fighter or gunship", "roles": ["Heavy Fighter", "Gunship"], "scu": 0}
        if high >= 3 or f["biggest"] >= 3:
            return {"kind": "Medium or heavy fighter", "roles": ["Medium Fighter", "Heavy Fighter"], "scu": 0}
        return {"kind": "Light or medium fighter", "roles": ["Light Fighter", "Medium Fighter"], "scu": 0}
    if f["people"]:
        return {"kind": "Any ship: the fight is on foot", "roles": [], "scu": 0}
    if f["carry"] and not f["fight"]:
        return {"kind": "Any ship: the goods are small", "roles": [], "scu": 0} if not f["scu"] else {"kind": "Freighter", "roles": ["Freight"], "scu": f["scu"]}
    return None


def advise(f, text, craft=()):
    """Everything the pages show. The examples are the cheapest ships of that kind sold in the game."""
    level, why = solo(f, text)
    kind = ship(f)
    fits = kind and kind["roles"] and sorted((c for c in craft if c["buy"] and c["scm"] and (c["scu"] or 0) >= kind["scu"] and any(r in c["role"] for r in kind["roles"])), key=lambda c: c["buy"]["price"])
    return {"level": level, "solo": "Not clear" if level is None else LEVELS[level], "why": why, "ship": kind["kind"] if kind else "Not clear", "scu": kind["scu"] if kind else 0, "box": f["box"] if kind and kind["scu"] else 0,
            "examples": [{"name": c["name"], "price": c["buy"]["price"], "crew": c["crew"], "scu": c["scu"]} for c in (fits or [])[:3]]}
