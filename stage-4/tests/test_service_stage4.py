"""Stage 4 of the service: amendments, withdrawals, late scans, `known`, accepted risk, and
the stage-3 import (the spec's "Amendments and withdrawals" to "Upgrades")."""

import json
import os
import tempfile
import unittest

from test_service import A1, FEED, OPS, SCANNER, Base, Node

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
LIBZ = [{"package": "libz", "version": "1.0.0"}]
SAFE = [{"package": "libz", "version": "1.2.0"}]


def exposures(test, query="", token=OPS):
    """The `exposures` of GET /exposures?<query>."""
    return test.ok(test.node.call("GET", "/exposures?limit=500" + query, token), 200)["exposures"]


def summary(test, query=""):
    return test.ok(test.node.call("GET", "/summary" + query, OPS), 200)


class Stage4(Base):
    def scan(self, day, packages, deployment="d1", token=SCANNER, expect=200):
        return self.ok(self.node.post(f"/deployments/{deployment}/scans", token,
                                      {"day": day, "packages": packages}), expect)

    def libz_released(self):
        for v in ("1.0.0", "1.1.0", "1.2.0"):
            self.ok(self.node.post("/releases", FEED, {"package": "libz", "version": v, "day": 0}), 201)
        self.ok(self.node.post("/advisories", FEED, A1), 201)

    def move_to(self, day):
        """Take the highest accepted day to `day` with a release."""
        self.ok(self.node.post("/releases", FEED, {"package": "pad", "version": f"1.{day}.0",
                                                   "day": day}), 201)


