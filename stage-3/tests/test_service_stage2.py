"""Stage-2 service tests: ecosystems, same-version rules, yanks, freezes, stage-1 import."""

import http.client
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from test_service import FEED, OPS, RESET, SCANNER, Base, Node  # noqa: E402

from exposure import api, versions  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def advisory(ecosystem, advisory_id="A1", package="libz", fixed="1.1.0", day=0, **more):
    """An advisory body fixed at `fixed` in `ecosystem` (none named = plain)."""
    body = {"advisory_id": advisory_id, "package": package, "severity": 75, "likelihood": 100,
            "day": day, "ranges": [{"introduced": None, "fixed": fixed}], **more}
    if ecosystem is not None:
        body["ecosystem"] = ecosystem
    return body


class Stage2(Base):
    """Helpers on top of the stage-1 base."""

    def release(self, ecosystem, package, *texts, day=0):
        for text in texts:
            body = {"package": package, "version": text, "day": day}
            if ecosystem is not None:
                body["ecosystem"] = ecosystem
            self.ok(self.node.post("/releases", FEED, body), 201)

    def scan(self, deployment, *running, day=0):
        packages = [{"ecosystem": e, "package": p, "version": v} for e, p, v in running]
        return self.node.post(f"/deployments/{deployment}/scans", SCANNER,
                              {"day": day, "packages": packages})

    def exposures(self, query="", token=OPS):
        return self.ok(self.node.call("GET", "/exposures" + query, token), 200)["exposures"]


