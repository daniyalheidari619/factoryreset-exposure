#!/usr/bin/env python3
"""Gate 3 input: record raw stage-1 (s1-final) response bytes, rotate the feed token, export.

Usage: probe_s1_record.py <stage-1 base url> <out-dir>
Writes <out-dir>/export.json (raw GET /_test/export bytes) and <out-dir>/requests.json (list of
{method, path, token, key, body, status, response}) in the format probe_s2_import.py reads.
Stdlib only.
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
OUT = sys.argv[2]
FEED, SCAN, OPS, T1, T2 = "feed-tok", "scan-tok", "ops-tok", "tok-t1", "tok-t2"
RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [3]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}
TOKEN_NAME = {FEED: "feed-tok", SCAN: "scan-tok", OPS: "ops-tok", T1: "tok-t1", T2: "tok-t2"}
RECORDS = []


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
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def rec(method, path, token, body, key):
    st, txt = raw_req(method, path, token, body, key)
    RECORDS.append({"method": method, "path": path, "token": TOKEN_NAME.get(token, token),
                    "key": key, "body": body, "status": st, "response": txt.decode("utf-8")})
    print(f"{st} {method} {path} key={key}")
    return st, txt


def main():
    os.makedirs(OUT, exist_ok=True)
    st, _ = raw_req("POST", "/_test/reset", body=RESET)
    assert st == 204, st
    rec("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 1}, "r1")
    rec("POST", "/releases", FEED, {"package": "libz", "version": "2.0.0", "day": 1}, "r2")
    rec("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 1}, "r3-dup")
    rec("POST", "/advisories", FEED, {"advisory_id": "A1", "package": "libz",
        "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}], "severity": 75, "likelihood": 120, "day": 2}, "a1")
    rec("POST", "/deployments/d1/scans", SCAN, {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]}, "s1")
    rec("POST", "/deployments/d1/scans", SCAN, {"day": 2, "packages": [{"package": "libz", "version": "9.9.9"}]}, "s-unk")
    rec("POST", "/deployments/d1/changes", OPS, {"day": 3, "criticality": 4}, "c1")
    rec("POST", "/plans", OPS, {"day": 3, "slots": 2}, "p1")
    rec("POST", "/tokens", OPS, {"role": "feed", "token": "feed-tok-2", "day": 4}, "t1")
    rec("POST", "/releases", "feed-tok-2", {"package": "libz", "version": "3.0.0", "day": 4}, "r4")
    rec("POST", "/advisories/A1/exploited", "feed-tok-2", {"day": 4}, "e1")
    rec("POST", "/plans", OPS, {"day": 5, "slots": 2}, "p2")
    st, export = raw_req("GET", "/_test/export")
    assert st == 200, st
    open(os.path.join(OUT, "export.json"), "wb").write(export)
    json.dump(RECORDS, open(os.path.join(OUT, "requests.json"), "w"), indent=1)
    print(f"recorded {len(RECORDS)} requests, export {len(export)} bytes")


if __name__ == "__main__":
    main()