class AmendmentTests(Stage4):
    def setUp(self):
        super().setUp()
        self.libz_released()
        self.scan(0, LIBZ)                                   # A1 (severity 75) covers 1.0.0

    def amend(self, advisory="A1", feed=FEED, **body):
        return self.node.post(f"/advisories/{advisory}/amendments", feed, body)

    def test_an_amendment_shows_in_the_record_and_moves_the_fix_by_day_read(self):
        got = self.ok(self.amend(day=2, severity=95), 200)["advisory"]
        self.assertEqual((got["severity"], got["amended_day"], got["withdrawn_day"]), (95, 2, None))
        self.assertEqual(got["ranges"], A1["ranges"])
        self.assertEqual(self.ok(self.node.call("GET", "/advisories/A1", OPS), 200)["advisory"], got)
        # fix_by follows the severity on the day read: 7 days from day 0 now, 30 before
        self.assertEqual(exposures(self, "")[0]["fix_by"], 7)
        self.assertEqual(exposures(self, "&as_of=1")[0]["fix_by"], 30)
        self.assertEqual(exposures(self, "&as_of=2")[0]["fix_by"], 7)

    def test_new_ranges_close_and_open_exposures_at_the_moment_of_the_amendment(self):
        self.ok(self.amend(day=2, ranges=[{"introduced": "1.1.0", "fixed": "1.2.0"}]), 200)
        self.assertEqual(exposures(self, ""), [])            # d1 runs 1.0.0: no longer covered
        self.assertEqual([e["opened_day"] for e in exposures(self, "&as_of=1")], [0])
        self.assertEqual(exposures(self, "&as_of=2"), [])
        self.ok(self.amend(day=4, ranges=[{"introduced": None, "fixed": "1.2.0"}]), 200)
        got = exposures(self, "")
        self.assertEqual([e["opened_day"] for e in got], [4])        # a new exposure
        self.assertEqual(exposures(self, "&as_of=3"), [])

    def test_a_withdrawal_stops_the_exposure_and_everything_after_it_is_withdrawn(self):
        got = self.ok(self.node.post("/advisories/A1/withdrawal", FEED, {"day": 3}), 200)["advisory"]
        self.assertEqual((got["withdrawn_day"], got["amended_day"]), (3, None))
        self.assertEqual(exposures(self, ""), [])
        self.assertEqual(len(exposures(self, "&as_of=2")), 1)
        self.code(self.node.post("/advisories/A1/withdrawal", FEED, {"day": 4}), 409, "withdrawn")
        self.code(self.amend(day=4, severity=5), 409, "withdrawn")
        self.code(self.node.post("/advisories/A1/exploited", FEED, {"day": 4}), 409, "withdrawn")
        self.assertEqual(summary(self)["open_exposures"], 0)

    def test_validation_and_order_of_checks(self):
        self.code(self.amend(day=2), 422, "validation_failed")                 # nothing to amend
        self.code(self.amend(day=2, severity=101), 422, "validation_failed")
        self.code(self.amend(day=2, ranges=[]), 422, "validation_failed")
        self.code(self.amend(day=2, severity=5, extra=1), 422, "validation_failed")
        self.code(self.amend(advisory="nope", day=2, severity=5), 404, "not_found")
        self.code(self.node.post("/advisories/A1/amendments", OPS, {}), 403, "forbidden")
        self.code(self.node.post("/advisories/A1/withdrawal", FEED, {"day": 1, "x": 1}), 422,
                  "validation_failed")
        self.code(self.node.call("POST", "/advisories/A1/amendments", FEED, {"day": 1, "severity": 5}),
                  422, "validation_failed")                                    # no Idempotency-Key
        self.move_to(5)
        self.code(self.amend(day=4, severity=5), 409, "stale_time")
        self.code(self.node.post("/advisories/A1/withdrawal", FEED, {"day": 4}), 409, "stale_time")

    def test_a_repeat_returns_the_first_answer_even_when_it_is_stale_now(self):
        first = self.node.post("/advisories/A1/amendments", FEED, {"day": 2, "severity": 10},
                               key="same")
        self.assertEqual(first[0], 200)
        self.move_to(9)
        self.assertEqual(self.node.post("/advisories/A1/amendments", FEED,
                                        {"day": 2, "severity": 10}, key="same"), first)
        self.code(self.node.post("/advisories/A1/amendments", FEED, {"day": 9, "severity": 11},
                                 key="same"), 409, "idempotency_key_reuse")

    def test_since_sets_the_exploited_day_and_is_checked(self):
        self.move_to(6)
        self.code(self.node.post("/advisories/A1/exploited", FEED, {"day": 6, "since": 7}), 422,
                  "validation_failed")
        self.code(self.node.post("/advisories/A1/exploited", FEED, {"day": 6, "since": -1}), 422,
                  "validation_failed")
        self.code(self.node.post("/advisories/A1/exploited", FEED, {"day": 6, "since": "x"}), 422,
                  "validation_failed")
        got = self.ok(self.node.post("/advisories/A1/exploited", FEED, {"day": 6, "since": 4}),
                      200)["advisory"]
        self.assertEqual(got["exploited_day"], 4)
        self.assertEqual([e["exploited"] for e in exposures(self, "&as_of=3")], [False])
        self.assertEqual([e["exploited"] for e in exposures(self, "&as_of=4")], [True])
        self.code(self.node.post("/advisories/A1/exploited", FEED, {"day": 7}), 409, "already_exploited")

    def test_since_before_the_publication_is_refused(self):
        self.ok(self.node.post("/advisories", FEED, {**A1, "advisory_id": "A2", "day": 5}), 201)
        self.code(self.node.post("/advisories/A2/exploited", FEED, {"day": 6, "since": 4}), 409,
                  "before_publication")
        self.assertEqual(self.ok(self.node.post("/advisories/A2/exploited", FEED,
                                                {"day": 6, "since": 5}), 200)["advisory"]["exploited_day"], 5)