class EcosystemTests(Stage2):
    def test_a_package_is_its_ecosystem_and_its_name(self):
        self.release("wren", "libz", "1.0.0", "1.1.0")
        self.release(None, "libz", "1.0.0")
        self.release("crane", "libz", "1.0-1")
        self.ok(self.node.post("/advisories", FEED, advisory("wren")), 201)
        self.ok(self.scan("d1", ("wren", "libz", "1.0.0"), ("plain", "libz", "1.0.0"),
                          ("crane", "libz", "1.0-1")), 200)
        got = self.exposures()
        self.assertEqual([(e["ecosystem"], e["package"], e["version"]) for e in got],
                         [("wren", "libz", "1.0.0")])
        dep = self.ok(self.node.call("GET", "/deployments/d1", OPS), 200)["deployment"]
        self.assertEqual([(p["ecosystem"], p["package"]) for p in dep["packages"]],
                         [("crane", "libz"), ("plain", "libz"), ("wren", "libz")])

    def test_records_carry_their_ecosystem(self):
        got = self.ok(self.node.post("/releases", FEED, {"package": "libz", "version": "1.0.0",
                                                         "day": 0}), 201)
        self.assertEqual(got, {"release": {"ecosystem": "plain", "package": "libz",
                                           "version": "1.0.0", "day": 0, "requires": []}})
        got = self.ok(self.node.post("/advisories", FEED, advisory("heron", fixed="2.0")), 201)
        self.assertEqual(got["advisory"]["ecosystem"], "heron")
        got = self.ok(self.node.call("GET", "/advisories/A1", OPS), 200)
        self.assertEqual(got["advisory"]["ranges"], [{"introduced": None, "fixed": "2.0"}])

    def test_packages_are_ordered_by_ecosystem_then_name(self):
        for e, p in (("wren", "abc"), ("plain", "zed"), ("plain", "abc"), ("crane", "m")):
            self.release(e, p, "1.0" if e in ("crane",) else "1.0.0")
        got = self.ok(self.scan("d1", ("wren", "abc", "1.0.0"), ("plain", "zed", "1.0.0"),
                                ("plain", "abc", "1.0.0"), ("crane", "m", "1.0")), 200)
        self.assertEqual([(p["ecosystem"], p["package"]) for p in got["deployment"]["packages"]],
                         [("crane", "m"), ("plain", "abc"), ("plain", "zed"), ("wren", "abc")])

    def test_unknown_ecosystems_are_422_everywhere(self):
        for value in ("pip", "", "Wren", None, 1, ["wren"]):
            body = {"ecosystem": value, "package": "libz", "version": "1.0.0", "day": 0}
            self.code(self.node.post("/releases", FEED, body), 422, "validation_failed")
            self.code(self.node.post("/yanks", FEED, body), 422, "validation_failed")
            self.code(self.node.post("/advisories", FEED, {**advisory("plain"), "ecosystem": value}),
                      422, "validation_failed")
            self.code(self.node.post("/deployments/d1/scans", SCANNER, {"day": 0, "packages": [
                {"ecosystem": value, "package": "libz", "version": "1.0.0"}]}), 422,
                "validation_failed")
        for query in ("?ecosystem=pip", "?ecosystem=", "?ecosystem=Wren"):
            self.code(self.node.call("GET", "/exposures" + query, OPS), 422, "validation_failed")
        self.code(self.node.call("GET", "/exposures?ecosystem=pip&deployment_id=zz", OPS),
                  422, "validation_failed")

    def test_versions_must_be_versions_of_their_ecosystem(self):
        for ecosystem, text in (("plain", "1.0"), ("plain", "1.0.0-rc1"), ("wren", "1.0"),
                                ("wren", "1.0.0-01"), ("heron", "1.0.0.0.0.0"), ("heron", "v1"),
                                ("crane", "x1"), ("crane", ""), ("plain", "1." * 40 + "0")):
            self.code(self.node.post("/releases", FEED, {"ecosystem": ecosystem, "package": "p",
                                                         "version": text, "day": 0}),
                      422, "validation_failed")
        self.code(self.node.post("/releases", FEED, {"ecosystem": "heron", "package": "p",
                                                     "version": "1" * 65, "day": 0}),
                  422, "validation_failed")
        self.code(self.node.post("/advisories", FEED, advisory("wren", fixed="1.0")),
                  422, "validation_failed")
        self.code(self.node.post("/advisories", FEED,
                                 {**advisory("heron"), "ranges": [{"introduced": "2.0",
                                                                    "fixed": "2.0.0"}]}),
                  422, "validation_failed")

    def test_exposures_filter_by_ecosystem(self):
        self.release("wren", "libz", "1.0.0", "1.1.0")
        self.release("crane", "libz", "1.0-1", "1.0-2")
        self.ok(self.node.post("/advisories", FEED, advisory("wren")), 201)
        self.ok(self.node.post("/advisories", FEED, advisory("crane", "A2", fixed="1.0-2")), 201)
        self.ok(self.scan("d1", ("wren", "libz", "1.0.0"), ("crane", "libz", "1.0-1")), 200)
        self.assertEqual([e["advisory_id"] for e in self.exposures()], ["A1", "A2"])
        self.assertEqual([e["advisory_id"] for e in self.exposures("?ecosystem=crane")], ["A2"])
        self.assertEqual(self.exposures("?ecosystem=heron"), [])
        page = self.ok(self.node.call("GET", "/exposures?ecosystem=wren&limit=1", OPS), 200)
        self.assertEqual((len(page["exposures"]), page["has_more"]), (1, False))


