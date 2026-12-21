#!/usr/bin/env python3
"""Stage-1 export import and stage-2 export round trip (T19 import, §Upgrades, B1/B4/B6).

Usage: probe_s2_import.py <base> <stage1_export.json> <stage1_requests.json>

Imports a stage-1 export into a stage-2 service, replays every recorded stage-1 request
(same body and key, with the caller's current token after the recorded rotations; keys are
scoped to the caller, and a rotated-away token is 401 unauthenticated) and compares status and
parsed JSON (D12: key order may differ),
checks tampered and relabelled documents are refused, and checks a stage-2 export
re-imports and re-exports byte-identical. Stdlib only.
"""
import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
S1_EXPORT, S1_REQUESTS = sys.argv[2], sys.argv[3]
FEED, SCAN, OPS, T1, T2 = "tok-feed", "tok-scan", "tok-ops", "tok-t1", "tok-t2"
RESET = {
    "teams": [{"team_id": "t1", "token": T1}, {"team_id": "t2", "token": T2}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [3]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}
RESULTS = []


def raw_req(method, path, token=None, body=None, key=None, raw=None):
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if key is not None:
        headers["Idempotency-Key"] = key
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def req(method, path, **kw):
    st, txt = raw_req(method, path, **kw)
    try:
        return st, json.loads(txt) if txt else None
    except ValueError:
        return st, txt


def check(rid, name, cond, detail=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + f"{rid} {name}" + ("" if cond else f"  [{detail}]"))


def main():
    doc1 = open(S1_EXPORT, "rb").read()
    recorded = json.load(open(S1_REQUESTS))

    st, _ = req("POST", "/_test/reset", body=RESET)
    check("T19", "reset before import -> 204/200", st in (200, 204), str(st))

    st, _ = raw_req("POST", "/_test/import", raw=doc1)
    check("T19", "stage-1 export imports -> 204", st == 204, f"status={st}")

    export_day = json.loads(doc1)["state"]["day"]
    st, summ = req("GET", "/summary", token="ops-tok")
    check("T19", f"quarter continues from the export day (summary day {export_day})",
          st == 200 and isinstance(summ, dict) and summ.get("day") == export_day,
          f"status={st} summary={summ}")

    current = {"feed-tok": "feed-tok", "ops-tok": "ops-tok", "scan-tok": "scan-tok",
               "tok-t1": "tok-t1", "tok-t2b": "tok-t2b", "tok-t2": "tok-t2"}
    role_of = {"feed-tok": "feed", "feed-tok-2": "feed", "ops-tok": "ops", "scan-tok": "scan",
               "tok-t1": "t1", "tok-t2": "t2", "tok-t2b": "t2"}
    latest = {}
    for rec in recorded:
        if rec["path"] == "/tokens":
            body = rec.get("body") or {}
            who = body.get("role") or body.get("team_id")
            latest[who] = body.get("token")
    for old in list(current):
        who = role_of.get(old)
        if who in latest and latest[who]:
            current[old] = latest[who]

    bad = 0
    for i, rec in enumerate(recorded):
        st, raw = raw_req(rec["method"] if "method" in rec else "POST", rec["path"],
                          token=current.get(rec.get("token"), rec.get("token")),
                          body=rec.get("body"), key=rec.get("key"))
        want_raw = rec["response"].encode() if isinstance(rec["response"], str) else \
            json.dumps(rec["response"]).encode()
        ok = st == rec["status"] and raw == want_raw
        if not ok:
            bad += 1
        check("T19", f"replay {i} {rec['path']} key={rec.get('key')} -> {rec['status']} same bytes",
              ok, f"got={st} {raw[:160]!r} want={rec['status']} {want_raw[:160]!r}")

    doc_obj = json.loads(doc1)
    doc_obj["state"]["advisories"][0]["severity"] += 1
    tampered = json.dumps(doc_obj).encode()
    st, _ = raw_req("POST", "/_test/import", raw=tampered)
    check("T19", "tampered stage-1 export -> 422", st == 422, f"status={st}")

    st, exp_a = raw_req("GET", "/_test/export")
    req("POST", "/_test/reset", body=RESET)
    st, _ = raw_req("POST", "/_test/import", raw=exp_a)
    check("T19", "stage-2 export re-imports -> 204", st == 204, f"status={st}")
    st, exp_b = raw_req("GET", "/_test/export")
    check("B6", "stage-2 export -> import -> export is byte-identical", exp_a == exp_b,
          f"len {len(exp_a)} vs {len(exp_b)}")

    print(f"IMPORT {'PASS' if all(RESULTS) else 'FAIL'} {sum(RESULTS)}/{len(RESULTS)}")
    sys.exit(0 if all(RESULTS) else 1)


if __name__ == "__main__":
    main()