class LateScanTests(Stage4):
    def setUp(self):
        super().setUp()
        self.libz_released()

    def test_a_scan_may_be_up_to_fourteen_days_below_the_highest_day(self):
        self.move_to(20)
        self.code(self.node.post("/deployments/d1/scans", SCANNER, {"day": 5, "packages": SAFE}), 409,
                  "stale_time")
        self.scan(6, SAFE)
        self.assertEqual(summary(self)["day"], 20)             # a late scan does not move the day
        self.code(self.node.post("/releases", FEED, {"package": "x", "version": "1.0.0", "day": 19}),
                  409, "stale_time")                           # every other request keeps §3
        self.ok(self.node.post("/releases", FEED, {"package": "x", "version": "1.0.0", "day": 20}), 201)

    def test_a_late_scan_runs_from_its_day_and_until_the_deployments_next_scan(self):
        self.scan(2, SAFE)
        self.move_to(10)
        self.scan(4, LIBZ)                                     # a late scan: exposed from day 4
        got = exposures(self, "")
        self.assertEqual([(e["opened_day"], e["version"]) for e in got], [(4, "1.0.0")])
        deployment = self.ok(self.node.call("GET", "/deployments/d1", OPS), 200)["deployment"]
        self.assertEqual((deployment["last_scan_day"], deployment["packages"][0]["version"]),
                         (4, "1.0.0"))
        self.assertEqual(exposures(self, "&as_of=3"), [])
        self.assertEqual(len(exposures(self, "&as_of=5")), 1)
        self.scan(8, SAFE)
        self.move_to(11)
        self.scan(6, LIBZ)                                     # before the day-8 scan: only until it
        self.assertEqual(exposures(self, ""), [])
        deployment = self.ok(self.node.call("GET", "/deployments/d1", OPS), 200)["deployment"]
        self.assertEqual((deployment["last_scan_day"], deployment["packages"][0]["version"]),
                         (8, "1.2.0"))
        self.assertEqual([e["opened_day"] for e in exposures(self, "&as_of=7")], [4])
        self.assertEqual(exposures(self, "&as_of=8"), [])

    def test_the_answer_of_a_late_scan_and_its_repeat(self):
        self.scan(8, SAFE)
        self.move_to(12)
        first = self.node.post("/deployments/d1/scans", SCANNER, {"day": 4, "packages": LIBZ},
                               key="late")
        self.assertEqual(first[0], 200)
        self.assertEqual(first[1]["deployment"]["last_scan_day"], 8)          # what runs is unchanged
        self.assertEqual(first[1]["deployment"]["packages"][0]["version"], "1.2.0")
        self.move_to(30)
        self.assertEqual(self.node.post("/deployments/d1/scans", SCANNER,
                                        {"day": 4, "packages": LIBZ}, key="late"), first)


class KnownTests(Stage4):
    def setUp(self):
        super().setUp()
        self.libz_released()
        self.scan(2, SAFE)
        self.move_to(10)
        self.scan(4, LIBZ)                                     # accepted after a day-10 request

    def test_known_leaves_out_the_scans_accepted_after_the_first_later_day(self):
        self.assertEqual(exposures(self, "&as_of=5&known=5"), [])
        self.assertEqual([e["opened_day"] for e in exposures(self, "&as_of=5&known=10")], [4])
        self.assertEqual([e["opened_day"] for e in exposures(self, "&as_of=5")], [4])
        self.assertEqual(summary(self, "?as_of=5&known=5")["open_exposures"], 0)
        self.assertEqual(summary(self, "?as_of=5&known=10")["open_exposures"], 1)
        self.assertEqual(summary(self, "?as_of=5&known=9")["open_exposures"], 0)

    def test_known_is_a_day_from_as_of_to_the_highest_day_and_needs_as_of(self):
        for query in ("&known=10", "&as_of=5&known=4", "&as_of=5&known=11", "&as_of=5&known=x",
                      "&as_of=5&known=-1", "&as_of=5&known=5&known=6", "&as_of=11&known=11"):
            self.code(self.node.call("GET", "/exposures?limit=5" + query, OPS), 422, "validation_failed")
            self.code(self.node.call("GET", "/summary?" + query[1:], OPS), 422, "validation_failed")

    def test_what_a_later_known_sees_does_not_change_with_requests_after_it(self):
        before = exposures(self, "&as_of=5&known=10")
        self.move_to(12)
        self.scan(11, SAFE)
        self.assertEqual(exposures(self, "&as_of=5&known=10"), before)
        self.assertEqual(exposures(self, "&as_of=5&known=5"), [])
        self.assertEqual(exposures(self, "&as_of=11&known=12")[0:1], [])

    def test_known_reads_the_exploit_flag_as_it_was_then(self):
        self.ok(self.node.post("/advisories/A1/exploited", FEED, {"day": 10, "since": 3}), 200)
        self.assertEqual([e["exploited"] for e in exposures(self, "&as_of=5&known=10")], [True])
        self.ok(self.node.post("/advisories", FEED, {**A1, "advisory_id": "A2", "day": 10}), 201)
        self.move_to(12)
        self.ok(self.node.post("/advisories/A2/exploited", FEED, {"day": 12, "since": 10}), 200)
        got = exposures(self, "&as_of=11&known=12")
        self.assertEqual({e["advisory_id"]: e["exploited"] for e in got}, {"A1": True, "A2": True})
        got = exposures(self, "&as_of=11&known=11")
        self.assertEqual({e["advisory_id"]: e["exploited"] for e in got}, {"A1": True, "A2": False})


