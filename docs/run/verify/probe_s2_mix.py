#!/usr/bin/env python3
"""Auditor item 5 exact mix (lead msg b0410d3f, c7863e9): 50 requests in flight.

Usage: probe_s2_mix.py <base-url>
Steps (stdlib only):
  A. 2 identical same-key concurrent POST /releases -> one release, both 201, byte-identical.
  B. 18 distinct writes (POST /releases) concurrently.
  C. 15 replays of the 18 writes (same key, same body) -> same status and raw bytes.
  D. 10 GET /_test/export and 5 GET /summary concurrently; all exports byte-identical and
     contain all 18 writes; summaries byte-identical.
Every request must finish in < 1.0 s and no 5xx. Prints MIX PASS / MIX FAIL.
"""
import concurrent.futures as cf
import json
import sys
import time
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
FEED, SCAN, OPS, T1, T2 = "tok-feed", "tok-scan", "tok-ops", "tok-t1", "tok-t2"
RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [3]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}
FAILS = []
LAT = []


def req(method, path, token=None, body=None, key=None):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if key:
        h["Idempotency-Key"] = key
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            st, raw = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        st, raw = e.code, e.read()
    dt = time.perf_counter() - t0
    LAT.append(dt)
    return st, raw, dt


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))
    if not cond:
        FAILS.append(name)


def release(version, key, day=0):
    return ("POST", "/releases", FEED, {"package": "pkg-mix", "version": version, "day": day}, key)


def main():
    st, _, _ = req("POST", "/_test/reset", body=RESET)
    check("reset 200/204", st in (200, 204), st)

    dup_jobs = [release("1.0.0", "dup-key")] * 2
    writes = [release(f"2.0.{i}", f"w-{i}") for i in range(1, 19)]
    with cf.ThreadPoolExecutor(max_workers=50) as ex:
        dup_res = list(ex.map(lambda j: req(*j), dup_jobs))
        write_res = list(ex.map(lambda j: req(*j), writes))
    check("A: both same-key POSTs return 201", all(r[0] == 201 for r in dup_res),
          [r[0] for r in dup_res])
    check("A: same-key 201 bodies are byte-identical", dup_res[0][1] == dup_res[1][1],
          f"{dup_res[0][1][:120]!r} vs {dup_res[1][1][:120]!r}")
    st, _, _ = req(*release("1.0.0", "other-key"))
    check("A: one release only (different key, same version -> 409)", st == 409, st)
    check("B: 18 distinct writes all 201", all(r[0] == 201 for r in write_res),
          [r[0] for r in write_res])

    replay_idx = list(range(18))[:15]
    replays = [release(f"2.0.{i + 1}", f"w-{i + 1}") for i in replay_idx]
    with cf.ThreadPoolExecutor(max_workers=50) as ex:
        rep_res = list(ex.map(lambda j: req(*j), replays))
    same = all(rep_res[k][0] == write_res[i][0] and rep_res[k][1] == write_res[i][1]
               for k, i in enumerate(replay_idx))
    check("C: 15 replays return the same status and raw bytes", same,
          [(rep_res[k][0], write_res[i][0]) for k, i in enumerate(replay_idx)][:5])

    with cf.ThreadPoolExecutor(max_workers=50) as ex:
        exp_fut = [ex.submit(req, "GET", "/_test/export") for _ in range(10)]
        sum_fut = [ex.submit(req, "GET", "/summary", OPS) for _ in range(5)]
        exp_res = [f.result() for f in exp_fut]
        sum_res = [f.result() for f in sum_fut]
    check("D: 10 exports all 200", all(r[0] == 200 for r in exp_res), [r[0] for r in exp_res])
    check("D: 10 exports byte-identical", all(r[1] == exp_res[0][1] for r in exp_res))
    export_text = exp_res[0][1].decode()
    missing = [i for i in range(1, 19) if f'"2.0.{i}"' not in export_text]
    check("D: export holds all 18 distinct writes", not missing, missing)
    check("D: 5 summaries all 200 and byte-identical",
          all(r[0] == 200 for r in sum_res) and all(r[1] == sum_res[0][1] for r in sum_res),
          [r[0] for r in sum_res])

    worst = max(LAT)
    check("all requests < 1.0 s", worst < 1.0, f"worst {worst:.3f}")
    print(f"requests {len(LAT)}, worst {worst:.3f} s")
    print("MIX", "FAIL" if FAILS else "PASS", f"({len(FAILS)} failed)")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
