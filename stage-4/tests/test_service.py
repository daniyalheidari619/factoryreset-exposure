"""Service tests: every request goes over HTTP to a server started on a free port."""

import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from exposure import api  # noqa: E402
from exposure.api import Service  # noqa: E402
from exposure.server import make_server  # noqa: E402

FEED, SCANNER, OPS = "feed-tok", "scan-tok", "ops-tok"
RESET = {
    "teams": [{"team_id": "t1", "token": "tok-t1"}, {"team_id": "t2", "token": "tok-t2"}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 5, "windows": [1]},
        {"deployment_id": "d3", "team_id": "t1", "criticality": 1, "windows": [0, 1, 2, 3, 4, 5, 6]},
    ],
    "feed_token": FEED, "scanner_token": SCANNER, "ops_token": OPS,
}
A1 = {"advisory_id": "A1", "package": "libz", "severity": 75, "likelihood": 100, "day": 0,
      "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}]}


class Node:
    """A service in a data directory, serving on a free port."""

    def __init__(self, directory):
        self.service = Service(directory)
        self.service.start()
        self.server = make_server(0, self.service)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def stop(self):
        """Stop serving without any clean-up of the data directory."""
        self.server.shutdown()
        self.server.server_close()
        self.service.journal.close()

    def call(self, method, path, token=None, body=None, key=None, raw=None):
        """One request. Returns (status, parsed JSON or None)."""
        headers = {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if key is not None:
            headers["Idempotency-Key"] = key
        data = raw if raw is not None else (None if body is None else json.dumps(body))
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body=data, headers=headers)
        answer = conn.getresponse()
        text = answer.read()
        conn.close()
        return answer.status, (json.loads(text) if text else None)

    def post(self, path, token, body, key=None):
        """POST with a fresh Idempotency-Key unless `key` is given."""
        if key is None:
            key = uuid.uuid4().hex
        return self.call("POST", path, token, body, key)

    def reset(self, body=RESET):
        """Reset to `body`."""
        return self.call("POST", "/_test/reset", body=body)


class Base(unittest.TestCase):
    """A fresh service per test."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.node = Node(self.dir.name)
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(lambda: self.node.stop())
        self.assertEqual(self.node.reset()[0], 204)

    def ok(self, got, status):
        """Assert the status of a (status, body) answer; return the body."""
        self.assertEqual(got[0], status, got)
        return got[1]

    def code(self, got, status, code):
        """Assert an error answer."""
        self.assertEqual(got[0], status, got)
        self.assertEqual(got[1]["error"]["code"], code)

    def libz(self, version="1.0.0", day=0):
        """libz 1.0.0, 1.1.0, 1.2.0 released, A1 published, d1 scanned at `version`."""
        for v in ("1.0.0", "1.1.0", "1.2.0"):
            self.ok(self.node.post("/releases", FEED, {"package": "libz", "version": v, "day": 0}), 201)
        self.ok(self.node.post("/advisories", FEED, A1), 201)
        self.ok(self.node.post("/deployments/d1/scans", SCANNER,
                               {"day": day, "packages": [{"package": "libz", "version": version}]}), 200)


class AuthTests(Base):
    def test_health_needs_no_token(self):
        self.assertEqual(self.node.call("GET", "/health")[0], 200)

    def test_missing_and_unknown_token_are_401(self):
        self.code(self.node.call("GET", "/summary"), 401, "unauthenticated")
        self.code(self.node.call("GET", "/summary", "nope"), 401, "unauthenticated")

    def test_known_token_without_permission_is_403(self):
        self.code(self.node.call("GET", "/summary", FEED), 403, "forbidden")
        self.code(self.node.post("/releases", OPS, {}), 403, "forbidden")
        self.code(self.node.call("GET", "/advisories/A1", "tok-t1"), 403, "forbidden")
        self.code(self.node.post("/plans", "tok-t1", {"day": 0, "slots": 1}), 403, "forbidden")

    def test_permission_is_checked_before_path_and_body(self):
        self.code(self.node.post("/deployments/nope/scans", FEED, "junk"), 403, "forbidden")

    def test_a_team_sees_only_its_deployments(self):
        self.ok(self.node.call("GET", "/deployments/d1", "tok-t1"), 200)
        self.code(self.node.call("GET", "/deployments/d2", "tok-t1"), 404, "not_found")
        self.ok(self.node.call("GET", "/deployments/d2", OPS), 200)

    def test_unknown_path_id_is_404_before_the_body_is_read(self):
        self.code(self.node.post("/deployments/nope/scans", SCANNER, "junk"), 404, "not_found")
        self.code(self.node.post("/advisories/nope/exploited", FEED, "junk"), 404, "not_found")
        self.code(self.node.call("GET", "/advisories/nope", OPS), 404, "not_found")


class ResetTests(Base):
    def bad(self, change):
        before = self.node.call("GET", "/deployments/d1", OPS)
        body = json.loads(json.dumps(RESET))
        change(body)
        self.code(self.node.reset(body), 422, "validation_failed")
        self.assertEqual(self.node.call("GET", "/deployments/d1", OPS), before)

    def test_invalid_bodies_change_nothing(self):
        self.bad(lambda b: b["teams"].append({"team_id": "t1", "token": "x"}))
        self.bad(lambda b: b["teams"].append({"team_id": "t9", "token": "tok-t1"}))
        self.bad(lambda b: b.update(ops_token=FEED))
        self.bad(lambda b: b.update(ops_token=""))
        self.bad(lambda b: b["deployments"][0].update(criticality=6))
        self.bad(lambda b: b["deployments"][0].update(criticality=True))
        self.bad(lambda b: b["deployments"][0].update(windows=[]))
        self.bad(lambda b: b["deployments"][0].update(windows=[1, 1]))
        self.bad(lambda b: b["deployments"][0].update(windows=[7]))
        self.bad(lambda b: b["deployments"][0].update(team_id="t9"))
        self.bad(lambda b: b["deployments"].append(dict(b["deployments"][0])))
        self.bad(lambda b: b.update(extra=1))
        self.bad(lambda b: b["teams"][0].update(extra=1))
        self.bad(lambda b: b.pop("scanner_token"))

    def test_reset_clears_state_and_day(self):
        self.libz(day=5)
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200)["day"], 5)
        self.ok(self.node.reset(), 204)
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200),
                         {"day": 0, "open_exposures": 0, "overdue": 0, "exploited_open": 0, "risk": 0})
        self.code(self.node.call("GET", "/advisories/A1", OPS), 404, "not_found")
        self.ok(self.node.post("/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 0}), 201)


class TokenTests(Base):
    def test_a_new_token_replaces_the_old_one(self):
        got = self.ok(self.node.post("/tokens", OPS, {"role": "feed", "token": "feed2", "day": 3}), 200)
        self.assertEqual(got, {"token": {"role": "feed", "day": 3}})
        self.code(self.node.post("/releases", FEED, {"package": "a", "version": "1.0.0", "day": 3}),
                  401, "unauthenticated")
        self.ok(self.node.post("/releases", "feed2", {"package": "a", "version": "1.0.0", "day": 3}), 201)
        got = self.ok(self.node.post("/tokens", OPS, {"team_id": "t1", "token": "t1b", "day": 3}), 200)
        self.assertEqual(got, {"token": {"team_id": "t1", "day": 3}})
        self.ok(self.node.call("GET", "/deployments/d1", "t1b"), 200)
        self.code(self.node.call("GET", "/deployments/d1", "tok-t1"), 401, "unauthenticated")

    def test_held_tokens_are_taken_even_old_ones(self):
        self.ok(self.node.post("/tokens", OPS, {"role": "feed", "token": "feed2", "day": 0}), 200)
        for token in (FEED, "feed2", OPS, "tok-t2", SCANNER):
            self.code(self.node.post("/tokens", OPS, {"role": "scanner", "token": token, "day": 0}),
                      409, "token_taken")

    def test_body_rules(self):
        for body in ({"token": "x", "day": 0},
                     {"token": "x", "day": 0, "role": "feed", "team_id": "t1"},
                     {"token": "x", "day": 0, "role": "ops"},
                     {"token": "x", "day": 0, "role": "team"},
                     {"token": "", "day": 0, "role": "feed"},
                     {"token": "x", "day": 0, "team_id": "bad id"},
                     {"token": "x", "day": 0, "role": "feed", "more": 1}):
            self.code(self.node.post("/tokens", OPS, body), 422, "validation_failed")
        self.code(self.node.post("/tokens", OPS, {"token": "x", "day": 0, "team_id": "ghost"}),
                  404, "not_found")


class ValidationTests(Base):
    def test_body_errors_are_422(self):
        path = "/releases"
        for body in ({"package": "libz", "version": "1.0.0"},
                     {"package": "libz", "version": "1.0.0", "day": 1.0},
                     {"package": "libz", "version": "1.0.0", "day": True},
                     {"package": "libz", "version": "1.0.0", "day": -1},
                     {"package": "libz", "version": "1.0.0", "day": "1"},
                     {"package": "Libz", "version": "1.0.0", "day": 0},
                     {"package": "-libz", "version": "1.0.0", "day": 0},
                     {"package": "a" * 65, "version": "1.0.0", "day": 0},
                     {"package": "libz", "version": "01.0.0", "day": 0},
                     {"package": "libz", "version": "1.0", "day": 0},
                     {"package": "libz", "version": "1.0.0.0", "day": 0},
                     {"package": "libz", "version": "1.0.0\n", "day": 0},
                     {"package": "libz", "version": "1234567890.0.0", "day": 0},
                     {"package": "libz", "version": 1, "day": 0},
                     {"package": "libz", "version": "1.0.0", "day": 0, "extra": 1},
                     [], None, "x"):
            self.code(self.node.post(path, FEED, body), 422, "validation_failed")
        for raw in ("", "{", "[1]", '{"day": NaN}', '{"day":1,"day":1}'):
            self.code(self.node.call("POST", path, FEED, key="k", raw=raw), 422, "validation_failed")

    def test_versions_compare_as_numbers(self):
        for v in ("1.9.0", "1.10.0", "0.0.0", "999999999.999999999.999999999"):
            self.ok(self.node.post("/releases", FEED, {"package": "libz", "version": v, "day": 0}), 201)

    def test_advisory_validation(self):
        good = dict(A1)
        for change in ({"ranges": []}, {"ranges": [{"introduced": "1.0.0"}]},
                       {"ranges": [{"introduced": "1.2.0", "fixed": "1.2.0"}]},
                       {"ranges": [{"introduced": "2.0.0", "fixed": "1.2.0"}]},
                       {"ranges": [{"introduced": "x", "fixed": None}]},
                       {"ranges": [{"introduced": None, "fixed": None, "more": 1}]},
                       {"ranges": [{"introduced": None, "fixed": None}] * 11},
                       {"severity": 101}, {"severity": -1}, {"severity": 1.5},
                       {"likelihood": 1001}, {"advisory_id": "a/b"}, {"advisory_id": ""},
                       {"package": "BAD"}):
            self.code(self.node.post("/advisories", FEED, {**good, **change}), 422, "validation_failed")
        self.ok(self.node.post("/advisories", FEED, {**good, "ranges": [{"introduced": None, "fixed": None}] * 10}), 201)

    def test_check_order_validation_before_stale_time(self):
        self.ok(self.node.post("/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 9}), 201)
        self.code(self.node.post("/releases", FEED, {"package": "libz", "version": "1.1.0", "day": 2}),
                  409, "stale_time")
        self.code(self.node.post("/releases", FEED, {"package": "libz", "version": "x", "day": 2}),
                  422, "validation_failed")
        self.code(self.node.post("/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 2}),
                  409, "stale_time")
        self.code(self.node.post("/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 9}),
                  409, "already_released")

    def test_idempotency_key_is_required_and_bounded(self):
        body = {"package": "libz", "version": "1.0.0", "day": 0}
        self.code(self.node.call("POST", "/releases", FEED, body), 422, "validation_failed")
        self.code(self.node.call("POST", "/releases", FEED, body, key=""), 422, "validation_failed")
        self.code(self.node.call("POST", "/releases", FEED, body, key="k" * 201), 422, "validation_failed")
        self.ok(self.node.call("POST", "/releases", FEED, body, key="k" * 200), 201)


class FlowTests(Base):
    def test_advisories_and_exploited(self):
        self.ok(self.node.post("/advisories", FEED, A1), 201)
        self.code(self.node.post("/advisories", FEED, A1), 409, "already_exists")
        got = self.ok(self.node.call("GET", "/advisories/A1", OPS), 200)["advisory"]
        self.assertEqual(got, {**{k: v for k, v in A1.items() if k != "day"},
                               "ecosystem": "plain", "published_day": 0, "exploited_day": None,
                               "amended_day": None, "withdrawn_day": None})
        got = self.ok(self.node.post("/advisories/A1/exploited", FEED, {"day": 9}), 200)["advisory"]
        self.assertEqual(got["exploited_day"], 9)
        self.code(self.node.post("/advisories/A1/exploited", FEED, {"day": 9}), 409, "already_exploited")
        self.assertEqual(self.ok(self.node.call("GET", "/advisories/A1", OPS), 200)["advisory"]["exploited_day"], 9)

    def test_release_duplicate_and_unknown_release(self):
        body = {"package": "libz", "version": "1.0.0", "day": 0}
        self.assertEqual(self.ok(self.node.post("/releases", FEED, body), 201),
                         {"release": {"ecosystem": "plain", **body, "requires": []}})
        self.code(self.node.post("/releases", FEED, body), 409, "already_released")
        self.code(self.node.post("/deployments/d1/scans", SCANNER,
                                 {"day": 0, "packages": [{"package": "libz", "version": "1.1.0"}]}),
                  409, "unknown_release")
        self.code(self.node.post("/deployments/d1/scans", SCANNER,
                                 {"day": 0, "packages": [{"package": "libz", "version": "1.0.0"}] * 2}),
                  422, "validation_failed")

    def test_scan_opens_and_closes_exposures(self):
        self.libz()
        got = self.ok(self.node.call("GET", "/exposures", OPS), 200)
        self.assertEqual(got, {"has_more": False, "exposures": [
            {"deployment_id": "d1", "advisory_id": "A1", "ecosystem": "plain", "package": "libz",
             "version": "1.0.0", "via": ["libz"], "opened_day": 0, "fix_by": 30, "exploited": False,
             "overdue": False, "accepted_until": None}]})
        self.ok(self.node.post("/deployments/d1/scans", SCANNER,
                               {"day": 2, "packages": [{"package": "libz", "version": "1.1.0"}]}), 200)
        got = self.ok(self.node.call("GET", "/exposures", OPS), 200)["exposures"][0]
        self.assertEqual((got["version"], got["opened_day"], got["fix_by"]), ("1.1.0", 0, 30))
        self.ok(self.node.post("/deployments/d1/scans", SCANNER,
                               {"day": 3, "packages": [{"package": "libz", "version": "1.2.0"}]}), 200)
        self.assertEqual(self.ok(self.node.call("GET", "/exposures", OPS), 200)["exposures"], [])
        self.ok(self.node.post("/deployments/d1/scans", SCANNER,
                               {"day": 4, "packages": [{"package": "libz", "version": "1.0.0"}]}), 200)
        got = self.ok(self.node.call("GET", "/exposures", OPS), 200)["exposures"][0]
        self.assertEqual((got["opened_day"], got["fix_by"]), (4, 34))
        self.ok(self.node.post("/deployments/d1/scans", SCANNER, {"day": 5, "packages": []}), 200)
        self.assertEqual(self.ok(self.node.call("GET", "/exposures", OPS), 200)["exposures"], [])

    def test_publication_opens_exposures_on_scanned_deployments(self):
        for v in ("1.0.0", "1.2.0"):
            self.ok(self.node.post("/releases", FEED, {"package": "libz", "version": v, "day": 0}), 201)
        self.ok(self.node.post("/deployments/d1/scans", SCANNER,
                               {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]}), 200)
        self.ok(self.node.post("/advisories", FEED, {**A1, "day": 6, "severity": 95}), 201)
        got = self.ok(self.node.call("GET", "/exposures", OPS), 200)["exposures"][0]
        self.assertEqual((got["opened_day"], got["fix_by"]), (6, 13))

    def test_deployment_record_and_changes(self):
        got = self.ok(self.node.call("GET", "/deployments/d1", OPS), 200)["deployment"]
        self.assertEqual(got, {"deployment_id": "d1", "team_id": "t1", "criticality": 3,
                               "windows": [0, 3], "packages": [], "last_scan_day": None})
        self.libz(day=4)
        got = self.ok(self.node.post("/deployments/d1/changes", OPS,
                                     {"day": 5, "criticality": 5, "windows": [2, 4]}), 200)["deployment"]
        self.assertEqual((got["criticality"], got["windows"], got["last_scan_day"]), (5, [2, 4], 4))
        self.assertEqual(self.ok(self.node.call("GET", "/exposures", OPS), 200)["exposures"][0]["fix_by"], 34)
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200)["risk"], 5 * 75)
        for body in ({"day": 6}, {"day": 6, "criticality": 0}, {"day": 6, "windows": []},
                     {"day": 6, "criticality": 2, "x": 1}):
            self.code(self.node.post("/deployments/d1/changes", OPS, body), 422, "validation_failed")

    def test_packages_are_listed_in_package_order(self):
        for p in ("zed", "abc"):
            self.ok(self.node.post("/releases", FEED, {"package": p, "version": "1.0.0", "day": 0}), 201)
        got = self.ok(self.node.post("/deployments/d1/scans", SCANNER, {"day": 0, "packages": [
            {"package": "zed", "version": "1.0.0"}, {"package": "abc", "version": "1.0.0"}]}), 200)
        self.assertEqual([p["package"] for p in got["deployment"]["packages"]], ["abc", "zed"])

    def test_summary_weights(self):
        self.libz()
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200),
                         {"day": 0, "open_exposures": 1, "overdue": 0, "exploited_open": 0, "risk": 225})
        self.ok(self.node.post("/advisories/A1/exploited", FEED, {"day": 31}), 200)
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200),
                         {"day": 31, "open_exposures": 1, "overdue": 1, "exploited_open": 1,
                          "risk": 3 * 75 * 10 * 5})
        shown = self.ok(self.node.call("GET", "/exposures", "tok-t1"), 200)["exposures"][0]
        self.assertTrue(shown["overdue"] and shown["exploited"])

    def test_plan(self):
        self.libz()
        seen = []

        def planner(day, slots, view):
            seen.append((day, slots, view))
            return [{"deployment_id": "d1", "ecosystem": "plain", "package": "libz",
                     "version": "1.2.0"}]

        with mock.patch.object(api.planner, "plan_upgrades", planner):
            got = self.ok(self.node.post("/plans", OPS, {"day": 0, "slots": 5}), 201)
            self.assertEqual(got, {"plan": {"day": 0, "slots": 5, "upgrades": [
                {"deployment_id": "d1", "ecosystem": "plain", "package": "libz",
                 "version": "1.2.0"}]}})
            self.code(self.node.post("/plans", OPS, {"day": 0, "slots": 1}), 409, "already_planned")
            before = self.ok(self.node.call("GET", "/deployments/d1", OPS), 200)
            self.assertEqual(before["deployment"]["packages"],
                             [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"}])
            self.assertEqual(len(self.ok(self.node.call("GET", "/exposures", OPS), 200)["exposures"]), 1)
            for body in ({"day": 1, "slots": -1}, {"day": 1, "slots": 1001}, {"day": 1}, {"slots": 1}):
                self.code(self.node.post("/plans", OPS, body), 422, "validation_failed")
            self.ok(self.node.post("/plans", OPS, {"day": 1, "slots": 0}), 201)
        self.assertEqual([(d, n) for d, n, _ in seen], [(0, 5), (1, 0)])


class ExposureListTests(Base):
    def setUp(self):
        super().setUp()
        for v in ("1.0.0", "1.2.0"):
            self.ok(self.node.post("/releases", FEED, {"package": "libz", "version": v, "day": 0}), 201)
        for i in range(3):
            self.ok(self.node.post("/advisories", FEED, {**A1, "advisory_id": f"A{i}"}), 201)
        for d in ("d1", "d2", "d3"):
            self.ok(self.node.post(f"/deployments/{d}/scans", SCANNER,
                                   {"day": 0, "packages": [{"package": "libz", "version": "1.0.0"}]}), 200)

    def keys(self, query, token=OPS):
        got = self.ok(self.node.call("GET", "/exposures" + query, token), 200)
        return [f"{e['deployment_id']}/{e['advisory_id']}" for e in got["exposures"]], got["has_more"]

    def test_order_paging_and_filters(self):
        every = [f"{d}/A{i}" for d in ("d1", "d2", "d3") for i in range(3)]
        self.assertEqual(self.keys(""), (every, False))
        self.assertEqual(self.keys("?limit=4"), (every[:4], True))
        self.assertEqual(self.keys("?limit=4&after=d1/A2"), (every[3:7], True))
        self.assertEqual(self.keys("?limit=5&after=d2/A2"), (every[6:], False))
        self.assertEqual(self.keys("?after=d1/A1&limit=1"), (["d1/A2"], True))
        self.assertEqual(self.keys("?after=d0/Z"), (every, False))
        self.assertEqual(self.keys("?deployment_id=d2"), (every[3:6], False))
        self.assertEqual(self.keys("", "tok-t1"), ([k for k in every if not k.startswith("d2")], False))

    def test_bad_queries(self):
        for query in ("?limit=0", "?limit=501", "?limit=x", "?limit=", "?limit=1.5", "?limit=-1",
                      "?after=d1", "?after=d1/", "?after=/A1", "?after=d1/A1/x", "?after=", "?after=d%201/A"):
            self.code(self.node.call("GET", "/exposures" + query, OPS), 422, "validation_failed")
        self.ok(self.node.call("GET", "/exposures?limit=500", OPS), 200)
        self.code(self.node.call("GET", "/exposures?deployment_id=zz", OPS), 404, "not_found")
        self.code(self.node.call("GET", "/exposures?deployment_id=d2", "tok-t1"), 404, "not_found")
        self.code(self.node.call("GET", "/exposures?deployment_id=zz&limit=0", OPS), 422, "validation_failed")
        self.code(self.node.call("GET", "/exposures?deployment_id=a%20b", OPS), 422, "validation_failed")
        self.code(self.node.call("GET", "/exposures?deployment_id=", OPS), 422, "validation_failed")


class IdempotencyTests(Base):
    def test_repeat_returns_the_first_response_without_a_second_effect(self):
        body = {"package": "libz", "version": "1.0.0", "day": 0}
        first = self.node.post("/releases", FEED, body, key="same")
        self.assertEqual(first[0], 201)
        self.assertEqual(self.node.post("/releases", FEED, body, key="same"), first)
        other = self.node.post("/releases", FEED, body, key="other")
        self.code(other, 409, "already_released")
        self.assertEqual(self.node.post("/releases", FEED, body, key="other"), other)

    def test_repeat_survives_a_new_token_and_precedes_stale_time(self):
        body = {"package": "libz", "version": "1.0.0", "day": 0}
        first = self.node.post("/releases", FEED, body, key="same")
        self.ok(self.node.post("/tokens", OPS, {"role": "feed", "token": "feed2", "day": 7}), 200)
        self.assertEqual(self.node.post("/releases", "feed2", body, key="same"), first)
        stale = self.node.post("/releases", "feed2", {**body, "version": "2.0.0", "day": 1}, key="s")
        self.code(stale, 409, "stale_time")
        self.assertEqual(self.node.post("/releases", "feed2", {**body, "version": "2.0.0", "day": 1}, key="s"), stale)

    def test_keys_are_scoped_to_the_caller(self):
        body = {"package": "libz", "version": "1.0.0", "day": 0}
        self.ok(self.node.post("/releases", FEED, body, key="same"), 201)
        self.ok(self.node.post("/deployments/d1/scans", SCANNER, {"day": 0, "packages": []}, key="same"), 200)

    def test_reuse_with_another_body_or_path_is_409(self):
        body = {"package": "libz", "version": "1.0.0", "day": 0}
        self.ok(self.node.post("/releases", FEED, body, key="same"), 201)
        self.code(self.node.post("/releases", FEED, {**body, "version": "1.1.0"}, key="same"),
                  409, "idempotency_key_reuse")
        self.code(self.node.post("/advisories", FEED, A1, key="same"), 409, "idempotency_key_reuse")
        self.ok(self.node.post("/releases", FEED, {**body, "version": "1.1.0"}), 201)

    def test_a_repeated_scan_does_not_scan_again(self):
        self.libz()
        again = {"day": 5, "packages": []}
        first = self.node.post("/deployments/d1/scans", SCANNER, again, key="s")
        self.ok(self.node.post("/deployments/d1/scans", SCANNER,
                               {"day": 6, "packages": [{"package": "libz", "version": "1.0.0"}]}), 200)
        self.assertEqual(self.node.post("/deployments/d1/scans", SCANNER, again, key="s"), first)
        self.assertEqual(len(self.ok(self.node.call("GET", "/exposures", OPS), 200)["exposures"]), 1)


class StateTests(Base):
    def populate(self):
        self.libz(day=2)
        self.ok(self.node.post("/advisories/A1/exploited", FEED, {"day": 3}), 200)
        self.ok(self.node.post("/deployments/d2/changes", OPS, {"day": 4, "criticality": 2}), 200)
        self.ok(self.node.post("/tokens", OPS, {"team_id": "t2", "token": "t2b", "day": 4}), 200)
        self.ok(self.node.post("/plans", OPS, {"day": 5, "slots": 3}), 201)
        self.node.post("/releases", FEED, {"package": "libz", "version": "9.9.9", "day": 1}, key="stale")

    def snapshot(self, node):
        """Everything the API shows."""
        views = [node.call("GET", p, OPS) for p in (
            "/summary", "/exposures", "/deployments/d1", "/deployments/d2", "/advisories/A1")]
        return views + [node.call("GET", "/deployments/d2", "t2b")]

    def test_restart_keeps_everything_and_keys(self):
        self.populate()
        before = self.snapshot(self.node)
        self.node.stop()
        self.node = Node(self.dir.name)
        self.assertEqual(self.snapshot(self.node), before)
        self.code(self.node.call("GET", "/deployments/d2", "tok-t2"), 401, "unauthenticated")
        self.code(self.node.post("/plans", OPS, {"day": 5, "slots": 3}), 409, "already_planned")
        self.code(self.node.post("/releases", FEED, {"package": "libz", "version": "9.9.9", "day": 1},
                                 key="stale"), 409, "stale_time")
        self.code(self.node.post("/tokens", OPS, {"role": "feed", "token": "tok-t2", "day": 9}), 409, "token_taken")

    def test_a_torn_journal_line_is_dropped(self):
        self.populate()
        before = self.snapshot(self.node)
        self.node.stop()
        with open(os.path.join(self.dir.name, "journal.log"), "ab") as handle:
            handle.write(b'{"g":1,"op":"release","package":"torn')
        self.node = Node(self.dir.name)
        self.assertEqual(self.snapshot(self.node), before)
        self.ok(self.node.post("/releases", FEED, {"package": "other", "version": "1.0.0", "day": 6}), 201)
        self.node.stop()
        self.node = Node(self.dir.name)
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200)["day"], 6)

    def test_restart_after_reset_ignores_older_journal(self):
        self.populate()
        self.node.reset()
        self.node.stop()
        self.node = Node(self.dir.name)
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200)["risk"], 0)

    def test_export_import_round_trip(self):
        self.populate()
        before = self.snapshot(self.node)
        status, exported = self.node.call("GET", "/_test/export")
        self.assertEqual(status, 200)
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        twin = Node(other.name)
        self.addCleanup(twin.stop)
        self.assertEqual(twin.call("POST", "/_test/import", raw=json.dumps(exported))[0], 204)
        self.assertEqual(self.snapshot(twin), before)
        self.code(twin.post("/releases", FEED, {"package": "libz", "version": "9.9.9", "day": 1}, key="stale"),
                  409, "stale_time")
        twin.stop()
        twin = Node(other.name)
        self.addCleanup(twin.stop)
        self.assertEqual(self.snapshot(twin), before)

    def test_foreign_and_tampered_documents_are_refused(self):
        self.populate()
        before = self.snapshot(self.node)
        _, exported = self.node.call("GET", "/_test/export")
        tampered = json.loads(json.dumps(exported))
        tampered["state"]["day"] += 1
        forged = {"format": exported["format"], "mac": "0" * 64, "state": exported["state"]}
        for document in (tampered, forged, exported["state"], {}, [], {"format": 1, "mac": 2, "state": 3},
                         {"format": exported["format"], "mac": "é", "state": {}}):
            self.code(self.node.call("POST", "/_test/import", raw=json.dumps(document)), 422, "validation_failed")
        self.code(self.node.call("POST", "/_test/import", raw="nope"), 422, "validation_failed")
        self.assertEqual(self.snapshot(self.node), before)


class ConcurrencyTests(Base):
    def test_fifty_in_flight_do_not_lose_updates(self):
        failures = []

        def work(i):
            got = self.node.post("/releases", FEED, {"package": "libz", "version": f"1.{i}.0", "day": 0})
            if got[0] != 201:
                failures.append(got)

        threads = [threading.Thread(target=work, args=(i,)) for i in range(50)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(failures, [])
        self.assertEqual(len(self.node.service.store.release_log), 50)


if __name__ == "__main__":
    unittest.main()
