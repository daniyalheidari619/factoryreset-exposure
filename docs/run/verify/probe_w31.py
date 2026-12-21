#!/usr/bin/env python3
"""WI-3.1 light review (V1, W8 validation matrix; V3, W4 via; V6 combined scan).

Usage: probe_w31.py <base>
Resets the service itself. Exit 0 only if every check passes. Stdlib only.
"""
import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
FEED, SCAN, OPS, T1, T2 = "tok-feed", "tok-scan", "tok-ops", "tok-t1", "tok-t2"
RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [3]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}
RESULTS = []
KEYS = [0]


def raw_req(method, path, token=None, body=None, key=None):
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if key is not None:
        headers["Idempotency-Key"] = key
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as e:
        txt = e.read()
        try:
            return e.code, json.loads(txt or b"null")
        except ValueError:
            return e.code, txt


def check(name, cond, detail=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))


def newkey():
    KEYS[0] += 1
    return f"w31-{KEYS[0]}"


ABSENT = object()


def release(pkg, ver, day, requires=ABSENT):
    body = {"package": pkg, "version": ver, "day": day}
    if requires is not ABSENT:
        body["requires"] = requires
    return raw_req("POST", "/releases", FEED, body, newkey())


def advisory(adv, pkg, intro, fixed, day=1):
    return raw_req("POST", "/advisories", FEED, {
        "advisory_id": adv, "package": pkg, "ranges": [{"introduced": intro, "fixed": fixed}],
        "severity": 60, "likelihood": 100, "day": day}, newkey())


def rq(pkg, intro=None, fixed=None):
    return {"package": pkg, "range": {"introduced": intro, "fixed": fixed}}


