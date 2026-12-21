#!/usr/bin/env python3
"""Auditor item 2 (c90d3e8 gate): stored refusal after token rotation and kill -9 (B6, R37, D5).

Usage: probe_s2_b6.py <stage-2 tree> <port> <data-dir>
Starts the service itself, SIGKILLs it, restarts it on the same data dir. Stdlib only.
"""
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

TREE, PORT, DATA = sys.argv[1], sys.argv[2], sys.argv[3]
BASE = f"http://127.0.0.1:{PORT}"
FEED, OPS, SCAN, T1, T2 = "tok-feed", "tok-ops", "tok-scan", "tok-t1", "tok-t2"
FEED2 = "tok-feed2"
FAILS = []
proc = None


def start():
    global proc
    env = dict(os.environ, PORT=PORT, DATA_DIR=DATA, PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.Popen([sys.executable, "-m", "exposure"], cwd=TREE, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            if raw("GET", "/health")[0] == 200:
                return
        except Exception:
            pass
        time.sleep(0.1)
    raise SystemExit("server did not start")


def raw(method, path, token=None, body=None, key=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["Idempotency-Key"] = key
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))
    if not cond:
        FAILS.append(name)


def code_of(body):
    try:
        return json.loads(body)["error"]["code"]
    except Exception:
        return None


RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [0, 1, 2, 3, 4, 5, 6]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}
YANK = {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 9}


def main():
    start()
    st, _ = raw("POST", "/_test/reset", body=RESET)
    check("reset 204", st == 204, f"status={st}")
    st1, b1 = raw("POST", "/yanks", FEED, YANK, "Y1")
    check("Y1 yank before release -> 409 unknown_release", st1 == 409 and code_of(b1) == "unknown_release",
          f"status={st1} body={b1[:160]}")
    st, b = raw("GET", "/summary", OPS)
    check("summary day stays 0 after refused yank", st == 200 and json.loads(b).get("day") == 0, b[:160])
    st, b = raw("POST", "/tokens", OPS, {"role": "feed", "token": FEED2, "day": 8}, "rot1")
    check("rot1 rotates feed token -> 2xx", st in (200, 201), f"status={st} body={b[:160]}")
    st, b = raw("POST", "/releases", FEED2, {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 8}, "rel1")
    check("rel1 heron libz 2.0 day 8 with new token -> 201", st == 201, f"status={st} body={b[:160]}")

    proc.send_signal(signal.SIGKILL)
    proc.wait()
    start()

    st2, b2 = raw("POST", "/yanks", FEED2, YANK, "Y1")
    check("Y1 replay after kill -9 with new feed token: same status", st2 == st1, f"{st2} vs {st1}")
    check("Y1 replay: raw bytes identical to original refusal", b2 == b1, f"{b2[:160]} vs {b1[:160]}")
    st, b = raw("POST", "/yanks", FEED, YANK, "Y1-old")
    check("old feed token -> 401", st == 401, f"status={st} body={b[:160]}")
    st, b = raw("GET", "/summary", OPS)
    check("summary day 8 after restart", st == 200 and json.loads(b).get("day") == 8, b[:160])
    st, b = raw("POST", "/releases", FEED2, {"package": "libz", "version": "1.0.0", "day": 8}, "X")
    check("X plain libz 1.0.0 day 8 -> 201", st == 201, f"status={st} body={b[:160]}")
    st, b = raw("POST", "/yanks", FEED2, {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 8}, "X")
    check("X reused on /yanks (same body shape) -> 409 idempotency_key_reuse",
          st == 409 and code_of(b) == "idempotency_key_reuse", f"status={st} body={b[:160]}")
    st, b = raw("POST", "/releases", FEED2, {"package": "libz", "version": "1.0.1", "day": 8}, "X")
    check("X with changed body on /releases -> 409", st == 409, f"status={st} body={b[:160]}")
    st, b = raw("GET", "/summary", OPS)
    check("no second effect: summary day still 8", st == 200 and json.loads(b).get("day") == 8, b[:160])
    st, b = raw("POST", "/yanks", FEED2, {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 8}, "Y2")
    check("heron libz 2.0 was not yanked by refused Y1 (fresh yank -> 200)", st == 200, f"status={st} body={b[:160]}")


try:
    main()
finally:
    if proc and proc.poll() is None:
        proc.kill()
        proc.wait()
print("FAILS:", len(FAILS))
print("B6 PASS" if not FAILS else "B6 FAIL")
sys.exit(1 if FAILS else 0)