class SameVersionTests(Stage2):
    def test_a_version_written_two_ways_is_one_release(self):
        self.release("heron", "libz", "2.0")
        self.code(self.node.post("/releases", FEED, {"ecosystem": "heron", "package": "libz",
                                                     "version": "2.0.0", "day": 0}),
                  409, "already_released")
        got = self.ok(self.scan("d1", ("heron", "libz", "2.0.0")), 200)
        self.assertEqual(got["deployment"]["packages"][0]["version"], "2.0.0")

    def test_texts_are_kept_as_written(self):
        self.release("heron", "libz", "1.9", "2.0")
        self.ok(self.node.post("/advisories", FEED, advisory("heron", fixed="2.0.0")), 201)
        self.ok(self.scan("d1", ("heron", "libz", "1.9")), 200)
        self.assertEqual(self.exposures()[0]["version"], "1.9")
        self.ok(self.scan("d1", ("heron", "libz", "1.9.0")), 200)
        self.assertEqual(self.exposures()[0]["version"], "1.9.0")
        self.ok(self.scan("d1", ("heron", "libz", "2.0.0")), 200)
        self.assertEqual(self.exposures(), [])
        dep = self.ok(self.node.call("GET", "/deployments/d1", OPS), 200)["deployment"]
        self.assertEqual(dep["packages"][0]["version"], "2.0.0")
        adv = self.ok(self.node.call("GET", "/advisories/A1", OPS), 200)["advisory"]
        self.assertEqual(adv["ranges"][0]["fixed"], "2.0.0")

    def test_comparisons_use_the_ecosystem_order(self):
        for ecosystem, older, newer in (("plain", "1.9.0", "1.10.0"),
                                        ("wren", "2.0.0-rc.1", "2.0.0"),
                                        ("heron", "9.0", "1!0.1"),
                                        ("crane", "1.0~rc1-1", "1.0-1")):
            self.release(ecosystem, "libz", older, newer)
            self.ok(self.node.post("/advisories", FEED,
                                   advisory(ecosystem, f"A-{ecosystem}", fixed=newer)), 201)
            self.ok(self.scan("d1", (ecosystem, "libz", older)), 200)
            self.ok(self.scan("d3", (ecosystem, "libz", newer)), 200)
            self.assertEqual([e["deployment_id"] for e in self.exposures(f"?ecosystem={ecosystem}")],
                             ["d1"], ecosystem)
            self.ok(self.scan("d1"), 200)
            self.ok(self.scan("d3"), 200)

    def test_a_scan_matches_a_release_by_version_not_by_text(self):
        self.release("wren", "libz", "1.0.0")
        self.code(self.scan("d1", ("wren", "libz", "1.0.1")), 409, "unknown_release")
        self.ok(self.scan("d1", ("wren", "libz", "1.0.0+build.7")), 200)    # build is ignored


class YankTests(Stage2):
    def test_a_yank_names_the_release_as_released(self):
        self.release("heron", "libz", "2.0")
        got = self.ok(self.node.post("/yanks", FEED, {"ecosystem": "heron", "package": "libz",
                                                      "version": "2.0.0", "day": 3}), 200)
        self.assertEqual(got, {"yank": {"ecosystem": "heron", "package": "libz",
                                        "version": "2.0", "day": 3}})
        self.code(self.node.post("/yanks", FEED, {"ecosystem": "heron", "package": "libz",
                                                  "version": "2.0", "day": 3}),
                  409, "already_yanked")

    def test_yank_refusals_and_roles(self):
        self.release(None, "libz", "1.0.0")
        body = {"package": "libz", "version": "1.1.0", "day": 0}
        self.code(self.node.post("/yanks", FEED, body), 409, "unknown_release")
        self.code(self.node.post("/yanks", FEED, {**body, "ecosystem": "wren", "version": "1.0.0"}),
                  409, "unknown_release")
        self.code(self.node.post("/yanks", OPS, {**body, "version": "1.0.0"}), 403, "forbidden")
        self.code(self.node.post("/yanks", FEED, {**body, "version": "1.0.0", "extra": 1}),
                  422, "validation_failed")
        self.ok(self.node.post("/yanks", FEED, {**body, "version": "1.0.0", "day": 5}), 200)
        self.code(self.node.post("/yanks", FEED, {**body, "version": "1.0.0", "day": 4}),
                  409, "stale_time")

    def test_a_yank_is_idempotent_and_a_yanked_release_may_still_be_scanned(self):
        self.release(None, "libz", "1.0.0")
        body = {"package": "libz", "version": "1.0.0", "day": 1}
        first = self.node.post("/yanks", FEED, body, key="y")
        self.assertEqual(self.node.post("/yanks", FEED, body, key="y"), first)
        self.ok(self.scan("d1", ("plain", "libz", "1.0.0"), day=2), 200)

    def test_the_plan_view_has_no_yanked_release(self):
        self.release("wren", "libz", "1.0.0", "1.1.0", "1.2.0")
        self.ok(self.node.post("/yanks", FEED, {"ecosystem": "wren", "package": "libz",
                                                "version": "1.1.0", "day": 0}), 200)
        seen = []
        with mock.patch.object(api.planner, "plan_upgrades",
                               lambda day, slots, view: seen.append(view) or []):
            self.ok(self.node.post("/plans", OPS, {"day": 0, "slots": 1}), 201)
        texts = [release[1] for release in seen[0].releases[("wren", "libz")]]
        self.assertEqual(texts, ["1.0.0", "1.2.0"])
        self.assertEqual(seen[0].releases[("wren", "libz")][0][0], versions.key("wren", "1.0.0"))