def main():
    raw_req("POST", "/_test/reset", body=RESET)

    bad = {
        "own package": [rq("app", "1.0.0", "2.0.0")],
        "repeated package": [rq("libz", "1.0.0", "2.0.0"), rq("libz", "2.0.0", "3.0.0")],
        "11 entries": [rq(f"p{i}", "1.0.0", "2.0.0") for i in range(11)],
        "requires is a string": "libz",
        "entry is null": [None],
        "requires is null": None,
        "uppercase package name": [rq("Libz", "1.0.0", "2.0.0")],
        "entry not an object": ["libz"],
        "missing package key": [{"range": {"introduced": "1.0.0", "fixed": "2.0.0"}}],
        "missing range": [{"package": "libz"}],
        "extra key on entry": [dict(rq("libz", "1.0.0", "2.0.0"), extra=1)],
        "introduced after fixed": [rq("libz", "2.0.0", "1.0.0")],
        "introduced equal fixed": [rq("libz", "1.0.0", "1.0.0")],
    }
    for i, (name, reqs) in enumerate(bad.items()):
        st, body = release("app", f"9.{i}.0", 1, reqs)
        check(f"V1 422 {name}", st == 422, f"status={st} body={str(body)[:160]}")

    st, body = release("app", "1.0.0", 1, [rq("libz", "1.2.0", "2.0.0")])
    check("V1 valid requires -> 201", st == 201, f"status={st} {body}")
    rec = body.get("release", {}) if st == 201 else {}
    check("V1 record shows requires as written",
          rec.get("requires") == [rq("libz", "1.2.0", "2.0.0")], str(body)[:300])
    st, body = release("tail", "1.0.0", 1)
    check("V1 no requires -> 201 and requires []",
          st == 201 and body.get("release", {}).get("requires") == [], f"status={st} {body}")
    st, body = release("nullreq", "1.0.0", 1)
    check("V1 requires absent -> 201 and requires []",
          st == 201 and body.get("release", {}).get("requires") == [], f"status={st} {body}")
    st, body = release("ten", "1.0.0", 1, [rq(f"q{i}", "1.0.0", "2.0.0") for i in range(10)])
    check("V1 ten requires -> 201", st == 201, f"status={st} {body}")
    st, body = release("ghosted", "1.0.0", 1, [rq("never-released", "1.0.0", "2.0.0")])
    check("V1 requirement on unreleased package -> 201", st == 201, f"status={st} {body}")
    st, body = release("app", "1.0.0", 1, [rq("libz", "1.2.0", "2.0.0")])
    check("V1 re-release refused (not 201)", st != 201, f"status={st}")

    # V3 / W4 / V6: one deployment runs every package below; one combined scan.
    # Expected via, computed by hand from the spec:
    #   libz (run, advisory L1): required by api, worker, zeta, top1 (via mid1), top2 (direct and via mid2)
    #     -> tops api, top1, top2, worker, zeta in package order.
    #   cycb (advisory A2): cyctop requires cyca, cyca <-> cycb cycle -> via [cyctop].
    #   xb (advisory A3): xa <-> xb cycle, nothing top-level reaches it -> via [].
    #   lone (advisory A5): top-level and vulnerable -> via [lone].
    #   ghostuser (advisory A6): requires ghost, which this deployment does not run -> via [ghostuser].
    release("top1", "1.0.0", 1, [rq("mid1", "1.0.0")])
    release("mid1", "1.0.0", 1, [rq("libz", "1.0.0", "1.3.0")])
    release("top2", "1.0.0", 1, [rq("libz", "1.0.0", "1.3.0"), rq("mid2", "1.0.0")])
    release("mid2", "1.0.0", 1, [rq("libz", "1.0.0", "1.3.0")])
    release("api", "1.0.0", 1, [rq("libz", "1.0.0", "1.3.0")])
    release("worker", "1.0.0", 1, [rq("libz", "1.0.0", "1.3.0")])
    release("zeta", "1.0.0", 1, [rq("libz", "1.0.0", "1.3.0")])
    release("libz", "1.0.0", 1)
    release("cyctop", "1.0.0", 1, [rq("cyca", "1.0.0", "2.0.0")])
    release("cyca", "1.0.0", 1, [rq("cycb", "1.0.0", "2.0.0")])
    release("cycb", "1.0.0", 1, [rq("cyca", "1.0.0", "2.0.0")])
    release("xa", "1.0.0", 1, [rq("xb", "1.0.0", "2.0.0")])
    release("xb", "1.0.0", 1, [rq("xa", "1.0.0", "2.0.0")])
    release("lone", "1.0.0", 1)
    release("ghostuser", "1.0.0", 1, [rq("ghost", "1.0.0", "2.0.0")])
    release("ghost", "1.0.0", 1)

    for adv, pkg, intro, fixed in [("L1", "libz", "1.0.0", "1.2.0"), ("A2", "cycb", "1.0.0", "2.0.0"),
                                   ("A3", "xb", "1.0.0", "2.0.0"), ("A5", "lone", "1.0.0", "2.0.0"),
                                   ("A6", "ghostuser", "1.0.0", "2.0.0")]:
        st, body = advisory(adv, pkg, intro, fixed)
        check(f"setup advisory {adv} -> 201", st == 201, f"status={st} {body}")

    packages = [{"package": p, "version": "1.0.0"} for p in
                ["top1", "mid1", "top2", "mid2", "api", "worker", "zeta", "libz", "cyctop", "cyca",
                 "cycb", "xa", "xb", "lone", "ghostuser"]]
    st, body = raw_req("POST", "/deployments/d1/scans", SCAN, {"day": 2, "packages": packages}, newkey())
    check("V6 combined scan (15 packages in one request) -> 200", st == 200, f"status={st} {str(body)[:200]}")

    st, body = raw_req("GET", "/exposures", OPS)
    exps = body["exposures"] if st == 200 else []
    got = {(e["advisory_id"], e["package"]): e.get("via") for e in exps}
    print("DIAG", json.dumps(sorted([[k[0], k[1], v] for k, v in got.items()])))
    want = {
        ("L1", "libz"): ["api", "top1", "top2", "worker", "zeta"],
        ("A2", "cycb"): ["cyctop"],
        ("A3", "xb"): [],
        ("A5", "lone"): ["lone"],
        ("A6", "ghostuser"): ["ghostuser"],
    }
    check("V6 exactly the expected exposures", set(got) == set(want), f"got {sorted(got)}")
    for k, v in want.items():
        check(f"V3/W4 via {k[0]} {k[1]} == {v}", got.get(k) == v, f"got {got.get(k)}")

    print(f"W31 {'PASS' if all(RESULTS) else 'FAIL'} {sum(RESULTS)}/{len(RESULTS)}")
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
