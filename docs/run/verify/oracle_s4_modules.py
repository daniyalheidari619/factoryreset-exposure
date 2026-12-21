#!/usr/bin/env python3
"""Module-level checks for WI-4.2 (X1-X4, X10-X11) against the spec text. Pure, no server.

Usage: oracle_s4_modules.py <stage-4 dir containing the exposure package>
Exit 0 only if every check passes.
"""
import sys

sys.path.insert(0, sys.argv[1])
from exposure import acceptances as acc  # noqa: E402
from exposure import revisions as rev  # noqa: E402

fails = []
n = 0


def check(name, got, want):
    global n
    n += 1
    if got != want:
        fails.append(name)
        print(f"FAIL {name}: got {got!r} want {want!r}")


def status(result):
    return None if result is None else result[0]


def code(result):
    return None if result is None else result[1]["code"]


# X1 amendment body
check("X1 day only -> 422", status(rev.validate_amendment({"day": 3})), 422)
check("X1 empty ranges -> 422", status(rev.validate_amendment({"day": 3, "ranges": []})), 422)
ten = [{"introduced": None, "fixed": f"{i}.0.0"} for i in range(1, 11)]
check("X1 ten ranges ok", rev.validate_amendment({"day": 3, "ranges": ten}), None)
check("X1 eleven ranges -> 422",
      status(rev.validate_amendment({"day": 3, "ranges": ten + [{"introduced": None, "fixed": "99.0.0"}]})), 422)
check("X1 severity 0 ok", rev.validate_amendment({"day": 3, "severity": 0}), None)
check("X1 severity 100 ok", rev.validate_amendment({"day": 3, "severity": 100}), None)
check("X1 severity 101 -> 422", status(rev.validate_amendment({"day": 3, "severity": 101})), 422)
check("X1 severity -1 -> 422", status(rev.validate_amendment({"day": 3, "severity": -1})), 422)
check("X1 severity true -> 422", status(rev.validate_amendment({"day": 3, "severity": True})), 422)
check("X1 introduced >= fixed -> 422", status(rev.validate_amendment(
    {"day": 3, "ranges": [{"introduced": "2.0.0", "fixed": "1.0.0"}]})), 422)
check("X1 unknown field -> 422", status(rev.validate_amendment({"day": 3, "severity": 5, "x": 1})), 422)
check("X1 day -1 -> 422", status(rev.validate_amendment({"day": -1, "severity": 5})), 422)
check("X1 no day -> 422", status(rev.validate_amendment({"severity": 5})), 422)

# X2 withdrawal body
check("X2 day only ok", rev.validate_withdrawal({"day": 3}), None)
check("X2 extra field -> 422", status(rev.validate_withdrawal({"day": 3, "severity": 5})), 422)
check("X2 missing day -> 422", status(rev.validate_withdrawal({})), 422)
check("X2 string day -> 422", status(rev.validate_withdrawal({"day": "3"})), 422)

# X3 / D21 precedence and X4 since bounds
pub = {"published_day": 5, "published_seq": 0, "ranges": [], "severity": 60}
check("X3 withdrawn beats before_publication",
      code(rev.validate_flag({"day": 6, "since": 2}, {**pub, "withdrawn_day": 5})), "withdrawn")
check("X3 withdrawn beats already_exploited",
      code(rev.validate_flag({"day": 6}, {**pub, "withdrawn_day": 5, "exploited_day": 5})), "withdrawn")
check("X3 already_exploited beats before_publication",
      code(rev.validate_flag({"day": 6, "since": 2}, {**pub, "exploited_day": 5})), "already_exploited")
check("X4 since > day -> 422", code(rev.validate_flag({"day": 6, "since": 7}, pub)), "validation_failed")
check("X4 since -1 -> 422", status(rev.validate_flag({"day": 6, "since": -1}, pub)), 422)
check("X4 since non-int -> 422", status(rev.validate_flag({"day": 6, "since": "2"}, pub)), 422)
check("X4 since < published -> 409 before_publication",
      code(rev.validate_flag({"day": 6, "since": 4}, pub)), "before_publication")
check("X4 since == published ok", rev.validate_flag({"day": 6, "since": 5}, pub), None)
check("X4 since == day ok", rev.validate_flag({"day": 6, "since": 6}, pub), None)
check("X4 since absent ok", rev.validate_flag({"day": 6}, pub), None)

# advisory_at: amendments, withdrawal, exploit since
base = {"published_day": 1, "published_seq": 0, "ranges": [{"introduced": None, "fixed": "2.0.0"}], "severity": 60}
events = [
    {"op": "amendment", "day": 4, "seq": 0, "severity": 70},
    {"op": "withdrawal", "day": 6, "seq": 0},
    {"op": "exploited", "day": 5, "seq": 0, "since": 2},
]
a = lambda m: rev.advisory_at({"advisory": base, "events": events}, m)  # noqa: E731
check("X1 before publication not covered", a((0, 0))["covers"], False)
check("X1 covered at publication", a((1, 0))["covers"], True)
check("X1 amendment not visible before its day", a((3, 0))["severity"], 60)
check("X1 amendment visible on its day", a((4, 0))["severity"], 70)
check("X1 amendment same day, earlier seq not visible", a((4, -1))["severity"], 60)
check("X1 ranges kept when amendment carries only severity", a((4, 0))["ranges"], base["ranges"])
check("X2 covered before withdrawal", a((5, 0))["covers"], True)
check("X2 not covered from withdrawal day", a((6, 0))["covers"], False)
check("X4 exploited_day = since", a((5, 0))["exploited_day"], 2)
check("X4 exploited not visible before its event", a((4, 0))["exploited_day"], None)

# X10 body and X11 accepted_until
store_open = {"deployments": {"d1": {"team_id": "t1"}},
              "open_exposures": [{"deployment_id": "d1", "advisory_id": "A1"}]}
store_closed = {"deployments": {"d1": {"team_id": "t1"}}, "open_exposures": []}
good = {"deployment_id": "d1", "advisory_id": "A1", "until": 9, "day": 4}
check("X10 until < day -> 422", status(acc.validate({**good, "until": 3}, "team:t1", store_open)), 422)
check("X10 until == day ok", acc.validate({**good, "until": 4}, "team:t1", store_open), None)
check("X10 other team -> 404", status(acc.validate(good, "team:t2", store_open)), 404)
check("X10 ops any deployment ok", acc.validate(good, "ops", store_open), None)
check("X10 no open exposure -> 409", code(acc.validate(good, "team:t1", store_closed)), "not_exposed")
rows = [{"from": 2, "until": 5}, {"from": 3, "until": 9}, {"from": 6, "until": 8}, {"from": 9, "until": 4}]
check("X11 highest covering until day 4 -> 9", acc.accepted_until(rows, 4), 9)
check("X11 only {2,5} covers day 2 -> 5", acc.accepted_until(rows[:1], 2), 5)
check("X11 highest covering until day 7 -> 9", acc.accepted_until(rows, 7), 9)
check("X11 day 1 -> null", acc.accepted_until(rows, 1), None)
check("X11 day 10 -> null", acc.accepted_until(rows, 10), None)
check("X11 inverted row never covers", acc.accepted_until(rows[3:], 9), None)

print(f"ORACLE {'PASS' if not fails else 'FAIL'} {n - len(fails)}/{n}")
sys.exit(1 if fails else 0)
