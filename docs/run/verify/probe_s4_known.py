#!/usr/bin/env python3
"""Stage-4 probe for X9 (`known` validation on /exposures and /summary). Spec: stage-4.md
"Reading what was known". Validation and boundaries only; the content of a known read
is covered with the X7/X14 probes.

Usage: probe_s4_known.py <base>
Resets the service itself. Exit 0 only if every check passes. Stdlib only.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s4_common import OPS, Probe  # noqa: E402


def is_422(st, body):
    return st == 422 and isinstance(body, dict) and body.get("error", {}).get("code") == "validation_failed"


def main():
    p = Probe(sys.argv[1])
    p.reset()
    p.release("libz", "1.0.0", 0)
    p.release("libz", "2.0.0", 0)
    p.advisory("A1", "libz", "1.0.0", "2.0.0", day=1)
    st, _, raw = p.scan("d1", 10, [("libz", "1.0.0")])
    p.check("setup: scan d1 day 10 (highest accepted day 10) -> 200", st == 200, f"{st} {raw[:150]}")

    for path in ("/exposures", "/summary"):
        st, body, raw = p.raw("GET", f"{path}?known=5", OPS)
        p.check(f"{path}?known=5 without as_of -> 422 validation_failed", is_422(st, body), f"{st} {raw[:150]}")

        st, body, raw = p.raw("GET", f"{path}?as_of=3&known=2", OPS)
        p.check(f"{path}?as_of=3&known=2 (known < as_of) -> 422", is_422(st, body), f"{st} {raw[:150]}")

        st, body, raw = p.raw("GET", f"{path}?as_of=3&known=11", OPS)
        p.check(f"{path}?as_of=3&known=11 (known > highest 10) -> 422", is_422(st, body), f"{st} {raw[:150]}")

        st, body, raw = p.raw("GET", f"{path}?as_of=3&known=x", OPS)
        p.check(f"{path}?as_of=3&known=x (not an integer) -> 422", is_422(st, body), f"{st} {raw[:150]}")

        st, body, raw = p.raw("GET", f"{path}?as_of=99&known=5", OPS)
        p.check(f"{path}?as_of=99&known=5 (as_of above highest) -> 422", is_422(st, body), f"{st} {raw[:150]}")

        st, body, raw = p.raw("GET", f"{path}?as_of=3&known=3", OPS)
        p.check(f"{path}?as_of=3&known=3 (known equal to as_of) -> 200", st == 200, f"{st} {raw[:150]}")

        st, body, raw = p.raw("GET", f"{path}?as_of=3&known=10", OPS)
        p.check(f"{path}?as_of=3&known=10 (known equal to highest) -> 200", st == 200, f"{st} {raw[:150]}")

    st, _, raw = p.scan("d1", 4, [("libz", "1.0.0")], key="d24-late")
    p.check("D24 setup: late scan d1 day 4 on libz 1.0.0 (6 below highest 10) -> 200", st == 200, f"{st} {raw[:150]}")

    st5, _, raw5 = p.raw("GET", "/exposures?as_of=4&known=5", OPS)
    st10, _, raw10 = p.raw("GET", "/exposures?as_of=4&known=10", OPS)
    d1_at_4 = lambda raw: any(e["deployment_id"] == "d1" for e in json.loads(raw)["exposures"])
    p.check("D24 known=5 excludes the late day-4 scan (after the day-10 request) -> no d1 exposure at day 4",
            st5 == 200 and not d1_at_4(raw5), f"{st5} {raw5[:200]}")
    p.check("D24 known=10 includes the late day-4 scan -> d1 exposed to A1 at day 4",
            st10 == 200 and d1_at_4(raw10), f"{st10} {raw10[:200]}")

    return p.finish("KNOWN")


if __name__ == "__main__":
    sys.exit(main())