class AcceptanceTests(Stage4):
    def setUp(self):
        super().setUp()
        self.libz_released()
        self.scan(0, LIBZ)

    def accept(self, token="tok-t1", **body):
        return self.node.post("/acceptances", token, {"deployment_id": "d1", "advisory_id": "A1",
                                                      "until": 40, "day": 1, **body})

    def test_an_acceptance_is_recorded_and_idempotent(self):
        first = self.node.post("/acceptances", "tok-t1", {"deployment_id": "d1", "advisory_id": "A1",
                                                          "until": 40, "day": 1}, key="acc")
        self.assertEqual(first, (201, {"acceptance": {"deployment_id": "d1", "advisory_id": "A1",
                                                      "from": 1, "until": 40}}))
        self.move_to(3)
        self.assertEqual(self.node.post("/acceptances", "tok-t1", {
            "deployment_id": "d1", "advisory_id": "A1", "until": 40, "day": 1}, key="acc"), first)
        self.ok(self.accept(OPS, until=50, day=3), 201)           # ops may too

    def test_validation_and_refusals(self):
        self.code(self.accept(until=0, day=1), 422, "validation_failed")
        self.code(self.accept(day=-1), 422, "validation_failed")
        self.code(self.node.post("/acceptances", "tok-t1", {"deployment_id": "d1"}), 422,
                  "validation_failed")
        self.code(self.accept(deployment_id="nope"), 404, "not_found")
        self.code(self.node.post("/acceptances", "tok-t2", {"deployment_id": "d1", "advisory_id": "A1",
                                                            "until": 9, "day": 1}), 404, "not_found")
        self.code(self.accept(advisory_id="nope"), 409, "not_exposed")
        self.code(self.accept(deployment_id="d3"), 409, "not_exposed")        # no exposure there
        self.code(self.node.post("/acceptances", FEED, {}), 403, "forbidden")
        self.move_to(5)
        self.code(self.accept(day=2), 409, "stale_time")

    def test_an_accepted_exposure_is_not_overdue_and_weighs_nothing(self):
        before = summary(self)
        self.assertGreater(before["risk"], 0)
        self.ok(self.accept(until=40, day=1), 201)
        self.move_to(2)
        got = exposures(self, "")[0]
        self.assertEqual((got["accepted_until"], got["overdue"]), (40, False))
        self.assertEqual(summary(self)["risk"], 0)
        self.assertEqual(summary(self)["open_exposures"], 1)
        self.assertIsNone(exposures(self, "&as_of=0")[0]["accepted_until"])   # not before it began
        self.assertEqual(summary(self, "?as_of=0")["risk"], before["risk"])

    def test_acceptance_covers_the_days_from_to_until_and_overdue_follows(self):
        self.ok(self.accept(until=8, day=5), 201)               # fix_by is day 30 for severity 75
        self.move_to(31)
        self.assertEqual(exposures(self, "")[0]["overdue"], True)
        self.assertEqual(exposures(self, "&as_of=6")[0]["accepted_until"], 8)
        self.assertIsNone(exposures(self, "&as_of=9")[0]["accepted_until"])
        self.assertEqual(exposures(self, "&as_of=8")[0]["accepted_until"], 8)
        self.assertEqual(exposures(self, "&as_of=4")[0]["accepted_until"], None)
        self.move_to(32)
        self.ok(self.accept(until=60, day=32), 201)
        got = exposures(self, "")[0]
        self.assertEqual((got["accepted_until"], got["overdue"]), (60, False))

    def test_the_plan_leaves_accepted_exposures_off(self):
        self.ok(self.accept(until=40, day=1), 201)
        plan = self.ok(self.node.post("/plans", OPS, {"day": 3, "slots": 5}), 201)["plan"]
        self.assertEqual(plan["upgrades"], [])
        self.move_to(4)
        self.ok(self.node.post("/advisories", FEED, {**A1, "advisory_id": "A2", "day": 4}), 201)
        plan = self.ok(self.node.post("/plans", OPS, {"day": 7, "slots": 5}), 201)["plan"]
        self.assertEqual([(u["deployment_id"], u["package"]) for u in plan["upgrades"]],
                         [("d1", "libz")])                       # A2 is not accepted: d1 is upgraded


