#!/usr/bin/env python3
"""WI-2.4 in-process check (T12, T17, T22, T25) against a stage-2 tree.

Usage: check_wi24.py <stage-2 tree>
The reference policy below is written from stage-2.md "A starting policy" and "Plans", not from
planner.py. Stdlib only.
"""
import random
import sys

sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[1] + "/tests")

from exposure import versions  # noqa: E402
from exposure.planner import plan_upgrades  # noqa: E402
from plan_rules import check_plan  # noqa: E402

FAILS = []
COUNT = [0, 0]


def check(rid, name, ok, detail=""):
    COUNT[0] += 1
    if ok:
        COUNT[1] += 1
    print(f"{'PASS' if ok else 'FAIL'} {rid} {name}" + ("" if ok else f"  [{detail}]"))
    if not ok:
        FAILS.append(name)


def K(eco, text):
    return versions.key(eco, text)


def inside(k, ranges):
    return any((lo is None or k >= lo) and (hi is None or k < hi) for lo, hi in ranges)


def ref_plan(day, slots, view):
    """The starting policy, written from the spec text."""
    deps, rel, adv = view["deployments"], view["releases"], view["advisories"]
    listed = []
    for e in view["exposures"]:
        d, a = deps.get(e["deployment_id"]), adv.get(e["advisory_id"])
        if d is None or a is None or d["frozen"] or day % 7 not in d["windows"]:
            continue
        name = (a["ecosystem"], a["package"])
        if name not in d["packages"]:
            continue
        run = d["packages"][name]
        if not any(k > run and not inside(k, a["ranges"]) for k, _ in rel.get(name, [])):
            continue
        ex = a["exploited_day"] is not None and a["exploited_day"] <= day
        w = d["criticality"] * a["severity"] * (10 if ex else 1) * (5 if day > e["fix_by"] else 1)
        listed.append((-w, e["deployment_id"], e["advisory_id"]))
    listed.sort()
    plan, used, shared = [], 0, set()
    for _, dep, aid in listed:
        a = adv[aid]
        name = (a["ecosystem"], a["package"])
        if any(u["deployment_id"] == dep and (u["ecosystem"], u["package"]) == name for u in plan):
            continue
        run = deps[dep]["packages"][name]
        for k, text in rel[name]:
            if k <= run or inside(k, a["ranges"]):
                continue
            free = name[0] != "plain" and (name, k) in shared
            cost = 0 if free else 1
            if used + cost <= slots:
                plan.append({"deployment_id": dep, "ecosystem": name[0], "package": name[1],
                             "version": text})
                used += cost
                shared.add((name, k))
                break
    return plan


def ids(plan):
    return [(u["deployment_id"], u["ecosystem"], u["package"], u["version"]) for u in plan]


