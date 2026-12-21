#!/usr/bin/env python3
"""Stage-4 probe for X16 (accepted exposures and the starting policy). Spec: stage-4.md "Accepted risk" and "A starting policy".

Checks, on a running service:
  (a) an acceptance covering a day makes the exposure accepted on that day: accepted_until set,
      overdue false, on the day read and not before its `from`
  (b) an acceptance that ended before the read day no longer applies
  (c) acceptance on an exposure with no open exposure -> 409 not_exposed
  (d) a team may not accept another team's deployment -> 404 not_found

The plan-list filter (accepted exposures left off a starting policy) is covered by the WI-4.3
differential against 2c387ef and by check_plan rule 4 in measure4, not by this probe.

Usage: probe_s4_accepted.py <base>. Resets the service itself. Stdlib only. Run one at a time.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s4_common import FEED, OPS, T1, T2, Probe  # noqa: E402


def exposure(p, as_of, dep, adv="A1"):
    st, _, raw = p.raw("GET", f"/exposures?as_of={as_of}&limit=500", OPS)
    if st != 200:
        return None
    hits = [r for r in json.loads(raw)["exposures"]
            if r["deployment_id"] == dep and r["advisory_id"] == adv]
    return hits[0] if hits else None


def accept(p, token, dep, adv, day, until):
    return p.raw("POST", "/acceptances", token, {
        "deployment_id": dep, "advisory_id": adv, "until": until, "day": day}, p.newkey())


def main():
    p = Probe(sys.argv[1])
    p.reset()
    for v in ("1.0.0", "1.1.0"):
        p.release("libz", v, 0)
    p.advisory("A1", "libz", None, "1.1.0", day=0, severity=60)
    p.scan("d1", 0, [("libz", "1.0.0")])
    p.scan("d2", 0, [("libz", "1.0.0")])
    p.check("setup: d1 exposed at day 0", exposure(p, 0, "d1") is not None, "")

    st, _, raw = accept(p, T1, "d1", "A1", day=3, until=10)
    p.check("accept d1 A1 from 3 to 10 -> 201", st == 201, f"{st} {raw[:120]}")
    p.scan("d1", 4, [("libz", "1.0.0")])
    e4 = exposure(p, 4, "d1")
    p.check("(a) day 4 accepted: accepted_until 10", e4 is not None and e4.get("accepted_until") == 10,
            str(e4))
    p.check("(a) day 4 accepted: not overdue", e4 is not None and e4.get("overdue") is False, str(e4))
    e2 = exposure(p, 2, "d1")
    p.check("(a) day 2 before from: accepted_until null", e2 is not None and e2.get("accepted_until") is None,
            str(e2))
    p.scan("d1", 11, [("libz", "1.0.0")])
    e11 = exposure(p, 11, "d1")
    p.check("(b) day 11 after until: no longer accepted", e11 is not None and e11.get("accepted_until") is None,
            str(e11))

    st, _, raw = accept(p, T2, "d2", "A9", day=11, until=12)
    p.check("(c) unknown advisory on d2 -> 409 not_exposed", st == 409 and b"not_exposed" in raw,
            f"{st} {raw[:120]}")
    st, _, raw = accept(p, T1, "d2", "A1", day=11, until=12)
    p.check("(d) team t1 accepts t2's d2 -> 404 not_found", st == 404 and b"not_found" in raw,
            f"{st} {raw[:120]}")
    return p.finish("ACCEPTED")


if __name__ == "__main__":
    sys.exit(main())
