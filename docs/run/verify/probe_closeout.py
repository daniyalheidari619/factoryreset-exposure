#!/usr/bin/env python3
"""Stage-1 closeout probes: R5 fix_by tiers, R15 nested unknown fields. Stdlib only.

Usage: probe_closeout.py <base-url>
Expects a fresh container. Resets state itself; does not touch stage-1 code.
"""
import json
import sys
import time
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
FEED, SCAN, OPS, T1, T2 = "tok-feed", "tok-scan", "tok-ops", "tok-t1", "tok-t2"
FAILS = []
_n = [0]


def key():
    _n[0] += 1
    return f"c-{_n[0]}-{time.time_ns()}"


def req(method, path, token=None, body=None, k=None, raw=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if k:
        headers["Idempotency-Key"] = k
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            t = resp.read().decode()
            return resp.status, (json.loads(t) if t else None)
    except urllib.error.HTTPError as e:
        t = e.read().decode()
        return e.code, (json.loads(t) if t else None)


def P(path, token, body):
    return req("POST", path, token, body, key())


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))
    if not cond:
        FAILS.append(name)


RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [0, 1, 2, 3, 4, 5, 6]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}


def reset(body):
    st, b = req("POST", "/_test/reset", body=body)
    return st, b


def r5():
    print("-- R5 fix_by tiers through real exposures")
    st, _ = reset(RESET)
    check("R5 setup reset 204", st == 204, f"{st}")
    P("/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0})
    P("/deployments/d1/scans", SCAN, {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]})
    cases = [(39, 180), (40, 90), (69, 90), (70, 30), (89, 30), (90, 7)]
    expected = {}
    day = 2
    for sev, days in cases:
        adv = f"S{sev}"
        st, b = P("/advisories", FEED, {"advisory_id": adv, "package": "libz",
                  "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": sev, "likelihood": 1, "day": day})
        check(f"R5 publish {adv} severity {sev} day {day} -> 201", st == 201, f"{st} {b}")
        expected[adv] = (day, day + days, sev)
        day += 1
    st, b = req("GET", "/exposures", OPS)
    got = {e["advisory_id"]: e for e in b["exposures"]} if st == 200 else {}
    for adv, (opened, fix_by, sev) in expected.items():
        e = got.get(adv)
        check(f"R5 severity {sev}: {adv} opened_day {opened} fix_by {fix_by}",
              e is not None and e["opened_day"] == opened and e["fix_by"] == fix_by,
              f"{e}")


def r15():
    print("-- R15 unknown fields nested in teams[], deployments[], ranges[], scan packages[], changes body")
    nested = [
        ("teams[]", "/_test/reset", None, {**RESET, "teams": [
            {"team_id": "t1", "token": T1, "extra": 1}, {"team_id": "t2", "token": T2}]}),
        ("deployments[]", "/_test/reset", None, {**RESET, "deployments": [
            {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0], "extra": 1},
            {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [0]}]}),
    ]
    for label, path, _, body in nested:
        st, b = reset(body)
        check(f"R15 {label} unknown field -> 422 validation_failed", st == 422 and b and
              b["error"]["code"] == "validation_failed", f"{st} {b}")
    reset(RESET)
    P("/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0})
    P("/deployments/d1/scans", SCAN, {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]})
    st, b = P("/advisories", FEED, {"advisory_id": "R1", "package": "libz",
              "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0", "extra": 1}], "severity": 10, "likelihood": 1, "day": 2})
    check("R15 ranges[] unknown field -> 422 validation_failed", st == 422 and b["error"]["code"] == "validation_failed",
          f"{st} {b}")
    st, b = P("/deployments/d1/scans", SCAN, {"day": 3, "packages": [{"package": "libz", "version": "1.0.0", "extra": 1}]})
    check("R15 scan packages[] unknown field -> 422 validation_failed", st == 422 and b["error"]["code"] == "validation_failed",
          f"{st} {b}")
    st, b = P("/deployments/d1/changes", OPS, {"day": 4, "criticality": 2, "extra": 1})
    check("R15 /changes body unknown field -> 422 validation_failed", st == 422 and b["error"]["code"] == "validation_failed",
          f"{st} {b}")


if __name__ == "__main__":
    which = sys.argv[2] if len(sys.argv) > 2 else "r5r15"
    if "5" in which:
        r5()
    if "15" in which:
        r15()
    print("CLOSEOUT", "PASS" if not FAILS else f"FAIL {len(FAILS)}: {FAILS}")
    sys.exit(0 if not FAILS else 1)
