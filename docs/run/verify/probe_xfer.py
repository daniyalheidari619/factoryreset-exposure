#!/usr/bin/env python3
"""R38 transfer probe: export from container A, import into container B (separately started).
Usage: probe_xfer.py <baseA> <baseB>

Both containers must be running from the same image. Writes state into A, exports, resets B,
imports the document into B, then checks B answers exactly as A does and that B's own export
re-imports cleanly into A after a reset (the HMAC key is the same in both containers).
Stdlib only.
"""
import json
import sys
import urllib.error
import urllib.request

A, B = (u.rstrip("/") for u in sys.argv[1:3])
FEED, SCAN, OPS, T1 = "tok-feed", "tok-scan", "tok-ops", "tok-t1"
FAILS = []


def req(base, method, path, token=None, body=None, key=None, raw=None):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if key:
        h["Idempotency-Key"] = key
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(base + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            t = resp.read().decode()
            return resp.status, (json.loads(t) if t else None)
    except urllib.error.HTTPError as e:
        t = e.read().decode()
        return e.code, (json.loads(t) if t else None)


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))
    if not cond:
        FAILS.append(name)


RESET = {"teams": [{"team_id": "t1", "token": T1}],
         "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}],
         "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS}

req(A, "POST", "/_test/reset", body=RESET)
req(A, "POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}, "x1")
req(A, "POST", "/releases", FEED, {"package": "libz", "version": "1.2.0", "day": 0}, "x2")
req(A, "POST", "/advisories", FEED, {"advisory_id": "A1", "package": "libz",
    "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": 75, "likelihood": 1, "day": 1}, "x3")
req(A, "POST", "/deployments/d1/scans", SCAN, {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]}, "x4")
req(A, "POST", "/plans", OPS, {"day": 3, "slots": 2}, "x5")
req(A, "POST", "/advisories/A1/exploited", FEED, {"day": 4}, "x6")

st, doc = req(A, "GET", "/_test/export")
check("R38 export from A is 200 JSON", st == 200 and isinstance(doc, dict), f"{st}")
print("  export top-level keys:", sorted(doc.keys()) if isinstance(doc, dict) else doc)

st, _ = req(B, "POST", "/_test/reset", body=RESET)
st, _ = req(B, "POST", "/_test/import", raw=json.dumps(doc).encode())
check("R38 import of A's export into separately started B -> 204", st == 204, f"{st}")

for path, tok in [("/summary", OPS), ("/exposures", OPS), ("/deployments/d1", OPS), ("/deployments/d1", T1)]:
    a, b = req(A, "GET", path, tok), req(B, "GET", path, tok)
    check(f"R38 B answers GET {path} like A", a == b, f"A={a} B={b}")
check("R38 completed response restored in B (replay x1)",
      req(B, "POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}, "x1")[0] == 201)

st, doc_b = req(B, "GET", "/_test/export")
req(A, "POST", "/_test/reset", body=RESET)
st2, _ = req(A, "POST", "/_test/import", raw=json.dumps(doc_b).encode())
check("R38 B's export re-imports into A (same HMAC key across containers) -> 204", st2 == 204, f"{st2}")
check("R38 round trip A->B->A keeps the state (summary equal)",
      req(A, "GET", "/summary", OPS) == req(B, "GET", "/summary", OPS), "")

tampered = json.dumps(doc).replace('"libz"', '"libx"', 1).encode()
st, _ = req(B, "POST", "/_test/import", raw=tampered)
check("R38 tampered export into B -> 422", st == 422, f"{st}")

print("XFER", "PASS" if not FAILS else f"FAIL {len(FAILS)}")
sys.exit(0 if not FAILS else 1)
