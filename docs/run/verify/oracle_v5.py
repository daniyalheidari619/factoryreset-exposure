"""Independent oracle for stage-3 deps (V2-V5, W3, W4). Stdlib only.

Usage: oracle_v5.py <stage-3 tree> [inputs=5000] [seed=1]

Brute force over every upgrade assignment of one deployment's packages.
Rule 3 and closing are re-implemented here from the spec, not imported from
exposure/deps.py. Compares:
  - via(): reachability from top-level packages over listed requirements
  - allowed(): rule 3 for every upgrade subset
  - closing_sets(): complete minimum-size set list vs brute force
Exit 0 only if 0 misses/mismatches over all inputs and the spec control passes.
"""
import itertools
import random
import sys

TREE = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 5000
SEED = int(sys.argv[3]) if len(sys.argv) > 3 else 1
sys.path.insert(0, TREE)
from exposure import deps  # noqa: E402

ECO = "wren"
PKGS = [(ECO, f"p{i}") for i in range(4)]
VERSIONS = [1, 2, 3]


def contains(v, rng):
    intro, fixed = rng
    return (intro is None or v >= intro) and (fixed is None or v < fixed)


def brute_allowed(final, changed, req):
    for src, ver in final.items():
        src_changed = src in changed
        for name, rng in req.get((src, ver), []):
            tgt = (src[0], name)
            if not src_changed and tgt not in changed:
                continue
            if tgt not in final or not contains(final[tgt], rng):
                return False
    return True


def brute_via(installed, req):
    names = set(installed)
    edges = {n: set() for n in names}
    incoming = {n: set() for n in names}
    for src, ver in installed.items():
        for name, _ in req.get((src, ver), []):
            tgt = (src[0], name)
            if tgt in names:
                edges[src].add(tgt)
                incoming[tgt].add(src)
    tops = [n for n in names if not incoming[n]]
    out = {}
    for n in names:
        reach = set()
        for t in tops:
            stack, seen = [t], set()
            while stack:
                x = stack.pop()
                if x in seen:
                    continue
                seen.add(x)
                stack.extend(edges[x])
            if n in seen:
                reach.add(t[1])
        out[n] = sorted(reach)
    return out


def gen_case(rng):
    k = rng.randint(2, 4)
    chosen = rng.sample(PKGS, k)
    installed = {p: rng.choice(VERSIONS) for p in chosen}
    req = {}
    for p in chosen:
        for v in VERSIONS:
            entries = []
            for q in chosen:
                if q != p and rng.random() < 0.35:
                    lo = rng.choice([None, 1, 2, 3])
                    hi = rng.choice([None, 2, 3, 4])
                    entries.append((q[1], (lo, hi)))
            req[(p, v)] = entries
    releases = {p: list(VERSIONS) for p in chosen}
    target = rng.choice(chosen)
    ranges = []
    for _ in range(rng.randint(1, 2)):
        ranges.append((rng.choice([None, 1, 2]), rng.choice([2, 3, 4])))
    if not any(contains(installed[target], r) for r in ranges):
        return None
    return installed, req, releases, target, ranges


def requires_of_factory(req):
    return lambda source, version: req.get((source, version), [])


def brute_closing(installed, req, releases, target, ranges):
    names = list(installed)
    options = {}
    for p in names:
        cur = installed[p]
        options[p] = [cur] + sorted(v for v in releases[p] if v > cur)
    sols = []
    for combo in itertools.product(*(options[p] for p in names)):
        final = dict(zip(names, combo))
        changed = {p: final[p] for p in names if final[p] != installed[p]}
        if target not in changed:
            continue
        if any(contains(final[target], r) for r in ranges):
            continue
        if brute_allowed(final, set(changed), req):
            sols.append(changed)
    if not sols:
        return []
    best = min(len(s) for s in sols)
    return [s for s in sols if len(s) == best]


def norm(sols):
    return sorted(tuple(sorted(s.items())) for s in sols)


def check_allowed_all(installed, req, ro):
    bad = 0
    names = list(installed)
    for size in range(0, len(names) + 1):
        for subset in itertools.combinations(names, size):
            choices = [[v for v in VERSIONS if v != installed[p]] for p in subset]
            for vals in itertools.product(*choices):
                up = dict(zip(subset, vals))
                final = dict(installed)
                final.update(up)
                if brute_allowed(final, set(up), req) != deps.allowed(installed, up, ro):
                    bad += 1
    return bad


def run_random(n, seed):
    rng = random.Random(seed)
    checked = misses = mismatches = 0
    while checked < n:
        case = gen_case(rng)
        if case is None:
            continue
        installed, req, releases, target, ranges = case
        checked += 1
        ro = requires_of_factory(req)

        if deps.via(installed, ro) != brute_via(installed, req):
            mismatches += 1
            if mismatches <= 3:
                print("VIA MISMATCH", installed, req)

        mismatches += check_allowed_all(installed, req, ro)

        got = deps.closing_sets(installed, target, list(ranges), releases, ro)
        want = brute_closing(installed, req, releases, target, ranges)
        if not want:
            if got:
                mismatches += 1
                if mismatches <= 3:
                    print("CLOSING FALSE POSITIVE", installed, req, target, ranges, got)
            continue
        if norm(got) != norm(want):
            misses += 1
            if misses <= 3:
                print("CLOSING MISS", installed, req, releases, target, ranges, "got", got, "want", want)
        for s in got:
            final = dict(installed)
            final.update(s)
            if not brute_allowed(final, set(s), req):
                mismatches += 1
                print("RETURNED SET NOT ALLOWED", s)
    return checked, misses, mismatches


def spec_control():
    """Spec wren example: libz advisory below 1.1.0; closing set is api, worker, libz at 2 (1.1.0)."""
    api, worker, libz = (ECO, "api"), (ECO, "worker"), (ECO, "libz")
    installed = {api: 1, worker: 1, libz: 1}
    req = {
        (api, 1): [("libz", (None, 2))],
        (worker, 1): [("libz", (None, 2))],
        (api, 2): [("libz", (2, None))],
        (worker, 2): [("libz", (2, 3))],
        (libz, 1): [], (libz, 2): [], (libz, 3): [],
    }
    releases = {api: [2], worker: [2], libz: [2, 3]}
    got = deps.closing_sets(installed, libz, [(None, 2)], releases, requires_of_factory(req))
    want = [{api: 2, worker: 2, libz: 2}]
    return norm(got) == norm(want)


def main():
    checked, misses, mismatches = run_random(N, SEED)
    print(f"checked {checked} inputs: closing misses {misses}, other mismatches {mismatches}")
    control = spec_control()
    print(f"spec control (api/worker/libz, 3 upgrades): {'PASS' if control else 'FAIL'}")
    ok = misses == 0 and mismatches == 0 and control
    print("ORACLE PASS" if ok else "ORACLE FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