class FreezeTests(Stage2):
    def test_a_team_freezes_its_own_deployment(self):
        body = {"deployment_id": "d1", "from": 12, "until": 15, "day": 10}
        got = self.ok(self.node.post("/freezes", "tok-t1", body), 201)
        self.assertEqual(got, {"freeze": body})
        self.assertEqual(self.ok(self.node.post("/freezes", OPS, {**body, "deployment_id": "d2"}),
                                 201)["freeze"]["deployment_id"], "d2")

    def test_refusals(self):
        body = {"deployment_id": "d2", "from": 1, "until": 3, "day": 0}
        self.code(self.node.post("/freezes", "tok-t1", body), 404, "not_found")   # t2's
        self.code(self.node.post("/freezes", OPS, {**body, "deployment_id": "zz"}), 404, "not_found")
        self.code(self.node.post("/freezes", FEED, body), 403, "forbidden")
        self.code(self.node.post("/freezes", SCANNER, body), 403, "forbidden")
        for change in ({"from": -1}, {"from": 5, "day": 6}, {"until": 0}, {"until": 0, "from": 1},
                       {"from": True}, {"until": 2.5}, {"extra": 1}, {"deployment_id": "a b"}):
            self.code(self.node.post("/freezes", OPS, {**body, **change}), 422, "validation_failed")
        for name in ("from", "until", "day", "deployment_id"):
            self.code(self.node.post("/freezes", OPS, {k: v for k, v in body.items() if k != name}),
                      422, "validation_failed")
        self.ok(self.node.post("/freezes", OPS, {**body, "from": 0, "until": 0}), 201)
        self.ok(self.node.post("/releases", FEED, {"package": "libz", "version": "1.0.0", "day": 4}), 201)
        self.code(self.node.post("/freezes", OPS, {**body, "from": 5, "until": 6, "day": 2}),
                  409, "stale_time")

    def test_the_plan_view_marks_frozen_deployments_on_the_plan_day(self):
        self.ok(self.node.post("/freezes", "tok-t1", {"deployment_id": "d1", "from": 2, "until": 3,
                                                       "day": 0}), 201)
        self.ok(self.node.post("/freezes", OPS, {"deployment_id": "d1", "from": 7, "until": 7,
                                                 "day": 0}), 201)
        seen = {}

        def planner(day, slots, view):
            seen[day] = {i: d["frozen"] for i, d in view.deployments.items()}
            return []

        with mock.patch.object(api.planner, "plan_upgrades", planner):
            for day in (1, 2, 3, 4, 7, 8):
                self.ok(self.node.post("/plans", OPS, {"day": day, "slots": 1}), 201)
        self.assertEqual({d: v["d1"] for d, v in seen.items()},
                         {1: False, 2: True, 3: True, 4: False, 7: True, 8: False})
        self.assertFalse(any(v["d2"] for v in seen.values()))


