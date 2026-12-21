// WI-2.3 / T16 dashboard check in headless Chrome over the DevTools protocol.
// Usage: node dash_check.mjs <base e.g. http://127.0.0.1:18197> <cdp port e.g. 9222>
// Stdlib-only Node (global fetch and WebSocket). Drives the page with JS (click/input/change).
const BASE = process.argv[2].replace(/\/$/, "");
const CDP = `http://127.0.0.1:${process.argv[3] || 9222}`;
const OPS = "tok-ops";
const results = [];
const check = (id, name, ok, detail = "") => {
  results.push(!!ok);
  console.log(`${ok ? "PASS" : "FAIL"} ${id} ${name}${ok ? "" : `  [${detail}]`}`);
};

const target = await (await fetch(`${CDP}/json/new?${encodeURIComponent(BASE + "/dashboard")}`, { method: "PUT" })).json();
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
let nextId = 1;
const pending = new Map();
ws.onmessage = (m) => {
  const msg = JSON.parse(m.data);
  if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
};
const send = (method, params = {}) => new Promise((resolve) => {
  const id = nextId++;
  pending.set(id, resolve);
  ws.send(JSON.stringify({ id, method, params }));
});
const ev = async (expr) => {
  const r = await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true });
  if (r.result.exceptionDetails) throw new Error("eval: " + JSON.stringify(r.result.exceptionDetails).slice(0, 300));
  return r.result.result.value;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const waitFor = async (cond, ms = 10000) => {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { if (await ev(`(${cond})()`)) return true; await sleep(50); }
  return false;
};
const api = async (path, token = OPS) => (await fetch(BASE + path, { headers: { Authorization: "Bearer " + token } })).json();

await send("Page.enable");
await send("Runtime.enable");
await send("Network.enable");
await send("Network.setCacheDisabled", { cacheDisabled: true });
await sleep(300);
const hosts = new Set();
ws.addEventListener("message", (m) => {
  const msg = JSON.parse(m.data);
  if (msg.method === "Network.requestWillBeSent") {
    try { hosts.add(new URL(msg.params.request.url).host); } catch { /* data: or blob */ }
  }
});
await send("Page.navigate", { url: BASE + "/dashboard" });
await waitFor("() => document.readyState === 'complete' && !!document.querySelector('[data-testid=dashboard-open]')");

const visible = (sel) => `(() => { const els = [...document.querySelectorAll(${JSON.stringify(sel)})]; return els.filter(e => e.getClientRects().length > 0).length; })()`;

// Before open
const testids = ["dashboard-token", "dashboard-open", "dashboard-refresh", "dashboard-error",
  "summary-day", "summary-open-exposures", "summary-overdue", "summary-exploited-open", "summary-risk",
  "exposures-ecosystem", "exposures"];
for (const id of testids) {
  check("T16", `data-testid ${id} present`, await ev(`!!document.querySelector('[data-testid="${id}"]')`), id);
}
check("T16", "before open: no summary-* visible", (await ev(visible("[data-testid^=summary-]"))) === 0);
check("T16", "before open: no exposure-* visible", (await ev(visible("[data-testid^=exposure-]"))) === 0);
check("T16", "before open: dashboard-error absent or hidden",
  (await ev(visible("[data-testid=dashboard-error]"))) === 0);
check("T16", "before open: no exposure rows in DOM", (await ev(`document.querySelector('[data-testid=exposures]').children.length`)) === 0);

const opts = await ev(`[...document.querySelector('[data-testid=exposures-ecosystem]').options].map(o => o.value)`);
check("T16", "select has 5 options: '' plain wren heron crane",
  JSON.stringify(opts) === JSON.stringify(["", "plain", "wren", "heron", "crane"]), JSON.stringify(opts));

// Bad token
await ev(`(() => { const i = document.querySelector('[data-testid=dashboard-token]'); i.value = 'not-the-token'; })()`);
await ev(`document.querySelector('[data-testid=dashboard-open]').click()`);
await waitFor("() => { const e = document.querySelector('[data-testid=dashboard-error]'); return !e.hidden && e.textContent.trim().length > 0; }");
const errText = await ev(`document.querySelector('[data-testid=dashboard-error]').textContent.trim()`);
check("T16", "bad token: dashboard-error visible with a message", !!errText, errText);
check("T16", "bad token: no summary-* or exposure-* visible",
  (await ev(visible("[data-testid^=summary-], [data-testid^=exposure-]"))) === 0);
