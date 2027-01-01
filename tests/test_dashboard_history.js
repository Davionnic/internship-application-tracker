// Run with node --test tests/test_dashboard_history.js. No browser dependency.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

class Element {
  constructor(tagName) {
    this.tagName = tagName;
    this.children = [];
    this.attrs = {};
    this.listeners = {};
    this.text = "";
    this.open = false;
  }
  set textContent(value) {
    this.text = String(value);
    this.children = [];
  }
  get textContent() {
    return this.text + this.children.map((child) => child.textContent).join("");
  }
  appendChild(node) { this.children.push(node); }
  replaceChildren() { this.children = []; this.text = ""; }
  setAttribute(key, value) { this.attrs[key] = value; }
  addEventListener(event, handler) { this.listeners[event] = handler; }
  async toggle(open) {
    this.open = open;
    await this.listeners.toggle();
  }
}

function loadHistory(fetch) {
  const html = fs.readFileSync(path.join(__dirname, "../app/static/dashboard.html"), "utf8");
  const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
  // Only suppress automatic initial dashboard network loading. Execute the
  // actual statusHistory and getJSON functions, backed by the tiny DOM double.
  const context = vm.createContext({
    document: { createElement: (tag) => new Element(tag) },
    fetch,
  });
  vm.runInContext(script.replace(/\bload\(\);\s*$/, ""), context);
  return vm.runInContext("statusHistory(42)", context);
}

test("opening history loads the correct application and renders ordered transitions", async () => {
  const requests = [];
  const details = loadHistory(async (url) => {
    requests.push(url);
    return { ok: true, json: async () => [
      { previous_status: null, status: "applied", changed_at: "2026-12-31 01:00:00" },
      { previous_status: "applied", status: "interview", changed_at: "2026-12-31 02:00:00" },
    ] };
  });
  assert.deepEqual(requests, []);
  await details.toggle(true);
  assert.deepEqual(requests, ["/applications/42/history"]);
  const content = details.children[1];
  assert.equal(content.attrs["aria-live"], "polite");
  assert.equal(content.children[0].tagName, "ol");
  assert.deepEqual(content.children[0].children.map((item) => item.textContent), [
    "Created: applied2026-12-31 01:00:00 UTC",
    "applied -> interview2026-12-31 02:00:00 UTC",
  ]);
});

test("failed requests can be retried and empty history has a clear message", async () => {
  let calls = 0;
  const details = loadHistory(async () => {
    calls += 1;
    if (calls === 1) return { ok: false, status: 500 };
    return { ok: true, json: async () => [] };
  });
  const content = details.children[1];
  await details.toggle(true);
  assert.match(content.textContent, /Close and reopen to retry/);
  await details.toggle(false);
  await details.toggle(true);
  assert.match(content.textContent, /No recorded changes yet/);
  assert.equal(calls, 2);
});

test("closing and reopening ignores the stale first response", async () => {
  const resolvers = [];
  const details = loadHistory(() => new Promise((resolve) => resolvers.push(resolve)));
  const first = details.toggle(true);
  await details.toggle(false);
  const second = details.toggle(true);
  resolvers[1]({ ok: true, json: async () => [] });
  await second;
  resolvers[0]({ ok: true, json: async () => [
    { previous_status: null, status: "applied", changed_at: "old" },
  ] });
  await first;
  assert.match(details.children[1].textContent, /No recorded changes yet/);
});