class EffectBoundaryTests(Stage2):
    """T22: yanks and freezes against the real planner, through the HTTP API."""

    def setUp(self):
        super().setUp()
        self.release("heron", "libz", "1.0", "2.0", "2.1")
        self.ok(self.node.post("/advisories", FEED, advisory("heron", fixed="2.0")), 201)
        self.ok(self.scan("d1", ("heron", "libz", "1.0")), 200)

    def plan(self, day):
        got = self.ok(self.node.post("/plans", OPS, {"day": day, "slots": 3}), 201)["plan"]
        return [(u["deployment_id"], u["version"]) for u in got["upgrades"]]

    def test_a_yanked_release_is_never_planned_from_the_yank_day(self):
        closing = ("2.0", "2.1")                      # the releases that close the exposure
        self.assertIn(self.plan(0)[0][1], closing)
        self.ok(self.node.post("/yanks", FEED, {"ecosystem": "heron", "package": "libz",
                                                "version": "2.0", "day": 7}), 200)
        self.assertEqual(self.plan(7), [("d1", "2.1")])        # 2.0 is yanked: only 2.1 closes
        self.ok(self.node.post("/yanks", FEED, {"ecosystem": "heron", "package": "libz",
                                                "version": "2.1", "day": 14}), 200)
        self.assertEqual(self.plan(14), [])                    # nothing left to close it with
        self.ok(self.scan("d1", ("heron", "libz", "2.1"), day=15), 200)      # a scan may still report it

    def test_a_freeze_is_inclusive_on_both_ends(self):
        self.ok(self.node.post("/deployments/d1/changes", OPS,
                               {"day": 0, "windows": [0, 1, 2, 3, 4, 5, 6]}), 200)   # a window every day
        self.ok(self.node.post("/freezes", OPS, {"deployment_id": "d1", "from": 7, "until": 14,
                                                 "day": 0}), 201)
        got = {day: self.plan(day) for day in (6, 7, 14, 15)}
        for day in (7, 14):                                     # frozen on from and until
            self.assertEqual(got[day], [], day)
        for day in (6, 15):                                     # free on from-1 and until+1
            self.assertEqual([dep for dep, _ in got[day]], ["d1"], day)
            self.assertIn(got[day][0][1], ("2.0", "2.1"), day)


class EcosystemFilterTests(Stage2):
    """T23: the ecosystem filter applies before ordering, `after` and `has_more`."""

    def test_has_more_counts_only_matching_exposures(self):
        self.release("wren", "libz", "1.0.0", "1.1.0")
        self.release("crane", "libz", "1.0-1", "1.0-2")
        self.ok(self.node.post("/advisories", FEED, advisory("wren")), 201)
        self.ok(self.node.post("/advisories", FEED, advisory("crane", "A2", fixed="1.0-2")), 201)
        for dep in ("d1", "d2", "d3"):
            self.ok(self.scan(dep, ("wren", "libz", "1.0.0"), ("crane", "libz", "1.0-1")), 200)
        page = self.ok(self.node.call("GET", "/exposures?ecosystem=wren&limit=3", OPS), 200)
        self.assertEqual(([e["deployment_id"] for e in page["exposures"]], page["has_more"]),
                         (["d1", "d2", "d3"], False))
        page = self.ok(self.node.call("GET", "/exposures?ecosystem=crane&limit=2&after=d1/A2", OPS), 200)
        self.assertEqual(([e["deployment_id"] for e in page["exposures"]], page["has_more"]),
                         (["d2", "d3"], False))
        page = self.ok(self.node.call("GET", "/exposures?ecosystem=crane&limit=1&deployment_id=d2", OPS), 200)
        self.assertEqual(([e["deployment_id"] for e in page["exposures"]], page["has_more"]),
                         (["d2"], False))
        self.code(self.node.call("GET", "/exposures?ecosystem=wren", FEED), 403, "forbidden")
        self.code(self.node.call("GET", "/exposures?ecosystem=&deployment_id=zz", OPS), 422,
                  "validation_failed")