class StageThreeImportTests(Stage4):
    def fixture(self):
        with open(os.path.join(FIXTURES, "stage3_export.json"), "rb") as handle:
            export = handle.read()
        with open(os.path.join(FIXTURES, "stage3_requests.json")) as handle:
            requests = json.load(handle)
        with open(os.path.join(FIXTURES, "stage3_reads.json")) as handle:
            reads = json.load(handle)
        return export, requests, reads

    def imported(self):
        export, requests, reads = self.fixture()
        status = self.node.call("POST", "/_test/import", raw=export)[0]
        self.assertEqual(status, 204)
        return requests, reads

    @staticmethod
    def without_new_fields(value):
        if isinstance(value, list):
            return [StageThreeImportTests.without_new_fields(v) for v in value]
        if isinstance(value, dict):
            return {k: StageThreeImportTests.without_new_fields(v) for k, v in value.items()
                    if k not in ("accepted_until", "amended_day", "withdrawn_day")}
        return value

    def test_every_response_before_the_export_replays(self):
        requests, _ = self.imported()
        for item in requests:
            token = {"scan-tok": "scan-tok"}.get(item["token"], item["token"])
            status, body = self.node.call("POST", item["path"], token, item["body"], item["key"])
            self.assertEqual((status, json.dumps(body, separators=(",", ":"))),
                             (item["status"], item["response"]), item)

    def test_the_days_before_the_export_read_as_the_stage_three_service_showed_them(self):
        _, reads = self.imported()
        for item in reads:
            status, body = self.node.call("GET", item["path"], item["token"])
            self.assertEqual(status, item["status"], item)
            self.assertEqual(self.without_new_fields(body), item["response"], item)

    def test_a_scan_before_the_documents_highest_day_is_stale_and_known_has_a_floor(self):
        self.imported()                                         # the document ends on day 9
        self.code(self.node.post("/deployments/d1/scans", SCANNER, {"day": 8, "packages": []}), 409,
                  "stale_time")
        self.ok(self.node.post("/deployments/d1/scans", SCANNER, {"day": 9, "packages": []}), 200)
        self.code(self.node.call("GET", "/exposures?as_of=3&known=8", OPS), 422, "validation_failed")
        self.ok(self.node.call("GET", "/exposures?as_of=3&known=9", OPS), 200)
        self.code(self.node.call("GET", "/summary?as_of=3&known=8", OPS), 422, "validation_failed")

    def test_the_quarter_continues_with_late_scans_known_and_acceptances(self):
        self.imported()
        self.ok(self.node.post("/releases", FEED, {"ecosystem": "wren", "package": "wlib",
                                                   "version": "2.0.0", "day": 12}), 201)
        wren = [{"ecosystem": "wren", "package": "wlib", "version": "1.0.0"}]
        self.ok(self.node.post("/deployments/d3/scans", SCANNER, {"day": 11, "packages": wren}), 200)
        got = exposures(self, "&as_of=11")
        self.assertIn("d3", {e["deployment_id"] for e in got})
        self.assertNotIn("d3", {e["deployment_id"] for e in exposures(self, "&as_of=10&known=12")})
        self.assertIn("d3", {e["deployment_id"] for e in exposures(self, "&as_of=11&known=12")})
        self.ok(self.node.post("/acceptances", OPS, {"deployment_id": "d3", "advisory_id": "A2",
                                                     "until": 30, "day": 12}), 201)
        accepted = [e for e in exposures(self, "") if e["deployment_id"] == "d3"]
        self.assertEqual([e["accepted_until"] for e in accepted], [30])
        self.assertEqual(self.ok(self.node.post("/advisories/A2/amendments", FEED,
                                                {"day": 13, "severity": 10}), 200)["advisory"]["amended_day"], 13)


