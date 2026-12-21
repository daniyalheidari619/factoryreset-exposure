"""Stage-3 service tests: requires on releases, via on exposures, combined scans, stage-2 import."""

import http.client
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from test_service import FEED, OPS, SCANNER, Base, Node  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def need(package, introduced=None, fixed=None):
    """A requirement of a release."""
    return {"package": package, "range": {"introduced": introduced, "fixed": fixed}}


class Stage3(Base):
    """Helpers on top of the stage-1 base: wren packages that require each other."""

    def release(self, package, version, *requires, ecosystem="wren", day=0, status=201):
        body = {"ecosystem": ecosystem, "package": package, "version": version, "day": day}
        if requires:
            body["requires"] = list(requires)
        return self.ok(self.node.post("/releases", FEED, body), status)

    def advise(self, package="libz", fixed="1.1.0", advisory_id="A1", day=0):
        self.ok(self.node.post("/advisories", FEED, {
            "advisory_id": advisory_id, "ecosystem": "wren", "package": package,
            "ranges": [{"introduced": None, "fixed": fixed}], "severity": 80, "likelihood": 100,
            "day": day}), 201)

    def scan(self, deployment="d1", day=0, **running):
        packages = [{"ecosystem": "wren", "package": p, "version": v}
                    for p, v in sorted(running.items())]
        return self.ok(self.node.post(f"/deployments/{deployment}/scans", SCANNER,
                                      {"day": day, "packages": packages}), 200)

    def vias(self, query="", token=OPS):
        got = self.ok(self.node.call("GET", "/exposures" + query, token), 200)["exposures"]
        return {(e["deployment_id"], e["package"]): e["via"] for e in got}


class RequiresTests(Stage3):
    def bad(self, requires, **more):
        body = {"ecosystem": "wren", "package": "app", "version": "2.0.0", "day": 0,
                "requires": requires, **more}
        self.code(self.node.post("/releases", FEED, body), 422, "validation_failed")

    def test_invalid_requires_are_422(self):
        self.bad([need("app")])                                             # its own package
        self.bad([need("libz"), need("libz", "1.0.0", "2.0.0")])            # twice, any range
        self.bad([need(f"lib{i}") for i in range(11)])                      # eleven
        self.bad([need("libz", "2.0.0", "1.0.0")])                          # introduced after fixed
        self.bad([need("libz", "1.0.0", "1.0.0")])                          # introduced == fixed
        self.bad([need("libz", "1.0", None)])                               # not a wren version
        self.bad([need("libz", "01.0.0", None)])
        self.bad([need("Bad Name")])
        self.bad([need("")])
        for broken in (None, "libz", {}, 3, [None], ["libz"], [3]):
            self.bad(broken)
        self.bad([{"package": "libz"}])                                      # no range
        self.bad([{"range": {"introduced": None, "fixed": None}}])           # no package
        self.bad([{"package": "libz", "range": {"introduced": None}}])       # range lacks fixed
        self.bad([{"package": "libz", "range": {"introduced": None, "fixed": None, "x": 1}}])
        self.bad([{"package": "libz", "range": None}])
        self.bad([{"package": "libz", "range": [] }])
        self.bad([{**need("libz"), "ecosystem": "heron"}])                   # another ecosystem
        self.bad([{**need("libz"), "extra": 1}])
        self.bad([], requires_extra=1)

    def test_valid_requires_are_kept_as_written(self):
        got = self.release("app", "2.1.0", need("libz", "1.2.0", "2.0.0"), need("tool"))
        self.assertEqual(got["release"]["requires"], [need("libz", "1.2.0", "2.0.0"), need("tool")])
        self.assertEqual(list(got["release"]), ["ecosystem", "package", "version", "day", "requires"])
        heron = self.release("happ", "2.0", need("hlib", "1.0", "2.0.0"), ecosystem="heron")
        self.assertEqual(heron["release"]["requires"], [need("hlib", "1.0", "2.0.0")])  # as written
        ten = self.release("big", "1.0.0", *[need(f"lib{i}") for i in range(10)])
        self.assertEqual(len(ten["release"]["requires"]), 10)

    def test_a_release_always_shows_requires(self):
        for body in ({"package": "libz", "version": "1.0.0", "day": 0},
                     {"ecosystem": "crane", "package": "libq", "version": "1.0-1", "day": 0},
                     {"package": "libp", "version": "1.0.0", "day": 0, "requires": []}):
            got = self.ok(self.node.post("/releases", FEED, body), 201)
            self.assertEqual(got["release"]["requires"], [], body)

    def test_the_required_package_need_not_be_released_and_a_rerelease_is_refused(self):
        self.release("app", "1.0.0", need("never-released"))
        self.code(self.node.post("/releases", FEED, {"ecosystem": "wren", "package": "app",
                                                     "version": "1.0.0+build.2", "day": 0,
                                                     "requires": [need("other")]}),
                  409, "already_released")

    def test_yanks_take_no_requires(self):
        self.release("libz", "1.0.0")
        self.code(self.node.post("/yanks", FEED, {"ecosystem": "wren", "package": "libz",
                                                  "version": "1.0.0", "day": 0, "requires": []}),
                  422, "validation_failed")