class PlanViewTests(Stage2):
    def test_the_view_follows_the_contract_and_upgrades_keep_their_ecosystem(self):
        self.release("heron", "libz", "1.0", "2.0")
        self.ok(self.node.post("/advisories", FEED, advisory("heron", fixed="2.0.0")), 201)
        self.ok(self.scan("d1", ("heron", "libz", "1.0")), 200)
        seen = []

        def planner(day, slots, view):
            seen.append(view)
            return [{"deployment_id": "d1", "ecosystem": "heron", "package": "libz",
                     "version": "2.0"}]

        with mock.patch.object(api.planner, "plan_upgrades", planner):
            got = self.ok(self.node.post("/plans", OPS, {"day": 0, "slots": 2}), 201)
        self.assertEqual(got["plan"]["upgrades"], [{"deployment_id": "d1", "ecosystem": "heron",
                                                    "package": "libz", "version": "2.0"}])
        view = seen[0]
        self.assertEqual(view.deployments["d1"]["packages"],
                         {("heron", "libz"): versions.key("heron", "1.0")})
        self.assertEqual(view.deployments["d1"]["windows"], {0, 3})
        self.assertIs(view.deployments["d1"]["frozen"], False)
        self.assertEqual(view.releases[("heron", "libz")],
                         [(versions.key("heron", "1.0"), "1.0", []),
                          (versions.key("heron", "2.0"), "2.0", [])])
        self.assertEqual(view.requires_of(("heron", "libz"), versions.key("heron", "2.0")), [])
        adv = view.advisories["A1"]
        self.assertEqual((adv["ecosystem"], adv["package"], adv["severity"], adv["likelihood"],
                          adv["published_day"], adv["exploited_day"]),
                         ("heron", "libz", 75, 100, 0, None))
        self.assertEqual(adv["ranges"], [(None, versions.key("heron", "2.0"))])
        self.assertEqual(view.exposures, [{"deployment_id": "d1", "advisory_id": "A1", "fix_by": 30}])


class StageOneImportTests(Stage2):
    def fixture(self):
        with open(os.path.join(FIXTURES, "stage1_export.json"), "rb") as handle:
            export = handle.read()
        with open(os.path.join(FIXTURES, "stage1_requests.json")) as handle:
            return export, json.load(handle)

    def raw(self, node, method, path, token=None, body=None, key=None, data=None):
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if key:
            headers["Idempotency-Key"] = key
        conn = http.client.HTTPConnection("127.0.0.1", node.port, timeout=5)
        conn.request(method, path, body=data if data is not None else
                     (None if body is None else json.dumps(body)), headers=headers)
        answer = conn.getresponse()
        text = answer.read()
        conn.close()
        return answer.status, text

    def test_a_stage_one_export_continues_the_quarter(self):
        export, requests = self.fixture()
        self.assertEqual(self.raw(self.node, "POST", "/_test/import", data=export)[0], 204)
        dep = self.ok(self.node.call("GET", "/deployments/d1", OPS), 200)["deployment"]
        self.assertEqual(dep["packages"], [{"ecosystem": "plain", "package": "libz",
                                            "version": "1.0.0"}])
        self.assertEqual(dep["last_scan_day"], 2)
        listed = self.exposures()
        self.assertEqual([e["advisory_id"] for e in listed], ["A1", "A2"])
        self.assertEqual((listed[0]["ecosystem"], listed[0]["exploited"], listed[0]["overdue"]),
                         ("plain", True, False))
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200)["day"], 7)
        self.assertEqual(self.ok(self.node.call("GET", "/deployments/d2", "tok-t2b"), 200)
                         ["deployment"]["criticality"], 2)
        self.code(self.node.call("GET", "/deployments/d2", "tok-t2"), 401, "unauthenticated")
        self.code(self.node.post("/plans", OPS, {"day": 7, "slots": 1}), 409, "already_planned")
        self.code(self.node.post("/releases", FEED, {"package": "x", "version": "1.0.0", "day": 7}),
                  401, "unauthenticated")            # the feed's first token was replaced
        # the quarter continues, in any ecosystem
        self.ok(self.node.post("/releases", "feed-tok-2", {"ecosystem": "wren", "package": "libz",
                                                   "version": "1.0.0", "day": 7}), 201)
        self.ok(self.node.post("/releases", "feed-tok-2", {"package": "libz", "version": "1.3.0",
                                                   "day": 7}), 201)
        self.ok(self.scan("d1", ("plain", "libz", "1.3.0"), ("wren", "libz", "1.0.0"), day=8), 200)
        self.assertEqual(self.exposures(), [])

    def test_responses_completed_before_the_export_replay_byte_for_byte(self):
        export, requests = self.fixture()
        self.assertEqual(self.raw(self.node, "POST", "/_test/import", data=export)[0], 204)
        for item in requests:
            token = {"feed-tok": "feed-tok-2"}.get(item["token"], item["token"])   # rotated at day 6
            status, text = self.raw(self.node, "POST", item["path"], token, item["body"],
                                    item["key"])
            self.assertEqual(status, item["status"], item)
            self.assertEqual(text, item["response"].encode(), item)       # byte for byte

    def test_a_tampered_or_relabeled_stage_one_document_is_refused(self):
        export, _ = self.fixture()
        document = json.loads(export)
        tampered = json.loads(export)
        tampered["state"]["day"] += 1
        relabeled = {**document, "format": "exposure-export-2"}
        for bad in (tampered, relabeled, {**document, "format": "exposure-export-3"}):
            self.code(self.node.call("POST", "/_test/import", raw=json.dumps(bad)), 422,
                      "validation_failed")
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200)["day"], 0)


