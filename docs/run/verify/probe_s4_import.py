#!/usr/bin/env python3
"""Stage-4 import probe (X13, spec §13 state transfer and §12 replay of stored responses).

Usage: probe_s4_import.py <stage4-base> <stage3-base> <fixtures-dir>
The stage-3 service (s3-final tree) plays the stage-3 request fixture on a fresh data dir, and its
export is imported into the stage-4 service. Checks: a tampered export is 422 and changes nothing;
the real import is 204; every keyed request replays its stage-3 bytes; reads match once the new
stage-4 fields are removed; a scan dated before the highest day is 409 stale_time; a known day
below the highest day is 422. Resets both services itself. Stdlib only.
"""
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s4_common import Probe  # noqa: E402

FEED, OPS, SCAN = "feed-tok", "ops-tok", "scan-tok"

RESET3 = {
    "teams": [{"team_id": "t1", "token": "tok-t1"}, {"team_id": "t2", "token": "tok-t2"}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 5, "windows": [1]},
        {"deployment_id": "d3", "team_id": "t1", "criticality": 1, "windows": [0, 1, 2, 3, 4, 5, 6]},
    ],
    "feed_token": FEED, "scanner_token": SCAN, "ops_token": OPS,
}
NEW_FIELDS = {"amended_day", "withdrawn_day", "accepted_until"}


def call(base, method, path, token=None, body=None, raw=None, key=None):
    headers = {}
    data = raw
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if key is not None:
        headers["Idempotency-Key"] = key
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def strip(value):
    if isinstance(value, dict):
        return {k: strip(v) for k, v in value.items() if k not in NEW_FIELDS}
    if isinstance(value, list):
        return [strip(v) for v in value]
    return value


def code_of(raw):
    try:
        return json.loads(raw)["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return None


def load(fixtures, name):
    with open(os.path.join(fixtures, name), encoding="utf-8") as handle:
        return json.load(handle)


def main():
    s4, s3, fixtures = sys.argv[1], sys.argv[2], sys.argv[3]
    p = Probe(s4)
    requests = load(fixtures, "stage3_requests.json")
    reads = load(fixtures, "stage3_reads.json")

    st, _ = call(s3, "POST", "/_test/reset", body=RESET3)
    p.check("stage-3 reset -> 204", st == 204, str(st))
    live = []
    for item in requests:
        st, raw = call(s3, "POST", item["path"], item["token"], item.get("body"), key=item.get("key"))
        live.append((st, raw))
    p.check("stage-3 replay of fixture statuses match the fixture",
            all(got[0] == item["status"] for got, item in zip(live, requests)),
            str([(g[0], i["status"]) for g, i in zip(live, requests) if g[0] != i["status"]]))
    s3_reads = {}
    for item in reads:
        st, raw = call(s3, "GET", item["path"], item["token"])
        s3_reads[item["path"]] = (st, raw)
    st, export = call(s3, "GET", "/_test/export")
    p.check("stage-3 export -> 200 exposure-export-3",
            st == 200 and export.startswith(b'{"format":"exposure-export-3"'), f"{st} {export[:60]}")

    st, _ = call(s4, "POST", "/_test/reset", body=RESET3)
    p.check("stage-4 reset -> 204", st == 204, str(st))
    tampered = export.replace(b'"day":9', b'"day":8', 1)
    p.check("tamper changes the export", tampered != export, "no match")
    st, raw = call(s4, "POST", "/_test/import", raw=tampered)
    p.check("tampered import -> 422 validation_failed", st == 422 and code_of(raw) == "validation_failed",
            f"{st} {raw[:120]}")
    st, raw = call(s4, "GET", "/advisories/A1", OPS)
    p.check("tampered import changed nothing (A1 still not found)", st == 404, f"{st}")

    st, raw = call(s4, "POST", "/_test/import", raw=export)
    p.check("import of the stage-3 export -> 204", st == 204, f"{st} {raw[:120]}")

    bad = []
    keyed = [(item, live[i]) for i, item in enumerate(requests) if item.get("key")]
    for item, (want_st, want_raw) in keyed:
        st, raw = call(s4, "POST", item["path"], item["token"], item.get("body"), key=item["key"])
        if (st, raw) != (want_st, want_raw):
            bad.append(f"{item['key']} {item['path']} {st} vs {want_st}")
    p.check(f"keyed stage-3 requests replay byte-exact ({len(keyed)} of them)", not bad, "; ".join(bad[:4]))

    diff = []
    for item in reads:
        st4, raw4 = call(s4, "GET", item["path"], item["token"])
        st3, raw3 = s3_reads[item["path"]]
        if st4 != st3:
            diff.append(f"{item['path']} status {st4} vs {st3}")
        elif raw4 != raw3:
            a, b = json.loads(raw4), json.loads(raw3)
            if strip(a) != strip(b):
                diff.append(f"{item['path']} content")
    p.check(f"reads after import match stage-3 reads ({len(reads)} paths, new fields removed)",
            not diff, "; ".join(diff[:4]))

    st, raw = call(s4, "POST", "/deployments/d1/scans", SCAN, {
        "day": 8, "packages": [{"ecosystem": "heron", "package": "libz", "version": "1.1"}]},
        key="imp-stale")
    p.check("scan dated before the highest day (9) -> 409 stale_time",
            st == 409 and code_of(raw) == "stale_time", f"{st} {raw[:120]}")

    st, raw = call(s4, "GET", "/exposures?as_of=5&known=5", OPS)
    p.check("known below the highest day -> 422", st == 422, f"{st} {raw[:120]}")

    st, raw = call(s4, "GET", "/_test/export")
    p.check("stage-4 export after import is exposure-export-4",
            st == 200 and raw.startswith(b'{"format":"exposure-export-4"'), f"{st} {raw[:60]}")
    return p.finish("IMPORT")


if __name__ == "__main__":
    sys.exit(main())
