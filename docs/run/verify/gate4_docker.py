#!/usr/bin/env python3
"""Gate 4 (c7863e9): kill -9 restart in Docker, stored-refusal replay (B6), second-container
export/import with byte-identical re-export.

Usage: gate4_docker.py <image> <host-data-dir>
Container A: volume <host-data-dir>/a mounted at /data, port 18990. SIGKILL via `docker kill -s KILL`,
then `docker start` on the same volume. Container B: fresh volume <host-data-dir>/b, port 18991,
receives container A's export through POST /_test/import. Stdlib + docker CLI only.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

IMAGE, DATA = sys.argv[1], sys.argv[2]
FEED, SCAN, OPS, T1, T2 = "tok-feed", "tok-scan", "tok-ops", "tok-t1", "tok-t2"
FEED2 = "tok-feed2"
FAILS = []
A, B = "g4-a", "g4-b"
BASE_A, BASE_B = "http://127.0.0.1:18990", "http://127.0.0.1:18991"
RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [0, 1, 2, 3, 4, 5, 6]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}
YANK = {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 9}


def sh(*args):
    return subprocess.run(args, capture_output=True, text=True)


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"), flush=True)
    if not cond:
        FAILS.append(name)


def raw(base, method, path, token=None, body=None, key=None, data=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["Idempotency-Key"] = key
    payload = data if data is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(base + path, data=payload, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except OSError as e:
        return 0, str(e).encode()


def code_of(body):
    try:
        return json.loads(body)["error"]["code"]
    except Exception:
        return None


def wait_health(base):
    for _ in range(200):
        if raw(base, "GET", "/health")[0] == 200:
            return True
        time.sleep(0.1)
    return False


def run_container(name, port, volume):
    sh("docker", "rm", "-f", name)
    r = sh("docker", "run", "-d", "--name", name, "-p", f"{port}:8080", "-v", volume,
           "-e", "PORT=8080", IMAGE)
    return r.returncode == 0


def main():
    os.makedirs(os.path.join(DATA, "a"), exist_ok=True)
    os.makedirs(os.path.join(DATA, "b"), exist_ok=True)
    check("container A started", run_container(A, 18990, f"{DATA}/a:/data"))
    check("container A healthy", wait_health(BASE_A))

    st, _ = raw(BASE_A, "POST", "/_test/reset", body=RESET)
    check("reset 204", st == 204, st)
    st1, b1 = raw(BASE_A, "POST", "/yanks", FEED, YANK, "Y1")
    check("Y1 yank before release -> 409 unknown_release", st1 == 409 and code_of(b1) == "unknown_release",
          f"status={st1} body={b1[:160]}")
    st, b = raw(BASE_A, "POST", "/tokens", OPS, {"role": "feed", "token": FEED2, "day": 8}, "rot1")
    check("rot1 rotates feed token", st in (200, 201), f"status={st} body={b[:160]}")
    st, b = raw(BASE_A, "POST", "/releases", FEED2,
                {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 8}, "rel1")
    check("rel1 with new token -> 201", st == 201, f"status={st} body={b[:160]}")

    r = sh("docker", "kill", "-s", "KILL", A)
    check("docker kill -s KILL on container A", r.returncode == 0, r.stderr)
    r = sh("docker", "start", A)
    check("docker start A after SIGKILL", r.returncode == 0, r.stderr)
    check("container A healthy after kill -9", wait_health(BASE_A))

    st2, b2 = raw(BASE_A, "POST", "/yanks", FEED2, YANK, "Y1")
    check("Y1 replay after kill -9: same status", st2 == st1, f"{st2} vs {st1}")
    check("Y1 replay after kill -9: raw bytes identical", b2 == b1, f"{b2[:160]} vs {b1[:160]}")
    st, b = raw(BASE_A, "POST", "/yanks", FEED, YANK, "Y1-old")
    check("old feed token -> 401", st == 401, f"status={st} body={b[:160]}")
    st, b = raw(BASE_A, "GET", "/summary", token=OPS)
    check("summary day 8 after restart", st == 200 and json.loads(b).get("day") == 8, b[:160])
    st, b = raw(BASE_A, "POST", "/releases", FEED2, {"package": "libz", "version": "1.0.0", "day": 8}, "X")
    check("X plain libz 1.0.0 -> 201", st == 201, f"status={st} body={b[:160]}")
    st, b = raw(BASE_A, "POST", "/yanks", FEED2, {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 8}, "X")
    check("X reused on /yanks -> 409 idempotency_key_reuse",
          st == 409 and code_of(b) == "idempotency_key_reuse", f"status={st} body={b[:160]}")
    st, b = raw(BASE_A, "POST", "/releases", FEED2, {"package": "libz", "version": "1.0.1", "day": 8}, "X")
    check("X with changed body -> 409", st == 409, f"status={st} body={b[:160]}")
    st, b = raw(BASE_A, "GET", "/summary", token=OPS)
    check("no second effect: summary day still 8", st == 200 and json.loads(b).get("day") == 8, b[:160])

    st, exp_a = raw(BASE_A, "GET", "/_test/export", token=None)
    check("export A 200", st == 200, st)

    check("container B started", run_container(B, 18991, f"{DATA}/b:/data"))
    check("container B healthy", wait_health(BASE_B))
    st, b = raw(BASE_B, "POST", "/_test/import", data=exp_a)
    check("import export A into container B -> 204", st == 204, f"status={st} body={b[:160]}")
    st, b = raw(BASE_B, "POST", "/yanks", FEED2, YANK, "Y1")
    check("Y1 replay in container B: same status", st == st1, f"{st} vs {st1}")
    check("Y1 replay in container B: raw bytes identical", b == b1, f"{b[:160]} vs {b1[:160]}")
    st, exp_b = raw(BASE_B, "GET", "/_test/export")
    check("re-export B byte-identical to export A", st == 200 and exp_b == exp_a,
          f"len {len(exp_b)} vs {len(exp_a)}")

    for name in (A, B):
        sh("docker", "rm", "-f", name)
    print("FAILS:", len(FAILS))
    print("GATE4 PASS" if not FAILS else "GATE4 FAIL")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
