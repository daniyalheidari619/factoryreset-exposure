#!/usr/bin/env python3
"""Stage-3 light probes at WI-3.3 (RA1 as_of fidelity, RA4 query ordering per D16, W6 floor).

Usage: probe_s3_asof.py <base>
Resets the service, runs one scripted history, reads `as_of` at each day, then imports the
stage-2 fixture. Exit 0 only if every check passes. Stdlib only.
"""
import json
import re
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
FEED, SCAN, OPS, T1 = "tok-feed", "tok-scan", "tok-ops", "tok-t1"
RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": "tok-t2"}],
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
            txt = resp.read()
            return resp.status, (json.loads(txt) if txt else None)
    except urllib.error.HTTPError as e:
        txt = e.read()
        try:
            return e.code, json.loads(txt or b"null")
        except ValueError:
            return e.code, txt


def check(name, cond, detail=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))


def range_of(body):
    m = re.search(r"from (\d+) to (\d+)", json.dumps(body))
    return (int(m.group(1)), int(m.group(2))) if m else None


def newkey():
    KEYS[0] += 1
    return f"asof-{KEYS[0]}"


def post(path, token, body):
    return raw_req("POST", path, token, body, newkey())


def exposures(as_of, dep=None):
    q = f"?as_of={as_of}" + (f"&deployment_id={dep}" if dep else "")
    st, body = raw_req("GET", "/exposures" + q, OPS)
    return st, (body or {}).get("exposures", []) if st == 200 else body


def one(as_of, dep, adv):
    st, rows = exposures(as_of, dep)
    if st != 200:
        return st, None
    hits = [r for r in rows if r["advisory_id"] == adv]
    return st, (hits[0] if hits else None)


