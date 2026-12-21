#!/usr/bin/env python3
"""Stage-4 round-trip probe (X14, §13 state transfer, §12 replay across restart and import).

Builds amendments, a withdrawal, an acceptance, an exploit flag and a late scan; records the reads
and the export; then checks that restart, import into a fresh service, and restart after import
keep every read byte-identical, that re-export is byte-identical, and that a keyed acceptance
repeat returns its first response bytes after each step.
Usage: probe_s4_roundtrip.py <base> <restart_cmd>. Resets the service itself. Stdlib only.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s4_common import FEED, OPS, Probe  # noqa: E402

READS = ["/exposures?as_of=3&known=8", "/exposures?as_of=5&known=5", "/exposures?as_of=8&known=8",
         "/summary?as_of=8&known=8", "/advisories/A1", "/advisories/A2"]


def reads(p):
    return [p.raw("GET", path, OPS)[2] for path in READS]


def export(p):
    st, _, raw = p.raw("GET", "/_test/export")
    return raw


def build(p):
    p.reset()
    p.release("libz", "1.0.0", 0)
    p.release("libz", "2.0.0", 0)
    p.release("libz", "3.0.0", 0)
    p.advisory("A1", "libz", "1.0.0", "2.0.0", day=1)
    p.scan("d1", 2, [("libz", "1.0.0")])
    p.scan("d2", 2, [("libz", "1.0.0")])
    p.raw("POST", "/advisories/A1/amendments", FEED, {"day": 3, "severity": 75}, p.newkey())
    p.flag("A1", {"day": 5, "since": 3})
    p.advisory("A2", "libz", "2.0.0", "3.0.0", day=6)
    p.raw("POST", "/advisories/A2/withdrawal", FEED, {"day": 7}, p.newkey())
    p.scan("d2", 6, [("libz", "1.0.0")])
    st, _, first_acc = p.raw("POST", "/acceptances", OPS,
                             {"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": 8},
                             key="rt-acc")
    p.check("build: acceptance keyed first call -> 201", st == 201, f"{st} {first_acc[:150]}")
    return first_acc


def repeat_acc(p, first):
    st, _, raw = p.raw("POST", "/acceptances", OPS,
                       {"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": 8},
                       key="rt-acc")
    return st, raw == first


def main():
    p = Probe(sys.argv[1])
    restart = sys.argv[2]
    first = build(p)
    r1, e1 = reads(p), export(p)
    p.check("export non-empty", len(e1) > 0, "empty")

    subprocess.run([restart], check=True)
    p.check("after restart: every read byte-identical", reads(p) == r1, "")
    p.check("after restart: keyed acceptance repeat -> first bytes", repeat_acc(p, first) == (201, True), "")

    p.reset()
    st, _, raw = p.raw("POST", "/_test/import", body=json.loads(e1))
    p.check("import of own export -> 204", st == 204, f"{st} {raw[:150]}")
    p.check("after import: every read byte-identical", reads(p) == r1, "")
    p.check("after import: re-export byte-identical", export(p) == e1, "")
    p.check("after import: keyed acceptance repeat -> first bytes", repeat_acc(p, first) == (201, True), "")

    subprocess.run([restart], check=True)
    p.check("after import and restart: every read byte-identical", reads(p) == r1, "")
    p.check("after import and restart: export byte-identical", export(p) == e1, "")
    p.check("after import and restart: keyed acceptance repeat -> first bytes",
            repeat_acc(p, first) == (201, True), "")
    return p.finish("ROUNDTRIP")


if __name__ == "__main__":
    sys.exit(main())
