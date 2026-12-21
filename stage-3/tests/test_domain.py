import unittest

from exposure.domain import fix_by, inside, parse_ranges, parse_version, weight


class ParseVersionTests(unittest.TestCase):
    def test_accepts_numeric_components_and_nine_digits(self):
        self.assertEqual(parse_version("0.0.0"), (0, 0, 0))
        self.assertEqual(parse_version("1.10.0"), (1, 10, 0))
        self.assertEqual(parse_version("123456789.0.999999999"), (123456789, 0, 999999999))

    def test_rejects_non_spec_versions(self):
        for invalid in (
            "01.2.3",
            "1.02.3",
            "1.2.03",
            "1234567890.0.0",
            "1.1234567890.0",
            "1.0.1234567890",
            " 1.2.3",
            "1.2.3 ",
            "+1.2.3",
            "-1.2.3",
            "1.2",
            "1.2.3.4",
            "１.2.3",
            "",
            None,
            1,
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    parse_version(invalid)


class RangeTests(unittest.TestCase):
    def test_lower_is_inclusive_and_upper_is_exclusive(self):
        ranges = parse_ranges("plain",
            [{"introduced": "1.2.0", "fixed": "2.0.0"}]
        )
        self.assertFalse(inside((1, 1, 99), ranges))
        self.assertTrue(inside((1, 2, 0), ranges))
        self.assertTrue(inside((1, 10, 0), ranges))
        self.assertFalse(inside((2, 0, 0), ranges))

    def test_null_bounds_are_unbounded_and_ranges_are_union(self):
        ranges = parse_ranges("plain",
            [
                {"introduced": None, "fixed": "1.0.0"},
                {"introduced": "3.0.0", "fixed": None},
            ]
        )
        self.assertTrue(inside((0, 0, 0), ranges))
        self.assertFalse(inside((2, 0, 0), ranges))
        self.assertTrue(inside((3, 0, 0), ranges))

    def test_rejects_bad_shapes_and_nonincreasing_bounds(self):
        for invalid in (
            None,
            {},
            [],
            [{"introduced": "1.0.0", "fixed": "1.0.0"}],
            [{"introduced": "2.0.0", "fixed": "1.0.0"}],
            [{"introduced": "1.0.0"}],
            [{"introduced": None, "fixed": None, "extra": 1}],
            [{"introduced": 1, "fixed": None}],
            [{"introduced": None, "fixed": None}] * 11,
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    parse_ranges("plain", invalid)

    def test_ranges_use_the_advisory_ecosystem_order(self):
        ranges = parse_ranges(
            "heron", [{"introduced": "1.0.dev0", "fixed": "1.0a1"}]
        )
        introduced, fixed = ranges[0]
        self.assertTrue(inside(introduced, ranges))
        self.assertFalse(inside(fixed, ranges))
        with self.assertRaises(ValueError):
            parse_ranges(
                "heron", [{"introduced": "2.0", "fixed": "2.0.0"}]
            )

    def test_range_bounds_reject_versions_from_another_grammar(self):
        with self.assertRaises(ValueError):
            parse_ranges("wren", [{"introduced": "1.2", "fixed": None}])
        with self.assertRaises(ValueError):
            parse_ranges("unknown", [{"introduced": None, "fixed": None}])


class ExposureWeightTests(unittest.TestCase):
    def test_fix_by_severity_bands(self):
        for severity, delay in ((100, 7), (90, 7), (89, 30), (70, 30),
                                (69, 90), (40, 90), (39, 180), (0, 180)):
            with self.subTest(severity=severity):
                self.assertEqual(fix_by(12, severity), 12 + delay)

    def test_weight_applies_exploit_and_overdue_multipliers_on_exact_days(self):
        base = 3 * 75
        self.assertEqual(weight(3, 75, None, 10, 10), base)
        self.assertEqual(weight(3, 75, 11, 10, 10), base)
        self.assertEqual(weight(3, 75, 10, 10, 10), base * 10)
        self.assertEqual(weight(3, 75, None, 10, 11), base * 5)
        self.assertEqual(weight(3, 75, 10, 10, 11), base * 50)
        self.assertEqual(weight(1, 0, 0, 0, 1), 0)


if __name__ == "__main__":
    unittest.main()