class RetryTests(Stage4):
    """§12 for the new endpoints: amendments, withdrawals and acceptances."""

    CASES = {
        "amendment": ("/advisories/A1/amendments", FEED, {"day": 2, "severity": 10}),
        "acceptance": ("/acceptances", "tok-t1", {"deployment_id": "d1", "advisory_id": "A1",
                                                    "until": 40, "day": 2}),
        "withdrawal": ("/advisories/A1/withdrawal", FEED, {"day": 3}),    # last: it ends A1
    }

    def setUp(self):
        super().setUp()
        self.libz_released()
        self.scan(0, LIBZ)

    def send(self, node, path, token, body, key):
        """(status, response bytes) of one POST, straight from the service."""
        headers = {"Authorization": f"Bearer {token}"}
        if key is not None:
            headers["Idempotency-Key"] = key
        return node.service.handle("POST", path, headers, json.dumps(body).encode())

    def restart(self):
        self.node.stop()
        self.node = Node(self.dir.name)

    def test_a_missing_or_invalid_key_is_422_and_changes_nothing(self):
        for name, (path, token, body) in self.CASES.items():
            before = self.node.call("GET", "/advisories/A1", OPS)
            for key in (None, "", "k" * 201):
                status, text = self.send(self.node, path, token, body, key)
                self.assertEqual(status, 422, (name, key))
                self.assertIn(b"validation_failed", text)
            self.assertEqual(self.node.call("GET", "/advisories/A1", OPS), before, name)
            self.assertEqual(exposures(self, "")[0]["accepted_until"], None, name)

    def today(self):
        return self.node.service.store.day

    def test_a_repeat_replays_the_first_response_byte_for_byte_also_after_a_restart(self):
        for name, (path, token, body) in self.CASES.items():
            body = {**body, "day": self.today()}
            first = self.send(self.node, path, token, body, "key-" + name)
            self.assertIn(first[0], (200, 201), name)
            self.move_to(self.today() + 5)
            self.assertEqual(self.send(self.node, path, token, body, "key-" + name), first, name)
            self.restart()
            self.assertEqual(self.send(self.node, path, token, body, "key-" + name), first, name)

    def test_a_refusal_for_an_unknown_path_id_is_decided_before_the_key_and_not_stored(self):
        # §4: the ids in the path are checked before a repeated key (§12), so the key is free
        for path, body in (("/advisories/A9/withdrawal", {"day": 5}),
                           ("/advisories/A9/amendments", {"day": 5, "severity": 3})):
            self.assertEqual(self.send(self.node, path, FEED, body, "k-" + path)[0], 404)
        self.ok(self.node.post("/advisories", FEED, {**A1, "advisory_id": "A9", "day": 5}), 201)
        self.assertEqual(self.send(self.node, "/advisories/A9/amendments", FEED,
                                   {"day": 5, "severity": 3}, "k-/advisories/A9/amendments")[0], 200)

    def test_a_scan_of_an_unknown_deployment_does_not_keep_its_key(self):
        body = {"day": 7, "packages": []}
        self.assertEqual(self.send(self.node, "/deployments/zz/scans", SCANNER, body, "unstored")[0],
                         404)
        self.assertEqual(self.send(self.node, "/deployments/d1/scans", SCANNER, body, "unstored")[0],
                         200)

    def test_a_refusal_after_the_key_step_is_stored_and_replays(self):
        # an acceptance refused for lack of an exposure, repeated once there is one
        body = {"deployment_id": "d3", "advisory_id": "A1", "until": 30, "day": 7}
        first = self.send(self.node, "/acceptances", "tok-t1", body, "acc-refused")
        self.assertEqual(first[0], 409)
        self.scan(7, LIBZ, deployment="d3")
        self.assertEqual(self.send(self.node, "/acceptances", "tok-t1", body, "acc-refused"), first)
        # and the same for a deployment that is not the team's
        other = {"deployment_id": "d2", "advisory_id": "A1", "until": 30, "day": 7}
        self.assertEqual(self.send(self.node, "/acceptances", "tok-t1", other, "acc-404")[0], 404)

    def test_the_same_key_with_another_body_or_path_is_409_key_reuse(self):
        for name, (path, token, body) in self.CASES.items():
            body = {**body, "day": self.today()}
            self.assertIn(self.send(self.node, path, token, body, "reuse-" + name)[0], (200, 201))
            self.assertIn(b"idempotency_key_reuse", self.send(
                self.node, path, token, {**body, "day": body["day"] + 1}, "reuse-" + name)[1], name)
            other, other_token, other_body = {
                "amendment": ("/advisories/A1/withdrawal", FEED, {"day": body["day"]}),
                "acceptance": ("/freezes", "tok-t1", {"deployment_id": "d1", "from": 5, "until": 6,
                                                      "day": body["day"]}),
                "withdrawal": ("/advisories/A1/amendments", FEED,
                               {"day": body["day"], "severity": 1})}[name]
            self.assertIn(b"idempotency_key_reuse", self.send(
                self.node, other, other_token, other_body, "reuse-" + name)[1], name)

    def test_a_repeat_is_recognised_before_stale_time_and_before_withdrawn(self):
        first = self.send(self.node, "/advisories/A1/withdrawal", FEED, {"day": 3}, "w1")
        self.assertEqual(first[0], 200)
        self.move_to(9)
        self.assertEqual(self.send(self.node, "/advisories/A1/withdrawal", FEED, {"day": 3}, "w1"),
                         first)                                  # not 409 stale_time, not withdrawn
        self.assertIn(b"withdrawn", self.send(self.node, "/advisories/A1/withdrawal", FEED,
                                              {"day": 9}, "w2")[1])
        stale = self.send(self.node, "/advisories/A1/amendments", FEED, {"day": 4, "severity": 1}, "s1")
        self.assertIn(b"stale_time", stale[1])
        self.assertEqual(self.send(self.node, "/advisories/A1/amendments", FEED,
                                   {"day": 4, "severity": 1}, "s1"), stale)       # a refusal replays


