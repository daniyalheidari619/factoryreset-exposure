#!/usr/bin/env python3
"""T23 (T4): GET /exposures?ecosystem filters BEFORE ordering, `after` and `has_more`.

Usage: probe_s2_filter.py http://127.0.0.1:PORT
has_more counts only matching exposures; combines with deployment_id; ecosystem="" or unknown
-> 422 before the deployment lookup (R36); permission before query (feed -> 403).
Imports helpers from probe_s2_versions.py (same directory). Stdlib only.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe_s2_versions as V  # noqa: E402

req, check, reset, key, nxt, rel = V.req, V.check, V.reset, V.key, V.nxt, V.rel
FEED, SCAN, OPS, T1 = V.FEED, V.SCAN, V.OPS, V.T1


def ids(body):
    return [(r["deployment_id"], r["advisory_id"]) for r in (body or {}).get("exposures", [])]


def get(path, token=OPS):
    return req("GET", path, token)


def main():
    reset()
    rel(None, "libz", "1.0.0", 0)
    rel("heron", "libz", "1.0", 0)
    for adv, eco, lo, hi in [("P1", None, "1.0.0", "2.0.0"), ("P2", None, "1.0.0", "2.0.0"),
                             ("H1", "heron", "1.0", "2.0"), ("H2", "heron", "1.0", "2.0"),
                             ("H3", "heron", "1.0", "2.0")]:
        body = {"advisory_id": adv, "package": "libz", "ranges": [{"introduced": lo, "fixed": hi}],
                "severity": 75, "likelihood": 1, "day": nxt()}
        if eco:
            body["ecosystem"] = eco
        st, _ = req("POST", "/advisories", FEED, body, key())
        check(f"setup advisory {adv}", st == 201, st)
    st, _ = req("POST", "/deployments/d1/scans", SCAN, {"day": nxt(), "packages": [
        {"package": "libz", "version": "1.0.0"}, {"ecosystem": "heron", "package": "libz", "version": "1.0"}]}, key())
    check("setup scan d1", st == 200, st)
    st, _ = req("POST", "/deployments/d2/scans", SCAN, {"day": nxt(), "packages": [
        {"ecosystem": "heron", "package": "libz", "version": "1.0"}]}, key())
    check("setup scan d2", st == 200, st)

    heron_all = [("d1", "H1"), ("d1", "H2"), ("d1", "H3"), ("d2", "H1"), ("d2", "H2"), ("d2", "H3")]
    plain_all = [("d1", "P1"), ("d1", "P2")]

    st, b = get("/exposures?ecosystem=heron&limit=6")
    check("T23 heron limit=6 (exactly the 6 heron rows) returns all, has_more false",
          st == 200 and ids(b) == heron_all and b.get("has_more") is False, json.dumps(b)[:300])
    st, b = get("/exposures?limit=6")
    check("T23 control: unfiltered limit=6 over 8 rows has_more true",
          st == 200 and len(ids(b)) == 6 and b.get("has_more") is True, json.dumps(b)[:200])
    st, b = get("/exposures?ecosystem=heron&limit=5")
    check("T23 heron limit=5 returns 5 heron rows, has_more true",
          st == 200 and ids(b) == heron_all[:5] and b.get("has_more") is True, json.dumps(b)[:200])
    st, b = get("/exposures?ecosystem=plain&limit=2")
    check("T23 plain limit=2 returns both plain rows, has_more false",
          st == 200 and ids(b) == plain_all and b.get("has_more") is False, json.dumps(b)[:200])
    st, b = get("/exposures?ecosystem=heron&limit=2")
    check("T23 heron page 1 (limit=2) = d1/H1, d1/H2, has_more true",
          st == 200 and ids(b) == heron_all[:2] and b.get("has_more") is True, json.dumps(b)[:200])
    st, b = get("/exposures?ecosystem=heron&limit=2&after=d1/H2")
    check("T23 heron after=d1/H2 skips plain rows in the cursor walk",
          st == 200 and ids(b) == heron_all[2:4] and b.get("has_more") is True, json.dumps(b)[:200])
    st, b = get("/exposures?ecosystem=heron&limit=2&after=d2/H2")
    check("T23 heron after=d2/H2 returns d2/H3 with has_more false",
          st == 200 and ids(b) == [("d2", "H3")] and b.get("has_more") is False, json.dumps(b)[:200])
    st, b = get("/exposures?ecosystem=heron&after=d1/P2")
    check("T23 heron after=d1/P2 returns only d2 heron rows",
          st == 200 and ids(b) == heron_all[3:], json.dumps(b)[:200])

    st, b = get("/exposures?deployment_id=d2&ecosystem=heron")
    check("T23 deployment_id=d2 + heron returns d2 heron rows only",
          st == 200 and ids(b) == heron_all[3:] and b.get("has_more") is False, json.dumps(b)[:200])
    st, b = get("/exposures?deployment_id=d2&ecosystem=plain")
    check("T23 deployment_id=d2 + plain returns empty, has_more false",
          st == 200 and b.get("exposures") == [] and b.get("has_more") is False, json.dumps(b)[:200])
    st, b = get("/exposures?deployment_id=d1&ecosystem=heron&limit=2")
    check("T23 deployment_id=d1 + heron limit=2 pages within d1 only",
          st == 200 and ids(b) == heron_all[:2] and b.get("has_more") is True, json.dumps(b)[:200])

    st, b = get("/exposures?ecosystem=")
    check("T23 ecosystem= (empty) -> 422 validation_failed",
          st == 422 and isinstance(b, dict) and b.get("error", {}).get("code") == "validation_failed",
          f"status={st}")
    st, b = get("/exposures?ecosystem=debian")
    check("T23 unknown ecosystem -> 422 validation_failed",
          st == 422 and isinstance(b, dict) and b.get("error", {}).get("code") == "validation_failed",
          f"status={st}")
    st, b = get("/exposures?deployment_id=nope&ecosystem=debian")
    check("T23 bad ecosystem + unknown deployment -> 422 (validated before deployment lookup)",
          st == 422, f"status={st} body={json.dumps(b)[:160]}")
    st, b = get("/exposures?deployment_id=nope&ecosystem=heron")
    check("T23 valid ecosystem + unknown deployment -> 404", st == 404, f"status={st}")

    st, b = get("/exposures?ecosystem=heron", FEED)
    check("T23 feed token on filtered exposures -> 403 (permission before query)",
          st == 403, f"status={st}")
    st, b = get("/exposures?ecosystem=heron", T1)
    check("T23 team t1 + heron returns only d1 heron rows",
          st == 200 and ids(b) == heron_all[:3], json.dumps(b)[:200])

    print("T23", "FAIL" if V.FAILS else "PASS", f"({len(V.FAILS)} failed)")
    sys.exit(1 if V.FAILS else 0)


if __name__ == "__main__":
    main()
