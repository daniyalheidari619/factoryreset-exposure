import unittest

from exposure.versions import ECOSYSTEMS, key


class VersionGrammarTests(unittest.TestCase):
    def test_ecosystems_and_examples(self):
        self.assertEqual(ECOSYSTEMS, ("crane", "heron", "plain", "wren"))
        examples = {
            "plain": ("0.0.0", "1.10.0", "123456789.0.999999999"),
            "wren": (
                "1.4.0", "1.4.0-rc.2", "1.4.0+exp.7",
                "1.4.0-rc.2+exp.7",
            ),
            "heron": (
                "2.0", "1.4.2", "1!0.3", "2.0rc1",
                "2.0.post3", "3.1.dev0",
            ),
            "crane": ("1.2", "1.2-3", "2:0.9~rc1-1", "1.10+dfsg.1"),
        }
        for ecosystem, versions in examples.items():
            for version in versions:
                with self.subTest(ecosystem=ecosystem, version=version):
                    key(ecosystem, version)

    def test_unknown_ecosystem_nontext_and_long_text_are_rejected(self):
        for ecosystem, version in (
            ("unknown", "1.0.0"),
            ("plain", None),
            ("wren", "1.0.0+" + "a" * 64),
        ):
            with self.subTest(ecosystem=ecosystem, version=version):
                with self.assertRaises(ValueError):
                    key(ecosystem, version)

    def test_plain_rejects_leading_zeroes_and_oversized_components(self):
        for version in ("01.2.3", "1.02.3", "1.2.03", "1234567890.0.0"):
            with self.subTest(version=version):
                with self.assertRaises(ValueError):
                    key("plain", version)

    def test_wren_rejects_bad_core_identifiers_and_numeric_prerelease_zeroes(self):
        for version in (
            "01.2.3", "1.2", "1.2.3-", "1.2.3+",
            "1.2.3-rc..1", "1.2.3-01", "1.2.3-1234567890",
            "1.2.3+bad_underscore",
        ):
            with self.subTest(version=version):
                with self.assertRaises(ValueError):
                    key("wren", version)

    def test_heron_rejects_bad_releases_suffixes_and_numbers(self):
        for version in (
            "", "1.2.3.4.5.6", "01.2", "1.2a01", "1.2rc",
            "1.2dev1", "1.2.dev1.post2", "1.2-rc1", "1.2.1234567890",
        ):
            with self.subTest(version=version):
                with self.assertRaises(ValueError):
                    key("heron", version)

    def test_crane_rejects_invalid_upstream_runs_and_revision(self):
        for version in (
            "v1.0", "1.1234567890", "1.0-1234567890",
            "1.0-", "1.0-1-2", "1:2:3", "01:1.0",
            "1.0_1", "1.0-1_2",
        ):
            with self.subTest(version=version):
                with self.assertRaises(ValueError):
                    key("crane", version)


class VersionOrderTests(unittest.TestCase):
    def assertOlder(self, ecosystem, older, newer):
        self.assertLess(key(ecosystem, older), key(ecosystem, newer))

    def test_plain_numeric_component_order(self):
        self.assertOlder("plain", "1.9.0", "1.10.0")

    def test_wren_prerelease_order_and_build_metadata(self):
        self.assertOlder("wren", "1.0.0-a", "1.0.0-1")
        self.assertOlder("wren", "1.0.0-rc.1", "1.0.0-rc.1.1")
        self.assertOlder("wren", "1.0.0-rc.2", "1.0.0")
        self.assertEqual(key("wren", "1.4.0+a"), key("wren", "1.4.0"))
        self.assertEqual(key("wren", "1.0.0-1+a"), key("wren", "1.0.0-1+b"))

    def test_heron_release_suffix_and_epoch_order(self):
        self.assertEqual(key("heron", "2.0"), key("heron", "2.0.0"))
        ordered = (
            "1.0.dev0", "1.0a1", "1.0b1", "1.0rc1", "1.0", "1.0.post1",
        )
        for older, newer in zip(ordered, ordered[1:]):
            self.assertOlder("heron", older, newer)
        self.assertOlder("heron", "9.0", "1!0.1")

    def test_crane_run_order_epochs_and_equivalent_spelling(self):
        ordered = ("1.0~rc1", "1.0", "1.0a", "1.0.1", "1.0+x")
        for older, newer in zip(ordered, ordered[1:]):
            self.assertOlder("crane", older, newer)
        self.assertEqual(key("crane", "1.2"), key("crane", "1.2-0"))
        self.assertEqual(key("crane", "01"), key("crane", "1"))
        self.assertOlder("crane", "9.0", "1:0.1")


if __name__ == "__main__":
    unittest.main()