class ViaTests(Stage3):
    def test_a_top_level_package_is_its_own_via(self):
        self.release("libz", "1.0.0")
        self.release("libz", "1.1.0")
        self.advise()
        self.scan(libz="1.0.0")
        self.assertEqual(self.vias(), {("d1", "libz"): ["libz"]})

    def test_a_chain_leads_to_its_top_level(self):
        for p, v, r in (("libz", "1.0.0", None), ("libz", "1.1.0", None)):
            self.release(p, v)
        self.release("api", "1.0.0", need("libz", "1.0.0", "2.0.0"))
        self.release("app", "1.0.0", need("api"))
        self.advise()
        self.scan(libz="1.0.0", api="1.0.0", app="1.0.0")
        self.assertEqual(self.vias(), {("d1", "libz"): ["app"]})

    def test_clients_each_bring_it_in_and_are_listed_in_package_order(self):
        self.release("libz", "1.0.0")
        self.release("libz", "1.1.0")
        self.release("worker", "1.0.0", need("libz"))
        self.release("api", "1.0.0", need("libz"))
        self.advise()
        self.scan(libz="1.0.0", worker="1.0.0", api="1.0.0")
        self.assertEqual(self.vias(), {("d1", "libz"): ["api", "worker"]})

    def test_a_diamond_names_its_single_top_level_once(self):
        self.release("libz", "1.0.0")
        self.release("libz", "1.1.0")
        self.release("api", "1.0.0", need("libz"))
        self.release("worker", "1.0.0", need("libz"))
        self.release("app", "1.0.0", need("api"), need("worker"))
        self.advise()
        self.scan(libz="1.0.0", api="1.0.0", worker="1.0.0", app="1.0.0")
        self.assertEqual(self.vias(), {("d1", "libz"): ["app"]})

    def test_a_cycle_reached_from_a_top_level_names_that_top_level(self):
        self.release("a", "1.0.0", need("b"))
        self.release("b", "1.0.0", need("a"))
        self.release("c", "1.0.0", need("a"))
        self.release("b", "1.1.0", need("a"))
        self.advise(package="b", fixed="1.1.0")
        self.scan(a="1.0.0", b="1.0.0", c="1.0.0")
        self.assertEqual(self.vias(), {("d1", "b"): ["c"]})

    def test_a_cycle_no_top_level_reaches_has_an_empty_via(self):
        self.release("a", "1.0.0", need("b"))
        self.release("b", "1.0.0", need("a"))
        self.release("a", "1.1.0", need("b"))
        self.advise(package="a", fixed="1.1.0")
        self.scan(a="1.0.0", b="1.0.0")
        self.assertEqual(self.vias(), {("d1", "a"): []})

    def test_a_listed_requirement_counts_even_when_it_does_not_hold(self):
        self.release("libz", "1.0.0")
        self.release("libz", "1.1.0")
        self.release("app", "1.0.0", need("libz", "2.0.0", "3.0.0"))      # excludes libz 1.0.0
        self.advise()
        self.scan(libz="1.0.0", app="1.0.0")
        self.assertEqual(self.vias(), {("d1", "libz"): ["app"]})

    def test_a_requirement_on_a_package_the_deployment_does_not_run_changes_nothing(self):
        self.release("libz", "1.0.0")
        self.release("libz", "1.1.0")
        self.release("app", "1.0.0", need("ghost"))
        self.advise()
        self.scan(libz="1.0.0", app="1.0.0")
        self.assertEqual(self.vias(), {("d1", "libz"): ["libz"]})

    def test_via_follows_the_version_the_deployment_runs(self):
        self.release("libz", "1.0.0")
        self.release("libz", "1.1.0")
        self.release("api", "1.0.0", need("libz"))
        self.release("api", "2.0.0")                 # the newer api no longer requires libz
        self.advise(fixed="1.1.0")
        self.scan(libz="1.0.0", api="1.0.0")
        self.assertEqual(self.vias(), {("d1", "libz"): ["api"]})
        self.scan(libz="1.0.0", api="2.0.0", day=1)
        self.assertEqual(self.vias(), {("d1", "libz"): ["libz"]})

    def test_via_is_per_deployment_and_shown_to_a_team(self):
        self.release("libz", "1.0.0")
        self.release("libz", "1.1.0")
        self.release("api", "1.0.0", need("libz"))
        self.advise()
        self.scan("d1", libz="1.0.0", api="1.0.0")
        self.scan("d2", libz="1.0.0")
        self.assertEqual(self.vias(), {("d1", "libz"): ["api"], ("d2", "libz"): ["libz"]})
        self.assertEqual(self.vias("", "tok-t1"), {("d1", "libz"): ["api"]})
        self.assertEqual(self.vias("?deployment_id=d2"), {("d2", "libz"): ["libz"]})
        self.assertEqual(self.vias("?ecosystem=wren&limit=1"), {("d1", "libz"): ["api"]})

    def test_an_advisory_published_after_the_scan_gets_its_via(self):
        self.release("libz", "1.0.0")
        self.release("libz", "1.1.0")
        self.release("api", "1.0.0", need("libz"))
        self.scan(libz="1.0.0", api="1.0.0")
        self.advise(day=2)
        self.assertEqual(self.vias(), {("d1", "libz"): ["api"]})