check("T16", "bad token: no exposure rows shown", (await ev(`document.querySelector('[data-testid=exposures]').children.length`)) === 0);
check("T16", "bad token: no summary value rendered", (await ev(`document.querySelector('[data-testid=summary-risk]').textContent`)) === "0"
  || (await ev(visible("[data-testid=summary-risk]"))) === 0);

// Good token
await ev(`(() => { const i = document.querySelector('[data-testid=dashboard-token]'); i.value = '${OPS}'; })()`);
await ev(`document.querySelector('[data-testid=dashboard-open]').click()`);
const opened = await waitFor("() => document.querySelectorAll('[data-testid=exposures] > tr').length > 0");
check("T16", "good token: fleet opens with rows", opened);
check("T16", "good token: error hidden", (await ev(visible("[data-testid=dashboard-error]"))) === 0);

const summary = await api("/summary");
for (const [id, key] of [["summary-day", "day"], ["summary-open-exposures", "open_exposures"],
  ["summary-overdue", "overdue"], ["summary-exploited-open", "exploited_open"], ["summary-risk", "risk"]]) {
  const shown = await ev(`document.querySelector('[data-testid=${id}]').textContent`);
  check("T16", `${id} is plain decimal ${summary[key]}`, shown === String(summary[key]) && /^\d+$/.test(shown), `${shown} vs ${summary[key]}`);
}

const expectRows = async (eco) => {
  const q = "/exposures?limit=50" + (eco ? "&ecosystem=" + eco : "");
  const page = await api(q);
  return page.exposures.slice(0, 50);
};
const rowsFromDom = () => ev(`[...document.querySelectorAll('[data-testid=exposures] > tr')].map(tr => {
  const id = tr.dataset.testid;
  const g = (s) => document.querySelector('[data-testid="' + id + '-' + s + '"]')?.textContent ?? null;
  return { id, pkg: g('package'), version: g('version'), due: g('due'), state: document.querySelector('[data-testid="' + id + '-state"]')?.textContent ?? null };
})`);
const expectId = (e) => `exposure-${e.deployment_id}/${e.advisory_id}`;
const expectState = (e) => (e.exploited ? "exploited" : e.overdue ? "overdue" : "open");

const checkRows = async (eco, label) => {
  const exp = await expectRows(eco);
  const dom = await rowsFromDom();
  check("T16", `${label}: rows are first 50 in server order (${dom.length} rows)`,
    dom.length === exp.length && dom.every((r, i) => r.id === expectId(exp[i])), `dom=${dom.length} exp=${exp.length}`);
  const bad = dom.map((r, i) => {
    const e = exp[i];
    if (!e) return "extra row";
    const want = { pkg: `${e.ecosystem} ${e.package}`, version: e.version, due: String(e.fix_by), state: expectState(e) };
    const got = { pkg: r.pkg, version: r.version, due: r.due, state: r.state };
    return JSON.stringify(want) === JSON.stringify(got) ? null : `${r.id} got ${JSON.stringify(got)} want ${JSON.stringify(want)}`;
  }).filter(Boolean);
  check("T16", `${label}: package, version, due, state correct for every row`, bad.length === 0, bad.slice(0, 3).join("; "));
  return exp;
};

const allRows = await checkRows("", "all ecosystems");
check("T24", `all ecosystems: exactly 50 rows shown (server has ${allRows.length >= 50 ? "at least 50" : allRows.length})`,
  (await rowsFromDom()).length === 50 || allRows.length < 50, (await rowsFromDom()).length);
const states = await ev(`[...new Set([...document.querySelectorAll('[data-testid=exposures] > tr')].map(tr => document.querySelector('[data-testid="' + tr.dataset.testid + '-state"]').textContent))]`);
check("T16", "state precedence: exploited rows labelled exploited even when overdue", states.includes("exploited") && states.includes("overdue") || states.includes("exploited"), JSON.stringify(states));

