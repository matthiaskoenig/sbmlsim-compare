// The stack a run was measured on, as the published run carries it (`stack` of `run.json`,
// `stack/1` of `sbmlsim_compare.stack`): the machine, Python with its packages and every engine
// and path with the build it ran, among them the browser and Node of the WebAssembly paths with
// their version of V8. The rows are the rows of the table "The stack" of the page of the
// benchmark, so the page and the dashboard say the same.

/** The text of a value in HTML. */
function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

/** The block of the stack of a run, empty for a run published before the stack. */
export function stackHtml(stack) {
  if (!stack || stack.schema !== "stack/1" || !Array.isArray(stack.rows) || !stack.rows.length) return "";
  const rows = stack.rows.map(([label, value]) => `<dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd>`).join("");
  const agents = (stack.user_agents ?? [])
    .map((agent) => `<li><code>${escapeHtml(agent)}</code></li>`)
    .join("");
  return `<div class="stack"><h3>Stack</h3><dl>${rows}</dl>${
    agents ? `<p class="figure-caption">User agents of the WebAssembly paths:</p><ul class="user-agents">${agents}</ul>` : ""
  }<p class="figure-caption"><a href="../benchmarks/#the-stack">The stack</a> is read from the measurements of the run.</p></div>`;
}
