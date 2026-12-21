#!/usr/bin/env python3
"""Stage-4 probe for X19 (§12 retry contract on /amendments, /withdrawal and /acceptances). Spec: stage-4.md §12.

Checks, run on all three endpoints:
  (a) no Idempotency-Key -> 422 validation_failed, and the advisory is unchanged
  (b) keyed repeat after restart -> byte-identical stored response, not 409 withdrawn
  (c) key reuse with a different body or a different path -> 409 idempotency_key_reuse
  (d) unknown A9: a path-404 is not stored (repeat after publication is processed fresh: 409 stale_time
      on amendments and withdrawal, since their days are below the highest accepted day); an acceptance
      refusal (state refusal) is stored and replays

Usage: probe_s4_retry.py <base> <restart_cmd>
<restart_cmd> must stop and start the service on the same data dir and return once it answers.
Without it, check (b) cannot run and the probe fails. Resets the service itself. Stdlib only.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s4_common import FEED, OPS, T1, Probe  # noqa: E402


def code(body):
    return body.get("error", {}).get("code") if isinstance(body, dict) else None


def parse(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return None


def main():
    base = sys.argv[1]
    restart_cmd = sys.argv[2] if len(sys.argv) > 2 else None
    p = Probe(base)
    p.reset()
    p.release("libz", "1.0.0", 0)
    p.release("libz", "2.0.0", 0)
    p.advisory("A1", "libz", "1.0.0", "2.0.0", day=1)
    p.advisory("A2", "libz", "1.0.0", "2.0.0", day=2)
    st, _, raw = p.scan("d1", 3, [("libz", "1.0.0")])
    p.check("setup: d1 runs libz 1.0.0, A1 and A2 open on d1 -> scan 200", st == 200, f"{st} {raw[:150]}")

    amend_body = {"day": 4, "severity": 70}
    acc_body = {"deployment_id": "d1", "advisory_id": "A2", "until": 40, "day": 4}
    wd_body = {"day": 5}

    # (a) no key: 422, and A1 is not changed (its first keyed withdrawal still records day 5)
    st, body, raw = p.raw("POST", "/advisories/A1/amendments", FEED, amend_body, None)
    p.check("amendments (a) no key -> 422 validation_failed",
            st == 422 and code(body) == "validation_failed", f"{st} {raw[:150]}")
    st, body, raw = p.raw("POST", "/acceptances", T1, acc_body, None)
    p.check("acceptances (a) no key -> 422 validation_failed",
            st == 422 and code(body) == "validation_failed", f"{st} {raw[:150]}")
    st, body, raw = p.raw("POST", "/advisories/A1/withdrawal", FEED, wd_body, None)
    p.check("withdrawal (a) no key -> 422 validation_failed",
            st == 422 and code(body) == "validation_failed", f"{st} {raw[:150]}")

    # keyed first calls, stored for (b)
    st, _, am_raw = p.raw("POST", "/advisories/A1/amendments", FEED, amend_body, "k-am")
    p.check("amendments keyed first call -> 200", st == 200, f"{st} {am_raw[:150]}")
    st, _, acc_raw = p.raw("POST", "/acceptances", T1, acc_body, "k-acc")
    p.check("acceptances keyed first call -> 201", st == 201, f"{st} {acc_raw[:150]}")
    st, body, wd_raw = p.raw("POST", "/advisories/A1/withdrawal", FEED, wd_body, "k-wd")
    adv = body.get("advisory", {}) if isinstance(body, dict) else {}
    p.check("withdrawal keyed first call A1 day 5 -> 200, withdrawn_day 5",
            st == 200 and adv.get("withdrawn_day") == 5, f"{st} {wd_raw[:150]}")

    # (b) keyed repeat after restart
    if restart_cmd is None:
        p.check("(b) restart command supplied", False, "pass restart_cmd as the second argument")
    else:
        r = subprocess.run(restart_cmd, shell=True)
        p.check("(b) restart command exit 0", r.returncode == 0, f"exit {r.returncode}")
        st, _, raw = p.raw("POST", "/advisories/A1/amendments", FEED, amend_body, "k-am")
        p.check("amendments (b) keyed repeat after restart -> same status and bytes, not 409",
                st == 200 and raw == am_raw, f"{st} {raw[:150]} vs {am_raw[:150]}")
        st, _, raw = p.raw("POST", "/acceptances", T1, acc_body, "k-acc")
        p.check("acceptances (b) keyed repeat after restart -> same status and bytes",
                st == 201 and raw == acc_raw, f"{st} {raw[:150]} vs {acc_raw[:150]}")
        st, _, raw = p.raw("POST", "/advisories/A1/withdrawal", FEED, wd_body, "k-wd")
        p.check("withdrawal (b) keyed repeat after restart -> 200, same bytes, not 409 withdrawn",
                st == 200 and raw == wd_raw, f"{st} {raw[:150]} vs {wd_raw[:150]}")

    # (c) key reuse with a different body or a different path -> 409 idempotency_key_reuse
    st, body, raw = p.raw("POST", "/advisories/A1/amendments", FEED, {"day": 4, "severity": 71}, "k-am")
    p.check("amendments (c) same key, different body -> 409 idempotency_key_reuse",
            st == 409 and code(body) == "idempotency_key_reuse", f"{st} {raw[:150]}")
    st, body, raw = p.raw("POST", "/acceptances", T1, {**acc_body, "until": 41}, "k-acc")
    p.check("acceptances (c) same key, different body -> 409 idempotency_key_reuse",
            st == 409 and code(body) == "idempotency_key_reuse", f"{st} {raw[:150]}")
    st, body, raw = p.raw("POST", "/advisories/A1/withdrawal", FEED, {"day": 15}, "k-wd")
    p.check("withdrawal (c) same key, {\"day\": 15} -> 409 idempotency_key_reuse",
            st == 409 and code(body) == "idempotency_key_reuse", f"{st} {raw[:150]}")
    st, body, raw = p.raw("POST", "/advisories/A2/amendments", FEED, amend_body, "k-am")
    p.check("amendments (c) same key, different path (A2) -> 409 idempotency_key_reuse",
            st == 409 and code(body) == "idempotency_key_reuse", f"{st} {raw[:150]}")
    st, body, raw = p.raw("POST", "/advisories/A1/amendments", FEED, amend_body, "k-wd")
    p.check("(c) withdrawal key reused on the amendments path -> 409 idempotency_key_reuse",
            st == 409 and code(body) == "idempotency_key_reuse", f"{st} {raw[:150]}")

    # (d) stored responses for unknown A9 survive A9's publication
    st, _, a9_am = p.raw("POST", "/advisories/A9/amendments", FEED, amend_body, "k-a9-am")
    p.check("amendments (d) unknown A9 -> 404 not_found",
            st == 404 and code(parse(a9_am)) == "not_found", f"{st} {a9_am[:150]}")
    st, _, a9_wd = p.raw("POST", "/advisories/A9/withdrawal", FEED, wd_body, "k-a9-wd")
    p.check("withdrawal (d) unknown A9 -> 404 not_found",
            st == 404 and code(parse(a9_wd)) == "not_found", f"{st} {a9_wd[:150]}")
    st, _, a9_acc = p.raw("POST", "/acceptances", T1, {**acc_body, "advisory_id": "A9"}, "k-a9-acc")
    p.check("acceptances (d) unknown A9 on d1 -> stored refusal", st >= 400, f"{st} {a9_acc[:150]}")

    p.advisory("A9", "libz", "1.0.0", "2.0.0", day=6)
    p.scan("d1", 7, [("libz", "1.0.0")])
    st, _, raw = p.raw("POST", "/advisories/A9/amendments", FEED, amend_body, "k-a9-am")
    p.check("amendments (d) path-404 not stored: repeat after A9 published is processed fresh -> 409 stale_time (day 4 < highest 7, §3)",
            st == 409 and code(parse(raw)) == "stale_time", f"{st} {raw[:150]}")
    st, _, raw = p.raw("POST", "/advisories/A9/withdrawal", FEED, wd_body, "k-a9-wd")
    p.check("withdrawal (d) path-404 not stored: repeat after A9 published is processed fresh -> 409 stale_time (day 5 < highest 7, §3)",
            st == 409 and code(parse(raw)) == "stale_time", f"{st} {raw[:150]}")
    st, _, raw = p.raw("POST", "/acceptances", T1, {**acc_body, "advisory_id": "A9"}, "k-a9-acc")
    p.check("acceptances (d) repeat after A9 published -> stored bytes, not 201",
            raw == a9_acc, f"{st} {raw[:150]}")

    return p.finish("RETRY")


if __name__ == "__main__":
    sys.exit(main())
