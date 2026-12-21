#!/usr/bin/env python3
"""X16 timing: wall time of planner.plan_upgrades on large synthetic views (in-process).
Usage: time_planner_s4.py <tree-root> <deployments> <advisories> <views>. Prints load before/after."""
import os
import random
import sys
import time

sys.path.insert(0, sys.argv[1])
from exposure import versions  # noqa: E402
from exposure.domain import inside  # noqa: E402
from exposure.planner import plan_upgrades  # noqa: E402

TEXTS = {"plain": [f"{i}.0.0" for i in range(1, 9)],
         "wren": [f"1.{i}.0" for i in range(0, 8)],
         "heron": [f"1.{i}" for i in range(0, 8)],
         "crane": [f"1.{i}-1" for i in range(0, 8)]}
PACKAGES = ("a", "b", "c", "d")


def big(rng, deployments, advisories):
    releases = {}
    for eco, texts in TEXTS.items():
        for pkg in PACKAGES:
            releases[(eco, pkg)] = [(versions.key(eco, t), t) for t in texts]
    names = list(releases)
    deps = {}
    for i in range(deployments):
        running = {n: rng.choice(TEXTS[n[0]]) for n in names if rng.random() < .7}
        deps[f"d{i}"] = {"criticality": rng.randint(1, 5), "windows": set(rng.sample(range(7), 3)),
                         "frozen": False,
                         "packages": {n: versions.key(n[0], t) for n, t in running.items()}}
    advs, exposures = {}, []
    for j in range(advisories):
        n = rng.choice(names)
        lo, hi = sorted(rng.sample(TEXTS[n[0]], 2), key=lambda t: versions.key(n[0], t))
        advs[f"A{j}"] = {"ecosystem": n[0], "package": n[1], "severity": rng.randrange(101),
                         "exploited_day": None, "likelihood": 100, "published_day": 0,
                         "ranges": [(versions.key(n[0], lo), versions.key(n[0], hi))]}
    for dep, d in deps.items():
        for adv, a in advs.items():
            n = (a["ecosystem"], a["package"])
            if n in d["packages"] and inside(d["packages"][n], a["ranges"]) and rng.random() < .5:
                exposures.append({"deployment_id": dep, "advisory_id": adv, "fix_by": rng.randrange(30)})
    view = {"deployments": deps, "releases": releases, "advisories": advs, "exposures": exposures}
    return view


def load():
    return os.getloadavg()[0]


rng = random.Random(7)
deployments, advisories, views = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
cases = [big(rng, deployments, advisories) for _ in range(views)]
print("exposures per view:", [len(c["exposures"]) for c in cases][:5], "load1 before", round(load(), 2))
worst = 0.0
for c in cases:
    t0 = time.perf_counter()
    plan_upgrades(rng.randrange(14), 5, c)
    worst = max(worst, time.perf_counter() - t0)
print(f"max plan {worst:.3f}s over {views} views, load1 after {round(load(), 2)}")
