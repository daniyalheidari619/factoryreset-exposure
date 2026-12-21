#!/usr/bin/env python3
"""Auditor probes (msg 2cb588a8) at d2130ab: V8 boundary, V3/V8 via then vs now, V9/W6 stage-2
import floor with a write on the floor day, V9/V8 stage-3 export/import byte identity, V1 range
ordering. Usage: probe_aud5.py <stage3 A> <stage3 B> <stage2 base>
Stdlib only. Exit 0 only if every check passes."""
import json
import sys
import urllib.error
import urllib.request

A, B = sys.argv[1].rstrip("/"), sys.argv[2].rstrip("/")
S2 = sys.argv[3].rstrip("/")
S2_EXPORT = None
FEED, SCAN, OPS = "tok-feed", "tok-scan", "tok-ops"
RESET = {
    "teams": [{"team_id": "t1", "token": "tok-t1"}],
    "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]}],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}
KEY = [0]
fails = 0


def req(base, method, path, token=None, body=None, key=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if key:
        headers["Idempotency-Key"] = key
    data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    r = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def j(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return None


def check(name, ok, detail=""):
    global fails
    fails += 0 if ok else 1
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{str(detail)[:400]}]"))


def nk():
    KEY[0] += 1
    return f"aud5-{KEY[0]}"


def reset(base, extra=None):
    body = dict(RESET)
    if extra:
        body.update(extra)
    st, _ = req(base, "POST", "/_test/reset", body=body)
    assert st in (200, 204), st


def post(base, path, token, body):
    return req(base, "POST", path, token, body, nk())


def release(base, pkg, ver, day, requires=None, eco="wren"):
    body = {"ecosystem": eco, "package": pkg, "version": ver, "day": day}
    if requires is not None:
        body["requires"] = requires
    return post(base, "/releases", FEED, body)


def advisory(base, aid, pkg, fixed, day, severity=50, eco="wren"):
    return post(base, "/advisories", FEED, {
        "advisory_id": aid, "ecosystem": eco, "package": pkg,
        "ranges": [{"introduced": None, "fixed": fixed}], "severity": severity, "likelihood": 100, "day": day})


def scan(base, day, pkgs, dep="d1"):
    return post(base, f"/deployments/{dep}/scans", SCAN, {
        "day": day, "packages": [{"ecosystem": "wren", "package": p, "version": v} for p, v in pkgs]})


def read(base, path, tok=OPS):
    st, raw = req(base, "GET", path, tok)
    return st, raw, j(raw)


def exp_rows(base, as_of, dep="d1"):
    st, raw, body = read(base, f"/exposures?as_of={as_of}")
    if st != 200:
        return st, None
    return st, [r for r in body["exposures"] if r.get("deployment_id") == dep]


# 1. V8 end-of-day boundary, several requests on one day
def probe1():
    print("--- probe 1: V8 end-of-day boundary")
    reset(A, {"deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 2, "windows": [0, 1, 2, 3, 4, 5, 6]}]})
    release(A, "libz", "1.0.0", 0)
    release(A, "libz", "1.1.0", 0)
    check("p1 scan day 1 libz 1.0.0", scan(A, 1, [("libz", "1.0.0")])[0] == 200)
    check("p1 advisory A1 day 1", advisory(A, "A1", "libz", "1.1.0", 1, severity=50)[0] == 201)
    check("p1 scan day 5 libz 1.1.0", scan(A, 5, [("libz", "1.1.0")])[0] == 200)
    st, _ = post(A, "/deployments/d1/changes", OPS, {"day": 5, "criticality": 5})
    check("p1 criticality change day 5", st == 200, st)
    st, body = post(A, "/advisories", FEED, {"advisory_id": "A1", "ecosystem": "wren", "package": "libz",
                                              "ranges": [{"introduced": None, "fixed": "1.1.0"}],
                                              "severity": 50, "likelihood": 100, "day": 9})
    check("p1 duplicate advisory day 9 refused", st >= 400, st)

    st, rows = exp_rows(A, 4)
    hits = [r for r in rows or [] if r["advisory_id"] == "A1"]
    check("p1 as_of=4 exposures: A1 open, version 1.0.0", st == 200 and len(hits) == 1 and hits[0]["version"] == "1.0.0", rows)
    st, raw, body = read(A, "/deployments/d1?as_of=4")
    dep = (body or {}).get("deployment", {})
    check("p1 as_of=4 deployment criticality 2 last_scan_day 1",
          st == 200 and dep.get("criticality") == 2 and dep.get("last_scan_day") == 1, body)
    st, raw, body = read(A, "/summary?as_of=4")
    check("p1 as_of=4 summary risk 100", st == 200 and body.get("risk") == 100, body)
    print("   as_of=4 summary:", body)

    st, rows = exp_rows(A, 5)
    check("p1 as_of=5 exposures empty", st == 200 and rows == [], rows)
    st, raw, body = read(A, "/deployments/d1?as_of=5")
    dep = (body or {}).get("deployment", {})
    check("p1 as_of=5 deployment criticality 5 last_scan_day 5",
          st == 200 and dep.get("criticality") == 5 and dep.get("last_scan_day") == 5, body)

    st, raw, body = read(A, "/exposures?as_of=9")
    check("p1 as_of=9 -> 422 (refusal did not raise ceiling)", st == 422, f"{st} {raw[:200]}")
    st, raw, body = read(A, "/summary?as_of=9")
    check("p1 summary as_of=9 -> 422", st == 422, st)
    st, raw, body = read(A, "/deployments/d1?as_of=9")
    check("p1 deployment as_of=9 -> 422", st == 422, st)


# 2. V3/V8 via then vs via now
def probe2():
    print("--- probe 2: via then vs via now")
    reset(A)
    release(A, "libz", "1.0.0", 0)
    release(A, "libz", "2.0.0", 0)
    release(A, "app", "1.0.0", 0, requires=[{"package": "libz", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}])
    release(A, "app", "2.0.0", 0)
    check("p2 scan day 1 app 1.0.0 libz 1.0.0", scan(A, 1, [("app", "1.0.0"), ("libz", "1.0.0")])[0] == 200)
    check("p2 advisory A1 libz <2.0.0 day 2", advisory(A, "A1", "libz", "2.0.0", 2)[0] == 201)
    check("p2 scan day 5 app 2.0.0 libz 1.0.0", scan(A, 5, [("app", "2.0.0"), ("libz", "1.0.0")])[0] == 200)
    st, rows = exp_rows(A, 4)
    h4 = [r for r in rows or [] if r["advisory_id"] == "A1"]
    check("p2 as_of=4 libz via [app], opened_day 2, version 1.0.0",
          len(h4) == 1 and h4[0]["via"] == ["app"] and h4[0]["opened_day"] == 2 and h4[0]["version"] == "1.0.0", h4)
    st, rows5 = exp_rows(A, 5)
    h5 = [r for r in rows5 or [] if r["advisory_id"] == "A1"]
    check("p2 as_of=5 same opened_day 2 and version 1.0.0, via [libz]",
          len(h5) == 1 and h5[0]["via"] == ["libz"] and h5[0]["opened_day"] == 2 and h5[0]["version"] == "1.0.0", h5)
    st, now_raw, _ = read(A, "/exposures")
    st, asof5_raw, _ = read(A, "/exposures?as_of=5")
    check("p2 as_of=5 equals live read after day 5 (raw bytes)", st == 200 and asof5_raw == now_raw,
          f"{asof5_raw[:200]!r} vs {now_raw[:200]!r}")


# 3. V9/W6 stage-2 import floor, write on floor day
def make_stage2_export():
    reset(S2)
    post(S2, "/releases", FEED, {"ecosystem": "wren", "package": "libz", "version": "1.0.0", "day": 0})
    post(S2, "/releases", FEED, {"ecosystem": "wren", "package": "libz", "version": "1.1.0", "day": 0})
    post(S2, "/advisories", FEED, {"advisory_id": "A1", "ecosystem": "wren", "package": "libz",
                                    "ranges": [{"introduced": None, "fixed": "1.1.0"}], "severity": 60,
                                    "likelihood": 100, "day": 1})
    post(S2, "/deployments/d1/scans", SCAN, {"day": 1, "packages": [{"ecosystem": "wren", "package": "libz", "version": "1.0.0"}]})
    st, _ = post(S2, "/deployments/d1/scans", SCAN, {"day": 7, "packages": [{"ecosystem": "wren", "package": "libz", "version": "1.0.0"}]})
    assert st == 200, st
    st, raw = req(S2, "GET", "/_test/export", OPS)
    assert st == 200 and raw[:1] == b"{", st
    return raw


def probe3():
    print("--- probe 3: stage-2 import floor and write on floor day")
    reset(A)
    st, raw = req(A, "POST", "/_test/import", body=S2_EXPORT)
    check("p3 stage-2 export imports 204", st in (200, 204), f"{st} {raw[:200]}")
    st, raw, body = read(A, "/exposures?as_of=7")
    hits = [r for r in (body or {}).get("exposures", []) if r.get("advisory_id") == "A1"] if st == 200 else []
    check("p3 as_of=7 -> 200 with A1 via [libz]", st == 200 and len(hits) == 1 and hits[0]["via"] == ["libz"], f"{st} {raw[:200]}")
    st, raw, body = read(A, "/summary?as_of=7")
    check("p3 summary as_of=7 -> 200 day 7", st == 200 and body.get("day") == 7, f"{st} {raw[:200]}")
    st, raw, body = read(A, "/exposures?as_of=6")
    check("p3 as_of=6 -> 422 validation_failed", st == 422 and (body or {}).get("error", {}).get("code") == "validation_failed", f"{st} {raw[:200]}")
    st, _ = post(A, "/deployments/d1/scans", SCAN, {"day": 7, "packages": [{"ecosystem": "wren", "package": "libz", "version": "1.1.0"}]})
    check("p3 scan day 7 libz 1.1.0 accepted", st == 200, st)
    st, raw, body = read(A, "/exposures?as_of=7")
    check("p3 after write as_of=7 exposures []", st == 200 and body.get("exposures") == [], f"{st} {raw[:200]}")
    st, raw, body = read(A, "/summary?as_of=7")
    check("p3 after write summary as_of=7 open 0", st == 200 and body.get("open_exposures") == 0, f"{st} {raw[:200]}")
    st, raw, body = read(A, "/exposures?as_of=6")
    check("p3 after write as_of=6 still 422", st == 422, st)


# 4. V9/V8 stage-3 export/import byte identity, past days immutable
def history(base):
    reset(base)
    release(base, "libz", "1.0.0", 0)
    release(base, "libz", "1.1.0", 0)
    release(base, "api", "1.0.0", 0, requires=[{"package": "libz", "range": {"introduced": "1.0.0", "fixed": "1.1.0"}}])
    release(base, "api", "2.0.0", 0)
    scan(base, 1, [("api", "1.0.0"), ("libz", "1.0.0")])
    advisory(base, "A1", "libz", "1.1.0", 2, severity=60)
    post(base, "/deployments/d1/changes", OPS, {"day": 3, "criticality": 4})
    scan(base, 4, [("api", "2.0.0"), ("libz", "1.0.0")])
    post(base, "/advisories/A1/exploited", FEED, {"day": 5})
    scan(base, 6, [("api", "2.0.0"), ("libz", "1.1.0")])


def reads_of(base, d):
    return [read(base, f"/exposures?as_of={d}")[:2], read(base, f"/summary?as_of={d}")[:2],
            read(base, f"/deployments/d1?as_of={d}")[:2]]


def probe4():
    print("--- probe 4: stage-3 export/import byte identity and immutable past days")
    history(A)
    before = {d: reads_of(A, d) for d in range(7)}
    st, exp = req(A, "GET", "/_test/export", OPS)
    check("p4 export at day 6 is 200", st == 200, st)
    reset(B)
    st, raw = req(B, "POST", "/_test/import", body=exp)
    check("p4 import into fresh container 204", st in (200, 204), f"{st} {raw[:200]}")
    dst_before = {}
    for d in range(7):
        dst_before[d] = reads_of(B, d)
        check(f"p4 d={d} exposures/summary/deployment byte-identical to source", dst_before[d] == before[d],
              f"{before[d][0][1][:120]!r} vs {dst_before[d][0][1][:120]!r}")
    st, reexp = req(B, "GET", "/_test/export", OPS)
    check("p4 export->import->export byte-identical", st == 200 and reexp == exp, f"len {len(exp)} vs {len(reexp)}")
    st, _ = post(A, "/deployments/d1/changes", OPS, {"day": 7, "criticality": 2})
    st2, _ = post(B, "/deployments/d1/changes", OPS, {"day": 7, "criticality": 2})
    check("p4 day-7 criticality change on source and imported", st == 200 and st2 == 200, f"{st} {st2}")
    for d in range(7):
        check(f"p4 after day-7 change d={d} unchanged on source", reads_of(A, d) == before[d])
        check(f"p4 after day-7 change d={d} unchanged on imported", reads_of(B, d) == before[d])
    st, _, _ = read(B, "/exposures?as_of=7")
    check("p4 imported as_of=7 -> 200", st == 200, st)
    st, _, _ = read(B, "/exposures?as_of=8")
    check("p4 imported as_of=8 -> 422", st == 422, st)


# 5. V1 requirement range ordering per ecosystem, bounds echoed as written
def probe5():
    print("--- probe 5: V1 range ordering per ecosystem")
    reset(A)

    def rel_ok(name, eco, pkg, ver, reqs, expect):
        st, raw = release(A, pkg, ver, 0, requires=reqs, eco=eco)
        body = j(raw) or {}
        if expect == 201:
            got = body.get("release", {}).get("requires")
            ok = st == 201 and got is not None and sorted(
                (r["package"], r["range"]["introduced"], r["range"]["fixed"]) for r in got) == sorted(
                (r["package"], r["range"]["introduced"], r["range"]["fixed"]) for r in reqs)
            check(f"p5 {name} -> 201 bounds echoed", ok, f"{st} {raw[:300]}")
        else:
            check(f"p5 {name} -> 422", st == 422, f"{st} {raw[:200]}")

    def rq(pkg, i, f):
        return {"package": pkg, "range": {"introduced": i, "fixed": f}}

    rel_ok("wren 1.9.0-1.10.0 and 1.0.0-alpha-1.0.0 (distinct names)", "wren", "app1", "1.0.0",
           [rq("libz", "1.9.0", "1.10.0"), rq("libq", "1.0.0-alpha", "1.0.0")], 201)
    rel_ok("wren reversed 1.10.0 > 1.9.0", "wren", "app2", "1.0.0", [rq("libz", "1.10.0", "1.9.0")], 422)
    rel_ok("wren reversed 1.0.0 > 1.0.0-alpha", "wren", "app3", "1.0.0", [rq("libq", "1.0.0", "1.0.0-alpha")], 422)
    rel_ok("heron 1.0.0-1!0.0.1", "heron", "hp1", "1.0", [rq("hq", "1.0.0", "1!0.0.1")], 201)
    rel_ok("heron 1!0.0.0-2.0", "heron", "hp2", "1.0", [rq("hr", "1!0.0.0", "2.0")], 422)
    rel_ok("crane 1.0~rc1-1.0", "crane", "cp1", "1.0", [rq("cq", "1.0~rc1", "1.0")], 201)
    rel_ok("crane 1.0-10 > 1.0-2", "crane", "cp2", "1.0", [rq("cr", "1.0-10", "1.0-2")], 422)
    st, raw = release(A, "app4", "1.0.0", 0, requires=[rq("libz", "1.0.0", "2.0.0"), rq("libz", "1.5.0", "2.0.0")])
    check("p5 duplicate requirement name refused (spec uniqueness)", st == 422, f"{st} {raw[:200]}")


def main():
    probe1()
    probe2()
    print("--- building stage-2 export at day 7 (s2-final)")
    global S2_EXPORT
    S2_EXPORT = make_stage2_export()
    probe3()
    probe4()
    probe5()
    print(f"TOTAL fails={fails}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
