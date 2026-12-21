#!/usr/bin/env python3
"""Stage-4 timeline content probe (X5 moments, X6 fix_by on the day read, X7 late scans,
X12 failed upgrades). Reads the service's own answers and checks them against the timeline
written in the comments. Not the simulator: every expected value is worked out here by hand.

Usage: probe_s4_timeline.py <base>. Resets the service itself. Stdlib only. Run one at a time.
Spec §9: fix_by = opened_day + 7 (severity >= 90), +30 (70-89), +90 (40-69), +180 (below 40).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s4_common import FEED, OPS, Probe  # noqa: E402


def rows(p, as_of):
    st, _, raw = p.raw("GET", f"/exposures?as_of={as_of}&limit=500", OPS)
    return json.loads(raw)["exposures"] if st == 200 else None


def find(listed, dep, adv="A1"):
    return [r for r in (listed or []) if r["deployment_id"] == dep and r["advisory_id"] == adv]


def amend(p, adv, day, **changes):
    body = {"day": day, **changes}
    return p.raw("POST", f"/advisories/{adv}/amendments", FEED, body, p.newkey())


def main():
    p = Probe(sys.argv[1])
    p.reset()
    # Timeline. libz 1.0.0 / 1.1.0 / 1.2.0 exist from day 0.
    for v in ("1.0.0", "1.1.0", "1.2.0"):
        p.release("libz", v, 0)
    # Day 0: A1 covers below 1.1.0, severity 50 (fix_by band +90). d1 runs 1.1.0 (not covered),
    # d2 runs 1.0.0 (covered).
    p.advisory("A1", "libz", None, "1.1.0", day=0, severity=50)
    p.scan("d1", 0, [("libz", "1.1.0")])
    p.scan("d2", 0, [("libz", "1.0.0")])
    p.check("X5 day 0: d1 (1.1.0) not exposed", not find(rows(p, 0), "d1"), str(rows(p, 0)))
    d2 = find(rows(p, 0), "d2")
    p.check("X5 day 0: d2 exposed from day 0", len(d2) == 1 and d2[0]["opened_day"] == 0,
            str(d2))
    # as_of runs from 0 to the highest accepted day (stage-3 spec §3), so day 1 needs an event first.
    p.scan("d1", 1, [("libz", "1.1.0")])
    p.check("as_of 1 readable", rows(p, 1) is not None, "")
    # Day 2: the feed widens A1 to below 1.2.0, so d1 (1.1.0) opens at the amendment's moment.
    p.check("amend day 2 -> 200", amend(p, "A1", 2, ranges=[{"introduced": None, "fixed": "1.2.0"}])[0]
            == 200, "")
    p.check("X5 as_of 1: d1 still closed", rows(p, 1) is not None and not find(rows(p, 1), "d1"), "")
    d1 = find(rows(p, 2), "d1")
    p.check("X5 as_of 2: d1 opened at the amendment's day 2", len(d1) == 1 and d1[0]["opened_day"] == 2,
            str(d1))
    # Day 4: severity goes to 95 (band +7). Reads of earlier days keep their severity.
    p.check("amend day 4 severity 95 -> 200", amend(p, "A1", 4, severity=95)[0] == 200, "")
    d2_4 = find(rows(p, 4), "d2")
    p.check("X6 as_of 4: d2 fix_by 0+7 on the read day", d2_4 and d2_4[0]["fix_by"] == 7, str(d2_4))
    p.check("X6 as_of 3: d2 fix_by still 0+90 (earlier severity)",
            find(rows(p, 3), "d2")[0]["fix_by"] == 90, "")
    d1_4 = find(rows(p, 4), "d1")
    p.check("X6 as_of 4: d1 fix_by 2+7", d1_4 and d1_4[0]["fix_by"] == 9, str(d1_4))
    # Day 5: the feed narrows A1 back below 1.1.0, so d1 closes at its moment.
    p.check("amend day 5 narrow -> 200", amend(p, "A1", 5, ranges=[{"introduced": None, "fixed": "1.1.0"}])[0]
            == 200, "")
    p.check("X5 as_of 4: d1 still open before the narrowing", find(rows(p, 4), "d1"), "")
    p.check("X5 as_of 5: d1 closed at the narrowing", not find(rows(p, 5), "d1"), "")
    p.check("X5 as_of 5: d2 still exposed", find(rows(p, 5), "d2"), "")
    # Day 6: withdrawal closes every A1 exposure.
    p.check("withdraw A1 day 6 -> 200", p.raw("POST", "/advisories/A1/withdrawal", FEED,
                                             {"day": 6}, p.newkey())[0] == 200, "")
    p.check("X5 as_of 5: A1 rows exist before the withdrawal", find(rows(p, 5), "d2"), "")
    p.check("X5 as_of 6: withdrawal closes d2's A1", not find(rows(p, 6), "d2"), str(rows(p, 6)))
    # Day 7: A3 (fixed 1.2.0, severity 95) published; d1 runs 1.1.0 and is exposed; a plan asks
    # for an upgrade, but nothing scans the upgrade, so the exposure must stay (X12).
    p.advisory("A3", "libz", None, "1.2.0", day=7, severity=95)
    before = rows(p, 7)
    d1_a3 = find(before, "d1", "A3")
    p.check("X5 as_of 7: d1 exposed to A3 from its publication", d1_a3 and d1_a3[0]["opened_day"] == 7,
            str(d1_a3))
    st, _, _ = p.raw("POST", "/plans", OPS, {"day": 7, "slots": 2}, p.newkey())
    p.check("X12 plan day 7 -> 201", st == 201, str(st))
    after = rows(p, 7)
    p.check("X12 failed upgrade: reads at day 7 unchanged after the plan", before == after,
            "rows differ after the plan")
    p.check("X12 deployment still runs 1.1.0 (plan changed no version)",
            d1_a3 and d1_a3[0].get("version") == "1.1.0", str(d1_a3))
    # Day 8: d1 scans 1.2.0, so A3 closes at its moment. A late scan dated day 7 then says d1
    # was already on 1.2.0 on day 7 (X7): as_of 7 must lose d1's A3 row.
    p.scan("d1", 8, [("libz", "1.2.0")])
    p.check("X12 scan changes what runs: d1 A3 closed at day 8", not find(rows(p, 8), "d1", "A3"), "")
    p.check("X7 before the late scan: as_of 7 still shows d1 A3", find(rows(p, 7), "d1", "A3"), "")
    p.scan("d1", 7, [("libz", "1.2.0")])
    p.check("X7 late scan dated 7 rewrites as_of 7: d1 A3 gone", not find(rows(p, 7), "d1", "A3"),
            str(find(rows(p, 7), "d1", "A3")))
    p.check("X7 late scan leaves as_of 6 unchanged (no d1 A3 before publication)",
            not find(rows(p, 6), "d1", "A3"), "")
    return p.finish("TIMELINE")


if __name__ == "__main__":
    sys.exit(main())