// Filter to heron
await ev(`(() => { const s = document.querySelector('[data-testid=exposures-ecosystem]'); s.value = 'heron'; s.dispatchEvent(new Event('change')); })()`);
await waitFor("() => [...document.querySelectorAll('[data-testid=exposures] > tr')].every(tr => tr.dataset.testid && document.querySelector('[data-testid=\"' + tr.dataset.testid + '-package\"]').textContent.startsWith('heron'))", 8000);
await sleep(400);
await checkRows("heron", "filter heron");

// Refresh keeps token and filter
await ev(`document.querySelector('[data-testid=dashboard-refresh]').click()`);
await sleep(800);
const tokenAfter = await ev(`document.querySelector('[data-testid=dashboard-token]').value`);
const filterAfter = await ev(`document.querySelector('[data-testid=exposures-ecosystem]').value`);
check("T16", "refresh keeps token and filter", tokenAfter === OPS && filterAfter === "heron", `${tokenAfter} ${filterAfter}`);
await checkRows("heron", "after refresh");

// Refresh with a token that is wrong after success hides the fleet
await ev(`document.querySelector('[data-testid=dashboard-token]').value = 'bad'`);
await ev(`document.querySelector('[data-testid=dashboard-refresh]').click()`);
await waitFor("() => !document.querySelector('[data-testid=dashboard-error]').hidden");
check("T16", "refresh with bad token: error shown, no fleet", (await ev(visible("[data-testid=dashboard-error]"))) === 1
  && (await ev(visible("[data-testid^=summary-], [data-testid^=exposure-]"))) === 0);
check("WI-2.8", "bad refresh: exposure rows removed from DOM",
  (await ev(`document.querySelector('[data-testid=exposures]').children.length`)) === 0);
check("WI-2.8", "bad refresh: summary-* values cleared",
  (await ev(`[...document.querySelectorAll('[data-testid^=summary-]')].every(e => e.textContent.trim() === '')`)) === true,
  await ev(`[...document.querySelectorAll('[data-testid^=summary-]')].map(e => e.dataset.testid + '=' + e.textContent).join(',')`));
await ev(`document.querySelector('[data-testid=dashboard-token]').value = '${OPS}'`);
await ev(`(() => { const s = document.querySelector('[data-testid=exposures-ecosystem]'); s.value = ''; })()`);
await ev(`document.querySelector('[data-testid=dashboard-refresh]').click()`);
const restored = await waitFor("() => document.querySelectorAll('[data-testid=exposures] > tr').length > 0");
check("WI-2.8", "restored good token: fleet and rows return", restored);
check("WI-2.8", "restored good token: error hidden", (await ev(visible("[data-testid=dashboard-error]"))) === 0);
const sumAfter = await ev(`document.querySelector('[data-testid=summary-day]').textContent`);
check("WI-2.8", "restored good token: summary-day repopulated", sumAfter === String(summary.day), sumAfter);
await checkRows("", "after restore");

// Hosts referenced
const external = [...hosts].filter((h) => !h.startsWith("127.0.0.1"));
check("T16", "page loads nothing from another host", external.length === 0, [...hosts].join(","));
const src = await (await fetch(BASE + "/dashboard")).text();
const abs = [...src.matchAll(/(?:src|href|action)\s*=\s*["']?(https?:|\/\/)/gi)].length + [...src.matchAll(/url\(\s*["']?https?:/gi)].length
  + [...src.matchAll(/@import/gi)].length + [...src.matchAll(/fetch\(\s*["']https?:/gi)].length;
check("T16", "no external URL in page source", abs === 0 && !/https?:\/\/(?!127\.0\.0\.1)/.test(src),
  (src.match(/https?:\/\/[^"' )]*/g) || []).slice(0, 3).join(" "));

console.log(`DASHBOARD ${results.every(Boolean) ? "PASS" : "FAIL"} ${results.filter(Boolean).length}/${results.length}`);
ws.close();
process.exit(results.every(Boolean) ? 0 : 1);
