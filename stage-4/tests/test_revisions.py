import unittest

from exposure.revisions import (
    advisory_at,
    validate_amendment,
    validate_flag,
    validate_withdrawal,
)


class AdvisoryAtTests(unittest.TestCase):
    def setUp(self):
        self.events = {
            "advisory": {
                "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}],
                "severity": 40,
                "published_day": 2,
                "published_seq": 1,
                "exploited_day": None,
            },
            "events": [
                {"op": "amendment", "day": 3, "seq": 2,
                 "severity": 80},
                {"op": "amendment", "day": 3, "seq": 4,
                 "ranges": [{"introduced": "1.2.0", "fixed": None}]},
                {"op": "exploited", "day": 4, "seq": 1, "since": 3},
                {"op": "withdrawal", "day": 5, "seq": 2},
            ],
        }

    def test_publication_is_not_visible_before_its_moment(self):
        self.assertEqual(advisory_at(self.events, (2, 0)),
                         {"ranges": self.events["advisory"]["ranges"],
                          "severity": 40, "covers": False,
                          "exploited_day": None})
        self.assertTrue(advisory_at(self.events, (2, 1))["covers"])

    def test_same_day_events_follow_acceptance_sequence(self):
        before = advisory_at(self.events, (3, 1))
        after_first = advisory_at(self.events, (3, 2))
        before_second = advisory_at(self.events, (3, 3))
        after_second = advisory_at(self.events, (3, 4))
        self.assertEqual(before["severity"], 40)
        self.assertEqual(after_first["severity"], 80)
        self.assertEqual(before_second["ranges"], self.events["advisory"]["ranges"])
        self.assertEqual(after_second["ranges"],
                         [{"introduced": "1.2.0", "fixed": None}])

    def test_late_exploit_event_sets_since_but_not_before_flag_moment(self):
        before_flag = advisory_at(self.events, (4, 0))
        after_flag = advisory_at(self.events, (4, 1))
        self.assertIsNone(before_flag["exploited_day"])
        self.assertEqual(after_flag["exploited_day"], 3)

    def test_withdrawal_stops_coverage_at_its_moment(self):
        self.assertTrue(advisory_at(self.events, (5, 1))["covers"])
        self.assertFalse(advisory_at(self.events, (5, 2))["covers"])
        self.assertFalse(advisory_at(self.events, (6, 0))["covers"])

    def test_unordered_event_stream_is_replayed_in_moment_order(self):
        reversed_events = {**self.events, "events": list(reversed(self.events["events"]))}
        self.assertEqual(advisory_at(reversed_events, (4, 1)),
                         advisory_at(self.events, (4, 1)))

    def test_standalone_advisory_record_is_supported(self):
        advisory = {
            "ranges": [{"introduced": "1.0.0", "fixed": None}],
            "severity": 90, "published_day": 0, "exploited_day": 7,
        }
        self.assertEqual(advisory_at(advisory, (8, 0)), {
            "ranges": advisory["ranges"], "severity": 90, "covers": True,
            "exploited_day": 7,
        })


class AmendmentValidationTests(unittest.TestCase):
    def test_accepts_either_or_both_fields(self):
        self.assertIsNone(validate_amendment({"day": 3, "severity": 85}))
        self.assertIsNone(validate_amendment(
            {"day": 3, "ranges": [{"introduced": "1.0.0", "fixed": None}]}, "plain"))
        self.assertIsNone(validate_amendment(
            {"day": 3, "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}],
             "severity": 0}))

    def test_requires_day_and_at_least_one_amendment_value(self):
        for body in ({}, {"day": 0}, {"severity": 5}, {"day": -1, "severity": 5}):
            with self.subTest(body=body):
                result = validate_amendment(body)
                self.assertEqual((result[0], result[1]["code"]),
                                 (422, "validation_failed"))

    def test_rejects_bad_fields_severity_ranges_and_ecosystem_order(self):
        invalid = (
            {"day": 1, "severity": True},
            {"day": 1, "severity": -1},
            {"day": 1, "severity": 101},
            {"day": 1, "ranges": []},
            {"day": 1, "ranges": [{"introduced": "1.0.0"}]},
            {"day": 1, "ranges": [{"introduced": "1.0.0", "fixed": "1.0.0"}]},
            {"day": 1, "ranges": [{"introduced": "2.0.0", "fixed": "1.0.0"}]},
            {"day": 1, "severity": 4, "other": 1},
        )
        for body in invalid:
            with self.subTest(body=body):
                self.assertEqual(validate_amendment(body)[0], 422)

        # Heron's version ordering is used rather than plain text ordering.
        self.assertIsNone(validate_amendment(
            {"day": 0, "ranges": [{"introduced": "1.0.dev0", "fixed": "1.0a1"}]},
            "heron"))
        self.assertEqual(validate_amendment(
            {"day": 0, "ranges": [{"introduced": "2.0", "fixed": "2.0.0"}]},
            "heron")[0], 422)


class WithdrawalValidationTests(unittest.TestCase):
    def test_accepts_only_nonnegative_integer_day(self):
        self.assertIsNone(validate_withdrawal({"day": 4}))
        for body in ({"day": True}, {"day": -1}, {"day": 2, "ranges": []}, {}):
            with self.subTest(body=body):
                self.assertEqual(validate_withdrawal(body)[0], 422)


class FlagValidationTests(unittest.TestCase):
    def setUp(self):
        self.advisory = {
            "published_day": 10,
            "exploited_day": None,
            "withdrawn_day": None,
        }

    def test_since_defaults_to_day_and_accepts_publication_day(self):
        self.assertIsNone(validate_flag({"day": 10}, self.advisory))
        self.assertIsNone(validate_flag({"day": 12, "since": 10}, self.advisory))

    def test_since_must_be_an_integer_between_zero_and_flag_day(self):
        for body in (
            {"day": 12, "since": -1},
            {"day": 12, "since": 13},
            {"day": 12, "since": True},
            {"day": 12.0, "since": 12},
        ):
            with self.subTest(body=body):
                result = validate_flag(body, self.advisory)
                self.assertEqual((result[0], result[1]["code"]),
                                 (422, "validation_failed"))

    def test_since_before_publication_is_conflict(self):
        result = validate_flag({"day": 12, "since": 9}, self.advisory)
        self.assertEqual((result[0], result[1]["code"]), (409, "before_publication"))

    def test_withdrawn_precedes_exploited_and_before_publication(self):
        advisory = {**self.advisory, "withdrawn_day": 11, "exploited_day": 10}
        result = validate_flag({"day": 12, "since": 2}, advisory)
        self.assertEqual((result[0], result[1]["code"]), (409, "withdrawn"))

    def test_already_exploited_precedes_before_publication(self):
        advisory = {**self.advisory, "exploited_day": 10}
        result = validate_flag({"day": 12, "since": 2}, advisory)
        self.assertEqual((result[0], result[1]["code"]), (409, "already_exploited"))

    def test_invalid_body_precedes_state_errors(self):
        advisory = {**self.advisory, "withdrawn_day": 11, "exploited_day": 10}
        result = validate_flag({"day": 12, "since": 13}, advisory)
        self.assertEqual((result[0], result[1]["code"]), (422, "validation_failed"))


if __name__ == "__main__":
    unittest.main()
