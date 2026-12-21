#!/usr/bin/env python3
"""Auditor gap probes (5 riskiest Stage-1 gaps). Stdlib only.

Usage: probe_gaps.py <base-url> <scenarios e.g. 1234 or 5> [stage-1 tree for check_plan]
Scenario 5 expects the state left by probe_load.py on the same container.
"""
import concurrent.futures as cf
import json
import sys
import time
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
SCEN = sys.argv[2] if len(sys.argv) > 2 else "12345"
TREE = sys.argv[3] if len(sys.argv) > 3 else None
FEED, SCAN, OPS, T1, T2 = "tok-feed", "tok-scan", "tok-ops", "tok-t1", "tok-t2"
FAILS = []
_n = [0]


def key():
    _n[0] += 1
    return f"g-{_n[0]}-{time.time_ns()}"


def req(method, path, token=None, body=None, k=None, raw=None, timeout=10):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if k:
        headers["Idempotency-Key"] = k
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    t0 = time.time()
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            t = resp.read().decode()
            return resp.status, (json.loads(t) if t else None), time.time() - t0
    except urllib.error.HTTPError as e:
        t = e.read().decode()
        return e.code, (json.loads(t) if t else None), time.time() - t0


def P(path, token, body):
    return req("POST", path, token, body, key())


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))
    if not cond:
        FAILS.append(name)


RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [3]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}
ALL = [0, 1, 2, 3, 4, 5, 6]


def reset(body):
    st, _, _ = req("POST", "/_test/reset", body=body, timeout=10)
    assert st == 204, st


def scenario_1():
    print("-- gap 1: exposure opened by advisory publication")
    reset(RESET)
    P("/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0})
    P("/deployments/d1/scans", SCAN, {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]})
    st, b, _ = req("GET", "/exposures", OPS)
    check("G1 no exposure before advisory", st == 200 and b["exposures"] == [], f"{st} {b}")
    st, b, _ = P("/advisories", FEED, {"advisory_id": "A1", "package": "libz",
                 "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": 90, "likelihood": 1, "day": 5})
    check("G1 advisory publish 201", st == 201, f"{st} {b}")
    st, b, _ = req("GET", "/exposures", OPS)
    e = b["exposures"] if st == 200 else []
    check("G1 one d1/A1 exposure opened day 5, fix_by 12, version 1.0.0",
          len(e) == 1 and e[0]["deployment_id"] == "d1" and e[0]["advisory_id"] == "A1"
          and e[0]["opened_day"] == 5 and e[0]["fix_by"] == 12 and e[0]["version"] == "1.0.0", f"{st} {b}")
    st, b, _ = req("GET", "/summary", OPS)
    check("G1 summary 270 risk",
          b == {"day": 5, "open_exposures": 1, "overdue": 0, "exploited_open": 0, "risk": 270}, f"{st} {b}")


