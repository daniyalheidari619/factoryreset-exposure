import unittest
from types import SimpleNamespace

from exposure.acceptances import accepted_until, validate


class AcceptedUntilTests(unittest.TestCase):
    def test_inclusive_coverage_and_highest_until(self):
        acceptances = [
            {"from": 2, "until": 8},
            {"from": 5, "until": 12},
            {"from": 13, "until": 20},
        ]
        self.assertIsNone(accepted_until(acceptances, 1))
        self.assertEqual(accepted_until(acceptances, 2), 8)
        self.assertEqual(accepted_until(acceptances, 5), 12)
        self.assertEqual(accepted_until(acceptances, 8), 12)
        self.assertEqual(accepted_until(acceptances, 12), 12)
        self.assertEqual(accepted_until(acceptances, 13), 20)
        self.assertIsNone(accepted_until(acceptances, 21))

    def test_non_day_read_does_not_match(self):
        self.assertIsNone(accepted_until([{"from": 0, "until": 10}], True))

    def test_ignores_invalid_records_and_accepts_attribute_records(self):
        rows = [
            {"from": True, "until": 8},
            {"from": 1, "until": False},
            SimpleNamespace(**{"from": 3, "until": 7}),
        ]
        self.assertEqual(accepted_until(rows, 5), 7)


class AcceptanceValidationTests(unittest.TestCase):
    def setUp(self):
        self.view = {
            "day": 10,
            "deployments": {
                "d1": {"deployment_id": "d1", "team_id": "t1"},
                "d2": {"deployment_id": "d2", "team_id": "t2"},
            },
            "exposures": {"d1": {"A1": {"opened_day": 4}}},
        }
        self.body = {
            "deployment_id": "d1", "advisory_id": "A1", "until": 20, "day": 10
        }

    def test_valid_ops_and_own_team_acceptance(self):
        self.assertIsNone(validate(self.body, "ops", self.view))
        self.assertIsNone(validate(self.body, "team:t1", self.view))

    def test_body_errors_precede_state_lookup(self):
        for body in (
            {},
            {**self.body, "extra": 1},
            {**self.body, "day": True},
            {**self.body, "until": 9},
            {**self.body, "deployment_id": "bad id"},
        ):
            with self.subTest(body=body):
                result = validate(body, "team:other", {})
                self.assertEqual(result[0], 422)
                self.assertEqual(result[1]["code"], "validation_failed")

    def test_unknown_or_other_team_deployment_is_not_found(self):
        for deployment_id, caller in (("missing", "ops"), ("d2", "team:t1")):
            result = validate({**self.body, "deployment_id": deployment_id},
                              caller, self.view)
            self.assertEqual((result[0], result[1]["code"]), (404, "not_found"))

    def test_absent_or_closed_pair_is_not_exposed_including_unknown_advisory(self):
        for advisory_id in ("A2", "unknown"):
            result = validate({**self.body, "advisory_id": advisory_id},
                              "ops", self.view)
            self.assertEqual((result[0], result[1]["code"]), (409, "not_exposed"))

    def test_pair_marked_closed_is_not_exposed(self):
        closed = {
            "deployments": self.view["deployments"],
            "exposures": {"d1": {"A1": {"closed_day": 9}}},
        }
        result = validate(self.body, "ops", closed)
        self.assertEqual((result[0], result[1]["code"]), (409, "not_exposed"))

    def test_open_exposure_list_view_is_supported(self):
        view = {
            "deployments": {"d1": {"team_id": "t1"}},
            "open_exposures": [
                {"deployment_id": "d1", "advisory_id": "A1"}
            ],
        }
        self.assertIsNone(validate(self.body, "team:t1", view))

    def test_object_store_view_is_supported(self):
        view = SimpleNamespace(
            deployments={"d1": SimpleNamespace(team_id="t1")},
            exposures={"d1": {"A1": {}}},
        )
        self.assertIsNone(validate(self.body, "team:t1", view))


if __name__ == "__main__":
    unittest.main()
