#!/usr/bin/env python3
"""Seed a stage-2 service for the dashboard browser check (WI-2.3 / T16).

Usage: seed_dashboard.py <base>
60 deployments of team t1, four ecosystems, exploited and overdue exposures, more than 50 rows.
Stdlib only.
"""
import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
FEED, SCAN, OPS, T1 = "tok-feed", "tok-scan", "tok-ops", "tok-t1"
N = 60
DEPS = [f"d{i:02d}" for i in range(1, N + 1)]
SCANNED = [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"},
           {"ecosystem": "wren", "package": "libz", "version": "1.0.0"},
           {"ecosystem": "heron", "package": "libz", "version": "1.0"},
           {"ecosystem": "crane", "package": "libz", "version": "1.0"}]


def req(method, path, token=None, body=None, key=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["Idempotency-Key"] = key
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            t = resp.read().decode()
            return resp.status, (json.loads(t) if t else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def main():
    reset = {
        "teams": [{"team_id": "t1", "token": T1}],
        "deployments": [{"deployment_id": d, "team_id": "t1", "criticality": 3, "windows": [0]} for d in DEPS],
        "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
    }
    fails = []
    st, _ = req("POST", "/_test/reset", body=reset)
    if st not in (200, 204):
        fails.append(f"reset {st}")
    n = 0

    def go(method, path, token, body):
        nonlocal n
        n += 1
        st, b = req(method, path, token, body, key=f"seed-{n}")
        if st not in (200, 201):
            fails.append(f"{path} {st} {b}")

    for eco, ver in [("plain", "1.0.0"), ("plain", "1.2.0"), ("wren", "1.0.0"), ("wren", "2.0.0"),
                     ("heron", "1.0"), ("heron", "2.0"), ("crane", "1.0"), ("crane", "2.0")]:
        go("POST", "/releases", FEED, {"ecosystem": eco, "package": "libz", "version": ver, "day": 0})
    advisories = [("A1", "plain", "1.0.0", "1.2.0", 75), ("A2", "wren", "1.0.0", "2.0.0", 50),
                  ("A3", "heron", "1.0", "2.0", 90), ("A4", "crane", "1.0", "2.0", 20)]
    for adv, eco, lo, hi, sev in advisories:
        go("POST", "/advisories", FEED, {"advisory_id": adv, "ecosystem": eco, "package": "libz",
                                         "ranges": [{"introduced": lo, "fixed": hi}], "severity": sev,
                                         "likelihood": 100, "day": 1})
    for d in DEPS:
        go("POST", f"/deployments/{d}/scans", SCAN, {"day": 2, "packages": SCANNED})
    go("POST", "/advisories/A3/exploited", FEED, {"day": 4})
    go("POST", "/deployments/d01/scans", SCAN, {"day": 40, "packages": SCANNED})
    print("seed failures:", fails[:5] if fails else "none")
    st, s = req("GET", "/summary", OPS)
    print("summary", st, s)


if __name__ == "__main__":
    main()
