#!/usr/bin/env python3
"""Stage-4 route probe for the per-ecosystem range order on amendments (X1, WI-4.1 route wiring).

A pair valid only in one ecosystem's order must be accepted on an advisory of that ecosystem,
and its reversed pair must be refused with 422. Usage: probe_s4_ecosystem.py <base>
Resets the service itself. Exit 0 only if every check passes. Stdlib only.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s4_common import FEED, Probe  # noqa: E402

CASES = [
    # (advisory, ecosystem, base range, valid pair, reversed pair)
    ("W1", "wren", ("1.0.0", "2.0.0"), ("1.9.0", "1.10.0"), ("1.10.0", "1.9.0")),
    ("W2", "wren", ("1.0.0", "2.0.0"), ("1.0.0-alpha", "1.0.0"), ("1.0.0", "1.0.0-alpha")),
    ("H1", "heron", ("1.0", "2.0"), ("1.0a1", "1.0"), ("1.0", "1.0a1")),
    ("C1", "crane", ("1.0", "2.0"), ("1.0~rc1", "1.0"), ("1.0", "1.0~rc1")),
]


def ranges(pair):
    return [{"introduced": pair[0], "fixed": pair[1]}]


def main():
    p = Probe(sys.argv[1])
    p.reset()
    for i, (adv, eco, base, valid, reversed_pair) in enumerate(CASES):
        day = 1 + 2 * i
        st, body, raw = p.raw("POST", "/advisories", FEED, {
            "advisory_id": adv, "package": "libz", "ecosystem": eco, "ranges": ranges(base),
            "severity": 60, "likelihood": 100, "day": day}, p.newkey())
        p.check(f"{adv} publish in {eco} -> 201", st == 201, f"{st} {raw[:150]}")

        st, body, raw = p.raw("POST", f"/advisories/{adv}/amendments", FEED,
                              {"day": day + 1, "ranges": ranges(valid)}, p.newkey())
        adv_out = body.get("advisory", {}) if isinstance(body, dict) else {}
        p.check(f"{adv} {eco} valid-only pair {valid} -> 200",
                st == 200 and adv_out.get("ranges") == ranges(valid), f"{st} {raw[:200]}")

        st, body, raw = p.raw("POST", f"/advisories/{adv}/amendments", FEED,
                              {"day": day + 1, "ranges": ranges(reversed_pair)}, p.newkey())
        p.check(f"{adv} {eco} reversed pair {reversed_pair} -> 422",
                st == 422 and isinstance(body, dict) and body.get("error", {}).get("code") == "validation_failed",
                f"{st} {raw[:200]}")

    return p.finish("ECOSYSTEM")


if __name__ == "__main__":
    sys.exit(main())
