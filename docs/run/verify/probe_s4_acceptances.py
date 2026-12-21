#!/usr/bin/env python3
"""Stage-4 probe for X10 (POST /acceptances error paths and the 201 shape). Spec: stage-4.md
"Accepted risk". Writes no late-scan or exposure-read checks; those come with X11.

Usage: probe_s4_acceptances.py <base>
Resets the service itself. Exit 0 only if every check passes. Stdlib only.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s4_common import FEED, OPS, T1, T2, Probe  # noqa: E402


def code(body):
    return body.get("error", {}).get("code") if isinstance(body, dict) else None


def main():
    p = Probe(sys.argv[1])
    p.reset()
    p.release("libz", "1.0.0", 0)
    p.release("libz", "2.0.0", 0)
    p.advisory("A1", "libz", "1.0.0", "2.0.0", day=1)
    st, _, raw = p.scan("d1", 2, [("libz", "1.0.0")])
    p.check("setup: d1 runs libz 1.0.0, so A1 is open on d1 -> scan 200", st == 200, f"{st} {raw[:150]}")

    valid = {"deployment_id": "d1", "advisory_id": "A1", "until": 40, "day": 12}
    st, body, raw = p.raw("POST", "/acceptances", T1, valid, "acc-1")
    want = {"acceptance": {"deployment_id": "d1", "advisory_id": "A1", "from": 12, "until": 40}}
    p.check("valid acceptance by team t1 on own deployment -> 201 with from 12, until 40",
            st == 201 and body == want, f"{st} {raw[:200]}")

    st, body, raw2 = p.raw("POST", "/acceptances", T1, valid, "acc-1")
    p.check("D-idempotent repeat with same key -> 201, same bytes", st == 201 and raw2 == raw, f"{st} {raw2[:200]}")

    st, body, raw = p.raw("POST", "/acceptances", T1, {"deployment_id": "d1", "advisory_id": "A1", "until": 11, "day": 12}, p.newkey())
    p.check("until 11 below day 12 -> 422 validation_failed",
            st == 422 and code(body) == "validation_failed", f"{st} {raw[:200]}")

    st, body, raw = p.raw("POST", "/acceptances", T1, {"deployment_id": "d9", "advisory_id": "A1", "until": 40, "day": 12}, p.newkey())
    p.check("unknown deployment d9 -> 404 not_found", st == 404 and code(body) == "not_found", f"{st} {raw[:200]}")

    st, body, raw = p.raw("POST", "/acceptances", T2, valid, p.newkey())
    p.check("team t2 accepting for team t1's d1 -> 404 not_found", st == 404 and code(body) == "not_found", f"{st} {raw[:200]}")

    st, body, raw = p.raw("POST", "/acceptances", T2, {"deployment_id": "d2", "advisory_id": "A1", "until": 40, "day": 12}, p.newkey())
    p.check("d2 has no open exposure to A1 -> 409 not_exposed", st == 409 and code(body) == "not_exposed", f"{st} {raw[:200]}")

    st, body, raw = p.raw("POST", "/acceptances", T1, {"deployment_id": "d1", "advisory_id": "A9", "until": 40, "day": 12}, p.newkey())
    p.check("unknown advisory A9 on d1 -> 409 not_exposed", st == 409 and code(body) == "not_exposed", f"{st} {raw[:200]}")

    st, body, raw = p.raw("POST", "/acceptances", FEED, valid, p.newkey())
    p.check("feed token cannot accept risk (team or ops only) -> not 2xx",
            st not in (200, 201), f"{st} {raw[:200]}")

    st, body, raw = p.raw("POST", "/acceptances", OPS, {"deployment_id": "d1", "advisory_id": "A1", "until": 40, "day": 13}, p.newkey())
    p.check("ops may accept on any deployment -> 201", st == 201, f"{st} {raw[:200]}")

    return p.finish("ACCEPT")


if __name__ == "__main__":
    sys.exit(main())
