import { engineColor, formatSeconds } from "./data.js";
import { DEFAULT_REFERENCE, NATIVE_REFERENCE, seriesKey, seriesLabel, taskKey, timeOf } from "./timings.js";
import { comparePeers, medianInterval, roundSpread } from "./statistics.js";

const html = value => String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const positive = value => Number.isFinite(value) && value > 0;
const confidenceRatio = value => positive(value) ? `${Number(value.toPrecision(4))}×` : "-";
const interval = (values, format = confidenceRatio) => values?.every(positive) ? `${format(values[0])} to ${format(values[1])}` : "unavailable";

/** A timing is comparable only when its available numerical checks passed. */
export function checkedTiming(row, core = false) {
  if (row.code !== "ok" || row.reference_passed === false || row.python_passed === false) return false;
  if (row.path !== "python" && row.python_passed !== true) return false;
  if (!core && row.core_passed !== true) return false;
  return core || row.engine !== "opencor" || row.opencor_timed_equivalent === true;
}

/** Match one workload at a time; the inference reference is always the Core of this mode. */
export function coreComparison(rows, phase, mode, groups) {
  const reference = mode === "native" ? NATIVE_REFERENCE : DEFAULT_REFERENCE;
  const peers = groups.filter(group => group !== reference);
  const base = new Map();
  const ambiguous = new Set();
  for (const row of rows) {
    if (seriesKey(row.engine, row.path) !== reference || !checkedTiming(row, true)) continue;
    const seconds = timeOf(row, phase);
    if (!positive(seconds)) continue;
    const key = taskKey(row);
    if (base.has(key) && (base.get(key).seconds !== seconds || base.get(key).row.cluster !== row.cluster)) ambiguous.add(key);
    base.set(key, { row, seconds });
  }
  const pairs = [];
  const excluded = new Map(peers.map(peer => [peer, 0]));
  for (const row of rows) {
    const peer = seriesKey(row.engine, row.path);
    if (!excluded.has(peer)) continue;
    const seconds = timeOf(row, phase);
    if (!positive(seconds)) continue;
    const task = taskKey(row);
    const core = base.get(task);
    if (!core || ambiguous.has(task) || !checkedTiming(row)) {
      excluded.set(peer, excluded.get(peer) + 1);
      continue;
    }
    const cluster = row.cluster && row.cluster === core.row.cluster ? row.cluster : null;
    pairs.push({ peer, task, cluster, peerTime: seconds, coreTime: core.seconds });
  }
  return { reference, available: base.size > ambiguous.size, excluded, results: comparePeers(pairs, peers) };
}

export function significance(result) {
  if (result.unknownClusters) return { kind: "neutral", text: "Source identity missing" };
  if (result.clusters < 6) return { kind: "neutral", text: "Too few source groups" };
  if (result.adjustedP == null || !result.ci?.every(positive)) return { kind: "neutral", text: "Inconclusive" };
  if (result.adjustedP < 0.05 && result.ci[0] > 1) return { kind: "good", text: "sbmlsim-core faster" };
  if (result.adjustedP < 0.05 && result.ci[1] < 1) return { kind: "serious", text: "Other engine faster" };
  return { kind: "neutral", text: "Inconclusive" };
}

export function pValue(value) {
  if (value == null) return "-";
  if (value < 1e-12) return "< 1e-12";
  return value < 0.001 ? value.toExponential(1) : Number(value.toPrecision(3)).toString();
}

/** Shared log scale: thick band is the middle half of source ratios, whisker is median CI. */
function glyph(result, limits, theme) {
  if (!positive(result.median)) return '<span class="na">No matched timing</span>';
  const x = value => 9 + 182 * (Math.log(value) - limits[0]) / (limits[1] - limits[0]);
  const color = engineColor(result.peer.split("/")[0], theme);
  const iqr = result.iqr?.every(positive) ? `<line class="uncertainty-iqr" x1="${x(result.iqr[0])}" x2="${x(result.iqr[1])}" y1="16" y2="16"/>` : "";
  const ci = result.ci?.every(positive) ? `<path class="uncertainty-ci" d="M${x(result.ci[0])} 10V22 M${x(result.ci[0])} 16H${x(result.ci[1])} M${x(result.ci[1])} 10V22"/>` : "";
  const label = `Median ${confidenceRatio(result.median)}; middle 50% ${interval(result.iqr)}; 95% confidence interval ${interval(result.ci)}`;
  return `<svg class="uncertainty-glyph" viewBox="0 0 200 32" role="img" aria-label="${html(label)}" style="color:${color}"><title>${html(label)}</title><line class="uncertainty-reference" x1="${x(1)}" x2="${x(1)}" y1="2" y2="30"/>${iqr}${ci}<circle cx="${x(result.median)}" cy="16" r="3" fill="currentColor"/></svg>`;
}

