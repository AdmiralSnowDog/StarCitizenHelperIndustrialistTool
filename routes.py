"""Where to leave quantum travel to land in an Aaron Halo band.

Quantum travel is a straight line and the belt is a set of rings centred on the
Stanton marker (the origin of the system's coordinates), so each answer is where a
line crosses a circle. Distances are km; the number that matters in the cockpit is
the distance still left to the destination.
"""

import math


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _point(a, d, t):
    return tuple(x + t * y for x, y in zip(a, d))


def _roots(a, d, radius):
    """Where along a + t*d (any t) the line is `radius` from the centre."""
    qa, qb, qc = _dot(d, d), 2 * _dot(a, d), _dot(a, a) - radius * radius
    disc = qb * qb - 4 * qa * qc
    if qa == 0 or disc <= 0:
        return None
    root = math.sqrt(disc)
    return (-qb - root) / (2 * qa), (-qb + root) / (2 * qa)


def crossings(start, dest, band):
    """Each pass through the band, first one first."""
    d = _sub(dest, start)
    length = math.sqrt(_dot(d, d))
    outer = _roots(start, d, band["outer"])
    if not length or not outer:
        return []
    inner = _roots(start, d, band["inner"])
    # Inside the outer circle but not inside the inner one.
    spans = [(outer[0], inner[0]), (inner[1], outer[1])] if inner else [outer]
    peaks = _roots(start, d, band["peak"])
    closest = -_dot(start, d) / _dot(d, d)
    found = []
    for lo, hi in spans:
        lo, hi = max(lo, 0.0), min(hi, 1.0)
        if hi <= lo:
            continue
        inside = [t for t in peaks or () if lo <= t <= hi]
        # A route can clip a band without reaching its densest line: use its nearest point.
        t = inside[0] if inside else min(max(closest, lo), hi)
        found.append({
            "exit": round(length * (1 - t)),
            "flight": round(length * t),
            "from": round(length * (1 - lo)),
            "until": round(length * (1 - hi)),
            "window": round(length * (hi - lo)),
            "reaches_peak": bool(inside),
            "point": [round(v) for v in _point(start, d, t)],
        })
    return found


def blockers(start, dest, bodies):
    """Planets, moons and stars whose no-quantum zone the line cuts through."""
    d = _sub(dest, start)
    dd = _dot(d, d)
    names = []
    for b in bodies:
        centre, radius = b["at"], b["radius"]
        if not dd or not radius:
            continue
        # Leaving from, or arriving at, something in orbit there is a different problem.
        if min(math.dist(centre, start), math.dist(centre, dest)) <= radius * 1.5:
            continue
        t = min(max(-_dot(_sub(start, centre), d) / dd, 0.0), 1.0)
        if math.dist(centre, _point(start, d, t)) < radius:
            names.append(b["name"])
    return names