def rand_view(rng):
    pool = {}
    for eco in ("plain", "wren", "heron", "crane"):
        texts = set()
        while len(texts) < 4:
            a, b, c = rng.randrange(0, 3), rng.randrange(0, 3), rng.randrange(0, 3)
            if eco in ("heron", "crane"):
                texts.add(f"{a}.{b}")
            else:
                texts.add(f"{a}.{b}.{c}")
        pool[eco] = sorted(texts, key=lambda t: K(eco, t))
    names = [(e, p) for e in pool for p in ("libz", "libq")]
    releases = {}
    for name in names:
        eco = name[0]
        pick = sorted(rng.sample(pool[eco], rng.randrange(0, len(pool[eco]) + 1)),
                      key=lambda t: K(eco, t))
        if pick:
            releases[name] = [(K(eco, t), t) for t in pick]
    deployments = {}
    for i in range(1, rng.randrange(2, 7) + 1):
        packs = {}
        for name in rng.sample(names, rng.randrange(1, 4)):
            if name in releases:
                packs[name] = rng.choice(releases[name])[0] if rng.random() < 0.7 else \
                    K(name[0], pool[name[0]][0])
        deployments[f"d{i}"] = {"criticality": rng.randrange(1, 6),
                                "windows": set(rng.sample(range(7), rng.randrange(3, 8))),
                                "frozen": rng.random() < 0.05, "packages": packs}
    advisories, exposures = {}, []
    for j in range(1, rng.randrange(2, 9) + 1):
        name = rng.choice(names)
        eco = name[0]
        ranges = []
        for _ in range(rng.randrange(1, 3)):
            lo, hi = sorted(K(eco, t) for t in rng.sample(pool[eco], 2))
            if lo == hi:
                continue
            r = rng.random()
            ranges.append((None if r < 0.1 else lo, None if r > 0.9 else hi))
        aid = f"A{j}"
        advisories[aid] = {"ecosystem": eco, "package": name[1], "ranges": ranges,
                           "severity": rng.randrange(1, 100),
                           "exploited_day": rng.choice([None, 0, 3, 7, 12]),
                           "likelihood": 1, "published_day": 0}
        for dep, d in deployments.items():
            if name in d["packages"] and rng.random() < 0.8:
                exposures.append({"deployment_id": dep, "advisory_id": aid,
                                  "fix_by": rng.randrange(0, 20)})
    return {"deployments": deployments, "releases": releases, "advisories": advisories,
            "exposures": exposures}


def fuzz():
    rng = random.Random(20260421)
    mismatch, violations, empty_plans, n = 0, 0, 0, 0
    for _ in range(1200):
        view = rand_view(rng)
        day = rng.randrange(0, 30)
        slots = rng.randrange(0, 6)
        got = plan_upgrades(day, slots, view)
        want = ref_plan(day, slots, view)
        n += 1
        if ids(got) != ids(want):
            mismatch += 1
            if mismatch == 1:
                print("  first mismatch:", ids(got), ids(want))
        if not got:
            empty_plans += 1
        v = check_plan(day, slots, view, got)
        if v:
            violations += 1
            if violations == 1:
                print("  first violation:", v[:2])
    check("T17", f"planner equals the reference policy on {n} random views (4 ecosystems, "
          "yanks as absent releases, freezes, windows, shared slots)", mismatch == 0,
          f"{mismatch} mismatches")
    check("T12/T17", f"check_plan has 0 violations on planner output ({n} views)", violations == 0,
          f"{violations} views")
    print(f"  (fuzz: {n} views, {empty_plans} with an empty plan)")


def base(**over):
    v = {
        "deployments": {
            "d1": {"criticality": 3, "windows": set(range(7)), "frozen": False,
                   "packages": {("wren", "libz"): K("wren", "1.0.0")}}},
        "releases": {("wren", "libz"): [(K("wren", t), t) for t in ("1.0.0", "1.1.0", "1.2.0")]},
        "advisories": {"A1": {"ecosystem": "wren", "package": "libz",
                              "ranges": [(K("wren", "1.0.0"), K("wren", "1.1.0"))],
                              "severity": 50, "exploited_day": None, "likelihood": 1,
                              "published_day": 0}},
        "exposures": [{"deployment_id": "d1", "advisory_id": "A1", "fix_by": 9}],
    }
    v.update(over)
    return v


def up(dep, eco, pkg, text):
    return {"deployment_id": dep, "ecosystem": eco, "package": pkg, "version": text}


def has(vs, word):
    return any(word in x for x in vs)


