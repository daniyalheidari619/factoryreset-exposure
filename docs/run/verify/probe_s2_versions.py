#!/usr/bin/env python3
"""Stage-2 version and ecosystem probes over HTTP (T1, T2, T3, T5, T6, T7, T8-T11).

Usage: probe_s2_versions.py http://127.0.0.1:PORT
Expectations come from oracle_s2.py (independent of the service). Prints PASS/FAIL per check,
exits 1 on any FAIL. Stdlib only. Writes nothing inside the result repo; each scenario resets.
Mutating refusals assert B4: summary and exposures are unchanged by a refused request.
"""
import functools
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_s2 as O  # noqa: E402

BASE = sys.argv[1].rstrip("/")
FEED, SCAN, OPS, T1, T2 = "tok-feed", "tok-scan", "tok-ops", "tok-t1", "tok-t2"
RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [0, 1, 2, 3, 4, 5, 6]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}
FAILS = []
_k = [0]
_day = [0]


def key():
    _k[0] += 1
    return f"s2v-{_k[0]}"


def nxt():
    _day[0] += 1
    return _day[0]


def req(method, path, token=None, body=None, k=None, raw=None):
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if k is not None:
        headers["Idempotency-Key"] = k
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            txt = resp.read().decode()
            return resp.status, (json.loads(txt) if txt else None)
    except urllib.error.HTTPError as e:
        txt = e.read().decode()
        try:
            return e.code, json.loads(txt)
        except Exception:
            return e.code, txt


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))
    if not cond:
        FAILS.append(name)


def expect(name, got, status, code=None):
    st, body = got
    ok = st == status
    if code is not None:
        ok = ok and isinstance(body, dict) and body.get("error", {}).get("code") == code
    check(name, ok, f"status={st} body={json.dumps(body)[:160]}")


def reset():
    st, _ = req("POST", "/_test/reset", body=RESET)
    if st != 204:
        check("setup reset 204", False, f"status={st}")


def snapshot():
    return (req("GET", "/summary", OPS), req("GET", "/exposures", OPS))


def find_key(obj, name):
    if isinstance(obj, dict):
        if name in obj:
            return obj[name]
        for v in obj.values():
            r = find_key(v, name)
            if r is not None:
                return r
    if isinstance(obj, list):
        for v in obj:
            r = find_key(v, name)
            if r is not None:
                return r
    return None


