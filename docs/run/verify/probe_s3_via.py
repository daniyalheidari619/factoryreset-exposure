#!/usr/bin/env python3
"""Verifier probe for stage-3 via (V2, V3, W4, RA3 diamond/cycle/self) and V6 combined plan.

Usage: probe_s3_via.py <base>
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
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [0, 1, 2, 3, 4, 5, 6]},
        {"deployment_id": "d3", "team_id": "t2", "criticality": 2, "windows": [0, 1, 2, 3, 4, 5, 6]},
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
    return f"via-{KEYS[0]}"


def release(pkg, ver, day, requires=None):
    body = {"package": pkg, "version": ver, "day": day}
    if requires is not None:
        body["requires"] = requires
    return raw_req("POST", "/releases", FEED, body, newkey())


def advisory(adv, pkg, intro, fixed, day=1):
    return raw_req("POST", "/advisories", FEED, {
        "advisory_id": adv, "package": pkg, "ranges": [{"introduced": intro, "fixed": fixed}],
        "severity": 60, "likelihood": 100, "day": day}, newkey())


def rq(pkg, intro=None, fixed=None):
    return {"package": pkg, "range": {"introduced": intro, "fixed": fixed}}


def scan(dep, day, pkgs):
    return raw_req("POST", f"/deployments/{dep}/scans", SCAN,
                   {"day": day, "packages": [{"package": p, "version": v} for p, v in pkgs]}, newkey())


def exposures():
    st, body = raw_req("GET", "/exposures", OPS)
    return body["exposures"] if st == 200 else []


def main():
    raw_req("POST", "/_test/reset", body=RESET)

    # Diamond: d2 runs app -> x -> z and app -> y -> z. Only z is vulnerable. Expected via ["app"].
    release("z", "1.0.0", 1)
    release("x", "1.0.0", 1, [rq("z", "1.0.0", "2.0.0")])
    release("y", "1.0.0", 1, [rq("z", "1.0.0", "2.0.0")])
    release("app", "1.0.0", 1, [rq("x", "1.0.0", "2.0.0"), rq("y", "1.0.0", "2.0.0")])
    advisory("ZD", "z", "1.0.0", "2.0.0")
    st, body = scan("d2", 2, [("app", "1.0.0"), ("x", "1.0.0"), ("y", "1.0.0"), ("z", "1.0.0")])
    check("diamond scan -> 200", st == 200, f"status={st} {str(body)[:200]}")

    # Cycle-only on d3: p <-> q, nothing top-level reaches them. Expected via [] for p.
    st, body = release("p", "1.0.0", 2, [rq("q", "1.0.0", "2.0.0")])
    check("cycle release p -> 201", st == 201, f"status={st} {str(body)[:200]}")
    st, body = release("q", "1.0.0", 2, [rq("p", "1.0.0", "2.0.0")])
    check("cycle release q -> 201", st == 201, f"status={st} {str(body)[:200]}")
    advisory("PD", "p", "1.0.0", "2.0.0", day=2)
    st, body = scan("d3", 2, [("p", "1.0.0"), ("q", "1.0.0")])
    check("cycle scan -> 200", st == 200, f"status={st} {str(body)[:200]}")

    # Self-top-level: solo on d3 is vulnerable and reaches itself. Expected via ["solo"].
    release("solo", "1.0.0", 3)
    advisory("SD", "solo", "1.0.0", "2.0.0", day=3)
    st, body = scan("d3", 3, [("p", "1.0.0"), ("q", "1.0.0"), ("solo", "1.0.0")])
    check("self scan -> 200", st == 200, f"status={st} {str(body)[:200]}")

    got = {(e.get("deployment_id"), e["package"]): e.get("via") for e in exposures()}
    print("DIAG", json.dumps(sorted([[k[0], k[1], v] for k, v in got.items()])))
    check("diamond: z exposed on d2 with via [app] (no repeats)",
          got.get(("d2", "z")) == ["app"], f"got {got.get(('d2', 'z'))}")
    check("cycle-only: p exposed on d3 with via []",
          got.get(("d3", "p")) == [], f"got {got.get(('d3', 'p'))}")
    check("self-top-level: solo exposed on d3 with via [solo]",
          got.get(("d3", "solo")) == ["solo"], f"got {got.get(('d3', 'solo'))}")

    # V6: app 2.0.0 requires libz 2.0.0. Upgrading app alone breaks rule 3 (libz 1.0.0 runs).
    # Both must go together on one day; the combined state closes both exposures at once.
    raw_req("POST", "/_test/reset", body=RESET)
    release("libz", "1.0.0", 0)
    release("libz", "2.0.0", 0)
    release("app", "1.0.0", 0)
    release("app", "2.0.0", 0, [rq("libz", "2.0.0", "3.0.0")])
    advisory("LZ", "libz", "1.0.0", "2.0.0")
    advisory("AP", "app", "1.0.0", "2.0.0")
    scan("d1", 1, [("libz", "1.0.0"), ("app", "1.0.0")])
    st, body = raw_req("POST", "/plans", OPS, {"day": 10, "slots": 2}, newkey())
    ups = sorted((u["package"], u["version"]) for u in body["plan"]["upgrades"]) if st == 201 else None
    check("V6 plan day 10 slots 2 -> 201 with upgrades {app 2.0.0, libz 2.0.0} together",
          ups == [("app", "2.0.0"), ("libz", "2.0.0")], f"status={st} {str(body)[:300]}")
    st, body = scan("d1", 11, [("libz", "2.0.0"), ("app", "2.0.0")])
    check("V6 combined scan after carry-out -> 200", st == 200, f"status={st} {str(body)[:200]}")
    left = [(e.get("deployment_id"), e["package"]) for e in exposures()]
    check("V6 combined state closes both exposures at once", left == [], f"open after combined={left}")

    print(f"VIA {'PASS' if all(RESULTS) else 'FAIL'} {sum(RESULTS)}/{len(RESULTS)}")
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
