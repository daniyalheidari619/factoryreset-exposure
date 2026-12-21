#!/usr/bin/env python3
"""Stage-1 HTTP probes. Stdlib only. Usage: probe_http.py http://127.0.0.1:PORT

Prints one line per check: PASS/FAIL <R-id> <name> [detail]. Exit 1 if any FAIL.
Each scenario resets the service first. Nothing is written inside the result repo.
"""
import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
RESULTS = []

FEED, SCAN, OPS, T1, T2 = "tok-feed", "tok-scan", "tok-ops", "tok-t1", "tok-t2"
RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [3]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}


def req(method, path, token=None, body=None, key=None, raw=None):
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if key is not None:
        headers["Idempotency-Key"] = key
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


def check(rid, name, cond, detail=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + f"{rid} {name}" + ("" if cond else f"  [{detail}]"))


def expect_status(rid, name, got, want_status, want_code=None):
    st, body = got
    ok = st == want_status
    if want_code is not None:
        ok = ok and isinstance(body, dict) and body.get("error", {}).get("code") == want_code
    check(rid, name, ok, f"status={st} body={json.dumps(body)[:200]}")


def reset(body=None):
    return req("POST", "/_test/reset", body=body or RESET)


def k(n):
    return f"k-{n}"


def scenario_auth_and_health():
    print("-- scenario: health, auth, reset")
    reset()
    st, _ = req("GET", "/health")
    check("R14", "GET /health 200", st == 200, f"status={st}")
    expect_status("R18", "no token -> 401", req("GET", "/deployments/d1"), 401, "unauthenticated")
    expect_status("R18", "unknown token -> 401", req("GET", "/deployments/d1", "nope"), 401, "unauthenticated")
    expect_status("R18", "team cannot release -> 403", req("POST", "/releases", T1,
                  {"package": "libz", "version": "1.0.0", "day": 0}, k("x")), 403, "forbidden")
    expect_status("R18", "scanner cannot read deployment -> 403", req("GET", "/deployments/d1", SCAN), 403, "forbidden")
    expect_status("R18", "team reads other team's deployment -> 404", req("GET", "/deployments/d2", T1), 404, "not_found")
    expect_status("R18", "unknown deployment -> 404 for ops", req("GET", "/deployments/zz", OPS), 404, "not_found")
    expect_status("R16", "auth before body: no token + bad body -> 401",
                  req("POST", "/releases", None, {"bad": 1}, k("y")), 401, "unauthenticated")
    expect_status("R16", "permission before body: team + bad body -> 403",
                  req("POST", "/releases", T1, {"bad": 1}, k("y")), 403, "forbidden")
    expect_status("R16", "body before stale_time: feed bad body, no key -> 422",
                  req("POST", "/releases", FEED, {"package": "Libz", "version": "1.0.0", "day": 0}, None), 422, "validation_failed")
    expect_status("R17", "reset with duplicate team id -> 422", reset({**RESET, "teams": [
        {"team_id": "t1", "token": "a"}, {"team_id": "t1", "token": "b"}]}), 422, "validation_failed")
    expect_status("R17", "reset with criticality 6 -> 422", reset({**RESET, "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 6, "windows": [0]}]}), 422, "validation_failed")
    expect_status("R17", "reset with window 7 -> 422", reset({**RESET, "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 1, "windows": [7]}]}), 422, "validation_failed")
    expect_status("R17", "reset with unknown team on deployment -> 422", reset({**RESET, "deployments": [
        {"deployment_id": "d1", "team_id": "nope", "criticality": 1, "windows": [0]}]}), 422, "validation_failed")
    expect_status("R15", "reset with unknown top-level field -> 422", reset({**RESET, "extra": 1}), 422, "validation_failed")
    st, _ = reset()
    check("R17", "valid reset -> 204", st == 204, f"status={st}")


def scenario_validation():
    print("-- scenario: validation")
    reset()
    for v in ["01.0.0", "1.0", "1.0.0.0", "1000000000.0.0", "1.0.a", " 1.0.0", "-1.0.0", "1.0.0 "]:
        expect_status("R11", f"release version {v!r} -> 422",
                      req("POST", "/releases", FEED, {"package": "libz", "version": v, "day": 0}, k("v" + v)),
                      422, "validation_failed")
    expect_status("R13", "package 'Libz' -> 422", req("POST", "/releases", FEED,
                  {"package": "Libz", "version": "1.0.0", "day": 0}, k("p1")), 422, "validation_failed")
    expect_status("R13", "package 65 chars -> 422", req("POST", "/releases", FEED,
                  {"package": "a" * 65, "version": "1.0.0", "day": 0}, k("p2")), 422, "validation_failed")
    expect_status("R15", "day as bool -> 422", req("POST", "/releases", FEED,
                  {"package": "libz", "version": "1.0.0", "day": True}, k("b1")), 422, "validation_failed")
    expect_status("R15", "day as float -> 422", req("POST", "/releases", FEED,
                  {"package": "libz", "version": "1.0.0", "day": 1.0}, k("b2")), 422, "validation_failed")
    expect_status("R15", "day negative -> 422", req("POST", "/releases", FEED,
                  {"package": "libz", "version": "1.0.0", "day": -1}, k("b3")), 422, "validation_failed")
    expect_status("R15", "unknown field in body -> 422", req("POST", "/releases", FEED,
                  {"package": "libz", "version": "1.0.0", "day": 0, "x": 1}, k("b4")), 422, "validation_failed")
    expect_status("R15", "malformed json -> 422", req("POST", "/releases", FEED, raw=b"{not json", key=k("b5")),
                  422, "validation_failed")
    expect_status("R31", "missing Idempotency-Key -> 422", req("POST", "/releases", FEED,
                  {"package": "libz", "version": "1.0.0", "day": 0}), 422, "validation_failed")
    expect_status("R31", "Idempotency-Key 201 chars -> 422", req("POST", "/releases", FEED,
                  {"package": "libz", "version": "1.0.0", "day": 0}, "x" * 201), 422, "validation_failed")
    expect_status("R12", "advisory introduced >= fixed -> 422", req("POST", "/advisories", FEED, {
        "advisory_id": "A9", "package": "libz", "ranges": [{"introduced": "2.0.0", "fixed": "1.0.0"}],
        "severity": 1, "likelihood": 1, "day": 0}, k("r1")), 422, "validation_failed")
    expect_status("R12", "advisory 0 ranges -> 422", req("POST", "/advisories", FEED, {
        "advisory_id": "A9", "package": "libz", "ranges": [],
        "severity": 1, "likelihood": 1, "day": 0}, k("r2")), 422, "validation_failed")
    expect_status("R21", "severity 101 -> 422", req("POST", "/advisories", FEED, {
        "advisory_id": "A9", "package": "libz", "ranges": [{"introduced": None, "fixed": None}],
        "severity": 101, "likelihood": 1, "day": 0}, k("r3")), 422, "validation_failed")
    expect_status("R13", "id with space -> 422", req("POST", "/advisories", FEED, {
        "advisory_id": "A 9", "package": "libz", "ranges": [{"introduced": None, "fixed": None}],
        "severity": 1, "likelihood": 1, "day": 0}, k("r4")), 422, "validation_failed")
    expect_status("R13", "criticality change to bool -> 422", req("POST", "/deployments/d1/changes", OPS,
                  {"day": 0, "criticality": True}, k("c1")), 422, "validation_failed")
    expect_status("R25", "change with neither criticality nor windows -> 422",
                  req("POST", "/deployments/d1/changes", OPS, {"day": 0}, k("c2")), 422, "validation_failed")


def scenario_days_and_conflicts():
    print("-- scenario: days, conflicts, idempotency")
    reset()
    expect_status("R20", "release day 5 -> 201", req("POST", "/releases", FEED,
                  {"package": "libz", "version": "1.0.0", "day": 5}, k("r5")), 201)
    expect_status("R10", "release day 4 after day 5 -> 409 stale_time", req("POST", "/releases", FEED,
                  {"package": "libz", "version": "1.1.0", "day": 4}, k("r4")), 409, "stale_time")
    expect_status("R20", "duplicate release -> 409 already_released", req("POST", "/releases", FEED,
                  {"package": "libz", "version": "1.0.0", "day": 6}, k("r6")), 409, "already_released")
    expect_status("R16", "stale_time before state: duplicate release at old day -> 409 stale_time",
                  req("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 2}, k("r2b")),
                  409, "stale_time")
    expect_status("R21", "advisory day 6", req("POST", "/advisories", FEED, {
        "advisory_id": "A1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
        "severity": 75, "likelihood": 120, "day": 6}, k("a1")), 201)
    st, body = req("POST", "/advisories", FEED, {
        "advisory_id": "A1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
        "severity": 75, "likelihood": 120, "day": 7}, k("a1b"))
    expect_status("R21", "duplicate advisory id -> 409 already_exists", (st, body), 409, "already_exists")
    st, body = req("POST", "/advisories/A1/exploited", FEED, {"day": 8}, k("e1"))
    check("R22", "exploited day 8 -> 200 exploited_day 8",
          st == 200 and body["advisory"]["exploited_day"] == 8, f"status={st} body={body}")
    expect_status("R22", "exploited again -> 409 already_exploited",
                  req("POST", "/advisories/A1/exploited", FEED, {"day": 9}, k("e2")), 409, "already_exploited")
    expect_status("R22", "exploited unknown advisory -> 404",
                  req("POST", "/advisories/ZZ/exploited", FEED, {"day": 9}, k("e3")), 404, "not_found")
    expect_status("R23", "scan unknown release -> 409 unknown_release", req("POST", "/deployments/d1/scans", SCAN,
                  {"day": 9, "packages": [{"package": "libz", "version": "9.9.9"}]}, k("s1")), 409, "unknown_release")
    expect_status("R23", "scan duplicate package -> 422", req("POST", "/deployments/d1/scans", SCAN,
                  {"day": 9, "packages": [{"package": "libz", "version": "1.0.0"}] * 2}, k("s2")), 422, "validation_failed")
    expect_status("R10", "late scan day 3 within 14 of highest day -> 200 (X8)", req("POST", "/deployments/d1/scans", SCAN,
                  {"day": 3, "packages": []}, k("s3")), 200)
    expect_status("R10", "release day 20 raises highest accepted day to 20", req("POST", "/releases", FEED,
                  {"package": "libz", "version": "9.0.0", "day": 20}, k("s4")), 201)
    expect_status("R10", "scan day 5 (15 below highest 20) -> 409 stale_time", req("POST", "/deployments/d1/scans", SCAN,
                  {"day": 5, "packages": []}, k("s5")), 409, "stale_time")


def scenario_lifecycle():
    print("-- scenario: exposure lifecycle, plans, summary")
    reset()
    req("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}, k("l1"))
    req("POST", "/releases", FEED, {"package": "libz", "version": "1.2.0", "day": 0}, k("l2"))
    req("POST", "/releases", FEED, {"package": "libz", "version": "1.1.0", "day": 0}, k("l3a"))
    req("POST", "/releases", FEED, {"package": "libz", "version": "1.10.0", "day": 0}, k("l3"))
    req("POST", "/advisories", FEED, {"advisory_id": "A1", "package": "libz",
        "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": 75, "likelihood": 120, "day": 1}, k("l4"))
    st, body = req("POST", "/deployments/d1/scans", SCAN,
                   {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]}, k("l5"))
    check("R23", "scan day 2 -> 200", st == 200, f"status={st} {body}")
    st, body = req("GET", "/exposures", OPS)
    exp = body["exposures"] if st == 200 else []
    check("R26", "exposure opened day 2, fix_by 32 (sev 75 -> +30), version 1.0.0",
          len(exp) == 1 and exp[0]["opened_day"] == 2 and exp[0]["fix_by"] == 32 and exp[0]["version"] == "1.0.0"
          and exp[0]["exploited"] is False and exp[0]["overdue"] is False and
          set(exp[0]) - {"via", "accepted_until"} ==
          {"deployment_id", "advisory_id", "ecosystem", "package", "version", "opened_day", "fix_by", "exploited", "overdue"}
          and set(exp[0]) <= {"deployment_id", "advisory_id", "ecosystem", "package", "version", "opened_day", "fix_by",
                              "exploited", "overdue", "via", "accepted_until"}
          and exp[0].get("accepted_until") is None
          and exp[0].get("via", ["libz"]) == ["libz"]
          and exp[0]["ecosystem"] == "plain",
          f"{st} {body}")
    req("POST", "/deployments/d1/scans", SCAN, {"day": 3, "packages": [{"package": "libz", "version": "1.1.0"}]}, k("l6"))
    st, body = req("GET", "/exposures", T1)
    e = body["exposures"]
    check("R2", "in-range move 1.0.0->1.1.0 keeps opened_day 2 and fix_by 32, version updates",
          len(e) == 1 and e[0]["opened_day"] == 2 and e[0]["fix_by"] == 32 and e[0]["version"] == "1.1.0", f"{body}")
    st, body = req("POST", "/plans", OPS, {"day": 3, "slots": 5}, k("p1"))
    check("R28", "plan day 3 -> 201", st == 201, f"status={st} {body}")
    ups = body["plan"]["upgrades"] if st == 201 else []
    check("R3", "plan upgrades d1 libz to a released newer version outside range (1.2.0 or 1.10.0; D8: judged by check_plan, not §14)",
          ups in ([{"deployment_id": "d1", "ecosystem": "plain", "package": "libz", "version": "1.2.0"}],
                  [{"deployment_id": "d1", "ecosystem": "plain", "package": "libz", "version": "1.10.0"}]), f"{ups}")
    expect_status("R28", "second plan same day -> 409 already_planned",
                  req("POST", "/plans", OPS, {"day": 3, "slots": 5}, k("p2")), 409, "already_planned")
    st, body = req("GET", "/exposures", OPS)
    check("R1", "plan does not change exposure or packages",
          len(body["exposures"]) == 1 and body["exposures"][0]["version"] == "1.1.0",
          f"{body}")
    st, body = req("GET", "/deployments/d1", OPS)
    check("R1", "plan does not change deployed packages",
          body["deployment"]["packages"] == [{"ecosystem": "plain", "package": "libz", "version": "1.1.0"}], f"{body}")
    req("POST", "/deployments/d1/scans", SCAN, {"day": 4, "packages": [{"package": "libz", "version": "1.2.0"}]}, k("l7"))
    st, body = req("GET", "/exposures", OPS)
    check("R2", "scan to 1.2.0 closes the exposure", st == 200 and body["exposures"] == [], f"{body}")
    req("POST", "/deployments/d1/scans", SCAN, {"day": 5, "packages": [{"package": "libz", "version": "1.0.0"}]}, k("l8"))
    st, body = req("GET", "/exposures", OPS)
    check("R2", "re-holding opens a NEW exposure at day 5",
          len(body["exposures"]) == 1 and body["exposures"][0]["opened_day"] == 5 and body["exposures"][0]["fix_by"] == 35, f"{body}")
    st, body = req("GET", "/deployments/d1", T1)
    check("R24", "deployment fields and last_scan_day 5",
          body["deployment"]["last_scan_day"] == 5 and body["deployment"]["packages"] == [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"}]
          and body["deployment"]["criticality"] == 3 and body["deployment"]["windows"] == [0, 3], f"{body}")
    st, body = req("GET", "/summary", OPS)
    check("R29", "summary day 5 open 1 risk = 3*75*1*1 = 225",
          st == 200 and body == {"day": 5, "open_exposures": 1, "overdue": 0, "exploited_open": 0, "risk": 225}, f"{body}")
    req("POST", "/advisories/A1/exploited", FEED, {"day": 6}, k("l9"))
    st, body = req("GET", "/summary", OPS)
    check("R29", "exploited day 6 weight 3*75*10 = 2250 and exploited_open 1",
          body.get("risk") == 2250 and body.get("exploited_open") == 1, f"{body}")
    st, body = req("POST", "/deployments/d1/changes", OPS, {"day": 36, "criticality": 5}, k("c3"))
    check("R25", "change day 36 -> 200 criticality 5", st == 200 and body["deployment"]["criticality"] == 5, f"{body}")
    st, body = req("GET", "/exposures", T1)
    e = body["exposures"]
    check("R5", "change does not move fix_by (35); overdue true since 36 > 35",
          len(e) == 1 and e[0]["fix_by"] == 35 and e[0]["overdue"] is True and e[0]["exploited"] is True, f"{body}")
    st, body = req("GET", "/summary", OPS)
    check("R29", "summary day 36: weight 5*75*10*5 = 18750 overdue 1",
          body.get("risk") == 18750 and body.get("overdue") == 1 and body.get("day") == 36, f"{body}")
    st, body = req("GET", "/exposures?limit=0", OPS)
    expect_status("R27", "limit=0 -> 422", (st, body), 422, "validation_failed")
    st, body = req("GET", "/exposures?limit=501", OPS)
    expect_status("R27", "limit=501 -> 422", (st, body), 422, "validation_failed")
    st, body = req("GET", "/exposures?after=nosep", OPS)
    expect_status("R27", "after without slash -> 422", (st, body), 422, "validation_failed")
    st, body = req("GET", "/exposures?deployment_id=d2", T1)
    expect_status("R27", "other team's deployment_id -> 404", (st, body), 404, "not_found")
    st, body = req("GET", "/exposures?deployment_id=nope", OPS)
    expect_status("R27", "unknown deployment_id -> 404", (st, body), 404, "not_found")


def scenario_idempotency_and_tokens():
    print("-- scenario: idempotency and tokens")
    reset()
    body = {"package": "libz", "version": "1.0.0", "day": 0}
    s1 = req("POST", "/releases", FEED, body, "idem-1")
    s2 = req("POST", "/releases", FEED, body, "idem-1")
    check("R31", "same key same body replays identical 201", s1 == s2 and s1[0] == 201, f"{s1} vs {s2}")
    expect_status("R31", "same key different body -> 409 idempotency_key_reuse",
                  req("POST", "/releases", FEED, {"package": "libz", "version": "1.1.0", "day": 0}, "idem-1"),
                  409, "idempotency_key_reuse")
    expect_status("R31", "same key different path -> 409 idempotency_key_reuse",
                  req("POST", "/advisories", FEED, {"advisory_id": "A9", "package": "libz",
                      "ranges": [{"introduced": None, "fixed": None}], "severity": 1, "likelihood": 1, "day": 0},
                      "idem-1"), 409, "idempotency_key_reuse")
    refusal1 = req("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}, "idem-2")
    refusal2 = req("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}, "idem-2")
    check("R31", "refusal (already_released) replayed identically", refusal1 == refusal2 and refusal1[0] == 409,
          f"{refusal1} vs {refusal2}")
    first = req("POST", "/releases", FEED, {"package": "libz", "version": "1.1.0", "day": 9}, "idem-3")
    req("POST", "/releases", FEED, {"package": "libz", "version": "1.3.0", "day": 10}, "idem-4")
    stale = req("POST", "/releases", FEED, {"package": "libz", "version": "1.1.0", "day": 9}, "idem-3")
    check("R31", "repeat of earlier request recognised before stale_time (highest day now 10)",
          first[0] == 201 and stale == first, f"first={first} replay={stale}")
    expect_status("R19", "token with role and team_id -> 422", req("POST", "/tokens", OPS,
                  {"token": "n1", "day": 10, "role": "feed", "team_id": "t1"}, "tk1"), 422, "validation_failed")
    expect_status("R19", "token with neither -> 422", req("POST", "/tokens", OPS,
                  {"token": "n1", "day": 10}, "tk2"), 422, "validation_failed")
    expect_status("R19", "token for unknown team -> 404", req("POST", "/tokens", OPS,
                  {"token": "n1", "day": 10, "team_id": "zz"}, "tk3"), 404, "not_found")
    expect_status("R19", "token reuse of ops token -> 409 token_taken", req("POST", "/tokens", OPS,
                  {"token": OPS, "day": 10, "team_id": "t1"}, "tk4"), 409, "token_taken")
    st, body = req("POST", "/tokens", OPS, {"token": "t1-new", "day": 10, "team_id": "t1"}, "tk5")
    check("R19", "new team token 200 without echoing token",
          st == 200 and body == {"token": {"team_id": "t1", "day": 10}}, f"{st} {body}")
    expect_status("R19", "old team token now 401", req("GET", "/deployments/d1", T1), 401, "unauthenticated")
    st, body = req("GET", "/deployments/d1", "t1-new")
    check("R19", "new team token works", st == 200, f"{st} {body}")
    st, body = req("POST", "/tokens", OPS, {"token": "feed-2", "day": 10, "role": "feed"}, "tk6")
    check("R19", "new feed token 200", st == 200 and body == {"token": {"role": "feed", "day": 10}}, f"{st} {body}")
    expect_status("R19", "old feed token now 401", req("POST", "/releases", FEED,
                  {"package": "libz", "version": "9.0.0", "day": 10}, "idem-9"), 401, "unauthenticated")
    first = req("POST", "/releases", "feed-2", {"package": "libz", "version": "1.0.0", "day": 0}, "idem-1")
    check("R31", "keys survive feed token change: same key and body replays first response",
          first == s1, f"first={first} s1={s1}")


def scenario_export_import():
    print("-- scenario: export/import")
    reset()
    req("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}, "x1")
    req("POST", "/advisories", FEED, {"advisory_id": "A1", "package": "libz",
        "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": 75, "likelihood": 120, "day": 1}, "x2")
    req("POST", "/deployments/d1/scans", SCAN, {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]}, "x3")
    st, doc = req("GET", "/_test/export")
    check("R32", "export 200 JSON", st == 200 and isinstance(doc, dict), f"{st}")
    reset()
    st, _ = req("POST", "/_test/import", body=doc)
    check("R32", "import of own export -> 204", st == 204, f"{st}")
    st, body = req("GET", "/exposures", OPS)
    check("R32", "exposures restored", st == 200 and len(body["exposures"]) == 1, f"{body}")
    expect_status("R31", "completed response restored: replay of x1",
                  req("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}, "x1"), 201)
    st, _ = req("POST", "/_test/import", body={"not": "ours"})
    check("R32", "foreign document -> 422", st == 422, f"{st}")
    tampered = json.dumps(doc).replace('"libz"', '"libx"', 1)
    st, _ = req("POST", "/_test/import", raw=tampered.encode())
    check("R32", "tampered export (package renamed) -> 422", st == 422, f"{st}")
    st2, body2 = req("GET", "/summary", OPS)
    check("R32", "failed import changed nothing", st2 == 200 and body2.get("day") == 2, f"{body2}")


def scenario_amendments():
    print("-- scenario: R34-R39 amendments")
    expect_status("R35", "reset team_id with space -> 422", reset({**RESET, "teams": [
        {"team_id": "t 1", "token": "a"}]}), 422, "validation_failed")
    expect_status("R35", "reset empty token -> 422", reset({**RESET, "teams": [
        {"team_id": "t1", "token": ""}]}), 422, "validation_failed")
    reset()
    expect_status("R35", "advisory id 'A/1' -> 422", req("POST", "/advisories", FEED, {
        "advisory_id": "A/1", "package": "libz", "ranges": [{"introduced": None, "fixed": None}],
        "severity": 1, "likelihood": 1, "day": 0}, k("am1")), 422, "validation_failed")
    expect_status("R35", "token-issue team_id 'bad id' -> 422", req("POST", "/tokens", OPS,
                  {"token": "zz", "day": 0, "team_id": "bad id"}, k("am2")), 422, "validation_failed")
    expect_status("R35", "malformed deployment id in path -> 404 for ops", req("GET", "/deployments/bad%20id", OPS),
                  404, "not_found")
    expect_status("R35", "malformed deployment id in path -> 404 for scanner", req(
                  "POST", "/deployments/bad%20id/scans", SCAN, {"day": 0, "packages": []}, k("am3")), 404, "not_found")
    expect_status("R35", "malformed after id -> 422", req("GET", "/exposures?after=bad%20id/x", OPS),
                  422, "validation_failed")
    expect_status("R36", "bad limit + unknown deployment_id -> 422 (validation first)",
                  req("GET", "/exposures?limit=0&deployment_id=nope", OPS), 422, "validation_failed")
    expect_status("R36", "unknown deployment_id alone -> 404",
                  req("GET", "/exposures?deployment_id=nope", OPS), 404, "not_found")
    st, body = req("GET", "/summary", OPS)
    check("R34", "summary day 0 right after reset (no clock)", st == 200 and body.get("day") == 0, f"{body}")
    req("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 7}, k("am4"))
    st, body = req("GET", "/summary", OPS)
    check("R34", "summary day follows accepted day 7", st == 200 and body.get("day") == 7, f"{body}")
    # R37: canonical body replay
    s1 = req("POST", "/releases", FEED, {"package": "libz", "version": "1.1.0", "day": 7}, "canon-1")
    raw = b'{ "day" : 7,\n "version":"1.1.0", "package": "libz" }'
    s2 = req("POST", "/releases", FEED, raw=raw, key="canon-1")
    check("R37", "reordered keys and whitespace replay the first response", s1[0] == 201 and s2 == s1,
          f"{s1} vs {s2}")
    # R37: pre-key refusals are not stored
    req("POST", "/releases", None, {"package": "libz", "version": "1.2.0", "day": 7}, "unstored-1")
    expect_status("R37", "401 with key not stored: same key with valid token -> 201",
                  req("POST", "/releases", FEED, {"package": "libz", "version": "1.2.0", "day": 7}, "unstored-1"),
                  201)
    req("POST", "/releases", FEED, {"package": "libz", "version": "1.3.0", "day": 7}, "unstored-2")
    req("POST", "/releases", FEED, {"package": "libz", "version": "1.3.0", "day": 7}, "unstored-2")
    expect_status("R37", "422 body-validation with key not stored: same key valid body -> 201",
                  req("POST", "/advisories", FEED, {"advisory_id": "Z", "package": "libz", "ranges": [],
                      "severity": 1, "likelihood": 1, "day": 7}, "unstored-3"), 422, "validation_failed")
    expect_status("R37", "same key, valid body after 422 -> 201",
                  req("POST", "/advisories", FEED, {"advisory_id": "Z", "package": "libz",
                      "ranges": [{"introduced": None, "fixed": None}], "severity": 1, "likelihood": 1, "day": 7},
                      "unstored-3"), 201)
    expect_status("R37", "path 404 with key not stored: scan unknown deployment then valid scan with same key",
                  req("POST", "/deployments/zz/scans", SCAN, {"day": 7, "packages": []}, "unstored-4"), 404, "not_found")
    expect_status("R37", "same key after path 404 -> 200 (not replayed)",
                  req("POST", "/deployments/d1/scans", SCAN, {"day": 7, "packages": []}, "unstored-4"), 200)
    # R37: keys scoped per caller
    expect_status("R37", "scanner key equal to feed key on other path is not a reuse",
                  req("POST", "/deployments/d2/scans", SCAN, {"day": 7, "packages": []}, "cx-1"), 200)
    expect_status("R37", "feed key cx-1 is independent of scanner key cx-1 -> 201",
                  req("POST", "/releases", FEED, {"package": "pkg-x", "version": "1.0.0", "day": 7}, "cx-1"), 201)
    expect_status("R37", "scanner's own key reuse on other path -> 409 idempotency_key_reuse",
                  req("POST", "/deployments/d1/scans", SCAN, {"day": 7, "packages": []}, "cx-1"),
                  409, "idempotency_key_reuse")
    # R37: stored refusals replay after key step, even if state would now allow it
    reset()
    req("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}, "stored-1")
    s1 = req("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}, "stored-2")
    s2 = req("POST", "/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}, "stored-2")
    check("R37", "stored 409 already_released replays identically", s1 == s2 and s1[0] == 409, f"{s1} {s2}")
    # R39: summary counts and rule-4 must-fill with slots remaining
    reset()
    for v in ["1.0.0", "1.2.0"]:
        req("POST", "/releases", FEED, {"package": "libz", "version": v, "day": 0}, f"r39-{v}")
    req("POST", "/advisories", FEED, {"advisory_id": "A1", "package": "libz",
        "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}], "severity": 75, "likelihood": 1, "day": 1}, "r39-a")
    req("POST", "/deployments/d1/scans", SCAN, {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]}, "r39-s")
    st, body = req("POST", "/plans", OPS, {"day": 3, "slots": 5}, "r39-p")
    check("R39", "rule 4: slots remain, closing upgrade to 1.2.0 must be in plan",
          st == 201 and {"deployment_id": "d1", "ecosystem": "plain", "package": "libz", "version": "1.2.0"} in body["plan"]["upgrades"],
          f"{st} {body}")
    st, body = req("GET", "/summary", OPS)
    check("R39", "summary counts open=1 overdue=0 exploited_open=0 risk=225 at day 3",
          body == {"day": 3, "open_exposures": 1, "overdue": 0, "exploited_open": 0, "risk": 225}, f"{body}")


if __name__ == "__main__":
    scenario_auth_and_health()
    scenario_validation()
    scenario_days_and_conflicts()
    scenario_lifecycle()
    scenario_idempotency_and_tokens()
    scenario_export_import()
    scenario_amendments()
    passed = sum(RESULTS)
    print(f"TOTAL {passed}/{len(RESULTS)} passed")
    sys.exit(0 if passed == len(RESULTS) else 1)