class PlannerViewTests(Stage4):
    """What the planner is told of recent plans (H4s4): internal, never in a response."""

    def test_attempts_are_the_recent_plans_upgrades_and_whether_a_scan_has_shown_them(self):
        self.libz_released()
        self.scan(0, LIBZ)
        plan = self.ok(self.node.post("/plans", OPS, {"day": 3, "slots": 5}), 201)["plan"]
        self.assertEqual([(u["deployment_id"], u["version"]) for u in plan["upgrades"]],
                         [("d1", "1.2.0")])
        store = self.node.service.store
        name, key = ("plain", "libz"), store.releases[("plain", "libz")][-1][0]
        self.assertEqual(store.recent_attempts(5), {"d1": [(3, name, key, False)]})
        self.assertEqual(store.recent_attempts(3), {})                    # not before the plan
        self.assertEqual(store.recent_attempts(18), {})                   # not after 14 days
        self.assertEqual(store.recent_attempts(17), {"d1": [(3, name, key, False)]})
        self.scan(4, SAFE)                                                 # the scan shows it
        self.assertEqual(store.recent_attempts(5), {"d1": [(3, name, key, True)]})
        view = store.planner_view(5)
        self.assertEqual(view.attempts, {"d1": [(3, name, key, True)]})
        self.assertEqual(view.deployments["d1"]["team"], "t1")
        for text in (json.dumps(self.ok(self.node.call("GET", "/deployments/d1", OPS), 200)),
                     json.dumps(self.ok(self.node.post("/plans", OPS, {"day": 6, "slots": 1}), 201))):
            self.assertNotIn("attempt", text)                              # never in a response


