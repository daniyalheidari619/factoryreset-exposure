#!/usr/bin/env python3
"""W7 (V10) world_3 largest() 180-day latency corpus and RA5 kill -9 with as_of byte comparison.

Usage: probe_w7_ra5.py <image> <host-data-dir> <challenge test dir> <measure dir> <profile> <seed>
  <challenge test dir>  .../starfield-buildathon-2026/challenges/exposure/test
  <measure dir>         .../band-work/run/measure (for measure3._track_plan_timing)
  Run with the starfield .venv python (world_1 uses httpx).

Container A: volume <data>/a at /data, port 18980, --cpus 2 --memory 3g. The world_3 quarter for
<profile> at largest() sizes is played through the service (every POST /plans is timed).
Before SIGKILL, raw bytes are captured for every as_of day 0..179 on /exposures (limit 500),
/summary and /deployments/{id} for the first and last deployment ids. Then `docker kill -s KILL A`,
`docker start A` on the same volume, and every capture is compared byte for byte.
Latency: worst-case as_of reads at day 0, mid-history and last day; /exposures?limit=500; export
of A (quiet) and import into container B (fresh volume <data>/b, port 18981).
Exit 0 only if every byte comparison matches and every latency limit holds.
Stdlib plus httpx (via the world module). Docker CLI.
"""
import copy
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

IMAGE, DATA, TEST_DIR, MEASURE_DIR, PROFILE, SEED = (
    sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], int(sys.argv[6]))
sys.path.insert(0, TEST_DIR)
sys.path.insert(0, MEASURE_DIR)
import world_3 as sim  # noqa: E402
import measure3  # noqa: E402

A, B = "w7-a", "w7-b"
BASE_A, BASE_B = "http://127.0.0.1:18980", "http://127.0.0.1:18981"
FAILS = []
LIMIT_READ, LIMIT_IMPORT, LIMIT_EXPORT, LIMIT_PLAN = 1.0, 10.0, 1.0, 1.0
TIMES = {}


def sh(*args):
    return subprocess.run(args, capture_output=True, text=True)


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{str(detail)[:300]}]"), flush=True)
    if not cond:
        FAILS.append(name)