class CombinedScanTests(Stage3):
    def test_a_deployments_upgrades_arrive_in_one_scan(self):
        self.release("libz", "1.0.0")
        self.release("libz", "1.1.0")
        self.release("api", "1.0.0", need("libz", "1.0.0", "1.1.0"))
        self.release("api", "2.0.0", need("libz", "1.1.0"))
        self.release("worker", "1.0.0", need("libz", "1.0.0", "1.1.0"))
        self.release("worker", "2.0.0", need("libz", "1.1.0", "2.0.0"))
        self.advise()
        self.scan(libz="1.0.0", api="1.0.0", worker="1.0.0")
        self.assertEqual(self.vias(), {("d1", "libz"): ["api", "worker"]})
        got = self.scan(libz="1.1.0", api="2.0.0", worker="2.0.0", day=1)["deployment"]
        self.assertEqual([(p["package"], p["version"]) for p in got["packages"]],
                         [("api", "2.0.0"), ("libz", "1.1.0"), ("worker", "2.0.0")])
        self.assertEqual(got["last_scan_day"], 1)
        self.assertEqual(self.vias(), {})                          # the exposure closed with it


class ImportHelpers:
    """Reading the stage-1 and stage-2 export fixtures and importing them."""

    def fixture(self):
        with open(os.path.join(FIXTURES, "stage2_export.json"), "rb") as handle:
            export = handle.read()
        with open(os.path.join(FIXTURES, "stage2_requests.json")) as handle:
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

    def imported(self):
        export, requests = self.fixture()
        self.assertEqual(self.raw(self.node, "POST", "/_test/import", data=export)[0], 204)
        return export, requests


