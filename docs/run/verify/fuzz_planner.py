#!/usr/bin/env python3
"""Independent check of planner.plan_upgrades against the spec's §14 policy and rules 3/4.

Usage: fuzz_planner.py <stage-1 dir> [iterations]
Reference is written straight from the spec text, brute force, no shared code with planner.py.
Stdlib only.
"""
import random
import sys

STAGE = sys.argv[1]
ITER = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
sys.path.insert(0, STAGE)
from exposure.planner import plan_upgrades  # noqa: E402
from exposure.domain import weight  # noqa: E402


def in_any(v, ranges):
    return any((i is None or v >= i) and (f is None or v < f) for i, f in ranges)


def reference(day, slots, view):
    """Spec 14 literally: candidate exposures ranked by weight, then ids; add oldest closing release."""
    cands = []
    for e in view["exposures"]:
        dep = view["deployments"].get(e["deployment_id"])
        adv = view["advisories"].get(e["advisory_id"])
        if dep is None or adv is None or day % 7 not in dep["windows"] or dep["frozen"]:
            continue
        pkg = adv["package"]
        if pkg not in dep["packages"]:
            continue
        cur = dep["packages"][pkg]
        closing = [r for r in view["releases"].get(pkg, []) if r > cur and not in_any(r, adv["ranges"])]
        if not closing:
            continue
        w = weight(dep["criticality"], adv["severity"], adv["exploited_day"], e["fix_by"], day)
        cands.append((w, e["deployment_id"], e["advisory_id"], pkg, cur, adv, closing))
    cands.sort(key=lambda c: (-c[0], c[1], c[2]))
    plan, seen = [], set()
    for w, dep, adv_id, pkg, cur, adv, closing in cands:
        if len(plan) >= slots:
            break
        if (dep, pkg) in seen:
            continue
        seen.add((dep, pkg))
        plan.append({"deployment_id": dep, "package": pkg, "version": ".".join(map(str, closing[0]))})
    return plan


def rule4_violations(day, slots, view, plan):
    """R39 must-fill: while slots remain, every eligible (dep, pkg) with an open exposure and a
    closing release must have an upgrade in the plan."""
    if len(plan) >= slots:
        return []
    planned = {(u["deployment_id"], u["package"]) for u in plan}
    out = []
    for e in view["exposures"]:
        dep = view["deployments"].get(e["deployment_id"])
        adv = view["advisories"].get(e["advisory_id"])
        if dep is None or adv is None or day % 7 not in dep["windows"] or dep["frozen"]:
            continue
        pkg = adv["package"]
        if pkg not in dep["packages"]:
            continue
        cur = dep["packages"][pkg]
        if (e["deployment_id"], pkg) in planned:
            continue
        if any(r > cur and not in_any(r, adv["ranges"]) for r in view["releases"].get(pkg, [])):
            out.append((e["deployment_id"], pkg))
    return out


def rand_view(rng):
    pkgs = [f"p{i}" for i in range(rng.randint(1, 4))]
    rel = {}
    for p in pkgs:
        vs = {(rng.randint(0, 3), rng.randint(0, 3), rng.randint(0, 2)) for _ in range(rng.randint(1, 8))}
        rel[p] = sorted(vs)
    deps, exposures, advs = {}, [], {}
    for _ in range(rng.randint(1, 6)):
        dep_id = f"d{rng.randint(1, 9)}{'abc'[rng.randint(0, 2)]}"
        if dep_id in deps:
            continue
        packages = {}
        for p in pkgs:
            if rng.random() < 0.7:
                packages[p] = rng.choice(rel[p])
        deps[dep_id] = {"criticality": rng.randint(1, 5),
                        "windows": set(rng.sample(range(7), rng.randint(1, 7))),
                        "frozen": rng.random() < 0.15,
                        "packages": packages}
    for _ in range(rng.randint(1, 5)):
        adv_id = f"A{rng.randint(1, 9)}"
        if adv_id in advs:
            continue
        ranges = []
        for _ in range(rng.randint(1, 3)):
            lo = None if rng.random() < 0.15 else rng.choice(rel[rng.choice(pkgs)])
            hi = None if rng.random() < 0.2 else rng.choice(rel[rng.choice(pkgs)])
            if lo is not None and hi is not None and not lo < hi:
                lo, hi = (hi, lo) if hi != lo else (lo, None)
            ranges.append((lo, hi))
        advs[adv_id] = {"package": rng.choice(pkgs), "ranges": ranges,
                        "severity": rng.randint(0, 100),
                        "exploited_day": None if rng.random() < 0.6 else rng.randint(0, 9)}
    for adv_id, adv in advs.items():
        for dep_id, dep in deps.items():
            cur = dep["packages"].get(adv["package"])
            if cur is None or not in_any(cur, adv["ranges"]):
                continue
            if rng.random() < 0.8:
                exposures.append({"deployment_id": dep_id, "advisory_id": adv_id,
                                  "fix_by": rng.randint(0, 30)})
    rng.shuffle(exposures)
    return {"deployments": deps, "releases": rel, "advisories": advs, "exposures": exposures}


def main():
    rng = random.Random(12345)
    bad = 0
    nonempty = 0
    for it in range(ITER):
        view = rand_view(rng)
        day = rng.randint(0, 20)
        slots = rng.randint(0, 6)
        got = plan_upgrades(day, slots, view)
        want = reference(day, slots, view)
        nonempty += bool(got)
        viol = rule4_violations(day, slots, view, got)
        pairs = [(u["deployment_id"], u["package"]) for u in got]
        ok = got == want and not viol and len(got) <= slots and len(set(pairs)) == len(pairs)
        if not ok:
            bad += 1
            if bad <= 3:
                print("MISMATCH iter", it, "day", day, "slots", slots)
                print("  got ", got)
                print("  want", want)
                print("  rule4 violations", viol)
    print(f"fuzz iterations={ITER} nonempty_plans={nonempty} mismatches={bad}")
    print("FUZZ", "PASS" if bad == 0 else "FAIL")
    sys.exit(0 if bad == 0 else 1)


if __name__ == "__main__":
    main()
