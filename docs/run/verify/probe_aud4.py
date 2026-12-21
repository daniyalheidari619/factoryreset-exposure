#!/usr/bin/env python3
"""Auditor item 4 (revised), stage 4: byte-exact as_of/known reads and a stored refusal survive
import and restart.

Reads: /exposures and /summary at as_of=4&known=5 and as_of=4&known=10.
Stored refusal: a keyed POST /advisories/A1/amendments with day 3 after highest accepted day 10 is
409 stale_time (stage-1 §3) and is stored under its key; the repeat must replay the same bytes.
Usage: probe_aud4.py <base> <restart_cmd>. Resets the service itself. Stdlib only.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s4_common import FEED, OPS, Probe  # noqa: E402

READS = ["/exposures?as_of=4&known=5", "/exposures?as_of=4&known=10",
         "/summary?as_of=4&known=5", "/summary?as_of=4&known=10"]
REFUSAL_KEY = "aud4-ref"


def reads(p):
    return [p.raw("GET", path, OPS)[2] for path in READS]


def export(p):
    return p.raw("GET", "/_test/export")[2]


def refuse(p):
    return p.raw("POST", "/advisories/A1/amendments", FEED,
                 {"day": 3, "severity": 60}, key=REFUSAL_KEY)


def build(p):
    p.reset()
    p.release("libz", "1.0.0", 0)
    p.release("libz", "2.0.0", 0)
    p.release("libz", "3.0.0", 0)
    p.advisory("A1", "libz", "1.0.0", "2.0.0", day=1)
    p.scan("d1", 2, [("libz", "1.0.0")])
    p.scan("d2", 2, [("libz", "1.0.0")])
    p.raw("POST", "/advisories/A1/amendments", FEED, {"day": 3, "severity": 75}, key="aud4-amd")
    p.flag("A1", {"day": 5, "since": 3})
    p.advisory("A2", "libz", "2.0.0", "3.0.0", day=6)
    p.raw("POST", "/advisories/A2/withdrawal", FEED, {"day": 7}, key="aud4-wd")
    p.scan("d2", 6, [("libz", "1.0.0")])
    p.scan("d2", 10, [("libz", "1.0.0")])
    st, _, first = refuse(p)
    p.check("build: stale amendment keyed -> 409 stale_time", st == 409 and b"stale_time" in first,
            f"{st} {first[:150]}")
    return first


def main():
    p = Probe(sys.argv[1])
    restart = sys.argv[2]
    first = build(p)
    r1, e1 = reads(p), export(p)
    subprocess.run([restart], check=True)
    p.check("after restart: as_of/known reads byte-identical", reads(p) == r1, "")
    p.check("after restart: stored refusal replays first bytes", refuse(p)[2] == first, "")

    p.reset()
    st, _, raw = p.raw("POST", "/_test/import", body=json.loads(e1))
    p.check("import of own export -> 204", st == 204, f"{st} {raw[:150]}")
    p.check("after import: as_of/known reads byte-identical", reads(p) == r1, "")
    p.check("after import: stored refusal replays first bytes", refuse(p)[2] == first, "")

    subprocess.run([restart], check=True)
    p.check("after import and restart: as_of/known reads byte-identical", reads(p) == r1, "")
    p.check("after import and restart: stored refusal replays first bytes", refuse(p)[2] == first, "")
    return p.finish("AUD4")


if __name__ == "__main__":
    sys.exit(main())