class StateTests(Stage2):
    def populate(self):
        self.release("heron", "libz", "1.0", "2.0", "2.1")
        self.release("wren", "libz", "1.0.0", "1.1.0")
        self.ok(self.node.post("/advisories", FEED, advisory("heron", fixed="2.0.0")), 201)
        self.ok(self.scan("d1", ("heron", "libz", "1.0"), ("wren", "libz", "1.0.0"), day=1), 200)
        self.ok(self.node.post("/yanks", FEED, {"ecosystem": "heron", "package": "libz",
                                                "version": "2.1.0", "day": 2}), 200)
        self.ok(self.node.post("/freezes", "tok-t1", {"deployment_id": "d1", "from": 5, "until": 6,
                                                       "day": 3}), 201)
        self.node.post("/releases", FEED, {"package": "x", "version": "1.0.0", "day": 0}, key="stale")

    def snapshot(self, node):
        views = [node.call("GET", p, OPS) for p in ("/summary", "/exposures", "/deployments/d1",
                                                    "/advisories/A1")]
        seen = []
        with mock.patch.object(api.planner, "plan_upgrades",
                               lambda day, slots, view: seen.append(view) or []):
            node.post("/plans", OPS, {"day": 5, "slots": 1}, key="probe-plan")
        view = seen[0]
        return views + [view.deployments["d1"]["frozen"], view.releases]

    def test_restart_keeps_yanks_freezes_and_keys(self):
        self.populate()
        before = self.snapshot(self.node)
        self.node.stop()
        self.node = Node(self.dir.name)
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200)["day"], 5)
        self.code(self.node.post("/yanks", FEED, {"ecosystem": "heron", "package": "libz",
                                                  "version": "2.1", "day": 9}),
                  409, "already_yanked")
        self.code(self.node.post("/releases", FEED, {"package": "x", "version": "1.0.0", "day": 0},
                                 key="stale"), 409, "stale_time")
        self.assertTrue(before[4])

    def test_export_import_round_trip_is_byte_identical(self):
        self.populate()
        first = StageOneImportTests.raw(None, self.node, "GET", "/_test/export")[1]
        again = StageOneImportTests.raw(None, self.node, "GET", "/_test/export")[1]
        self.assertEqual(first, again)
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        twin = Node(other.name)
        self.addCleanup(twin.stop)
        self.assertEqual(StageOneImportTests.raw(None, twin, "POST", "/_test/import", data=first)[0],
                         204)
        self.assertEqual(StageOneImportTests.raw(None, twin, "GET", "/_test/export")[1], first)
        for path, body in (("/releases", {"package": "x", "version": "1.0.0", "day": 0}),):
            a = StageOneImportTests.raw(None, self.node, "POST", path, FEED, body, "stale")
            b = StageOneImportTests.raw(None, twin, "POST", path, FEED, body, "stale")
            self.assertEqual(a, b)
        twin.stop()
        again = Node(other.name)
        self.addCleanup(again.stop)
        self.assertEqual(StageOneImportTests.raw(None, again, "GET", "/_test/export")[1], first)

    def test_tampering_with_a_stage_two_export_is_refused(self):
        self.populate()
        _, text = StageOneImportTests.raw(None, self.node, "GET", "/_test/export")
        document = json.loads(text)
        document["state"]["freezes"][0]["until"] += 1
        self.code(self.node.call("POST", "/_test/import", raw=json.dumps(document)), 422,
                  "validation_failed")


if __name__ == "__main__":
    unittest.main()