def main():
    raw_req("POST", "/_test/reset", body=RESET)

    for ver in ("1.0.0", "1.1.0", "1.2.0"):
        st, _ = post("/releases", FEED, {"package": "libz", "version": ver, "day": 0})
        check(f"setup release libz {ver} 201", st == 201, st)
    st, _ = post("/deployments/d1/scans", SCAN, {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]})
    check("setup d1 scan day 2 200", st == 200, st)
    st, _ = post("/deployments/d2/scans", SCAN, {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]})
    check("setup d2 scan day 2 200", st == 200, st)

    st, _ = post("/advisories", FEED, {
        "advisory_id": "A1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
        "severity": 60, "likelihood": 100, "day": 5})
    check("setup advisory A1 day 5 201", st == 201, st)

    st, _ = post("/advisories/A1/exploited", FEED, {"day": 7})
    check("setup exploited day 7", st == 200, st)
    st, _ = post("/deployments/d1/changes", OPS, {"day": 10, "criticality": 1})
    check("setup d1 criticality 3->1 day 10 200", st == 200, st)
    st, _ = post("/deployments/d1/scans", SCAN, {"day": 12, "packages": [{"package": "libz", "version": "1.2.0"}]})
    check("setup d1 scan day 12 fixed 200", st == 200, st)
    st, _ = post("/deployments/d2/scans", SCAN, {"day": 200, "packages": [{"package": "libz", "version": "1.0.0"}]})
    check("setup d2 scan day 200 200", st == 200, st)

    st, rows = exposures(4)
    check("as_of=4 before advisory: no exposures", st == 200 and rows == [], f"{st} {rows}")
    st, r = one(5, "d1", "A1")
    check("as_of=5 d1 open at 1.0.0 opened_day 5", r and r["version"] == "1.0.0" and r["opened_day"] == 5 and r["exploited"] is False, f"{st} {r}")
    st, r = one(6, "d1", "A1")
    check("as_of=6 d1 not exploited yet", r and r["exploited"] is False, f"{st} {r}")
    st, r = one(7, "d1", "A1")
    check("as_of=7 d1 exploited", r and r["exploited"] is True, f"{st} {r}")
    st, r = one(11, "d1", "A1")
    check("as_of=11 d1 still 1.0.0 (fix scanned day 12)", r and r["version"] == "1.0.0", f"{st} {r}")
    st, r = one(12, "d1", "A1")
    check("as_of=12 d1 closed", r is None, f"{st} {r}")

    st, r = one(5, "d2", "A1")
    fix_by = r["fix_by"] if r else None
    check("as_of=5 d2 exposure present", fix_by is not None, f"{st} {r}")
    if fix_by is not None:
        st, r = one(fix_by, "d2", "A1")
        check(f"as_of={fix_by} (=fix_by) not overdue", r and r["overdue"] is False, f"{st} {r}")
        st, r = one(fix_by + 1, "d2", "A1")
        check(f"as_of={fix_by + 1} (fix_by+1) overdue", r and r["overdue"] is True, f"{st} {r}")

    st, body = raw_req("GET", "/deployments/d1?as_of=9", OPS)
    check("as_of=9 d1 criticality old (3)", st == 200 and body["deployment"]["criticality"] == 3, f"{st} {body}")
    st, body = raw_req("GET", "/deployments/d1?as_of=10", OPS)
    check("as_of=10 d1 criticality new (1)", st == 200 and body["deployment"]["criticality"] == 1, f"{st} {body}")
    st, body = raw_req("GET", "/summary?as_of=5", OPS)
    check("summary as_of=5 200", st == 200, f"{st} {body}")

    st, body = raw_req("GET", "/exposures?as_of=201", OPS)
    check("as_of=201 above highest accepted day 200 -> 422", st == 422, f"{st} {body}")
    st, body = post("/deployments/d1/scans", SCAN, {"day": 900, "packages": "bad"})
    check("refused scan day 900 -> 422", st == 422, f"{st} {body}")
    st, body = raw_req("GET", "/exposures?as_of=201", OPS)
    check("refused day 900 does not raise ceiling: as_of=201 still 422", st == 422, f"{st} {body}")

    st, body = raw_req("GET", "/exposures?limit=0&as_of=-1", OPS)
    check("RA4 limit=0 & as_of=-1 -> 422 (query before ceiling check)", st == 422 and "limit" in json.dumps(body), f"{st} {body}")
    st, body = raw_req("GET", "/exposures?deployment_id=nope&as_of=-1", OPS)
    check("RA4 deployment_id=nope & as_of=-1 -> 422 (query 422 before 404)", st == 422, f"{st} {body}")
    st, body = raw_req("GET", "/exposures?deployment_id=nope&as_of=0", OPS)
    check("RA4 deployment_id=nope & as_of=0 -> 404", st == 404, f"{st} {body}")
    st, body = raw_req("GET", "/deployments/nope?as_of=-1", OPS)
    check("D16 path id nope & as_of=-1 -> 404 (path id before as_of)", st == 404, f"{st} {body}")
    st, body = raw_req("GET", "/deployments/d1?as_of=-1", OPS)
    check("D16 d1 & as_of=-1 -> 422", st == 422, f"{st} {body}")
    st, body = raw_req("GET", "/summary?as_of=-1", FEED)
    check("summary feed token & as_of=-1 -> 403 (permission first)", st == 403, f"{st} {body}")
    st, body = raw_req("GET", "/summary?as_of=-1", OPS)
    check("summary ops & as_of=-1 -> 422", st == 422, f"{st} {body}")
    st, body = raw_req("GET", "/exposures?as_of=abc", OPS)
    check("exposures as_of=abc -> 422", st == 422, f"{st} {body}")

    m = range_of(raw_req("GET", "/exposures?as_of=999999", OPS)[1])
    check("fresh-fleet floor is 0", m is not None and m[0] == 0, m)

    print("--- W6 import of the stage-2 fixture")
    fixture = json.load(open(sys.argv[2]))
    raw_req("POST", "/_test/reset", body=RESET)
    st, body = raw_req("POST", "/_test/import", body=fixture)
    check("stage-2 fixture imports 200/204", st in (200, 204), f"{st} {str(body)[:200]}")
    m = range_of(raw_req("GET", "/exposures?as_of=999999", "ops-tok")[1])
    check("import sets a floor above 0 (stage-2 history)", m is not None and m[0] > 0, m)
    if m is not None:
        floor = m[0]
        st, body = raw_req("GET", f"/exposures?as_of={floor - 1}", "ops-tok")
        check(f"W6 as_of={floor - 1} below floor -> 422", st == 422, f"{st} {body}")
        st, body = raw_req("GET", f"/exposures?as_of={floor}", "ops-tok")
        check(f"W6 as_of={floor} at floor -> 200", st == 200, f"{st} {body}")

    n_ok = sum(RESULTS)
    print(f"{n_ok}/{len(RESULTS)} PASS")
    return 0 if n_ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