class RoundTripTests(Stage4):
    def play(self):
        self.libz_released()
        self.scan(2, SAFE)
        self.move_to(10)
        self.scan(4, LIBZ)
        self.ok(self.node.post("/advisories/A1/exploited", FEED, {"day": 10, "since": 3}), 200)
        self.ok(self.node.post("/advisories/A1/amendments", FEED, {"day": 11, "severity": 95}), 200)
        self.ok(self.node.post("/acceptances", "tok-t1", {"deployment_id": "d1", "advisory_id": "A1",
                                                          "until": 40, "day": 11}), 201)
        self.ok(self.node.post("/advisories", FEED, {**A1, "advisory_id": "A2", "day": 12}), 201)
        self.ok(self.node.post("/advisories/A2/withdrawal", FEED, {"day": 13}), 200)
        self.scan(9, SAFE)

    READS = ("/summary", "/summary?as_of=5&known=9", "/summary?as_of=5&known=13",
             "/exposures?limit=500", "/exposures?limit=500&as_of=5&known=9",
             "/exposures?limit=500&as_of=5&known=13", "/exposures?limit=500&as_of=12",
             "/deployments/d1?as_of=6", "/advisories/A1", "/advisories/A2")

    def snapshot(self, node):
        return {path: node.call("GET", path, OPS) for path in self.READS}

    def test_export_import_and_restart_keep_every_read_identical(self):
        self.play()
        before = self.snapshot(self.node)
        self.assertEqual(before["/exposures?limit=500&as_of=5&known=9"][1]["exposures"], [])
        self.assertTrue(before["/exposures?limit=500&as_of=5&known=13"][1]["exposures"])
        _, export = self.node.service.handle("GET", "/_test/export", {}, b"")
        export = b"".join(export)
        with tempfile.TemporaryDirectory() as directory:
            twin = Node(directory)
            try:
                self.assertEqual(twin.call("POST", "/_test/import", raw=export)[0], 204)
                self.assertEqual(self.snapshot(twin), before)
                _, again = twin.service.handle("GET", "/_test/export", {}, b"")
                self.assertEqual(b"".join(again), export)
                twin.stop()
                twin = Node(directory)                          # a restart after the import
                self.assertEqual(self.snapshot(twin), before)
            finally:
                twin.stop()
        self.node.stop()
        self.node = Node(self.dir.name)                         # a restart: the journal replays
        self.assertEqual(self.snapshot(self.node), before)

    def test_idempotent_replays_survive_restart_and_import(self):
        self.libz_released()
        first = self.node.post("/deployments/d1/scans", SCANNER, {"day": 3, "packages": LIBZ}, key="k1")
        self.move_to(9)
        self.node.stop()
        self.node = Node(self.dir.name)
        self.assertEqual(self.node.post("/deployments/d1/scans", SCANNER,
                                        {"day": 3, "packages": LIBZ}, key="k1"), first)


if __name__ == "__main__":
    unittest.main()
