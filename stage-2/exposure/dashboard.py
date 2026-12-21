"""Self-contained operations dashboard served by the exposure service."""


_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Exposure operations</title>
  <style>
    :root {
      color-scheme: light;
      font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: #17231f;
      background: #f3f6f3;
      font-synthesis: none;
    }
    * { box-sizing: border-box; }
    body { margin: 0; min-width: 320px; }
    main { width: min(1120px, calc(100% - 40px)); margin: 0 auto; padding: 48px 0 64px; }
    header { margin-bottom: 30px; }
    .eyebrow { margin: 0 0 9px; color: #4a7562; font-size: .75rem; font-weight: 750; letter-spacing: .12em; text-transform: uppercase; }
    h1 { margin: 0; font-size: clamp(2rem, 5vw, 3.25rem); letter-spacing: -.055em; line-height: 1.05; }
    .lede { max-width: 610px; margin: 14px 0 0; color: #5b6862; line-height: 1.6; }
    .panel { border: 1px solid #dce5df; border-radius: 14px; background: #fff; box-shadow: 0 8px 26px #1c3b2b0a; }
    .access { display: flex; align-items: end; gap: 12px; padding: 20px; }
    .field { display: grid; flex: 1; gap: 7px; }
    label { color: #4b5a53; font-size: .82rem; font-weight: 650; }
    input, select {
      min-height: 44px; width: 100%; padding: 0 12px; border: 1px solid #cbd7d0;
      border-radius: 8px; background: #fff; color: #17231f; font: inherit;
    }
    input:focus, select:focus, button:focus-visible { outline: 3px solid #a7d6bd; outline-offset: 2px; }
    button { min-height: 44px; padding: 0 17px; border: 0; border-radius: 8px; background: #176844; color: #fff; font: inherit; font-weight: 700; cursor: pointer; }
    button:hover { background: #105535; }
    button:disabled { cursor: wait; opacity: .65; }
    .secondary { border: 1px solid #cbd7d0; background: #fff; color: #264436; }
    .secondary:hover { background: #f1f6f2; }
    [hidden] { display: none !important; }
    .error { margin-top: 16px; padding: 13px 16px; border: 1px solid #e8b8b2; border-radius: 9px; background: #fff3f1; color: #8d2921; line-height: 1.5; }
    .fleet { margin-top: 26px; }
    .section-heading { display: flex; align-items: end; justify-content: space-between; gap: 16px; margin: 0 0 14px; }
    h2 { margin: 0; font-size: 1.2rem; letter-spacing: -.025em; }
    .muted { color: #68756e; font-size: .86rem; }
    .metrics { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; }
    .metric { min-height: 112px; padding: 17px; }
    .metric-label { display: block; min-height: 2.5em; color: #637168; font-size: .8rem; line-height: 1.35; }
    .metric-value { display: block; margin-top: 7px; font-size: 2rem; font-variant-numeric: tabular-nums; font-weight: 730; letter-spacing: -.045em; }
    .exposure-panel { margin-top: 25px; overflow: hidden; }
    .table-heading { display: flex; align-items: end; justify-content: space-between; gap: 18px; padding: 19px 20px; border-bottom: 1px solid #e4ebe6; }
    .filter { width: min(220px, 42vw); }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; text-align: left; }
    th { padding: 11px 20px; background: #f7f9f7; color: #69766f; font-size: .72rem; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; }
    td { padding: 14px 20px; border-top: 1px solid #edf1ee; color: #35443b; font-size: .9rem; white-space: nowrap; }
    tbody tr:hover { background: #fbfdfb; }
    .state { display: inline-flex; align-items: center; gap: 7px; font-size: .81rem; font-weight: 700; }
    .state::before { width: 7px; height: 7px; border-radius: 50%; background: #669078; content: ""; }
    .state.overdue { color: #9c4c13; }
    .state.overdue::before { background: #d78331; }
    .state.exploited { color: #a22d29; }
    .state.exploited::before { background: #cf5148; }
    .empty { padding: 32px 20px; color: #68756e; text-align: center; }
    @media (max-width: 760px) {
      main { width: min(100% - 28px, 600px); padding-top: 30px; }
      .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .metric:last-child { grid-column: span 2; }
    }
    @media (max-width: 520px) {
      .access { align-items: stretch; flex-direction: column; }
      .access-actions { display: flex; gap: 9px; }
      .access-actions button { flex: 1; }
      .section-heading, .table-heading { align-items: stretch; flex-direction: column; }
      .filter { width: 100%; }
      .metrics { gap: 9px; }
      .metric { min-height: 100px; padding: 14px; }
      th, td { padding-right: 14px; padding-left: 14px; }
    }
  </style>
</head>
<body>
  <main>
    <header>
      <p class="eyebrow">Exposure · Operations</p>
      <h1>Fleet dashboard</h1>
      <p class="lede">A current view of open exposure, remediation deadlines, and fleet risk.</p>
    </header>
    <section class="panel access" aria-label="Dashboard access">
      <div class="field">
        <label for="ops-token">Ops token</label>
        <input id="ops-token" data-testid="dashboard-token" type="text" autocomplete="off" spellcheck="false">
      </div>
      <div class="access-actions">
        <button id="open-button" data-testid="dashboard-open" type="button">Open dashboard</button>
        <button id="refresh-button" data-testid="dashboard-refresh" class="secondary" type="button">Refresh</button>
      </div>
    </section>
    <div id="dashboard-error" data-testid="dashboard-error" class="error" role="alert" hidden></div>

    <section id="fleet" class="fleet" aria-label="Exposure fleet" hidden>
      <div class="section-heading">
        <div>
          <p class="eyebrow">Fleet snapshot</p>
          <h2>At a glance</h2>
        </div>
      </div>
      <div class="metrics" aria-label="Fleet summary">
        <article class="panel metric">
          <span class="metric-label">Reporting day</span>
          <span class="metric-value" data-testid="summary-day">0</span>
        </article>
        <article class="panel metric">
          <span class="metric-label">Open exposures</span>
          <span class="metric-value" data-testid="summary-open-exposures">0</span>
        </article>
        <article class="panel metric">
          <span class="metric-label">Overdue</span>
          <span class="metric-value" data-testid="summary-overdue">0</span>
        </article>
        <article class="panel metric">
          <span class="metric-label">Exploited · open</span>
          <span class="metric-value" data-testid="summary-exploited-open">0</span>
        </article>
        <article class="panel metric">
          <span class="metric-label">Fleet risk</span>
          <span class="metric-value" data-testid="summary-risk">0</span>
        </article>
      </div>

      <section class="panel exposure-panel" aria-labelledby="exposures-title">
        <div class="table-heading">
          <div>
            <p class="eyebrow">Remediation queue</p>
            <h2 id="exposures-title">Open exposures</h2>
          </div>
          <div class="field filter">
            <label for="ecosystem-filter">Ecosystem</label>
            <select id="ecosystem-filter" data-testid="exposures-ecosystem">
              <option value="">All ecosystems</option>
              <option value="plain">Plain</option>
              <option value="wren">Wren</option>
              <option value="heron">Heron</option>
              <option value="crane">Crane</option>
            </select>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th scope="col">Deployment</th><th scope="col">Advisory</th><th scope="col">Package</th><th scope="col">Version</th><th scope="col">Fix by</th><th scope="col">State</th></tr>
            </thead>
            <tbody id="exposures" data-testid="exposures">
            </tbody>
          </table>
          <div id="empty-exposures" class="empty" hidden>No open exposures in this view.</div>
        </div>
      </section>
    </section>
  </main>
  <script>
    (() => {
      "use strict";
      const tokenInput = document.querySelector('[data-testid="dashboard-token"]');
      const openButton = document.querySelector('[data-testid="dashboard-open"]');
      const refreshButton = document.querySelector('[data-testid="dashboard-refresh"]');
      const errorBox = document.querySelector('[data-testid="dashboard-error"]');
      const fleet = document.getElementById("fleet");
      const filter = document.querySelector('[data-testid="exposures-ecosystem"]');
      const tbody = document.querySelector('[data-testid="exposures"]');
      const emptyMessage = document.getElementById("empty-exposures");
      let requestNumber = 0;
      let opened = false;

      function showError(message) {
        fleet.hidden = true;
        tbody.replaceChildren();
        emptyMessage.hidden = true;
        document.querySelectorAll('[data-testid^="summary-"]').forEach((element) => {
          element.textContent = "";
        });
        errorBox.textContent = message;
        errorBox.hidden = false;
        opened = false;
      }

      function clearError() {
        errorBox.textContent = "";
        errorBox.hidden = true;
      }

      async function getJSON(path, token) {
        const response = await fetch(path, {
          method: "GET",
          headers: { "Authorization": "Bearer " + token, "Accept": "application/json" },
          cache: "no-store"
        });
        if (response.status === 401 || response.status === 403) {
          const error = new Error("The ops token was not accepted. Check the token and try again.");
          error.auth = true;
          throw error;
        }
        if (!response.ok) throw new Error("The service could not load the fleet (HTTP " + response.status + ").");
        return response.json();
      }

      function exposureURL(ecosystem) {
        const query = new URLSearchParams();
        query.set("limit", "50");
        if (ecosystem) query.set("ecosystem", ecosystem);
        return "/exposures?" + query.toString();
      }

      function setSummary(summary) {
        const fields = {
          "summary-day": summary.day,
          "summary-open-exposures": summary.open_exposures,
          "summary-overdue": summary.overdue,
          "summary-exploited-open": summary.exploited_open,
          "summary-risk": summary.risk
        };
        for (const [testid, value] of Object.entries(fields)) {
          document.querySelectorAll('[data-testid="' + testid + '"]').forEach((element) => {
            element.textContent = String(value);
          });
        }
      }

      function renderExposures(items) {
        const fragment = document.createDocumentFragment();
        for (const item of items) {
          const row = document.createElement("tr");
          row.dataset.testid = "exposure-" + item.deployment_id + "/" + item.advisory_id;
          const values = [
            ["deployment", item.deployment_id],
            ["advisory", item.advisory_id],
            ["package", item.ecosystem + " " + item.package],
            ["version", item.version],
            ["due", String(item.fix_by)]
          ];
          for (const [suffix, value] of values) {
            const cell = document.createElement("td");
            cell.dataset.testid = row.dataset.testid + "-" + suffix;
            cell.textContent = String(value);
            row.append(cell);
          }
          const state = item.exploited ? "exploited" : item.overdue ? "overdue" : "open";
          const stateCell = document.createElement("td");
          const badge = document.createElement("span");
          badge.dataset.testid = row.dataset.testid + "-state";
          badge.className = "state " + state;
          badge.textContent = state;
          stateCell.append(badge);
          row.append(stateCell);
          fragment.append(row);
        }
        tbody.replaceChildren(fragment);
        emptyMessage.hidden = items.length !== 0;
      }

      async function loadFleet() {
        const token = tokenInput.value;
        if (!token) {
          showError("Enter the ops token to open the dashboard.");
          tokenInput.focus();
          return;
        }
        const currentRequest = ++requestNumber;
        const ecosystem = filter.value;
        openButton.disabled = true;
        refreshButton.disabled = true;
        filter.disabled = true;
        clearError();
        try {
          const [summary, page] = await Promise.all([
            getJSON("/summary", token),
            getJSON(exposureURL(ecosystem), token)
          ]);
          if (currentRequest !== requestNumber) return;
          setSummary(summary);
          renderExposures(page.exposures.slice(0, 50));
          clearError();
          fleet.hidden = false;
          opened = true;
        } catch (error) {
          if (currentRequest !== requestNumber) return;
          showError(error.auth ? error.message : (error.message || "The fleet could not be loaded."));
        } finally {
          if (currentRequest === requestNumber) {
            openButton.disabled = false;
            refreshButton.disabled = false;
            filter.disabled = false;
          }
        }
      }

      async function loadExposures() {
        if (!opened) return;
        const currentRequest = ++requestNumber;
        openButton.disabled = true;
        refreshButton.disabled = true;
        try {
          const page = await getJSON(exposureURL(filter.value), tokenInput.value);
          if (currentRequest !== requestNumber) return;
          renderExposures(page.exposures.slice(0, 50));
        } catch (error) {
          if (currentRequest !== requestNumber) return;
          showError(error.auth ? error.message : (error.message || "The exposures could not be loaded."));
        } finally {
          if (currentRequest === requestNumber) {
            openButton.disabled = false;
            refreshButton.disabled = false;
          }
        }
      }

      openButton.addEventListener("click", loadFleet);
      refreshButton.addEventListener("click", loadFleet);
      filter.addEventListener("change", loadExposures);
      tokenInput.addEventListener("keydown", (event) => {
        if (event.key === "Enter") loadFleet();
      });
    })();
  </script>
</body>
</html>
"""


def page():
    """Return the dashboard document as UTF-8 bytes."""
    return _PAGE.encode("utf-8")
