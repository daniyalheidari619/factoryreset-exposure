#!/usr/bin/env python3
"""Max-volume load probe (R6, R8). Usage: probe_load.py <base-url>

Populates the service at the spec's maximum volume (20 teams, 300 deployments, 100 packages,
3,000 releases, 600 advisories, 30 packages per deployment, 180 days), then fires 50 requests
in flight at a time for several rounds. Reports max and p99 latency per endpoint kind.
Every request must finish in <= 1.0 s; reset and import must finish in <= 10 s.
Stdlib only. Run only when the machine is free (one heavy run at a time).
"""
import concurrent.futures as cf
import json
import random
import sys
import time
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
FEED, SCAN, OPS = "tok-feed", "tok-scan", "tok-ops"
random.seed(7)
TEAMS = [f"t{i}" for i in range(1, 21)]
TOKENS = {t: f"tok-{t}" for t in TEAMS}
LAT = {}


def req(method, path, token=None, body=None, key=None, kind=None):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if key:
        h["Idempotency-Key"] = key
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            st, txt = resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        st, txt = e.code, e.read().decode()
    dt = time.perf_counter() - t0
    if kind:
        LAT.setdefault(kind, []).append(dt)
    try:
        return st, json.loads(txt) if txt else None, dt
    except Exception:
        return st, txt, dt


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


def main():
    deps = [(f"d{i}", random.choice(TEAMS)) for i in range(1, 301)]
    pkgs = [f"pkg-{i}" for i in range(1, 101)]
    body = {"teams": [{"team_id": t, "token": TOKENS[t]} for t in TEAMS],
            "deployments": [{"deployment_id": d, "team_id": t, "criticality": random.randint(1, 5),
                             "windows": [0, 1, 2, 3, 4, 5, 6]} for d, t in deps],
            "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS}
    t0 = time.perf_counter()
    st, _, _ = req("POST", "/_test/reset", body=body)
    print(f"reset {st} in {time.perf_counter() - t0:.2f} s", flush=True)
    versions = [f"{a}.{b}.0" for a in range(1, 4) for b in range(0, 1000)][:30]
    n = 0
    for p in pkgs:
        for v in versions[:30]:
            st, _, _ = req("POST", "/releases", FEED, {"package": p, "version": v, "day": 0}, f"rel-{p}-{v}")
            n += st == 201
    print(f"releases created {n}/3000", flush=True)
    adv = 0
    for i in range(1, 601):
        st, _, _ = req("POST", "/advisories", FEED, {
            "advisory_id": f"A{i}", "package": random.choice(pkgs),
            "ranges": [{"introduced": "1.0.0", "fixed": random.choice(versions[1:])}],
            "severity": random.randint(0, 100), "likelihood": 10, "day": 1}, f"adv-{i}")
        adv += st == 201
    print(f"advisories created {adv}/600", flush=True)
    scans = 0
    for d, _ in deps:
        packages = [{"package": p, "version": random.choice(versions)} for p in random.sample(pkgs, 30)]
        st, _, _ = req("POST", f"/deployments/{d}/scans", SCAN, {"day": 2, "packages": packages}, f"scan-{d}")
        scans += st == 200
    print(f"scans {scans}/300", flush=True)

    day = 3
    rounds = 6
    failures = []
    for r in range(rounds):
        jobs = []
        with cf.ThreadPoolExecutor(max_workers=50) as ex:
            for j in range(50):
                kind = j % 4
                if kind == 0:
                    jobs.append(ex.submit(req, "GET", "/exposures?limit=500", OPS, None, None, "exposures-500"))
                elif kind == 1:
                    jobs.append(ex.submit(req, "GET", "/summary", OPS, None, None, "summary"))
                elif kind == 2:
                    d, t = random.choice(deps)
                    jobs.append(ex.submit(req, "GET", f"/deployments/{d}", OPS, None, None, "deployment"))
                else:
                    d, _ = random.choice(deps)
                    day += 1
                    jobs.append(ex.submit(req, "POST", f"/deployments/{d}/scans", SCAN,
                                          {"day": day, "packages": []}, f"load-{r}-{j}-{d}", "scan"))
            for f in cf.as_completed(jobs):
                st, _rbody, dt = f.result()
                if st >= 500 or dt > 1.0:
                    failures.append((st, round(dt, 3)))
        print(f"round {r + 1}/{rounds} done, worst so far {max(max(v) for v in LAT.values()):.3f} s", flush=True)

    print("latency (s):")
    for k, xs in sorted(LAT.items()):
        print(f"  {k:18s} n={len(xs):4d} p50={pct(xs, .5):.3f} p99={pct(xs, .99):.3f} max={max(xs):.3f}")
    print("over 1 s or 5xx:", failures[:10], "count", len(failures))
    t0 = time.perf_counter()
    st, rbody, _ = req("POST", "/_test/reset", body=body)
    print(f"reset again {st} in {time.perf_counter() - t0:.2f} s (limit 10 s)")
    if st != 204:
        print("reset again body:", json.dumps(rbody)[:400])
    ok = not failures and max(max(v) for v in LAT.values()) <= 1.0
    print("LOAD", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