export function uncertaintyPanel(rows, phase, mode, groups, hidden = new Set(), theme = "light") {
  let comparison;
  try { comparison = coreComparison(rows, phase, mode, groups); }
  catch { return '<section class="t-stats uncertainty-panel"><h2 class="section-title">Confidence and spread</h2><p class="empty">Conflicting paired measurements prevent a statistical comparison.</p></section>'; }
  const {reference, results, excluded} = comparison;
  const core = seriesLabel(reference);
  const header = `<h2 class="section-title" id="t-uncertainty-heading">Confidence and spread <span class="count count-wrap">against ${html(core)}</span></h2>`;
  if (!comparison.available) return `<section class="t-stats uncertainty-panel" id="t-uncertainty">${header}<p class="empty">${html(core)} has no comparable timing for this phase.</p></section>`;
  const bounds = [1, ...results.flatMap(r => [r.median, ...(r.iqr ?? []), ...(r.ci ?? [])])].filter(positive).map(Math.log);
  let limits = [Math.min(...bounds), Math.max(...bounds)];
  if (limits[1] - limits[0] < Math.log(1.5)) limits = [limits[0] - Math.log(1.5), limits[1] + Math.log(1.5)];
  const pad = (limits[1] - limits[0]) * 0.03;
  limits = [limits[0] - pad, limits[1] + pad];
  const body = results.filter(r => !hidden.has(r.peer)).map(r => {
    const decision = significance(r);
    const omitted = excluded.get(r.peer);
    const sources = r.unknownClusters ? "Source grouping incomplete" : `${r.clusters.toLocaleString("en")} source groups`;
    return `<tr><th scope="row">${html(seriesLabel(r.peer))}</th><td class="num">${r.tasks.toLocaleString("en")}<span class="sub">${sources}${omitted ? ` · ${omitted.toLocaleString("en")} excluded` : ""}</span></td><td class="num">${html(confidenceRatio(r.median))}<span class="sub">95% CI: ${html(interval(r.ci))}</span></td><td>${glyph(r, limits, theme)}<span class="sub">IQR: ${html(interval(r.iqr))}</span></td><td class="num mono">${html(pValue(r.adjustedP))}</td><td><span class="uncertainty-result ${decision.kind}">${html(decision.text)}</span></td></tr>`;
  }).join("");
  return `<section class="t-stats uncertainty-panel" id="t-uncertainty" aria-labelledby="t-uncertainty-heading">${header}
    <p class="fig-sub">Other engine time ÷ sbmlsim-core time on matched, accuracy-checked tasks. Above 1× favors sbmlsim-core. For the observed run timings, the thick band shows spread across model sources and the whisker shows a 95% interval for their median ratio. Hosted Python runs measure OpenCOR and AMICI in separate jobs. Hardware and load differences can affect their ratios even when the adjusted p-value is small.</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Statistical comparisons with sbmlsim-core"><table class="table compact uncertainty-table"><thead><tr><th scope="col">Engine and path</th><th scope="col" class="num">Matched tasks</th><th scope="col" class="num">Median ratio and 95% CI</th><th scope="col">Across-model spread</th><th scope="col" class="num">p, Holm adjusted</th><th scope="col">Conclusion</th></tr></thead><tbody>${body || '<tr><td colspan="6" class="empty">Show an engine to see its comparison.</td></tr>'}</tbody></table></div>
    <details class="more uncertainty-methods"><summary>How to read these intervals and tests</summary><p>Each input-source group has equal weight; reused or overlapping SBML inputs share a group. Task ratios are combined on a log scale before the source medians are compared. The IQR is the middle 50% of source ratios. The interval estimates their population median, assuming independent source groups. For a fixed collection it describes generalization across model sources, not measurement noise in a single simulation.</p><p>The two-sided exact sign test compares the directions of non-tied source ratios with equal win probabilities. Holm correction covers every peer in this mode and phase, including hidden engines. A faster conclusion requires adjusted p &lt; 0.05 and the pointwise 95% interval entirely on the same side of 1×. At least six source groups and verified source identity are required; inconclusive does not mean equal.</p><p>Failed numerical checks, missing Core references and OpenCOR weights that are unequal or undocumented are excluded. Recorded timing-round spreads appear in model details; a call count is never treated as additional independent observations. <a href="https://itl.nist.gov/div898/software/dataplot/refman1/auxillar/signtest.htm" target="_blank" rel="noopener noreferrer">Sign test</a> · <a href="https://www.stat.umn.edu/geyer/5102/examp/sign.html" target="_blank" rel="noopener noreferrer">Median interval</a> · <a href="https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html" target="_blank" rel="noopener noreferrer">Holm correction</a></p></details></section>`;
}

/** Repeat spread of recorded round medians, never of the unrecorded calls inside a round. */
export function timingSpread(timing) {
  const samples = timing.rounds ?? [];
  const spread = roundSpread(samples);
  if (!spread.count) return "";
  if (spread.count === 1) return '<span class="sub round-spread">Single observation; repeat uncertainty unavailable.</span>';
  const ci = medianInterval(samples);
  return `<span class="sub round-spread">${spread.count} recorded round medians${Number.isInteger(timing.calls) ? ` · ${timing.calls} calls per round` : ""}<br>IQR: ${html(interval(spread.iqr, formatSeconds))} · range: ${html(interval(spread.range, formatSeconds))}${ci ? `<br>95% median CI, assuming independent rounds: ${html(interval(ci, formatSeconds))}` : '<br>95% median CI needs at least six independent rounds.'}</span>`;
}
