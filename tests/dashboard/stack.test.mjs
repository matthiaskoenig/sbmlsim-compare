// The stack of a run in the dashboard: the rows of the published run, the user agents, nothing
// for a run published before the stack.
//
//   node --test --test-force-exit 'tests/dashboard/*.test.mjs'

import assert from "node:assert/strict";
import { test } from "node:test";

import { stackHtml } from "../../docs/dashboard/stack.js";

test("the stack is the rows of the run with the user agents", () => {
  const html = stackHtml({
    schema: "stack/1",
    rows: [
      ["CPU", "AMD EPYC 7763 64-Core Processor"],
      ["sbmlsim-core, WebAssembly, Chromium", "0.93.0; npm sbmlsim-core 0.93.0, Chromium 160 (V8 16.0) <b>"],
    ],
    user_agents: ["Mozilla/5.0 HeadlessChrome/160"],
  });
  assert.match(html, /<h3>Stack<\/h3>/);
  assert.match(html, /<dt>CPU<\/dt><dd>AMD EPYC 7763 64-Core Processor<\/dd>/);
  assert.match(html, /Chromium 160 \(V8 16\.0\) &lt;b&gt;/);
  assert.match(html, /<code>Mozilla\/5\.0 HeadlessChrome\/160<\/code>/);
});

test("a run without a stack shows none", () => {
  assert.equal(stackHtml(undefined), "");
  assert.equal(stackHtml({ schema: "stack/1", rows: [] }), "");
  assert.equal(stackHtml({ schema: "stack/2", rows: [["a", "b"]] }), "");
});
