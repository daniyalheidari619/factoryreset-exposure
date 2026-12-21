import os
import sys
import unittest
from html.parser import HTMLParser

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from exposure.dashboard import page  # noqa: E402


class DashboardMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.testids = []
        self.hidden = set()
        self.external_hosts = []
        self.script_depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        testid = attrs.get("data-testid")
        if testid:
            self.testids.append(testid)
        if "hidden" in attrs:
            self.hidden.add(testid)
        if tag in {"script", "link", "img", "iframe"}:
            url = attrs.get("src") or attrs.get("href")
            if url and not url.startswith("/"):
                self.external_hosts.append(url)


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.html = page().decode("utf-8")
        self.parser = DashboardMarkup()
        self.parser.feed(self.html)

    def test_is_self_contained_html_with_no_external_assets(self):
        self.assertTrue(self.html.startswith("<!doctype html>"))
        self.assertEqual(self.parser.external_hosts, [])
        self.assertIn("<style>", self.html)
        self.assertIn("<script>", self.html)

    def test_required_controls_and_summary_fields_are_present(self):
        expected = {
            "dashboard-token",
            "dashboard-open",
            "dashboard-refresh",
            "dashboard-error",
            "summary-day",
            "summary-open-exposures",
            "summary-overdue",
            "summary-exploited-open",
            "summary-risk",
            "exposures-ecosystem",
            "exposures",
        }
        self.assertTrue(expected.issubset(set(self.parser.testids)))
        self.assertEqual(self.parser.testids.count("summary-day"), 1)
        self.assertIn("dashboard-error", self.parser.hidden)

    def test_ecosystem_filter_has_all_five_options_and_fleet_starts_hidden(self):
        self.assertIn('<option value="">All ecosystems</option>', self.html)
        for ecosystem in ("plain", "wren", "heron", "crane"):
            self.assertIn(f'<option value="{ecosystem}">', self.html)
        self.assertIn('<section id="fleet" class="fleet" aria-label="Exposure fleet" hidden>', self.html)

    def test_script_fetches_protected_data_and_renders_exposure_state(self):
        self.assertIn('getJSON("/summary", token)', self.html)
        self.assertIn('getJSON(exposureURL(ecosystem), token)', self.html)
        self.assertIn('query.set("limit", "50")', self.html)
        self.assertIn('headers: { "Authorization": "Bearer " + token', self.html)
        self.assertIn('item.exploited ? "exploited" : item.overdue ? "overdue" : "open"', self.html)
        self.assertIn('item.ecosystem + " " + item.package', self.html)
        self.assertIn("fleet.hidden = true;", self.html)
        self.assertIn("opened = false;", self.html)

    def test_exposure_rows_are_created_with_contract_testids(self):
        self.assertIn('row.dataset.testid = "exposure-" + item.deployment_id + "/" + item.advisory_id', self.html)
        self.assertIn('cell.dataset.testid = row.dataset.testid + "-" + suffix', self.html)
        for suffix in ("package", "version", "due"):
            self.assertIn(f'["{suffix}"', self.html)
        self.assertIn('badge.dataset.testid = row.dataset.testid + "-state"', self.html)
        self.assertIn("tbody.replaceChildren(fragment)", self.html)


if __name__ == "__main__":
    unittest.main()