def pname(n):
    return "p" + chr(97 + n // 26) + chr(97 + n % 26)


def rel(eco, pkg, ver, day):
    body = {"package": pkg, "version": ver, "day": day}
    if eco is not None:
        body["ecosystem"] = eco
    return req("POST", "/releases", FEED, body, key())


def section_grammar():
    print("-- T5/T8-T11: grammar accept and reject per ecosystem (via /releases)")
    valid = {
        "plain": ["1.0.0", "0.0.0", "999999999.0.0"],
        "wren": ["1.4.0", "1.4.0-rc.2", "1.4.0+exp.7", "1.4.0-rc.2+exp.7", "1.0.0-1"],
        "heron": ["2.0", "1.4.2", "1!0.3", "2.0rc1", "2.0.post3", "3.1.dev0", "2.0a1", "2.0b2", "0!1.0"],
        "crane": ["1.2", "1.2-3", "2:0.9~rc1-1", "1.10+dfsg.1", "1.0-0", "1.02", "0:1.0"],
    }
    invalid = {
        "plain": ["1.0", "01.0.0", "1.0.0-rc.1", "1000000000.0.0", "v1.0.0"],
        "wren": ["1.4", "01.4.0", "1.4.0-01", "1.4.0-", "1.4.0-rc..2", "1.4.0+", "1.4.0_x"],
        "heron": ["2.0rc", "2.0.post", "2.0rc1.post1", "1!!0.3", "01.0", "1.2.3.4.5.6", "2.0-1", "2.0 rc1", "a1.0"],
        "crane": ["v1.2", "1.2-3-4", "1.2_3", "1.1234567890", "1.2-", ":1.0", "1:", "1.2 ~", "1234567890:1.0"],
    }
    reset()
    n = 0
    for eco, texts in valid.items():
        for t in texts:
            n += 1
            ok_oracle = O.parse(eco, t) is not None
            st, body = rel(eco, pname(n), t, 0)
            check(f"T5 {eco} valid {t!r} -> 201", ok_oracle and st == 201, f"oracle={ok_oracle} status={st}")
    before = snapshot()
    for eco, texts in invalid.items():
        for t in texts:
            n += 1
            ok_oracle = O.parse(eco, t) is None
            st, body = rel(eco, pname(n), t, 0)
            check(f"T5 {eco} invalid {t!r} -> 422",
                  ok_oracle and st == 422 and body.get("error", {}).get("code") == "validation_failed",
                  f"oracle={ok_oracle} status={st}")
    check("B4 refused grammar batch changes no state", snapshot() == before, "summary or exposures changed")


def section_length():
    print("-- T5: length limit 64 characters")
    reset()
    ok64 = "1.0.0-" + "a" * 58
    bad65 = "1.0.0-" + "a" * 59
    check("T5 wren 64-character version is valid (oracle)", O.parse("wren", ok64) is not None and len(ok64) == 64, "")
    expect("T5 wren 64 chars -> 201", rel("wren", "len64", ok64, 0), 201)
    expect("T5 wren 65 chars -> 422", rel("wren", "len65", bad65, 0), 422, "validation_failed")


def section_ecosystem_field():
    print("-- T1/T2: ecosystem field on releases; absent = plain")
    reset()
    expect("T1 release ecosystem 'debian' -> 422", rel("debian", "epkga", "1.0.0", 0), 422, "validation_failed")
    expect("T1 release ecosystem '' -> 422", rel("", "epkgb", "1.0.0", 0), 422, "validation_failed")
    expect("T1 release ecosystem 'PLAIN' -> 422", rel("PLAIN", "epkgc", "1.0.0", 0), 422, "validation_failed")
    expect("T1 release ecosystem null -> 422", req("POST", "/releases", FEED,
           {"package": "epkg", "version": "1.0.0", "day": 0, "ecosystem": None}, key()), 422, "validation_failed")
    expect("T2 absent ecosystem release 'zz' 1.0.0 -> 201", rel(None, "zz", "1.0.0", 0), 201)
    expect("T1 explicit plain on same package/version -> 409 already_released (absent = plain)",
           rel("plain", "zz", "1.0.0", 0), 409, "already_released")
    expect("T1 explicit heron libz 1.0.0 -> 201 (different package from plain)", rel("heron", "zz", "1.0.0", 0), 201)
    expect("T1 explicit wren libz 1.0.0 -> 201", rel("wren", "zz", "1.0.0", 0), 201)
    expect("T1 explicit crane libz 1.0.0 -> 201", rel("crane", "zz", "1.0.0", 0), 201)
    expect("T1 heron version '2.0+build' -> 422 (not heron)", rel("heron", "zh", "2.0+build", 0), 422, "validation_failed")
    expect("T1 wren version '2.0' -> 422 (not wren)", rel("wren", "zw", "2.0", 0), 422, "validation_failed")


def section_same_version():
    print("-- T6: same version, released and scanned; yank finds the release as released")
    reset()
    expect("T6 heron libz 2.0 released -> 201", rel("heron", "libz", "2.0", 0), 201)
    expect("T6 heron libz 2.0.0 is the same version -> 409 already_released", rel("heron", "libz", "2.0.0", 0),
           409, "already_released")
    expect("T6 crane libz 1.2 released -> 201", rel("crane", "libz", "1.2", 0), 201)
    expect("T6 crane libz 1.02 is the same version -> 409 already_released", rel("crane", "libz", "1.02", 0),
           409, "already_released")
    expect("T6 wren libz 1.0.0+a released -> 201", rel("wren", "libz", "1.0.0+a", 0), 201)
    expect("T6 wren libz 1.0.0+b same version (build ignored) -> 409", rel("wren", "libz", "1.0.0+b", 0),
           409, "already_released")
    st, body = req("POST", "/yanks", FEED, {"ecosystem": "heron", "package": "libz", "version": "2.0.0",
                                            "day": nxt()}, key())
    check("T6/T13 yank heron 2.0.0 finds release 2.0 -> 200 with version '2.0'",
          st == 200 and find_key(body, "version") == "2.0" and find_key(body, "ecosystem") == "heron",
          f"status={st} body={json.dumps(body)[:160]}")
    before = snapshot()
    expect("T13 yank heron 2.0 again -> 409 already_yanked",
           req("POST", "/yanks", FEED, {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": nxt()}, key()),
           409, "already_yanked")
    expect("T13 yank heron 9.9 never released -> 409 unknown_release",
           req("POST", "/yanks", FEED, {"ecosystem": "heron", "package": "libz", "version": "9.9", "day": nxt()}, key()),
           409, "unknown_release")
    check("B4 refused yanks change no state", snapshot() == before, "summary or exposures changed")


def section_scan_same_version_and_text():
    print("-- T6/T7: scan '1.0.0' matches heron release '1.0'; text kept as written")
    reset()
    expect("T7 heron libz 1.0 released -> 201", rel("heron", "libz", "1.0", 0), 201)
    expect("T7 heron libz 3.0 released -> 201", rel("heron", "libz", "3.0", 0), 201)
    expect("T7 advisory heron libz [1.0, 3.0.0) published -> 201",
           req("POST", "/advisories", FEED, {"advisory_id": "A1", "ecosystem": "heron", "package": "libz",
               "ranges": [{"introduced": "1.0", "fixed": "3.0.0"}], "severity": 75, "likelihood": 1,
               "day": nxt()}, key()), 201)
    expect("T7 scan heron libz '1.0.0' (same as released '1.0') -> 200",
           req("POST", "/deployments/d1/scans", SCAN, {"day": nxt(), "packages": [
               {"ecosystem": "heron", "package": "libz", "version": "1.0.0"}]}, key()), 200)
    st, body = req("GET", "/exposures", OPS)
    rows = [e for e in (body or {}).get("exposures", []) if e.get("advisory_id") == "A1"]
    check("T7 exposure opened with ecosystem heron and version text '1.0.0' as scanned",
          st == 200 and len(rows) == 1 and rows[0].get("ecosystem") == "heron" and rows[0].get("version") == "1.0.0",
          f"status={st} rows={json.dumps(rows)[:200]}")
    expect("T6 scan heron libz '3.0.0' (same as released '3.0') ok -> 200",
           req("POST", "/deployments/d2/scans", SCAN, {"day": nxt(), "packages": [
               {"ecosystem": "heron", "package": "libz", "version": "3.0.0"}]}, key()), 200)
    st, body = req("POST", "/plans", OPS, {"day": nxt(), "slots": 5}, key())
    ups = find_key(body, "upgrades") or []
    check("T7 plan upgrade names the release as released: version '3.0' (not '3.0.0')",
          st == 201 and any(u.get("ecosystem") == "heron" and u.get("package") == "libz" and u.get("version") == "3.0"
                            for u in ups),
          f"status={st} upgrades={json.dumps(ups)[:200]}")


def section_deployment_sort():
    print("-- T3: deployment packages ordered by ecosystem then package")
    reset()
    for eco, pkg, ver in [("wren", "libz", "1.0.0"), (None, "libz", "1.0.0"), ("heron", "zeta", "1.0"),
                          ("heron", "alpha", "1.0"), ("crane", "libz", "1.0")]:
        rel(eco, pkg, ver, 0)
    scan_pkgs = [
        {"ecosystem": "wren", "package": "libz", "version": "1.0.0"},
        {"package": "libz", "version": "1.0.0"},
        {"ecosystem": "heron", "package": "zeta", "version": "1.0"},
        {"ecosystem": "heron", "package": "alpha", "version": "1.0"},
        {"ecosystem": "crane", "package": "libz", "version": "1.0"},
    ]
    expect("T3 scan with mixed ecosystems -> 200",
           req("POST", "/deployments/d1/scans", SCAN, {"day": nxt(), "packages": scan_pkgs}, key()), 200)
    st, body = req("GET", "/deployments/d1", OPS)
    got = [(p.get("ecosystem"), p.get("package")) for p in (find_key(body, "packages") or [])]
    want = sorted([("wren", "libz"), ("plain", "libz"), ("heron", "zeta"), ("heron", "alpha"), ("crane", "libz")],
                  key=lambda p: (p[0], p[1]))
    check("T3 deployment packages sorted by (ecosystem, package) with absent ecosystem = plain",
          st == 200 and got == want, f"status={st} got={got}")
    versions = {(p.get("ecosystem"), p.get("package")): p.get("version")
                for p in (find_key(body, "packages") or [])}
    check("T7 deployment package version text kept as scanned",
          versions.get(("heron", "zeta")) == "1.0" and versions.get(("crane", "libz")) == "1.0", f"{versions}")


def section_order_via_ranges():
    print("-- T9-T11 order: advisory range intro < fixed in the ecosystem's order")
    chains = {
        "plain": ["0.9.9", "1.0.0", "1.0.1", "1.9.0", "1.10.0"],
        "wren": ["0.9.9", "1.0.0-alpha", "1.0.0-alpha.beta", "1.0.0-alpha.1", "1.0.0-beta", "1.0.0-beta.2",
                 "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0-1", "1.0.0", "1.0.1"],
        "heron": ["1.0.dev0", "1.0a1", "1.0b1", "1.0rc1", "1.0", "1.0.post1", "1.9", "1.10", "2.0", "1!0.1"],
        "crane": ["0.9~rc1", "1.0~rc1", "1.0", "1.0a", "1.0.1", "1.0+dfsg.1", "1.9", "1.10", "1:0.1"],
    }
    equal_pairs = {"plain": ("1.0.0", "1.0.0"), "wren": ("1.0.0+a", "1.0.0+b"),
                   "heron": ("2.0", "2.0.0"), "crane": ("1.2", "1.02")}
    reset()
    for eco, chain in chains.items():
        srt = sorted(chain, key=functools.cmp_to_key(lambda a, b, e=eco: O.cmp(e, a, b)))
        check(f"T9-T11 oracle chain strictly increasing for {eco}", len(set(chain)) == len(chain) and srt == chain,
              f"sorted={srt}")
        for i, (a, b) in enumerate(zip(chain, chain[1:])):
            st, _ = req("POST", "/advisories", FEED, {"advisory_id": f"O-{eco}-{i}", "ecosystem": eco,
                       "package": "libz", "ranges": [{"introduced": a, "fixed": b}], "severity": 1,
                       "likelihood": 1, "day": nxt()}, key())
            check(f"T9-T11 {eco} range [{a}, {b}) -> 201", st == 201, f"status={st}")
            st, body = req("POST", "/advisories", FEED, {"advisory_id": f"R-{eco}-{i}", "ecosystem": eco,
                           "package": "libz", "ranges": [{"introduced": b, "fixed": a}], "severity": 1,
                           "likelihood": 1, "day": nxt()}, key())
            check(f"T9-T11 {eco} range [{b}, {a}) (reversed) -> 422",
                  st == 422 and isinstance(body, dict) and body.get("error", {}).get("code") == "validation_failed",
                  f"status={st}")
        a, b = equal_pairs[eco]
        st, body = req("POST", "/advisories", FEED, {"advisory_id": f"E-{eco}", "ecosystem": eco,
                       "package": "libz", "ranges": [{"introduced": a, "fixed": b}], "severity": 1,
                       "likelihood": 1, "day": nxt()}, key())
        check(f"T6 {eco} range intro {a!r} == fixed {b!r} (same version) -> 422",
              st == 422 and isinstance(body, dict) and body.get("error", {}).get("code") == "validation_failed",
              f"status={st}")
    expect("T5 range bound invalid for heron ('2.0rc' as fixed) -> 422",
           req("POST", "/advisories", FEED, {"advisory_id": "BAD-H", "ecosystem": "heron", "package": "libz",
               "ranges": [{"introduced": "1.0", "fixed": "2.0rc"}], "severity": 1, "likelihood": 1,
               "day": nxt()}, key()), 422, "validation_failed")


def section_scan_validation():
    print("-- T5: scan versions validated in the package's ecosystem")
    reset()
    expect("T5 scan heron '1.0+x' -> 422",
           req("POST", "/deployments/d1/scans", SCAN, {"day": nxt(), "packages": [
               {"ecosystem": "heron", "package": "libz", "version": "1.0+x"}]}, key()), 422, "validation_failed")
    expect("T1 scan ecosystem 'debian' -> 422",
           req("POST", "/deployments/d1/scans", SCAN, {"day": nxt(), "packages": [
               {"ecosystem": "debian", "package": "libz", "version": "1.0"}]}, key()), 422, "validation_failed")


def main():
    section_grammar()
    section_length()
    section_ecosystem_field()
    section_same_version()
    section_scan_same_version_and_text()
    section_deployment_sort()
    section_order_via_ranges()
    section_scan_validation()
    print("VERSIONS", "PASS" if not FAILS else f"FAIL {len(FAILS)}")
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
