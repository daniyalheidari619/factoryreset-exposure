#!/usr/bin/env python3
"""Stage-4 probe for X8 (late-scan window) and D23 (idempotent repeat before stale_time).
Spec: stage-4.md "Late scans". Scope: the window and last_scan_day, not the run-change rule.

Usage: probe_s4_window.py <base>
Resets the service itself. Exit 0 only if every check passes. Stdlib only.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s4_common import OPS, Probe  # noqa: E402


def find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def code(body):
    return body.get("error", {}).get("code") if isinstance(body, dict) else None


def main():
    p = Probe(sys.argv[1])
    p.reset()
    p.release("libz", "1.0.0", 0)
    p.release("libz", "2.0.0", 0)

    st, body, raw = p.scan("d1", 15, [("libz", "1.0.0")])
    p.check("highest scan day 15 on d1 -> 200", st == 200, f"{st} {raw[:200]}")

    st, body, late_raw = p.scan("d1", 1, [("libz", "1.0.0")], key="late-1")
    p.check("late scan day 1 on d1 (14 below highest 15) -> 200", st == 200, f"{st} {late_raw[:200]}")

    st, body, raw = p.scan("d1", 0, [("libz", "1.0.0")])
    p.check("scan day 0 (15 below highest) -> 409 stale_time",
            st == 409 and code(body) == "stale_time", f"{st} {raw[:200]}")

    st, body, raw = p.scan("d1", 1, [("libz", "1.0.0")], key="late-1")
    p.check("D23 repeat of the late scan with same key -> 200, same bytes",
            st == 200 and raw == late_raw, f"{st} {raw[:200]}")

    st, body, raw = p.release("libz", "3.0.0", 14)
    p.check("late scan did not raise the highest day: release day 14 -> 409 stale_time",
            st == 409 and code(body) == "stale_time", f"{st} {raw[:200]}")
    st, body, raw = p.release("libz", "3.0.0", 15)
    p.check("release day 15 (equal to highest) -> 201", st == 201, f"{st} {raw[:200]}")

    st, body, raw = p.raw("GET", "/deployments/d1", OPS)
    p.check("GET /deployments/d1 -> 200", st == 200, f"{st} {raw[:200]}")
    p.check("last_scan_day = highest scan day 15 after a late scan",
            find_key(body, "last_scan_day") == 15, f"last_scan_day={find_key(body, 'last_scan_day')}")

    st, body, raw = p.scan("d2", 3, [("libz", "1.0.0")])
    p.check("late scan day 3 on another deployment (12 below highest) -> 200", st == 200, f"{st} {raw[:200]}")

    return p.finish("WINDOW")


if __name__ == "__main__":
    sys.exit(main())
