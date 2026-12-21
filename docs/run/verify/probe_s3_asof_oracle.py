#!/usr/bin/env python3
"""RA1 as_of fidelity oracle (WI-3.3): as_of=d must equal a live read after replaying the
accepted history up to day d, for every d in DAYS. Usage: probe_s3_asof_oracle.py <base>
Exit 0 only if every day matches. Stdlib only.
"""
import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
FEED, SCAN, OPS = "tok-feed", "tok-scan", "tok-ops"
RESET = {
    "teams": [{"team_id": "t1", "token": "tok-t1"}, {"team_id": "t2", "token": "tok-t2"}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [3]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}
DAYS = list(range(0, 13)) + [19, 20, 29, 30, 31, 34, 35, 36, 60, 95, 96, 150, 199, 200]
KEY = [0]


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


def post(path, token, body):
    KEY[0] += 1
    return raw_req("POST", path, token, body, f"orc-{KEY[0]}")


def events():
    """(day, action) in accepted order: non-decreasing days."""
    rel = [(0, lambda v=v: post("/releases", FEED, {"package": "libz", "version": v, "day": 0}))
           for v in ("1.0.0", "1.1.0", "1.2.0")]
    scan = lambda dep, day, v: (day, lambda: post(f"/deployments/{dep}/scans", SCAN, {
        "day": day, "packages": [{"package": "libz", "version": v}]}))
    adv = (5, lambda: post("/advisories", FEED, {
        "advisory_id": "A1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
        "severity": 60, "likelihood": 100, "day": 5}))
    ex = (7, lambda: post("/advisories/A1/exploited", FEED, {"day": 7}))
    chg = (10, lambda: post("/deployments/d1/changes", OPS, {"day": 10, "criticality": 1}))
    rest = [scan("d1", 2, "1.0.0"), scan("d2", 2, "1.0.0"), adv, ex, chg,
            scan("d1", 12, "1.2.0"), scan("d2", 200, "1.0.0")]
    return rel + rest


def replay(upto):
    raw_req("POST", "/_test/reset", body=RESET)
    for day, act in events():
        if day <= upto:
            st, body = act()
            if st not in (200, 201):
                return f"replay day {day} -> {st} {body}"
    st, body = post("/deployments/d2/scans", SCAN, {"day": upto, "packages": [{"package": "libz", "version": "1.0.0"}]})
    if st != 200:
        return f"tick day {upto} -> {st} {body}"
    return None


def snapshot(as_of=None):
    q = "" if as_of is None else f"?as_of={as_of}"
    out = []
    for path in (f"/exposures{q}", f"/deployments/d1{q}"):
        st, body = raw_req("GET", path, OPS)
        out.append((st, body))
    return out


def main():
    raw_req("POST", "/_test/reset", body=RESET)
    for day, act in events():
        st, body = act()
        if st not in (200, 201):
            print(f"FAIL full history day {day} -> {st} {body}")
            return 1
    full = {d: snapshot(d) for d in DAYS}

    bad = 0
    for d in DAYS:
        err = replay(d)
        if err:
            print(f"FAIL d={d} {err}")
            bad += 1
            continue
        live = snapshot()
        if live != full[d]:
            bad += 1
            print(f"FAIL d={d} as_of != live replay")
            print("  as_of:", json.dumps(full[d])[:400])
            print("  live: ", json.dumps(live)[:400])
        else:
            print(f"PASS d={d}")
    print(f"{len(DAYS) - bad}/{len(DAYS)} days match")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
