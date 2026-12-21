"""Stage-3 service tests: `as_of` reads of exposures, the summary and deployments."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from test_service import FEED, OPS, SCANNER, Node  # noqa: E402
from test_service_requires import FIXTURES, ImportHelpers, Stage3, need  # noqa: E402


class Scripted(Stage3):
    """A scripted quarter, read live at the end of every day and again with `as_of`."""

    DEPLOYMENTS = ("d1", "d2", "d3")

    def capture(self):
        """Everything `as_of` can read, as the live service shows it now."""
        shown, after = [], None
        while True:
            query = "?limit=3" + (f"&after={after}" if after else "")
            page = self.ok(self.node.call("GET", "/exposures" + query, OPS), 200)
            shown += page["exposures"]
            if not page["has_more"]:
                break
            after = f"{shown[-1]['deployment_id']}/{shown[-1]['advisory_id']}"
        return {"exposures": shown,
                "summary": self.ok(self.node.call("GET", "/summary", OPS), 200),
                "deployments": [self.ok(self.node.call("GET", f"/deployments/{d}", OPS), 200)
                                for d in self.DEPLOYMENTS]}

    def read(self, day):
        """The same reads, as of `day`."""
        shown, after = [], None
        while True:
            query = f"?as_of={day}&limit=3" + (f"&after={after}" if after else "")
            page = self.ok(self.node.call("GET", "/exposures" + query, OPS), 200)
            shown += page["exposures"]
            if not page["has_more"]:
                break
            after = f"{shown[-1]['deployment_id']}/{shown[-1]['advisory_id']}"
        return {"exposures": shown,
                "summary": self.ok(self.node.call("GET", f"/summary?as_of={day}", OPS), 200),
                "deployments": [self.ok(self.node.call("GET", f"/deployments/{d}?as_of={day}", OPS),
                                        200) for d in self.DEPLOYMENTS]}

    @staticmethod
    def on_day(live, day):
        """A live capture with the summary's day set to `day`: on a day without any request the
        live summary shows the highest accepted day, which is earlier."""
        return {**live, "summary": {**live["summary"], "day": day}}

    def quarter(self):
        """Nine days of every kind of change; returns {day: what the service showed at its end}."""
        seen = {}

        def end(day):
            seen[day] = self.capture()

        for version in ("1.0.0", "1.0.5", "1.1.0", "1.2.0"):
            self.release("libz", version)
        self.release("api", "1.0.0", need("libz", "1.0.0", "2.0.0"))
        self.release("api", "1.1.0", need("libz", "1.1.0", "2.0.0"))
        self.release("app", "1.0.0", need("api"))
        end(0)
        self.advise("libz", "1.1.0", "A1", day=1)
        self.advise("api", "1.1.0", "A2", day=1)
        self.scan("d1", day=1, libz="1.0.0", api="1.0.0", app="1.0.0")
        self.scan("d3", day=1, libz="1.0.0")
        end(1)
        end(2)                                                      # a day with no request
        self.ok(self.node.post("/deployments/d1/changes", OPS,
                               {"day": 3, "criticality": 5, "windows": [1, 2]}), 200)
        self.ok(self.node.post("/advisories/A1/exploited", FEED, {"day": 3}), 200)
        end(3)
        self.scan("d1", day=4, libz="1.0.5", api="1.0.0", app="1.0.0")   # moves inside the range
        end(4)
        self.advise("libz", "1.2.0", "A3", day=5)
        self.scan("d3", day=5, libz="1.1.0")                        # closes A1, A3 stays
        self.scan("d3", day=5, libz="1.0.0")                        # and opens A1 again, same day
        end(5)
        self.scan("d1", day=6, libz="1.1.0", api="1.1.0", app="1.0.0")   # closes A1 and A2 (A3 stays)
        end(6)
        end(7)
        self.scan("d2", day=8, libz="1.0.0")                        # the first scan of d2
        self.ok(self.node.post("/deployments/d2/changes", OPS, {"day": 8, "criticality": 2}), 200)
        end(8)
        return seen


class HistoryTests(Scripted, ImportHelpers):
    def test_as_of_equals_the_live_read_at_the_end_of_that_day_for_every_day(self):
        seen = self.quarter()
        self.assertTrue(any(s["exposures"] for s in seen.values()))
        self.assertTrue(any(not s["exposures"] for s in seen.values()))
        for day, live in seen.items():
            self.assertEqual(self.read(day), self.on_day(live, day), f"as_of={day}")
        # the script really did change the picture from day to day
        self.assertNotEqual(seen[1]["exposures"], seen[4]["exposures"])
        self.assertNotEqual(seen[4]["summary"], seen[6]["summary"])
        self.assertEqual(seen[1]["deployments"][1]["deployment"]["last_scan_day"], None)
        self.assertEqual(seen[8]["deployments"][1]["deployment"]["last_scan_day"], 8)

    def test_a_past_read_does_not_change_when_later_requests_arrive(self):
        seen = self.quarter()
        self.scan("d1", day=9, libz="1.2.0", api="1.1.0", app="1.0.0")
        self.ok(self.node.post("/advisories/A3/exploited", FEED, {"day": 9}), 200)
        for day, live in seen.items():
            self.assertEqual(self.read(day), self.on_day(live, day), f"as_of={day}")
        self.assertEqual(self.read(9)["summary"]["day"], 9)

    def test_the_read_follows_the_flags_and_the_weights_of_that_day(self):
        self.quarter()
        early = self.ok(self.node.call("GET", "/exposures?as_of=2", OPS), 200)["exposures"]
        late = self.ok(self.node.call("GET", "/exposures?as_of=3", OPS), 200)["exposures"]
        a1 = lambda rows, dep: next(e for e in rows if (e["deployment_id"], e["advisory_id"]) == (dep, "A1"))
        self.assertFalse(a1(early, "d1")["exploited"])         # flagged on day 3
        self.assertTrue(a1(late, "d1")["exploited"])
        self.assertEqual(a1(late, "d1")["via"], ["app"])
        self.assertEqual(a1(late, "d3")["via"], ["libz"])
        # day 2: d1 (criticality 3) runs libz and api inside A1 and A2, d3 (criticality 1) libz inside A1;
        # all severity 80 and not exploited: 3 x 80 + 3 x 80 + 1 x 80
        self.assertEqual(self.ok(self.node.call("GET", "/summary?as_of=2", OPS), 200),
                         {"day": 2, "open_exposures": 3, "overdue": 0, "exploited_open": 0,
                          "risk": 560})
        # day 3: A1 is exploited (x10) on d1 and d3, and d1 became criticality 5
        self.assertEqual(self.ok(self.node.call("GET", "/summary?as_of=3", OPS), 200),
                         {"day": 3, "open_exposures": 3, "overdue": 0, "exploited_open": 2,
                          "risk": 5 * 80 * 10 + 5 * 80 + 1 * 80 * 10})

    def test_filters_paging_and_teams_apply_with_as_of(self):
        self.quarter()
        everything = self.ok(self.node.call("GET", "/exposures?as_of=1", OPS), 200)["exposures"]
        self.assertEqual([(e["deployment_id"], e["advisory_id"]) for e in everything],
                         [("d1", "A1"), ("d1", "A2"), ("d3", "A1")])
        one = self.ok(self.node.call("GET", "/exposures?as_of=1&limit=2", OPS), 200)
        self.assertEqual((len(one["exposures"]), one["has_more"]), (2, True))
        rest = self.ok(self.node.call("GET", "/exposures?as_of=1&limit=2&after=d1/A2", OPS), 200)
        self.assertEqual([(e["deployment_id"], e["advisory_id"]) for e in rest["exposures"]],
                         [("d3", "A1")])
        only = self.ok(self.node.call("GET", "/exposures?as_of=1&deployment_id=d3", OPS), 200)
        self.assertEqual(len(only["exposures"]), 1)
        self.assertEqual(self.ok(self.node.call("GET", "/exposures?as_of=1&ecosystem=wren", OPS),
                                 200)["exposures"], everything)
        self.assertEqual(self.ok(self.node.call("GET", "/exposures?as_of=1&ecosystem=heron", OPS),
                                 200)["exposures"], [])
        team = self.ok(self.node.call("GET", "/exposures?as_of=1", "tok-t1"), 200)["exposures"]
        self.assertEqual({e["deployment_id"] for e in team}, {"d1", "d3"})
        self.ok(self.node.call("GET", "/deployments/d1?as_of=1", "tok-t1"), 200)
        self.code(self.node.call("GET", "/deployments/d2?as_of=1", "tok-t1"), 404, "not_found")

    def test_as_of_survives_a_restart_and_a_stage_three_export(self):
        seen = self.quarter()
        self.node.stop()
        self.node = Node(self.dir.name)
        for day, live in seen.items():
            self.assertEqual(self.read(day), self.on_day(live, day), f"restart as_of={day}")
        export = self.raw(self.node, "GET", "/_test/export")[1]
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        twin = Node(other.name)
        self.addCleanup(twin.stop)
        self.assertEqual(self.raw(twin, "POST", "/_test/import", data=export)[0],
                         204)
        original, self.node = self.node, twin
        for day, live in seen.items():
            self.assertEqual(self.read(day), self.on_day(live, day), f"imported as_of={day}")
        self.assertEqual(self.raw(twin, "GET", "/_test/export")[1], export)
        self.node = original


class AsOfValidation(Scripted):
    def test_what_is_not_a_readable_day_is_422(self):
        self.quarter()                                              # highest day 8
        for value in ("-1", "9", "100", "1.5", "abc", "", "+1", "1e1", "0x1", "%D9%A1", "%201", "1%20",
                      "99999999999999999999"):
            for path in ("/exposures", "/summary", "/deployments/d1"):
                self.code(self.node.call("GET", f"{path}?as_of={value}", OPS), 422,
                          "validation_failed")
        self.code(self.node.call("GET", "/summary?as_of=1&as_of=2", OPS), 422, "validation_failed")
        for value in ("0", "8", "007"):
            self.ok(self.node.call("GET", f"/summary?as_of={value}", OPS), 200)

    def test_the_order_of_the_checks(self):
        self.quarter()
        # token, then permission, then the id in the path, then the query, then the lookups
        self.code(self.node.call("GET", "/summary?as_of=99"), 401, "unauthenticated")
        self.code(self.node.call("GET", "/summary?as_of=99", FEED), 403, "forbidden")
        self.code(self.node.call("GET", "/deployments/zz?as_of=99", OPS), 404, "not_found")
        self.code(self.node.call("GET", "/deployments/d2?as_of=99", "tok-t1"), 404, "not_found")
        self.code(self.node.call("GET", "/deployments/d1?as_of=99", OPS), 422, "validation_failed")
        self.code(self.node.call("GET", "/exposures?as_of=99&deployment_id=zz", OPS), 422,
                  "validation_failed")
        self.code(self.node.call("GET", "/exposures?as_of=1&deployment_id=zz", OPS), 404, "not_found")
        self.code(self.node.call("GET", "/exposures?as_of=1&deployment_id=d2", "tok-t1"), 404,
                  "not_found")
        for query in ("limit=0&as_of=1", "limit=501&as_of=99", "after=x&as_of=1", "as_of=1&ecosystem=pip"):
            self.code(self.node.call("GET", f"/exposures?{query}", OPS), 422, "validation_failed")

    def test_the_highest_day_is_readable_and_equals_the_live_read(self):
        seen = self.quarter()
        self.assertEqual(self.read(8), seen[8])
        self.ok(self.node.post("/deployments/d1/changes", OPS, {"day": 8, "criticality": 1}), 200)
        self.assertEqual(self.ok(self.node.call("GET", "/deployments/d1?as_of=8", OPS), 200),
                         self.ok(self.node.call("GET", "/deployments/d1", OPS), 200))


class FloorTests(Scripted, ImportHelpers):
    def test_a_fresh_fleet_reads_from_day_zero(self):
        self.assertEqual(self.ok(self.node.call("GET", "/summary?as_of=0", OPS), 200)["day"], 0)
        self.code(self.node.call("GET", "/summary?as_of=1", OPS), 422, "validation_failed")

    def test_after_a_stage_two_import_nothing_earlier_than_the_export_is_read(self):
        self.imported()
        for day in (0, 3, 6):
            for path in ("/exposures", "/summary", "/deployments/d1"):
                self.code(self.node.call("GET", f"{path}?as_of={day}", OPS), 422, "validation_failed")
        live = self.ok(self.node.call("GET", "/exposures", OPS), 200)
        self.assertEqual(self.ok(self.node.call("GET", "/exposures?as_of=7", OPS), 200), live)
        self.assertEqual(self.ok(self.node.call("GET", "/summary?as_of=7", OPS), 200),
                         self.ok(self.node.call("GET", "/summary", OPS), 200))
        self.assertEqual(self.ok(self.node.call("GET", "/deployments/d1?as_of=7", OPS), 200),
                         self.ok(self.node.call("GET", "/deployments/d1", OPS), 200))
        # later requests extend the history; the imported end state stays readable as of day 7
        self.release("app", "1.0.0", day=8)
        self.ok(self.node.post("/deployments/d1/changes", OPS, {"day": 9, "criticality": 5}), 200)
        self.assertEqual(self.ok(self.node.call("GET", "/exposures?as_of=7", OPS), 200), live)
        self.assertEqual(self.ok(self.node.call("GET", "/deployments/d1?as_of=7", OPS), 200)
                         ["deployment"]["criticality"], 3)
        self.assertEqual(self.ok(self.node.call("GET", "/deployments/d1?as_of=9", OPS), 200)
                         ["deployment"]["criticality"], 5)
        self.code(self.node.call("GET", "/summary?as_of=10", OPS), 422, "validation_failed")

    def test_after_a_stage_one_import_the_floor_is_the_export_day_too(self):
        with open(os.path.join(FIXTURES, "stage1_export.json"), "rb") as handle:
            data = handle.read()
        self.assertEqual(self.raw(self.node, "POST", "/_test/import", data=data)[0], 204)
        day = self.ok(self.node.call("GET", "/summary", OPS), 200)["day"]
        self.code(self.node.call("GET", f"/summary?as_of={day - 1}", OPS), 422, "validation_failed")
        self.assertEqual(self.ok(self.node.call("GET", f"/summary?as_of={day}", OPS), 200),
                         self.ok(self.node.call("GET", "/summary", OPS), 200))

    def test_the_floor_survives_a_restart_and_a_stage_three_export(self):
        self.imported()
        export = self.raw(self.node, "GET", "/_test/export")[1]
        for node in (self.restarted(), self.twin(export)):
            self.node = node
            self.code(self.node.call("GET", "/summary?as_of=6", OPS), 422, "validation_failed")
            self.ok(self.node.call("GET", "/summary?as_of=7", OPS), 200)

    def restarted(self):
        self.node.stop()
        return Node(self.dir.name)

    def twin(self, export):
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        node = Node(other.name)
        self.addCleanup(node.stop)
        self.assertEqual(self.raw(node, "POST", "/_test/import", data=export)[0], 204)
        return node


if __name__ == "__main__":
    unittest.main()
