import os
import shutil
import subprocess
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


_BROWSER_FLOW = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const html = process.argv[1];
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

class Element {
  constructor(testid = "") {
    this.dataset = testid ? {testid} : {};
    this.hidden = false;
    this.textContent = "";
    this.value = "";
    this.disabled = false;
    this.children = [];
    this.listeners = {};
  }
  addEventListener(type, handler) { this.listeners[type] = handler; }
  append(...nodes) {
    for (const node of nodes) this.children.push(...(node.isFragment ? node.children : [node]));
  }
  replaceChildren(...nodes) {
    this.children = [];
    this.append(...nodes);
  }
  focus() {}
}

class Fragment extends Element {
  constructor() {
    super();
    this.isFragment = true;
  }
}

const byTestId = new Map();
function tagged(testid) {
  const element = new Element(testid);
  byTestId.set(testid, element);
  return element;
}

const token = tagged("dashboard-token");
const open = tagged("dashboard-open");
const refresh = tagged("dashboard-refresh");
const error = tagged("dashboard-error");
const filter = tagged("exposures-ecosystem");
const tbody = tagged("exposures");
const summary = Object.fromEntries([
  "summary-day",
  "summary-open-exposures",
  "summary-overdue",
  "summary-exploited-open",
  "summary-risk"
].map((id) => [id, tagged(id)]));
const fleet = new Element();
const empty = new Element();
const root = new Element();
root.children = [token, open, refresh, error, filter, fleet, empty, tbody, ...Object.values(summary)];

function descendants(node, result = []) {
  if (node.dataset.testid) result.push(node);
  for (const child of node.children) descendants(child, result);
  return result;
}

global.document = {
  querySelector(selector) {
    const match = selector.match(/^\[data-testid="([^"]+)"\]$/);
    return match ? byTestId.get(match[1]) : null;
  },
  querySelectorAll(selector) {
    if (selector === '[data-testid^="summary-"]') {
      return descendants(root).filter((element) => element.dataset.testid.startsWith("summary-"));
    }
    const match = selector.match(/^\[data-testid="([^"]+)"\]$/);
    return match && byTestId.has(match[1]) ? [byTestId.get(match[1])] : [];
  },
  getElementById(id) {
    return {"fleet": fleet, "empty-exposures": empty}[id] || null;
  },
  createDocumentFragment() { return new Fragment(); },
  createElement() { return new Element(); }
};

global.fetch = async (path, options) => {
  const authorization = options.headers.Authorization;
  if (authorization !== "Bearer good-token") return {status: 401, ok: false};
  if (path === "/summary") {
    return {
      status: 200,
      ok: true,
      json: async () => ({day: 3, open_exposures: 1, overdue: 1, exploited_open: 0, risk: 15})
    };
  }
  return {
    status: 200,
    ok: true,
    json: async () => ({
      exposures: [{
        deployment_id: "d1",
        advisory_id: "A1",
        ecosystem: "heron",
        package: "libz",
        version: "1.0",
        fix_by: 2,
        exploited: false,
        overdue: true
      }]
    })
  };
};

vm.runInThisContext(script);
async function click(element) {
  assert.equal(typeof element.listeners.click, "function");
  await element.listeners.click();
}
function exposureElements() {
  return descendants(root).filter((element) => element.dataset.testid.startsWith("exposure-"));
}

(async () => {
  fleet.hidden = true;
  token.value = "good-token";
  await click(open);
  assert.equal(fleet.hidden, false);
  assert.deepEqual(Object.values(summary).map((element) => element.textContent), ["3", "1", "1", "0", "15"]);
  assert.ok(exposureElements().some((element) => element.dataset.testid === "exposure-d1/A1"));

  token.value = "bad-token";
  await click(refresh);
  assert.equal(fleet.hidden, true);
  assert.equal(tbody.children.length, 0);
  assert.deepEqual(exposureElements(), []);
  assert.deepEqual(Object.values(summary).map((element) => element.textContent), ["", "", "", "", ""]);
  assert.equal(error.hidden, false);
  assert.ok(error.textContent.trim().length > 0);

  token.value = "good-token";
  await click(refresh);
  assert.equal(fleet.hidden, false);
  assert.equal(error.hidden, true);
  assert.deepEqual(Object.values(summary).map((element) => element.textContent), ["3", "1", "1", "0", "15"]);
  assert.ok(exposureElements().some((element) => element.dataset.testid === "exposure-d1/A1"));
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
"""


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

    def test_bad_token_clears_fleet_and_good_token_restores_it(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is required to exercise the dashboard script flow")
        subprocess.run(
            [node, "-e", _BROWSER_FLOW, self.html],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )


if __name__ == "__main__":
    unittest.main()