def controls():
    b = base()
    # Negative controls, one per rule-3 clause.
    v = check_plan(3, 5, b, [up("d1", "wren", "libz", "1.2.0")])
    check("T25-N0", "control: a valid plan (1.2.0 closes) gives no violation", v == [], v)

    w = base()
    w["deployments"]["d1"]["windows"] = {(3 + 1) % 7}
    check("T25-N1", "window: no window on the plan day is flagged",
          has(check_plan(3, 5, w, [up("d1", "wren", "libz", "1.2.0")]), "no window"))

    f = base()
    f["deployments"]["d1"]["frozen"] = True
    check("T25-N2", "frozen: upgrade of a frozen deployment is flagged",
          has(check_plan(3, 5, f, [up("d1", "wren", "libz", "1.2.0")]), "frozen"))

    y = base()
    y["releases"][("wren", "libz")] = [(K("wren", "1.0.0"), "1.0.0"), (K("wren", "1.1.0"), "1.1.0")]
    check("T25-N3", "yanked target: release absent from the view (yanked) is flagged",
          has(check_plan(3, 5, y, [up("d1", "wren", "libz", "1.2.0")]), "yanked"))

    r = base()
    check("T25-N4", "not run: a package the deployment does not run is flagged",
          has(check_plan(3, 5, r, [up("d1", "heron", "libz", "1.2")]), "does not run"))

    n = base()
    check("T25-N5", "not newer: version equal to the running one is flagged",
          has(check_plan(3, 5, n, [up("d1", "wren", "libz", "1.0.0")]), "not newer"))

    d = base()
    check("T25-N6", "duplicate: two upgrades for one deployment and package are flagged",
          has(check_plan(3, 5, d, [up("d1", "wren", "libz", "1.2.0"),
                                   up("d1", "wren", "libz", "1.1.0")]), "duplicate"))

    o = base()
    o["deployments"]["d2"] = {"criticality": 2, "windows": set(range(7)), "frozen": False,
                              "packages": {("plain", "libz"): K("plain", "1.0.0")}}
    o["releases"][("plain", "libz")] = [(K("plain", "1.0.0"), "1.0.0"), (K("plain", "2.0.0"), "2.0.0")]
    check("T25-N7", "slot overflow: two plain upgrades with slots 1 are flagged",
          has(check_plan(3, 1, o, [up("d1", "wren", "libz", "1.2.0"),
                                   up("d2", "plain", "libz", "2.0.0")]), "exceeding"))

    u = base()
    check("T25-N8", "rule 4: an empty plan with a closable exposure and free slots is flagged",
          has(check_plan(3, 2, u, []), "R4"))

    # Positive controls.
    p = base()
    check("T25-P1", "any valid closing version is accepted (1.2.0 not only the oldest)",
          check_plan(3, 1, p, [up("d1", "wren", "libz", "1.2.0")]) == [])

    fz = base()
    fz["deployments"]["d1"]["frozen"] = True
    check("T22", "frozen-only closure: plan [] has no rule-4 violation",
          check_plan(3, 3, fz, []) == [], check_plan(3, 3, fz, []))
    check("T22", "frozen-only closure: planner returns []", plan_upgrades(3, 3, fz) == [])

    yy = base()
    yy["releases"][("wren", "libz")] = [(K("wren", "1.0.0"), "1.0.0")]
    check("T25-P2", "underfill: only a yanked closure remains, plan [] is allowed",
          check_plan(3, 3, yy, []) == [], check_plan(3, 3, yy, []))

    nx = base()
    nx["advisories"]["A1"]["ranges"] = [(K("wren", "1.0.0"), None)]
    check("T25-P3", "underfill: no closing release exists, plan [] is allowed",
          check_plan(3, 3, nx, []) == [], check_plan(3, 3, nx, []))

    # Slot identity.
    s = {
        "deployments": {
            "d1": {"criticality": 3, "windows": set(range(7)), "frozen": False,
                   "packages": {("wren", "libz"): K("wren", "1.0.0")}},
            "d2": {"criticality": 3, "windows": set(range(7)), "frozen": False,
                   "packages": {("wren", "libz"): K("wren", "1.0.0")}},
            "d3": {"criticality": 3, "windows": set(range(7)), "frozen": False,
                   "packages": {("crane", "libz"): K("crane", "1.0")}},
            "d4": {"criticality": 3, "windows": set(range(7)), "frozen": False,
                   "packages": {("plain", "libz"): K("plain", "1.0.0")}},
            "d5": {"criticality": 3, "windows": set(range(7)), "frozen": False,
                   "packages": {("plain", "libz"): K("plain", "1.0.0")}},
        },
        "releases": {
            ("wren", "libz"): [(K("wren", "1.0.0"), "1.0.0"), (K("wren", "2.0.0"), "2.0.0")],
            ("crane", "libz"): [(K("crane", "1.0"), "1.0"), (K("crane", "2.0"), "2.0")],
            ("plain", "libz"): [(K("plain", "1.0.0"), "1.0.0"), (K("plain", "2.0.0"), "2.0.0")],
        },
        "advisories": {
            "W": {"ecosystem": "wren", "package": "libz",
                  "ranges": [(K("wren", "1.0.0"), K("wren", "2.0.0"))], "severity": 50,
                  "exploited_day": None, "likelihood": 1, "published_day": 0},
            "C": {"ecosystem": "crane", "package": "libz",
                  "ranges": [(K("crane", "1.0"), K("crane", "2.0"))], "severity": 50,
                  "exploited_day": None, "likelihood": 1, "published_day": 0},
            "P": {"ecosystem": "plain", "package": "libz",
                  "ranges": [(K("plain", "1.0.0"), K("plain", "2.0.0"))], "severity": 50,
                  "exploited_day": None, "likelihood": 1, "published_day": 0},
        },
        "exposures": [{"deployment_id": "d1", "advisory_id": "W", "fix_by": 9},
                      {"deployment_id": "d2", "advisory_id": "W", "fix_by": 9},
                      {"deployment_id": "d3", "advisory_id": "C", "fix_by": 9},
                      {"deployment_id": "d4", "advisory_id": "P", "fix_by": 9},
                      {"deployment_id": "d5", "advisory_id": "P", "fix_by": 9}],
    }
    wren12 = [up("d1", "wren", "libz", "2.0.0"), up("d2", "wren", "libz", "2.0.0")]
    crane = [up("d3", "crane", "libz", "2.0")]
    plain12 = [up("d4", "plain", "libz", "2.0.0"), up("d5", "plain", "libz", "2.0.0")]
    check("T12", "slot identity: wren 2.0.0 on d1+d2 is one slot (slots 1 passes)",
          check_plan(3, 1, s, wren12) == [], check_plan(3, 1, s, wren12))
    check("T12", "slot identity: crane 2.0 on d3 is a separate slot (wren+crane needs 2)",
          has(check_plan(3, 1, s, wren12 + crane), "exceeding")
          and check_plan(3, 2, s, wren12 + crane) == [],
          f"{check_plan(3, 1, s, wren12 + crane)} / {check_plan(3, 2, s, wren12 + crane)}")
    check("T12", "slot identity: plain 2.0.0 on d4+d5 is two slots (slots 1 flagged)",
          has(check_plan(3, 1, s, plain12), "exceeding")
          and check_plan(3, 2, s, plain12) == [],
          f"{check_plan(3, 1, s, plain12)} / {check_plan(3, 2, s, plain12)}")
    check("T12", "slot identity: wren 2.0.0 and crane 2.0 do not share (1 slot flagged)",
          has(check_plan(3, 1, s, wren12[:1] + crane), "exceeding"))

    pw = plan_upgrades(3, 1, s)
    check("T17", "planner with slots 1 upgrades wren d1 and d2 to 2.0.0 (one shared slot)",
          ids(pw) == [("d1", "wren", "libz", "2.0.0"), ("d2", "wren", "libz", "2.0.0")], ids(pw))
    check("T17", "planner's plan passes check_plan (slots 1)", check_plan(3, 1, s, pw) == [],
          check_plan(3, 1, s, pw))


def main():
    controls()
    fuzz()
    print(f"WI-2.4 in-process: {COUNT[1]}/{COUNT[0]} PASS")
    sys.exit(0 if not FAILS else 1)


if __name__ == "__main__":
    main()
