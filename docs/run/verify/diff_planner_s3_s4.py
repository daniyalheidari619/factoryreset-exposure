#!/usr/bin/env python3
"""X16 differential: stage-4 planner.plan_upgrades on views with no acceptances must equal the
stage-3 starting policy (s3-baseline 2c387ef). Usage: diff_planner_s3_s4.py <tree-root> <seed> <count>
where <tree-root> holds exposure/ (stage-3 or stage-4 package). Prints JSON rows to stdout.
View generator copied from stage-4 tests/test_planner.py PolicyTests.view (no acceptances)."""
import json
import random
import sys

sys.path.insert(0, sys.argv[1])
from exposure import versions  # noqa: E402
from exposure.domain import inside  # noqa: E402
from exposure.planner import plan_upgrades  # noqa: E402

TEXTS = {"plain": ["1.0.0", "1.1.0", "1.2.0", "2.0.0", "10.0.0"],
         "wren": ["1.0.0", "1.1.0-rc.1", "1.1.0-rc.2", "1.1.0", "1.1.0+b", "2.0.0"],
         "heron": ["1.0", "1.0.1", "1.1a1", "1.1", "1.1.post1", "2.0", "1!0.1"],
         "crane": ["1.0-1", "1.0-2", "1.0~rc1-1", "1.1", "2:0.1", "1.10"]}


def key(ecosystem, text):
    return versions.key(ecosystem, text)


def make_view(deployments, releases, advisories, exposures):
    return {
        "deployments": {
            dep: {"criticality": c, "windows": set(w), "frozen": frozen,
                  "packages": {name: key(name[0], text) for name, text in running.items()}}
            for dep, (c, w, frozen, running) in deployments.items()},
        "releases": {name: sorted((key(name[0], t), t) for t in texts)
                     for name, texts in releases.items()},
        "advisories": {
            adv: {"ecosystem": e, "package": p, "severity": sev, "exploited_day": exploited,
                  "likelihood": 100, "published_day": 0,
                  "ranges": [(None if lo is None else key(e, lo), None if hi is None else key(e, hi))
                             for lo, hi in ranges]}
            for adv, (e, p, ranges, sev, exploited) in advisories.items()},
        "exposures": [{"deployment_id": d, "advisory_id": a, "fix_by": f} for d, a, f in exposures],
    }


def view(rng):
    releases, running_choices = {}, {}
    for eco, texts in TEXTS.items():
        for package in ("a", "b"):
            chosen, seen, unique = rng.sample(texts, rng.randint(2, len(texts))), set(), []
            for text in chosen:
                if key(eco, text) not in seen:
                    seen.add(key(eco, text))
                    unique.append(text)
            releases[(eco, package)] = unique
    deployments = {}
    for number in range(rng.randint(2, 7)):
        running = {name: rng.choice(texts) for name, texts in releases.items() if rng.random() < .6}
        deployments[f"d{number}"] = (rng.randint(1, 5), rng.sample(range(7), rng.randint(1, 7)),
                                     rng.random() < .2, running)
    advisories, exposures = {}, []
    for number in range(rng.randint(1, 8)):
        name = rng.choice(list(releases))
        texts = releases[name]
        ordered = sorted(texts, key=lambda t: key(name[0], t))
        low, high = rng.choice([None, *ordered]), rng.choice([None, *ordered])
        if low is not None and high is not None and key(name[0], low) >= key(name[0], high):
            low = None
        advisories[f"A{number}"] = (name[0], name[1], [(low, high)], rng.randrange(101),
                                    rng.choice([None, rng.randrange(8)]))
    for dep, (_, _, _, running) in deployments.items():
        for adv, (eco, package, ranges, *_rest) in advisories.items():
            if (eco, package) in running and inside(key(eco, running[(eco, package)]),
                    [(None if lo is None else key(eco, lo), None if hi is None else key(eco, hi))
                     for lo, hi in ranges]):
                exposures.append((dep, adv, rng.randrange(12)))
    return make_view(deployments, releases, advisories, exposures)


rng = random.Random(int(sys.argv[2]))
rows = []
for _ in range(int(sys.argv[3])):
    v = view(rng)
    day, slots = rng.randrange(14), rng.randint(0, 6)
    rows.append({"day": day, "slots": slots, "plan": plan_upgrades(day, slots, v)})
json.dump(rows, sys.stdout, sort_keys=True, default=str)
