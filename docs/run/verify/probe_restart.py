#!/usr/bin/env python3
"""kill -9 restart probe (R9, R31). Usage: probe_restart.py <base-url> <container-name>

Writes state, records every response, kills the container with SIGKILL, starts it again,
waits for /health, then checks that every response sent before the kill is still true:
GETs return the same state and an idempotent replay returns the first response.
Stdlib + the docker CLI. Run only when the machine is free.
"""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
CONTAINER = sys.argv[2]
FEED, SCAN, OPS, T1 = "tok-feed", "tok-scan", "tok-ops", "tok-t1"
FAILS = []


def req(method, path, token=None, body=None, key=None):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if key:
        h["Idempotency-Key"] = key
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            t = resp.read().decode()
            return resp.status, (json.loads(t) if t else None)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "null")


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))
    if not cond:
        FAILS.append(name)


def wait_health(limit=60):
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            if req("GET", "/health")[0] == 200:
                return time.time() - t0
        except Exception:
            pass
        time.sleep(0.2)
    return None


def main():
    print(req("POST", "/_test/reset", body={
        "teams": [{"team_id": "t1", "token": T1}],
        "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}],
        "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS})[0])
    sent = []
    steps = [
        ("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}, "kr1"),
        ("POST", "/releases", FEED, {"package": "libz", "version": "1.2.0", "day": 0}, "kr2"),
        ("POST", "/advisories", FEED, {"advisory_id": "A1", "package": "libz",
         "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": 75, "likelihood": 1, "day": 1}, "kr3"),
        ("POST", "/deployments/d1/scans", SCAN, {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]}, "kr4"),
        ("POST", "/plans", OPS, {"day": 3, "slots": 3}, "kr5"),
        ("POST", "/advisories/A1/exploited", FEED, {"day": 4}, "kr6"),
    ]
    for m, p, tok, b, k in steps:
        st, body = req(m, p, tok, b, k)
        sent.append((m, p, tok, b, k, st, body))
        print(f"  {m} {p} -> {st}")
    snap_before = {
        "summary": req("GET", "/summary", OPS),
        "exposures": req("GET", "/exposures", OPS),
        "deployment": req("GET", "/deployments/d1", OPS),
    }
    subprocess.run(["docker", "kill", "-s", "KILL", CONTAINER], check=True)
    subprocess.run(["docker", "start", CONTAINER], check=True, capture_output=True)
    took = wait_health()
    check("R14/R7 healthy after kill -9 + start within 60 s", took is not None, f"took={took}")
    if took is None:
        sys.exit(1)
    print(f"  healthy after {took:.2f} s")
    for name, want in snap_before.items():
        path = {"summary": "/summary", "exposures": "/exposures", "deployment": "/deployments/d1"}[name]
        got = req("GET", path, OPS)
        check(f"R9 state survives kill -9: GET {path}", got == want, f"before={want} after={got}")
    for m, p, tok, b, k, st, body in sent:
        got = req(m, p, tok, b, k)
        check(f"R31/R9 replay after kill -9 returns first response: {p} key={k}", got == (st, body),
              f"first={st} {body} replay={got}")
    check("R9 no state change on replay", req("GET", "/summary", OPS) == snap_before["summary"], "")
    print("RESTART", "PASS" if not FAILS else f"FAIL {len(FAILS)}")
    sys.exit(0 if not FAILS else 1)


if __name__ == "__main__":
    main()
