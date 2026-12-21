#!/usr/bin/env python3
"""Stage-2 lifecycle probes: ecosystem separation and exposures filter (T1, T2, T4), yanks (T13),
freezes (T14), slot sharing (T12) with an own-counter negative control, and B4 invariants.

Usage: probe_s2_lifecycle.py http://127.0.0.1:PORT
Imports the request helpers from probe_s2_versions.py (same directory). Stdlib only.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe_s2_versions as V  # noqa: E402

req, check, expect, reset, snapshot, nxt, key, rel = (
    V.req, V.check, V.expect, V.reset, V.snapshot, V.nxt, V.key, V.rel)
FEED, SCAN, OPS, T1 = V.FEED, V.SCAN, V.OPS, V.T1


def state_without_clock():
    st, summary = V.req("GET", "/summary", OPS)
    summary = {k: v for k, v in (summary or {}).items() if k != "day"}
    return summary, snapshot()[1]


def exposures(eco=None):
    path = "/exposures" if eco is None else f"/exposures?ecosystem={eco}"
    st, body = req("GET", path, OPS)
    return st, (body or {}).get("exposures", []) if isinstance(body, dict) else body


def upgrades_of(body):
    return (body or {}).get("plan", {}).get("upgrades", []) if isinstance(body, dict) else []


def open_heron_libz(day_release=0):
    """heron libz 1.0 running on d1, advisory [1.0, 2.0) published; releases 1.0 and 2.0."""
    reset()
    rel("heron", "libz", "1.0", day_release)
    rel("heron", "libz", "2.0", day_release)
    expect("setup advisory heron libz [1.0, 2.0)", req("POST", "/advisories", FEED, {
        "advisory_id": "A1", "ecosystem": "heron", "package": "libz",
        "ranges": [{"introduced": "1.0", "fixed": "2.0"}], "severity": 75, "likelihood": 1, "day": nxt()}, key()), 201)
    expect("setup scan d1 heron libz 1.0", req("POST", "/deployments/d1/scans", SCAN, {"day": nxt(), "packages": [
        {"ecosystem": "heron", "package": "libz", "version": "1.0"}]}, key()), 200)


def section_ecosystem_filter():
    print("-- T1/T2/T4: ecosystem on exposures; filter; invalid filter")
    reset()
    rel(None, "libz", "1.0.0", 0)
    rel("heron", "libz", "1.0", 0)
    rel("wren", "libz", "1.0.0", 0)
    expect("setup advisory plain libz", req("POST", "/advisories", FEED, {
        "advisory_id": "A-plain", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}],
        "severity": 75, "likelihood": 1, "day": nxt()}, key()), 201)
    expect("setup advisory heron libz", req("POST", "/advisories", FEED, {
        "advisory_id": "A-heron", "ecosystem": "heron", "package": "libz",
        "ranges": [{"introduced": "1.0", "fixed": "2.0"}], "severity": 75, "likelihood": 1, "day": nxt()}, key()), 201)
    expect("setup scan d1 plain libz 1.0.0 and heron libz 1.0", req("POST", "/deployments/d1/scans", SCAN, {
        "day": nxt(), "packages": [{"package": "libz", "version": "1.0.0"},
                                   {"ecosystem": "heron", "package": "libz", "version": "1.0"}]}, key()), 200)
    st, rows = exposures()
    by_adv = {r.get("advisory_id"): r for r in rows}
    check("T2 exposures carry ecosystem (plain absent -> plain; heron explicit)",
          st == 200 and by_adv.get("A-plain", {}).get("ecosystem") == "plain"
          and by_adv.get("A-heron", {}).get("ecosystem") == "heron", json.dumps(rows)[:300])
    st, rows = exposures("heron")
    check("T4 filter heron returns only the heron exposure",
          st == 200 and [r.get("advisory_id") for r in rows] == ["A-heron"], json.dumps(rows)[:200])
    st, rows = exposures("plain")
    check("T4 filter plain returns only the plain exposure",
          st == 200 and [r.get("advisory_id") for r in rows] == ["A-plain"], json.dumps(rows)[:200])
    st, rows = exposures("wren")
    check("T4 filter wren with no wren exposure returns empty list", st == 200 and rows == [], json.dumps(rows)[:200])
    before = snapshot()
    st, body = req("GET", "/exposures?ecosystem=debian", OPS)
    check("T4 filter debian -> 422 validation_failed",
          st == 422 and isinstance(body, dict) and body.get("error", {}).get("code") == "validation_failed",
          f"status={st}")
    check("B4 refused read leaves state unchanged", snapshot() == before, "state changed")


def section_yank():
    print("-- T13: yank removes a release from plans; scans still report it; control without the yank")
    open_heron_libz()
    st, body = req("POST", "/plans", OPS, {"day": nxt(), "slots": 5}, key())
    ups = upgrades_of(body)
    check("T13 control (no yank): plan upgrades heron libz to '2.0' on d1",
          st == 201 and any(u.get("ecosystem") == "heron" and u.get("package") == "libz" and
                            u.get("version") == "2.0" and u.get("deployment_id") == "d1" for u in ups),
          f"status={st} ups={json.dumps(ups)[:200]}")

    open_heron_libz()
    expect("T13 yank heron libz 2.0 -> 200", req("POST", "/yanks", FEED, {
        "ecosystem": "heron", "package": "libz", "version": "2.0", "day": nxt()}, key()), 200)
    expect("T13 scan still reports yanked heron 2.0 -> 200", req("POST", "/deployments/d1/scans", SCAN, {
        "day": nxt(), "packages": [{"ecosystem": "heron", "package": "libz", "version": "2.0"}]}, key()), 200)
    st, body = req("POST", "/plans", OPS, {"day": nxt(), "slots": 5}, key())
    ups = upgrades_of(body)
    check("T13 after yank: plan upgrades no heron libz to '2.0'",
          st == 201 and not any(u.get("ecosystem") == "heron" and u.get("package") == "libz" and
                                u.get("version") == "2.0" for u in ups),
          f"status={st} ups={json.dumps(ups)[:200]}")


def section_freeze():
    print("-- T14: freeze blocks plan upgrades of the deployment on its days; control; refusals")
    open_heron_libz()
    d = nxt()
    fz = {"deployment_id": "d1", "from": d, "until": d + 1, "day": d}
    first_st, first_body = req("POST", "/freezes", T1, fz, "fz-first")
    check("T14 freeze d1 by own team -> 201", first_st == 201, f"status={first_st} body={json.dumps(first_body)[:160]}")
    st, body = req("POST", "/freezes", T1, fz, "fz-first")
    check("T14 idempotent replay answers 201 with the same body", st == 201 and body == first_body,
          f"status={st} body={json.dumps(body)[:160]}")
    before = snapshot()
    expect("T14 freeze unknown deployment -> 404 not_found",
           req("POST", "/freezes", T1, {"deployment_id": "zz", "from": d, "until": d, "day": d}, key()),
           404, "not_found")
    expect("T14 freeze other team's deployment d2 by T1 -> 404 not_found",
           req("POST", "/freezes", T1, {"deployment_id": "d2", "from": d, "until": d, "day": d}, key()),
           404, "not_found")
    expect("T14 freeze until < from -> 422 validation_failed",
           req("POST", "/freezes", T1, {"deployment_id": "d1", "from": 12, "until": 11, "day": nxt()}, key()),
           422, "validation_failed")
    check("B4 refused freezes change no state", snapshot() == before, "state changed")

    st, body = req("POST", "/plans", OPS, {"day": d, "slots": 5}, key())
    ups = upgrades_of(body)
    check("T14 plan on frozen day d: no upgrade of d1",
          st == 201 and not any(u.get("deployment_id") == "d1" for u in ups), json.dumps(ups)[:200])
    st, body = req("POST", "/plans", OPS, {"day": d + 2, "slots": 5}, key())
    ups = upgrades_of(body)
    check("T14 control: plan on day d+2 (after freeze) upgrades d1 heron libz to '2.0'",
          st == 201 and any(u.get("deployment_id") == "d1" and u.get("ecosystem") == "heron" and
                            u.get("version") == "2.0" for u in ups), json.dumps(ups)[:200])


def section_slots():
    print("-- T12: slot sharing; same heron version across deployments takes one slot")
    reset()
    rel("heron", "libz", "1.0", 0)
    rel("heron", "libz", "2.0", 0)
    rel(None, "libz", "1.0.0", 0)
    rel(None, "libz", "2.0.0", 0)
    expect("setup advisory heron [1.0, 2.0)", req("POST", "/advisories", FEED, {
        "advisory_id": "A-H", "ecosystem": "heron", "package": "libz",
        "ranges": [{"introduced": "1.0", "fixed": "2.0"}], "severity": 75, "likelihood": 1, "day": nxt()}, key()), 201)
    expect("setup advisory plain [1.0.0, 2.0.0)", req("POST", "/advisories", FEED, {
        "advisory_id": "A-P", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}],
        "severity": 75, "likelihood": 1, "day": nxt()}, key()), 201)
    expect("setup scan d1: heron 1.0 and plain 1.0.0", req("POST", "/deployments/d1/scans", SCAN, {
        "day": nxt(), "packages": [{"ecosystem": "heron", "package": "libz", "version": "1.0"},
                                   {"package": "libz", "version": "1.0.0"}]}, key()), 200)
    expect("setup scan d2: heron 1.0", req("POST", "/deployments/d2/scans", SCAN, {
        "day": nxt(), "packages": [{"ecosystem": "heron", "package": "libz", "version": "1.0"}]}, key()), 200)
    before_wo = state_without_clock()
    st, body = req("POST", "/plans", OPS, {"day": nxt(), "slots": 2}, key())
    check("B4 plan changes no packages or open exposures", state_without_clock() == before_wo,
          "packages, summary or exposures changed by plan")
    ups = upgrades_of(body)
    check("T12 slots 2: heron 2.0 on d1 and d2 (one slot) plus plain 2.0.0 on d1 (second slot)",
          st == 201 and {(u.get("deployment_id"), u.get("ecosystem"), u.get("package"), u.get("version"))
                         for u in ups} == {("d1", "heron", "libz", "2.0"), ("d2", "heron", "libz", "2.0"),
                                           ("d1", "plain", "libz", "2.0.0")},
          f"status={st} ups={json.dumps(ups)[:300]}")
    counted = slot_count(ups)
    check("T12 counter: at most 2 slots, one upgrade per (deployment, package)",
          counted["slots"] <= 2 and counted["dup"] == 0, json.dumps(counted))

    reset()
    rel("heron", "libz", "1.0", 0)
    rel("heron", "libz", "2.0", 0)
    rel(None, "libz", "1.0.0", 0)
    rel(None, "libz", "2.0.0", 0)
    req("POST", "/advisories", FEED, {"advisory_id": "A-H", "ecosystem": "heron", "package": "libz",
        "ranges": [{"introduced": "1.0", "fixed": "2.0"}], "severity": 75, "likelihood": 1, "day": nxt()}, key())
    req("POST", "/advisories", FEED, {"advisory_id": "A-P", "package": "libz",
        "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}], "severity": 75, "likelihood": 1, "day": nxt()}, key())
    req("POST", "/deployments/d1/scans", SCAN, {"day": nxt(), "packages": [
        {"ecosystem": "heron", "package": "libz", "version": "1.0"}, {"package": "libz", "version": "1.0.0"}]}, key())
    req("POST", "/deployments/d2/scans", SCAN, {"day": nxt(), "packages": [
        {"ecosystem": "heron", "package": "libz", "version": "1.0"}]}, key())
    st, body = req("POST", "/plans", OPS, {"day": nxt(), "slots": 1}, key())
    ups = upgrades_of(body)
    counted = slot_count(ups)
    check("T12 slots 1: at most one slot used (counter)", st == 201 and counted["slots"] <= 1, json.dumps(counted))
    check("T12 slots 1: heron 2.0 is shared across d1 and d2 or plain is used, not both",
          st == 201 and not (counted["slots"] == 1 and any(u.get("ecosystem") == "plain" for u in ups)
                             and any(u.get("ecosystem") == "heron" for u in ups)),
          json.dumps(ups)[:300])


def slot_count(ups):
    """Own counter of the slot rule: upgrades of one wren/heron/crane package to one version share a slot."""
    slots = set()
    seen = set()
    dup = 0
    for u in ups:
        pair = (u.get("deployment_id"), u.get("ecosystem", "plain"), u.get("package"))
        if pair in seen:
            dup += 1
        seen.add(pair)
        eco = u.get("ecosystem", "plain")
        if eco == "plain":
            slots.add(("plain", u.get("deployment_id"), u.get("package"), u.get("version")))
        else:
            slots.add((eco, u.get("package"), u.get("version")))
    return {"slots": len(slots), "dup": dup}


def negative_control_counter():
    bad = [{"deployment_id": "d1", "ecosystem": "plain", "package": "libz", "version": "2.0.0"},
           {"deployment_id": "d2", "ecosystem": "plain", "package": "libz", "version": "2.0.1"},
           {"deployment_id": "d1", "ecosystem": "heron", "package": "libz", "version": "2.0"},
           {"deployment_id": "d1", "ecosystem": "heron", "package": "libz", "version": "2.0"}]
    c = slot_count(bad)
    check("control: own counter flags a bad plan (3+ slots, duplicate on d1 heron)",
          c["dup"] == 1 and c["slots"] == 3, json.dumps(c))


def main():
    V.reset()
    section_ecosystem_filter()
    section_yank()
    section_freeze()
    section_slots()
    negative_control_counter()
    print("LIFECYCLE", "PASS" if not V.FAILS else f"FAIL {len(V.FAILS)}")
    return 0 if not V.FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