def scenario_2():
    print("-- gap 2: GET /exposures ordering, paging, has_more, team filtering")
    reset({
        "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
        "deployments": [
            {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": ALL},
            {"deployment_id": "d2", "team_id": "t1", "criticality": 2, "windows": ALL},
            {"deployment_id": "d3", "team_id": "t2", "criticality": 1, "windows": ALL},
        ],
        "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
    })
    P("/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0})
    P("/advisories", FEED, {"advisory_id": "A2", "package": "libz",
      "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}], "severity": 10, "likelihood": 1, "day": 1})
    P("/advisories", FEED, {"advisory_id": "A1", "package": "libz",
      "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}], "severity": 10, "likelihood": 1, "day": 1})
    for d in ["d2", "d1", "d3"]:
        P(f"/deployments/{d}/scans", SCAN, {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]})

    def pairs(path, token):
        st, b, _ = req("GET", path, token)
        if st != 200:
            return st, None, None
        return st, [(x["deployment_id"], x["advisory_id"]) for x in b["exposures"]], b["has_more"]

    cases = [
        ("/exposures?limit=2", OPS, 200, [("d1", "A1"), ("d1", "A2")], True),
        ("/exposures?limit=2&after=d1/A2", OPS, 200, [("d2", "A1"), ("d2", "A2")], True),
        ("/exposures?limit=2&after=d2/A2", OPS, 200, [("d3", "A1"), ("d3", "A2")], False),
        ("/exposures?limit=2&after=d1/A2", T1, 200, [("d2", "A1"), ("d2", "A2")], False),
    ]
    for path, tok, want_st, want_pairs, want_more in cases:
        st, got, more = pairs(path, tok)
        check(f"G2 {path} as {'ops' if tok == OPS else 't1'} -> {want_pairs} has_more={want_more}",
              st == want_st and got == want_pairs and more == want_more, f"{st} {got} {more}")


def scenario_3():
    print("-- gap 3: stored refusals replay after state changes; refusals do not advance day")
    reset(RESET)
    P("/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0})
    st, b, _ = req("GET", "/summary", OPS)
    check("G3 summary day 0 before refused scan", st == 200 and b["day"] == 0, f"{st} {b}")
    body = {"day": 5, "packages": [{"package": "libz", "version": "9.9.9"}]}
    first = req("POST", "/deployments/d1/scans", SCAN, body, "s-bad")
    check("G3 future-day scan of unreleased 9.9.9 -> 409 unknown_release",
          first[0] == 409 and first[1]["error"]["code"] == "unknown_release", f"{first[:2]}")
    st, b, _ = req("GET", "/summary", OPS)
    check("G3 refusal did not advance day (still 0)", st == 200 and b["day"] == 0, f"{st} {b}")
    st, b, _ = P("/releases", FEED, {"package": "libz", "version": "9.9.9", "day": 4})
    check("G3 release 9.9.9 day 4 -> 201 (refusal did not raise highest day)", st == 201, f"{st} {b}")
    again = req("POST", "/deployments/d1/scans", SCAN, body, "s-bad")
    check("G3 repeat of stored day-5 refusal replays 409 unknown_release, not 200",
          again[0] == 409 and again[1] == first[1] and again[0] == first[0], f"{again[:2]} vs {first[:2]}")
    st, b, _ = req("GET", "/deployments/d1", OPS)
    dep = b["deployment"] if st == 200 else {}
    check("G3 deployment unchanged: packages [] last_scan_day null",
          dep.get("packages") == [] and dep.get("last_scan_day") is None, f"{st} {b}")


def scenario_4():
    print("-- gap 4: rule-4 must-fill, windows, slots 0 (checked with rule-3/4 checker)")
    reset(RESET)
    P("/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0})
    P("/releases", FEED, {"package": "libz", "version": "1.2.0", "day": 0})
    P("/advisories", FEED, {"advisory_id": "A1", "package": "libz",
      "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": 75, "likelihood": 1, "day": 1})
    P("/deployments/d1/scans", SCAN, {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]})
    P("/deployments/d2/scans", SCAN, {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]})
    st, b, _ = P("/plans", OPS, {"day": 3, "slots": 0})
    check("G4 plan day 3 slots 0 -> 201, no upgrades", st == 201 and b["plan"]["upgrades"] == [], f"{st} {b}")
    st, b, _ = P("/plans", OPS, {"day": 10, "slots": 1})
    ups10 = b["plan"]["upgrades"] if st == 201 else None
    check("G4 plan day 10 slots 1 -> 201, one libz upgrade to 1.2.0 on d1 or d2",
          st == 201 and len(ups10) == 1 and ups10[0]["package"] == "libz"
          and ups10[0]["version"] == "1.2.0" and ups10[0]["deployment_id"] in ("d1", "d2"), f"{st} {b}")
    st, b, _ = P("/plans", OPS, {"day": 11, "slots": 5})
    check("G4 plan day 11 (no windows) -> 201, no upgrades", st == 201 and b["plan"]["upgrades"] == [], f"{st} {b}")
    if TREE:
        sys.path.insert(0, TREE)
        sys.path.insert(0, TREE + "/tests")
        from plan_rules import check_plan
        from exposure import versions
        eco = (ups10[0].get("ecosystem") if ups10 else None) or "wren"
        k = lambda t: versions.key(eco, t)  # noqa: E731
        view = {
            "deployments": {
                "d1": {"criticality": 3, "windows": {0, 3}, "frozen": False,
                       "packages": {(eco, "libz"): k("1.0.0")}},
                "d2": {"criticality": 2, "windows": {3}, "frozen": False,
                       "packages": {(eco, "libz"): k("1.0.0")}},
            },
            "releases": {(eco, "libz"): [(k("1.0.0"), "1.0.0"), (k("1.2.0"), "1.2.0")]},
            "advisories": {"A1": {"ecosystem": eco, "package": "libz",
                                  "ranges": [(k("1.0.0"), k("1.2.0"))],
                                  "severity": 75, "exploited_day": None}},
            "exposures": [{"deployment_id": "d1", "advisory_id": "A1", "fix_by": 31},
                          {"deployment_id": "d2", "advisory_id": "A1", "fix_by": 31}],
        }
        check("G4 rule-3/4 checker accepts day 3 slots 0", check_plan(3, 0, view, []) == [])
        check("G4 rule-3/4 checker accepts day 10 slots 1 plan", check_plan(10, 1, view, ups10) == [],
              f"{check_plan(10, 1, view, ups10)}")
        check("G4 rule-3/4 checker accepts day 11 slots 5 empty plan", check_plan(11, 5, view, []) == [])
    else:
        check("G4 rule-3/4 checker", False, "no stage-1 tree given")


def scenario_5():
    print("-- gap 5: timeouts and one-plan-per-day under max-volume state (from probe_load.py)")
    st, b, _ = req("GET", "/summary", OPS)
    d = b["day"] + 1
    st, b, dt = P("/plans", OPS, {"day": d, "slots": 1000})
    check(f"G5 plan day {d} slots 1000 -> 201 within 1.0 s", st == 201 and dt < 1.0, f"{st} {dt:.3f}s")
    st, doc, dt = req("GET", "/_test/export")
    check("G5 export 200 within 1.0 s", st == 200 and dt < 1.0, f"{st} {dt:.3f}s")
    jobs = [("POST", f"/plans", OPS, {"day": d + 1, "slots": 10}, key()) for _ in range(2)]
    with cf.ThreadPoolExecutor(max_workers=2) as ex:
        res = list(ex.map(lambda j: req(j[0], j[1], j[2], j[3], j[4]), jobs))
    codes = sorted(r[0] for r in res)
    check("G5 two concurrent plans day d+1: one 201, one 409 already_planned, no 5xx",
          codes == [201, 409] and all(r[0] < 500 for r in res)
          and any(r[0] == 409 and r[1]["error"]["code"] == "already_planned" for r in res), f"{codes} {res}")


if __name__ == "__main__":
    if "1" in SCEN:
        scenario_1()
    if "2" in SCEN:
        scenario_2()
    if "3" in SCEN:
        scenario_3()
    if "4" in SCEN:
        scenario_4()
    if "5" in SCEN:
        scenario_5()
    print("GAPS", "PASS" if not FAILS else f"FAIL {len(FAILS)}: {FAILS}")
    sys.exit(0 if not FAILS else 1)