class StageTwoImportTests(ImportHelpers, Stage3):
    def test_every_response_before_the_export_replays_byte_for_byte(self):
        _, requests = self.imported()
        for item in requests:
            token = {"scan-tok": "scan-tok-2"}.get(item["token"], item["token"])   # rotated at day 5
            status, text = self.raw(self.node, "POST", item["path"], token, item["body"], item["key"])
            self.assertEqual(status, item["status"], item)
            self.assertEqual(text, item["response"].encode(), item)

    def test_the_quarter_continues_with_ecosystems_and_no_requirements(self):
        self.imported()
        dep = self.ok(self.node.call("GET", "/deployments/d1", OPS), 200)["deployment"]
        self.assertEqual([(p["ecosystem"], p["package"]) for p in dep["packages"]],
                         [("heron", "libq"), ("plain", "p"), ("wren", "libz")])
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200)["day"], 7)
        # an imported release requires nothing: every exposure is its own top-level package
        got = self.ok(self.node.call("GET", "/exposures", OPS), 200)["exposures"]
        self.assertTrue(got)
        for exposure in got:
            self.assertEqual(exposure["via"], [exposure["package"]], exposure)
        self.code(self.node.post("/plans", OPS, {"day": 7, "slots": 1}), 409, "already_planned")
        # new releases carry requires, and may use it
        made = self.ok(self.node.post("/releases", "feed-tok", {
            "ecosystem": "wren", "package": "app", "version": "1.0.0", "day": 8}), 201)
        self.assertEqual(made["release"]["requires"], [])
        self.ok(self.node.post("/releases", "feed-tok", {
            "ecosystem": "wren", "package": "app", "version": "2.0.0", "day": 8,
            "requires": [need("libz", "1.0.0", "1.2.0")]}), 201)
        self.code(self.node.post("/yanks", "feed-tok", {"ecosystem": "wren", "package": "libz",
                                                        "version": "1.2.0", "day": 9}),
                  409, "already_yanked")                     # the yank survived the import

    def test_imported_releases_require_nothing_in_the_stage_three_export(self):
        self.imported()
        document = json.loads(self.raw(self.node, "GET", "/_test/export")[1])
        self.assertEqual(document["format"], "exposure-export-3")
        self.assertTrue(document["state"]["releases"])
        self.assertTrue(all(row["requires"] == [] for row in document["state"]["releases"]))
        self.assertEqual(document["state"]["history_floor"], 7)     # nothing earlier is kept

    def test_the_stage_three_export_round_trips_byte_for_byte_and_survives_a_restart(self):
        self.imported()
        self.ok(self.node.post("/releases", "feed-tok", {
            "ecosystem": "wren", "package": "app", "version": "2.0.0", "day": 8,
            "requires": [need("libz", "1.0.0", "1.2.0")]}), 201)
        first = self.raw(self.node, "GET", "/_test/export")[1]
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        twin = Node(other.name)
        self.addCleanup(twin.stop)
        self.assertEqual(self.raw(twin, "POST", "/_test/import", data=first)[0], 204)
        self.assertEqual(self.raw(twin, "GET", "/_test/export")[1], first)
        twin.stop()
        again = Node(other.name)
        self.addCleanup(again.stop)
        self.assertEqual(self.raw(again, "GET", "/_test/export")[1], first)
        self.node.stop()
        self.node = Node(self.dir.name)
        self.assertEqual(self.raw(self.node, "GET", "/_test/export")[1], first)

    def test_tampered_or_relabeled_documents_are_refused(self):
        export, _ = self.fixture()
        document = json.loads(export)
        tampered = json.loads(export)
        tampered["state"]["day"] += 1
        for bad in (tampered, {**document, "format": "exposure-export-3"},
                    {**document, "format": "exposure-export-4"},
                    {**document, "mac": "0" * 64}):
            self.code(self.node.call("POST", "/_test/import", raw=json.dumps(bad)), 422,
                      "validation_failed")
        self.assertEqual(self.ok(self.node.call("GET", "/summary", OPS), 200)["day"], 0)

    def test_a_stage_one_export_still_imports_and_its_exposures_carry_via(self):
        with open(os.path.join(FIXTURES, "stage1_export.json"), "rb") as handle:
            self.assertEqual(self.raw(self.node, "POST", "/_test/import", data=handle.read())[0], 204)
        got = self.ok(self.node.call("GET", "/exposures", OPS), 200)["exposures"]
        self.assertTrue(got)
        self.assertTrue(all(e["via"] == [e["package"]] for e in got))
        document = json.loads(self.raw(self.node, "GET", "/_test/export")[1])
        self.assertEqual(document["state"]["history_floor"], 7)


if __name__ == "__main__":
    unittest.main()
