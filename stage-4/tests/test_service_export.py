"""The export keeps the bytes it always had, and stays fast on a big state (WI-2.7)."""

import hashlib
import hmac
import json
import os
import random
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from exposure import transfer  # noqa: E402
from exposure.api import Service  # noqa: E402

ECOSYSTEMS = {"plain": ["{}.0.0", "{}.1.0", "{}.2.0"], "wren": ["{}.0.0", "{}.1.0-rc.1", "{}.1.0"],
              "heron": ["{}.0", "{}.1", "{}.2.post1"], "crane": ["{}.0-1", "{}.0-2", "{}.1"]}
FEED, SCANNER, OPS = "feed-tok", "scan-tok", "ops-tok"


def reference_dump(store):
    """The export as it was made before the completed requests were kept as JSON text."""
    canonical = json.dumps(store.to_doc(), separators=(",", ":"))
    mac = hmac.new(transfer.KEY, canonical.encode("ascii"), hashlib.sha256).hexdigest()
    return ('{"format":"%s","mac":"%s","state":%s}' % (transfer.FORMAT, mac, canonical)
            ).encode("ascii")


def big_service(directory, deployments=60, days=40, seed=5):
    """A service that has answered thousands of requests of every kind."""
    service = Service(directory)
    service.start()
    reset = {"teams": [{"team_id": f"t{i}", "token": f"tt{i}"} for i in range(5)],
             "deployments": [{"deployment_id": f"d{i:03}", "team_id": f"t{i % 5}",
                              "criticality": 1 + i % 5, "windows": [i % 7, (i + 3) % 7]}
                             for i in range(deployments)],
             "feed_token": FEED, "scanner_token": SCANNER, "ops_token": OPS}
    assert service.handle("POST", "/_test/reset", {}, json.dumps(reset).encode())[0] == 204
    rng, counter = random.Random(seed), [0]
    tokens = {"feed": FEED, "scanner": SCANNER, "ops": OPS}

    def post(path, caller, body, key=None):
        counter[0] += 1
        headers = {"Authorization": "Bearer " + tokens[caller],
                   "Idempotency-Key": key or f"k{counter[0]}"}
        return service.handle("POST", path, headers, json.dumps(body).encode())[0]

    packages = [(eco, f"pkg{n}") for eco in ECOSYSTEMS for n in range(6)]
    for day in range(days):
        for number, (eco, name) in enumerate(packages):
            for text in ECOSYSTEMS[eco]:
                post("/releases", "feed", {"ecosystem": eco, "package": name,
                                           "version": text.format(day % 3 + 1), "day": day})
        eco, name = rng.choice(packages)
        post("/advisories", "feed", {"advisory_id": f"A{day}", "ecosystem": eco, "package": name,
                                     "ranges": [{"introduced": None,
                                                 "fixed": ECOSYSTEMS[eco][1].format(2)}],
                                     "severity": rng.randrange(101), "likelihood": 10,
                                     "day": day})
        for i in range(deployments):
            eco, name = packages[(i + day) % len(packages)]
            running = [{"ecosystem": eco, "package": name,
                        "version": ECOSYSTEMS[eco][0].format(1)}]
            post(f"/deployments/d{i:03}/scans", "scanner", {"day": day, "packages": running})
        post("/plans", "ops", {"day": day, "slots": 8})
        post("/freezes", "ops", {"deployment_id": f"d{day % deployments:03}", "from": day + 1,
                                 "until": day + 2, "day": day})
        post("/releases", "feed", {"package": "stale", "version": "1.0.0", "day": 0})   # refusal
        post(f"/deployments/d001/scans", "scanner", {"day": day, "packages": []}, key="same")
    return service


class ExportBytesTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.service = big_service(self.dir.name)
        self.addCleanup(self.service.journal.close)

    def test_the_export_is_byte_identical_to_the_old_way_of_making_it(self):
        store = self.service.store
        self.assertGreater(len(store.keys), 2000)
        self.assertEqual(transfer.dump(store), reference_dump(store))

    def test_the_bytes_survive_import_and_a_restart(self):
        before = transfer.dump(self.service.store)
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        twin = Service(other.name)
        twin.start()
        self.addCleanup(twin.journal.close)
        self.assertEqual(twin.handle("POST", "/_test/import", {}, before)[0], 204)
        self.assertEqual(transfer.dump(twin.store), before)           # texts rebuilt on demand
        self.assertEqual(reference_dump(twin.store), before)

    def test_the_export_follows_new_requests(self):
        first = b"".join(self.service.handle("GET", "/_test/export", {}, b"")[1])
        headers = {"Authorization": "Bearer " + FEED, "Idempotency-Key": "late"}
        body = json.dumps({"package": "late", "version": "1.0.0", "day": 99}).encode()
        self.assertEqual(self.service.handle("POST", "/releases", headers, body)[0], 201)
        second = b"".join(self.service.handle("GET", "/_test/export", {}, b"")[1])
        self.assertNotEqual(first, second)
        self.assertEqual(second, reference_dump(self.service.store))

    def test_a_big_export_is_fast(self):
        store = self.service.store
        best = float("inf")
        for _ in range(3):
            started = time.perf_counter()
            transfer.dump(store)
            best = min(best, time.perf_counter() - started)
        self.assertLess(best, 0.4, f"export took {best:.3f}s")


if __name__ == "__main__":
    unittest.main()
