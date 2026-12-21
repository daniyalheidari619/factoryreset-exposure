#!/usr/bin/env python3
"""Stage-4 probe for X3 (record fields) and X4 (exploit flag `since`). Spec: stage-4.md.

Usage: probe_s4_records.py <base>
Resets the service itself. Exit 0 only if every check passes. Stdlib only.
Scope: needs no amendment or withdrawal endpoint. The withdrawn-advisory 409 (X3, D21) is
added with the X1/X2 probe.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s4_common import Probe  # noqa: E402


def adv_of(body):
    return body.get("advisory", body) if isinstance(body, dict) else {}


def main():
    p = Probe(sys.argv[1])
    p.reset()
    p.release("libz", "1.0.0", 0)
    p.release("libz", "2.0.0", 0)

    st, body, raw = p.advisory("A1", "libz", "1.0.0", "2.0.0", day=1)
    check_ok = st == 201
    p.check("publish A1 day 1 -> 201", check_ok, f"{st} {raw[:200]}")
    rec = adv_of(body)
    p.check("X3 record has amended_day null at publication",
            "amended_day" in rec and rec["amended_day"] is None, f"record={rec}")
    p.check("X3 record has withdrawn_day null at publication",
            "withdrawn_day" in rec and rec["withdrawn_day"] is None, f"record={rec}")
    p.check("X3 record shows current ranges and severity",
            rec.get("ranges") == [{"introduced": "1.0.0", "fixed": "2.0.0"}] and rec.get("severity") == 60,
            f"record={rec}")

    st, body, raw = p.flag("A1", {"day": 4, "since": "x"})
    p.check("X4 since non-integer -> 422 validation_failed",
            st == 422 and body and body.get("error", {}).get("code") == "validation_failed", f"{st} {raw[:200]}")
    st, body, raw = p.flag("A1", {"day": 4, "since": -1})
    p.check("X4 since -1 -> 422 validation_failed",
            st == 422 and body and body.get("error", {}).get("code") == "validation_failed", f"{st} {raw[:200]}")
    st, body, raw = p.flag("A1", {"day": 4, "since": 5})
    p.check("X4 since above flag day 4 -> 422 validation_failed",
            st == 422 and body and body.get("error", {}).get("code") == "validation_failed", f"{st} {raw[:200]}")
    st, body, raw = p.flag("A1", {"day": 4, "since": 0})
    p.check("X4 since 0 before published_day 1 -> 409 before_publication",
            st == 409 and body and body.get("error", {}).get("code") == "before_publication", f"{st} {raw[:200]}")

    st, body, raw = p.flag("A1", {"day": 4, "since": 2})
    p.check("X4 flag with since 2 on day 4 -> 200", st == 200, f"{st} {raw[:200]}")
    p.check("X4 exploited_day = since (2)", adv_of(body).get("exploited_day") == 2, f"{adv_of(body)}")

    p.release("libz", "3.0.0", 5)
    p.advisory("A2", "libz", "1.0.0", "2.0.0", day=5)
    st, body, raw = p.flag("A2", {"day": 6})
    p.check("X4 flag without since -> 200", st == 200, f"{st} {raw[:200]}")
    p.check("X4 exploited_day = flag day (6) when since absent",
            adv_of(body).get("exploited_day") == 6, f"{adv_of(body)}")

    st, body, raw = p.flag("A2", {"day": 7, "since": 7})
    p.check("X4 since equal to flag day 7 on an already-exploited advisory -> 409 already_exploited",
            st == 409 and body and body.get("error", {}).get("code") == "already_exploited",
            f"{st} {raw[:200]}")

    p.release("libz", "4.0.0", 8)
    p.advisory("A3", "libz", "1.0.0", "2.0.0", day=8)
    st, body, raw = p.flag("A3", {"day": 9, "since": 8})
    p.check("X4 since equal to published_day 8 -> 200 with exploited_day 8",
            st == 200 and adv_of(body).get("exploited_day") == 8, f"{st} {raw[:200]}")

    return p.finish("RECORDS")


if __name__ == "__main__":
    sys.exit(main())
