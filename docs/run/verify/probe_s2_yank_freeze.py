#!/usr/bin/env python3
"""Auditor item 3 (c90d3e8 gate): yank same-version identity and inclusive freeze boundaries.

Usage: probe_s2_yank_freeze.py http://127.0.0.1:PORT
Explicit days, all-day windows (reset default). Stdlib only, reuses probe_s2_versions helpers.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe_s2_versions as V  # noqa: E402

req, check, expect, reset, rel = V.req, V.check, V.expect, V.reset, V.rel
FEED, SCAN, OPS, T1 = V.FEED, V.SCAN, V.OPS, V.T1


def setup_libz(scan_deps=("d1",)):
    reset()
    for v in ("1.9", "2.0", "2.1"):
        expect(f"setup release heron libz {v} day 0", rel("heron", "libz", v, 0), 201)
    expect("setup advisory heron libz [1.0,2.1)", req("POST", "/advisories", FEED, {
        "advisory_id": "A1", "ecosystem": "heron", "package": "libz",
        "ranges": [{"introduced": "1.0", "fixed": "2.1"}], "severity": 75, "likelihood": 1, "day": 0},
        "adv-A1"), 201)
    for d in scan_deps:
        expect(f"scan {d} heron libz 1.9 day 1", req("POST", f"/deployments/{d}/scans", SCAN, {
            "day": 1, "packages": [{"ecosystem": "heron", "package": "libz", "version": "1.9"}]},
            f"scan-{d}-1"), 200)


def upgrades(st_body):
    st, body = st_body
    return st, (body or {}).get("plan", {}).get("upgrades", []) if isinstance(body, dict) else None


def section_identity():
    print("-- item 3a: same-version yank identity and plan targets")
    setup_libz()
    st, body = req("POST", "/yanks", FEED, {"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 3}, "y-200")
    check("yank 2.0.0 -> 200 with yank.version == '2.0'", st == 200 and isinstance(body, dict)
          and body.get("yank", {}).get("version") == "2.0", f"status={st} body={json.dumps(body)[:200]}")
    expect("repeat yank '2.0' fresh key -> 409 already_yanked",
           req("POST", "/yanks", FEED, {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 3}, "y-dup"),
           409, "already_yanked")
    expect("scan 2.0.0 day 3 -> 200 (scan may report yanked)",
           req("POST", "/deployments/d1/scans", SCAN, {"day": 3, "packages": [
               {"ecosystem": "heron", "package": "libz", "version": "2.0.0"}]}, "scan-y-3"), 200)
    st, ups = upgrades(req("POST", "/plans", OPS, {"day": 3, "slots": 1}, "plan-d3"))
    targets = [u.get("version") for u in ups or []]
    check("plan day 3 slots 1 targets 2.1 only (never 2.0 / 2.0.0)",
          st == 201 and targets == ["2.1"], f"status={st} targets={targets}")


def section_yank_freeze_day4():
    print("-- item 3b: yanked 2.0 gives no upgrade on day 4 (1.9 running, 2.1 not released)")
    reset()
    for v in ("1.9", "2.0"):
        expect(f"setup release heron libz {v} day 0", rel("heron", "libz", v, 0), 201)
    expect("setup advisory [1.0,2.1)", req("POST", "/advisories", FEED, {
        "advisory_id": "A1", "ecosystem": "heron", "package": "libz",
        "ranges": [{"introduced": "1.0", "fixed": "2.1"}], "severity": 75, "likelihood": 1, "day": 0},
        "adv-b"), 201)
    expect("scan d1 heron libz 1.9 day 1", req("POST", "/deployments/d1/scans", SCAN, {
        "day": 1, "packages": [{"ecosystem": "heron", "package": "libz", "version": "1.9"}]}, "scan-b"), 200)
    expect("yank heron libz 2.0 day 3", req("POST", "/yanks", FEED, {
        "ecosystem": "heron", "package": "libz", "version": "2.0", "day": 3}, "y-b"), 200)
    st, ups = upgrades(req("POST", "/plans", OPS, {"day": 4, "slots": 5}, "plan-b4"))
    check("plan day 4 slots 5: upgrades == []", st == 201 and ups == [], f"status={st} ups={ups}")


def section_freeze():
    print("-- item 3c: inclusive freeze boundaries 12..14 on d2 (only d2 exposed)")
    setup_libz(scan_deps=("d2",))
    expect("freeze d2 12..14 day 10 -> 201", req("POST", "/freezes", OPS, {
        "deployment_id": "d2", "from": 12, "until": 14, "day": 10}, "fz-b"), 201)
    want = {11: True, 12: False, 14: False, 15: True}
    for day in (11, 12, 14, 15):
        st, ups = upgrades(req("POST", "/plans", OPS, {"day": day, "slots": 5}, f"plan-f{day}"))
        has = any(u.get("deployment_id") == "d2" for u in ups or [])
        check(f"plan day {day}: d2 {'included' if want[day] else 'excluded'}",
              st == 201 and has == want[day], f"status={st} ups={json.dumps(ups)[:200]}")
    setup_libz(scan_deps=("d2",))
    expect("freeze d2 12..14 day 10 -> 201 (frozen-only closure)", req("POST", "/freezes", OPS, {
        "deployment_id": "d2", "from": 12, "until": 14, "day": 10}, "fz-c"), 201)
    st, ups = upgrades(req("POST", "/plans", OPS, {"day": 12, "slots": 5}, "plan-fz12"))
    check("frozen-only closure on day 12: upgrades == []", st == 201 and ups == [],
          f"status={st} ups={json.dumps(ups)[:200]}")


def main():
    section_identity()
    section_yank_freeze_day4()
    section_freeze()
    print("FAILS:", len(V.FAILS))
    print("YANK_FREEZE PASS" if not V.FAILS else "YANK_FREEZE FAIL")
    sys.exit(1 if V.FAILS else 0)


if __name__ == "__main__":
    main()