def raw(base, method, path, token=None, body=None, data=None, timeout=30):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = data if data is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(base + path, data=payload, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def timed_read(base, path, token, bucket):
    started = time.perf_counter()
    st, body = raw(base, "GET", path, token)
    elapsed = time.perf_counter() - started
    TIMES[bucket] = max(TIMES.get(bucket, 0.0), elapsed)
    return st, body


def wait_health(base):
    for _ in range(300):
        try:
            if raw(base, "GET", "/health")[0] == 200:
                return True
        except OSError:
            pass
        time.sleep(0.1)
    return False


def run_container(name, port, volume):
    sh("docker", "rm", "-f", name)
    r = sh("docker", "run", "-d", "--name", name, "--cpus", "2", "--memory", "3g",
           "-p", f"{port}:8080", "-v", volume, "-e", "PORT=8080", IMAGE)
    return r.returncode == 0


def reads_plan(days, deployment_ids, ops):
    plan = []
    for d in range(days):
        plan.append(("/exposures?as_of=%d&limit=500" % d, ops))
        plan.append(("/summary?as_of=%d" % d, ops))
        for dep in deployment_ids:
            plan.append(("/deployments/%s?as_of=%d" % (dep, d), ops))
    return plan


def capture(base, plan):
    out = {}
    for path, tok in plan:
        st, body = timed_read(base, path, tok, "read:" + path.split("?")[0].split("/")[1])
        out[path] = (st, body)
    return out


def main():
    os.makedirs(os.path.join(DATA, "a"), exist_ok=True)
    os.makedirs(os.path.join(DATA, "b"), exist_ok=True)
    check("container A started", run_container(A, 18980, f"{DATA}/a:/data"))
    check("container A healthy", wait_health(BASE_A))

    sizes = sim.largest(PROFILE)
    quarter = sim.make_quarter(SEED, profile=PROFILE, **sizes)
    days = len(quarter["days"])
    check("corpus is 180 days", days == 180, days)

    client = sim.Http(BASE_A, limit=1.0)
    plan_seconds = measure3._track_plan_timing(client)
    world = sim.World(copy.deepcopy(quarter), client, stage=3)
    try:
        result = world.play()
        sim.audit(world)
        check("world_3 %s seed %d played and audited" % (PROFILE, SEED), True)
    except Exception as exc:  # noqa: BLE001 - recorded as a failure
        check("world_3 %s seed %d played and audited" % (PROFILE, SEED), False, exc)
        return finish()
    client.close()
    TIMES["plan_max"] = max(plan_seconds, default=0.0)
    check("POST /plans max under 1 s (%s)" % PROFILE, TIMES["plan_max"] < LIMIT_PLAN, TIMES["plan_max"])
    print("loss", result.loss, "days", result.days, "plan_max %.4f" % TIMES["plan_max"])

    ops = world.ops
    dep_ids = sorted(world.deployments)
    sample = [dep_ids[0], dep_ids[-1]]
    plan = reads_plan(days, sample, ops)
    before = capture(BASE_A, plan)
    check("pre-kill captures all 200", all(st == 200 for st, _ in before.values()),
          [p for p, (st, _) in before.items() if st != 200][:3])

    export_started = time.perf_counter()
    st, export_bytes = raw(BASE_A, "GET", "/_test/export", ops, timeout=60)
    TIMES["export"] = time.perf_counter() - export_started
    check("export A 200", st == 200, st)
    check("export A under 1 s (quiet)", TIMES["export"] < LIMIT_EXPORT, TIMES["export"])

    r = sh("docker", "kill", "-s", "KILL", A)
    check("docker kill -s KILL A after last plan day", r.returncode == 0, r.stderr)
    r = sh("docker", "start", A)
    check("docker start A", r.returncode == 0, r.stderr)
    check("container A healthy after kill -9", wait_health(BASE_A))

    after = capture(BASE_A, plan)
    mismatches = [p for p in plan if after[p[0]] != before[p[0]]]
    check("RA5 as_of reads byte-identical after kill -9 (%d reads)" % len(plan),
          not mismatches, mismatches[:3])

    check("container B started", run_container(B, 18981, f"{DATA}/b:/data"))
    check("container B healthy", wait_health(BASE_B))
    import_started = time.perf_counter()
    st, body = raw(BASE_B, "POST", "/_test/import", data=export_bytes, timeout=60)
    TIMES["import"] = time.perf_counter() - import_started
    check("import into B 204/200", st in (200, 204), f"{st} {body[:200]}")
    check("import under 10 s", TIMES["import"] < LIMIT_IMPORT, TIMES["import"])

    imported = capture(BASE_B, plan)
    diff = [p for p in plan if imported[p[0]] != before[p[0]]]
    check("imported B as_of reads byte-identical to A (%d reads)" % len(plan), not diff, diff[:3])

    worst = {}
    for label, path in (
        ("exposures day 0 limit 500", "/exposures?as_of=0&limit=500"),
        ("exposures mid limit 500", "/exposures?as_of=90&limit=500"),
        ("exposures last limit 500", "/exposures?as_of=%d&limit=500" % (days - 1)),
        ("summary day 0", "/summary?as_of=0"),
        ("summary mid", "/summary?as_of=90"),
        ("deployment day 0", "/deployments/%s?as_of=0" % dep_ids[0]),
        ("deployment mid", "/deployments/%s?as_of=90" % dep_ids[0]),
    ):
        samples = []
        for _ in range(5):
            started = time.perf_counter()
            st, _ = raw(BASE_A, "GET", path, ops)
            samples.append(time.perf_counter() - started)
            check("read %s 200" % label, st == 200, st) if st != 200 else None
        worst[label] = max(samples)
        check("latency %s < 1 s" % label, worst[label] < LIMIT_READ, worst[label])

    print("W7 %s seed %d worst read %.4f s, plan max %.4f s, export %.4f s, import %.4f s" % (
        PROFILE, SEED, max(worst.values()), TIMES["plan_max"], TIMES["export"], TIMES["import"]))
    return finish()


def finish():
    for name in (A, B):
        sh("docker", "rm", "-f", name)
    print("TOTAL fails=%d" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
