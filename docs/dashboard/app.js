// The results dashboard: reads the published results of the runs (`../results/`) and
// shows them as filters, sortable tables, the detail of a model with its time courses and the
// history of the runs. Plain ES modules, no build step; the figures are drawn by the renderer
// of sbmlsim-core (`vendor/sbmlsim-core`), the state of a view is its URL.

import { attachFigure } from "./vendor/sbmlsim-core/figure.mjs";
import { loadPlot } from "./vendor/sbmlsim-core/plot.mjs";
import {
  DEFAULT_STATE,
  ENGINE_MARKERS,
  PATHS_FILTERS,
  TABS,
  TIMING_PHASE_ORDER,
  TIMING_SCALES,
  BENCHMARK_RUN,
  KIND_LABELS,
  corpusFilter,
  cpuText,
  datasetLabel,
  defaultRun,
  elsewhere,
  engineColor,
  engineName,
  modelBackendLabel,
  coreBackendNote,
  lineLabel,
  filterRows,
  formatBytes,
  formatNumber,
  formatSeconds,
  historyRows,
  historySpec,
  indexProblems,
  kindOf,
  overview,
  pageOf,
  parseState,
  phasesOf,
  resultStyle,
  resultText,
  rowsOf,
  runOf,
  runProblems,
  sortDatasets,
  sortRows,
  stateToSearch,
  timecourseSpec,
  BENCHMARK_DEVELOP_RUN,
  CHANNEL_LABELS,
  benchmarkChannels,
  channelOf,
} from "./data.js";
import {
  ALL_CORPORA,
  PATH_FILTER_LABELS,
  PHASE_LABELS,
  SIZE_LABEL,
  bandHeight,
  datasetsForMode,
  chooseReference,
  compareSeries,
  comparePhase,
  distributionMarks,
  distributionSpec,
  distributions,
  formatRatio,
  hitDistribution,
  hitScatter,
  isNative,
  matchesPaths,
  modelSize,
  poolDatasets,
  RING_RADIUS,
  scatter,
  scatterMarks,
  scatterSpec,
  slopeText,
  swatchSvg,
  seriesKey,
  seriesLabel,
  seriesOf,
  taskKey,
  timeOf,
  timingExclusion,
  withPhases,
} from "./timings.js";
import { stackHtml } from "./stack.js";
import { timingSpread, uncertaintyPanel } from "./uncertainty.js";
import {
  SWEEP_BASELINE,
  scalingRows,
  sweepDatasets,
  sweepSeries,
  sweepSpec,
} from "./sweep.js";

/** Where the published results are, relative to the page. */
const RESULTS = new URL("../results/", document.baseURI);

/** The key of the theme the viewer chose. */
const THEME_KEY = "sbmlsim-compare-theme";

const $ = (selector) => document.querySelector(selector);

/** The text of a value for HTML, in an element or in an attribute with either quote. */
function escape(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/** The JSON of a URL; `null` for a file which is not there. */
async function fetchJson(url) {
  const response = await fetch(url, { cache: "no-cache" });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`${url}: ${response.status} ${response.statusText}`);
  return response.json();
}

// ------------------------------------------------------------------------------------------------
// the theme

/** The theme of the page now, `light` or `dark`. */
function currentTheme() {
  const chosen = document.documentElement.dataset.theme;
  if (chosen === "light" || chosen === "dark") return chosen;
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

/** The choice of the viewer, `system`, `light` or `dark`. */
function chosenTheme() {
  return document.documentElement.dataset.theme ?? "system";
}

const THEME_ORDER = ["system", "light", "dark"];
const THEME_LABELS = { system: "System", light: "Light", dark: "Dark" };
const THEME_ICONS = { system: "◐", light: "☀", dark: "☾" };

function showTheme() {
  const choice = chosenTheme();
  $("#theme-text").textContent = THEME_LABELS[choice];
  $("#theme-icon").textContent = THEME_ICONS[choice];
  $("#theme").setAttribute("aria-label", `Theme: ${THEME_LABELS[choice]}, change it`);
}

function setTheme(choice) {
  if (choice === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = choice;
  try {
    if (choice === "system") localStorage.removeItem(THEME_KEY);
    else localStorage.setItem(THEME_KEY, choice);
  } catch {
    // a page without storage keeps the choice until it is left
  }
  showTheme();
  // the swatches of the comparison carry the colours of the theme, so it is drawn again
  if (data.run && !state.model && state.tab === "timings") renderResults().catch(fail);
  else redrawFigures();
}

// ------------------------------------------------------------------------------------------------
// the figures

let plotPromise = null;

/** The renderer of the figures, loaded once. */
function renderer() {
  plotPromise ??= loadPlot(new URL("./vendor/sbmlsim-core/plot.wasm", import.meta.url));
  return plotPromise;
}

/** The figures on the page: their container, how they are built for a width and theme, and handle. */
const figures = new Set();

const resizer = new ResizeObserver((entries) => {
  for (const entry of entries) {
    const figure = [...figures].find((f) => f.container === entry.target);
    if (figure) scheduleDraw(figure);
  }
});

function innerWidth(container) {
  const style = getComputedStyle(container);
  return Math.floor(container.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight));
}

function scheduleDraw(figure) {
  if (figure.frame) return;
  figure.frame = requestAnimationFrame(() => {
    figure.frame = null;
    drawFigure(figure);
  });
}

async function drawFigure(figure) {
  const width = innerWidth(figure.container);
  const theme = currentTheme();
  if (width <= 0 || (figure.width === width && figure.theme === theme && figure.handle)) return;
  const spec = figure.build(width, theme);
  if (!spec) return;
  const plot = await renderer();
  if (!figures.has(figure)) return;
  figure.width = width;
  figure.theme = theme;
  const started = performance.now();
  if (figure.handle) {
    figure.handle.update(spec);
  } else {
    figure.container.querySelector(".figure-placeholder")?.remove();
    figure.handle = attachFigure(figure.container, plot, spec, figure.options.figure ?? {});
  }
  figure.options.drawn?.(plot, spec);
  // how long the renderer took, which the browser tests read
  figure.container.dataset.drawMs = (performance.now() - started).toFixed(1);
  figure.container.dataset.drawn = "";
}

/**
 * Draws a figure into a container and keeps it drawn for the width of the container and the
 * theme; `options.figure` are the options of `attachFigure`, `options.drawn(plot, spec)` is
 * called after every drawing.
 */
function showFigure(container, build, options = {}) {
  const figure = { container, build, options, handle: null, width: 0, theme: null, frame: null };
  figures.add(figure);
  resizer.observe(container);
  drawFigure(figure).catch((error) => {
    container.innerHTML = `<p class="figure-placeholder">The figure could not be drawn: ${escape(error.message)}</p>`;
  });
}

function disposeFigures() {
  for (const figure of figures) {
    resizer.unobserve(figure.container);
    if (figure.frame) cancelAnimationFrame(figure.frame);
    figure.handle?.dispose();
    figure.options.dispose?.();
  }
  figures.clear();
}

function redrawFigures() {
  for (const figure of figures) scheduleDraw(figure);
}

// ------------------------------------------------------------------------------------------------
// the data

const data = {
  index: null,
  runs: [],
  // the run shown, set by `selectRun` once its run.json was read and checked; every render
  // waits for it, so nothing reads a run before one is shown
  run: null,
  // the id of a run the URL names which the index does not list, shown with a note
  unknownRun: null,
  summaries: new Map(),
  // the phases of the comparison of every dataset of a run, by `<run>/<dataset>` (`withPhases`)
  phases: new Map(),
  // what the simulations of a dataset were measured with, published by `publish._measured_block`
  measured: new Map(),
  rows: [],
};

/** The rows of a summary with the phases of the comparison, which are kept in `data.phases`. */
function readSummary(run, dataset, content) {
  const rows = rowsOf(content);
  data.phases.set(`${run}/${dataset}`, withPhases(rows, content));
  if (content.measured) data.measured.set(`${run}/${dataset}`, content.measured);
  return rows;
}

let state = parseState(location.search);

/** The summary of a dataset of a run, fetched once. */
async function summary(run, dataset) {
  const key = `${run}/${dataset}`;
  if (!data.summaries.has(key)) {
    data.summaries.set(
      key,
      fetchJson(new URL(`runs/${run}/summary/${dataset}.json`, RESULTS)).then((s) => (s ? readSummary(run, dataset, s) : [])),
    );
  }
  return data.summaries.get(key);
}

/** The rows of the datasets of the run of the state. */
async function rowsOfState() {
  const datasets = data.run.datasets.map((d) => d.id).filter((id) => !corpusFilter(state) || id === corpusFilter(state));
  const parts = await Promise.all(datasets.map((id) => summary(data.run.id, id)));
  return parts.flat();
}

// ------------------------------------------------------------------------------------------------
// the URL

function writeUrl(push = false) {
  const url = `${location.pathname}${stateToSearch(state)}${location.hash}`;
  if (push) history.pushState(null, "", url);
  else history.replaceState(null, "", url);
}

// ------------------------------------------------------------------------------------------------
// the run

function runLabel(run) {
  const id = run.id.slice(11);
  const channel = channelOf(run);
  const kind = channel === null ? "" : channel === "develop" ? " · benchmark, development heads" : " · benchmark";
  return `${run.created.slice(0, 16).replace("T", " ")} UTC · ${id}${kind}`;
}

/**
 * The choice between the latest run of the benchmark on the releases of the engines and the one on
 * the heads of their development branches, beside a run of the benchmark when both are published.
 */
function renderChannels() {
  const element = $("#channels");
  const entries = benchmarkChannels(data.runs, data.indexEntry ?? data.run);
  if (entries.length < 2) {
    element.hidden = true;
    element.innerHTML = "";
    return;
  }
  const own = channelOf(data.run);
  element.hidden = false;
  element.innerHTML = `<span class="field-label" id="channels-label">Engines</span><div class="segmented" role="group" aria-labelledby="channels-label">${entries
    .map(
      ({ channel, run }) =>
        `<button type="button" class="segment" data-channel-run="${escape(run.id)}" aria-pressed="${channel === own}">${escape(CHANNEL_LABELS[channel])}</button>`,
    )
    .join("")}</div>`;
}

function renderRuns() {
  const select = $("#run");
  select.innerHTML = data.runs.map((run) => `<option value="${escape(run.id)}">${escape(runLabel(run))}</option>`).join("");
  select.value = data.run.id;
  select.disabled = data.runs.length < 2;
}

/** The heading of a kind of run. */
const RUN_HEADINGS = { corpora: "Runs of the corpora", benchmark: "Speed benchmarks of the benchmark machine" };

function renderRunMeta() {
  const run = data.run;
  $("#run-heading").textContent = RUN_HEADINGS[run.kind === "benchmark" ? "benchmark" : "corpora"];
  const parts = [
    ...(channelOf(run) === "develop"
      ? ["On the heads of the development branches of the engines"]
      : channelOf(run) === "release"
        ? ["On the releases of the engines"]
        : []),
    `Measured ${escape(run.measured.first.slice(0, 16).replace("T", " "))} to ${escape(run.measured.last.slice(0, 16).replace("T", " "))} UTC`,
  ];
  if (run.commit) {
    parts.push(
      `sbmlsim-compare <a href="https://github.com/matthiaskoenig/sbmlsim-compare/commit/${escape(run.commit)}"><code>${escape(run.commit.slice(0, 8))}</code></a>`,
    );
  }
  if (run.run_url) parts.push(`<a href="${escape(run.run_url)}">workflow run</a>`);
  if (run.trigger) parts.push(escape(run.trigger.replaceAll("_", " ")));
  parts.push(`${escape(formatBytes(run.bytes))} published`);
  $("#run-meta").innerHTML = parts.join('<span class="sep" aria-hidden="true">·</span>');

  // what this run does not measure and another one does, e.g. the native paths and the sweep
  // over the output times of the benchmark machine beside a run of the corpora: the view
  // without a choice is a run of the corpora, which has neither, so a reader would never
  // learn that either is published
  const others = elsewhere(data.runs, data.indexEntry ?? run);
  const note = $("#run-elsewhere");
  note.hidden = others.length === 0;
  if (others.length) {
    const what = others.map((e) => escape(e.what));
    const named = what.length > 1 ? `${what.slice(0, -1).join(", ")} and ${what.at(-1)}` : what[0];
    const links = [...new Map(others.map((e) => [e.run.id, e.run])).values()].map(
      (r) =>
        `<a href="#" data-run="${escape(r.id)}" title="${escape(runLabel(r))}">Show that run →</a>`,
    );
    note.innerHTML = `<strong>${named.charAt(0).toUpperCase()}${named.slice(1)}</strong> ${
      others.length > 1 ? "are" : "is"
    } measured on the benchmark machine, not in this run: ${links.join(" ")}`;
  } else {
    note.innerHTML = "";
  }

  const engines = run.engines
    .map((e) => `<dt>${escape(engineName(e.engine))} (${escape(e.path)})</dt><dd>${escape(e.versions.join(", "))}</dd>`)
    .join("");
  const corpora = run.datasets
    .map((d) => `<dt>${escape(datasetLabel(d.id))}</dt><dd>${escape(d.version)} · ${d.models} models</dd>`)
    .join("");
  const packages = Object.entries(run.packages)
    .map(([name, versions]) => `<dt>${escape(name)}</dt><dd>${escape(versions.join(", "))}</dd>`)
    .join("");
  const machines = run.machines
    .map(
      (m) =>
        `<dt>${escape(m.system)} ${escape(m.architecture)}</dt><dd>${escape(cpuText(m))}, ${m.cpus} CPUs${m.affinity ? `, pinned to ${escape(m.affinity)}` : ""}, ${escape(m.libc ?? "")} ${escape(m.release ?? "")} (${m.measurements} measurements)</dd>`,
    )
    .join("");
  $("#versions-body").innerHTML = `
    <div><h3>Engines</h3><dl>${engines}</dl></div>
    <div><h3>Corpora</h3><dl>${corpora}</dl></div>
    <div><h3>Packages</h3><dl>${packages}<dt>python</dt><dd>${escape(run.python.join(", "))}</dd></dl></div>
    <div><h3>Machines</h3><dl>${machines}</dl>
      <p class="figure-caption">Time courses thinned at ${run.thinning.tolerance} of the span of the axes of a plot, stored in steps of at most ${run.thinning.resolution} of it.</p></div>
    ${stackHtml(run.stack)}`;
}

function renderNotes() {
  if (!data.run) return;
  const notes = [`<p class="note"><strong>Timings.</strong> ${escape(data.run.notes.timings)}</p>`];
  if (data.run.notes.run) {
    notes.push(`<p class="note important"><strong>This run.</strong> ${escape(data.run.notes.run)}</p>`);
  }
  if (data.unknownRun) {
    notes.push(
      `<p class="note important"><strong>Run.</strong> The run <code>${escape(data.unknownRun)}</code> of the link is not published; the latest run is shown.</p>`,
    );
  }
  if (data.indexEntry && data.indexEntry.models === false) {
    notes.push(
      '<p class="note important"><strong>Time courses.</strong> The models of this run are no longer published; its summaries are.</p>',
    );
  }
  $("#notes").innerHTML = notes.join("");
}

/** The note of a dataset, for the top of a panel, empty without one. */
function datasetNote(id) {
  const note = id ? data.notes.get(id) : null;
  return note ? `<p class="note panel-note"><strong>${escape(datasetLabel(id))}.</strong> ${escape(note)}</p>` : "";
}

/** The engines of the filter: every engine the run measured, the engine core first. */
function renderEngineOptions() {
  const select = $("#f-engine");
  const engines = [...new Set(data.run.engines.map((e) => e.engine))].sort((a, b) => compareSeries(`${a}/python`, `${b}/python`));
  if (state.engine && !engines.includes(state.engine)) engines.push(state.engine);
  select.innerHTML = '<option value="">All engines</option>' + engines.map((e) => `<option value="${escape(e)}">${escape(engineName(e))}</option>`).join("");
  select.value = state.engine;
}

function renderCorpusOptions() {
  const select = $("#f-corpus");
  const options = sortDatasets(data.run.datasets.map((d) => d.id));
  select.innerHTML =
    '<option value="">All corpora</option>' +
    options.map((id) => `<option value="${escape(id)}">${escape(datasetLabel(id))}</option>`).join("");
  if (state.corpus && state.corpus !== ALL_CORPORA && !options.includes(state.corpus)) state.corpus = "";
  select.value = corpusFilter(state);
}

function renderStatusOptions(rows) {
  const select = $("#f-status");
  const results = [...new Set(rows.map((r) => r.result))].filter((r) => r !== "pass").sort();
  if (state.status && !["pass", "fail", ...results].includes(state.status)) results.push(state.status);
  select.innerHTML =
    '<option value="">Every status</option><option value="pass">Passed</option><option value="fail">Not passed</option>' +
    (results.length
      ? `<optgroup label="Not passed">${results.map((r) => `<option value="${escape(r)}">${escape(resultText(r))}</option>`).join("")}</optgroup>`
      : "");
  select.value = state.status;
}

function syncControls() {
  $("#f-corpus").value = corpusFilter(state);
  $("#f-engine").value = state.engine;
  $("#f-path").value = state.path;
  $("#f-status").value = state.status;
  if ($("#f-q").value !== state.q) $("#f-q").value = state.q;
  $("#tab-sweep").hidden = !sweepOfRun().length;
  for (const tab of TABS) {
    const button = $(`#tab-${tab}`);
    const selected = state.tab === tab;
    button.setAttribute("aria-selected", String(selected));
    button.tabIndex = selected ? 0 : -1;
  }
  $("#panel").setAttribute("aria-labelledby", `tab-${state.tab}`);
}

function enableControls(enabled) {
  for (const id of ["#f-corpus", "#f-engine", "#f-path", "#f-status", "#f-q", "#f-reset"]) {
    $(id).disabled = !enabled;
  }
}

// ------------------------------------------------------------------------------------------------
// the tables

function badge(result) {
  const { symbol, tone } = resultStyle(result);
  return `<span class="badge tone-${tone}"><span class="symbol" aria-hidden="true">${symbol}</span>${escape(resultText(result))}</span>`;
}

function engineCell(engine) {
  return `<span class="engine-swatch" style="background:${engineColor(engine, currentTheme())}" aria-hidden="true"></span>${escape(engineName(engine))}`;
}

/**
 * A difference with a mark when its agreement failed, so a failure is not told by colour alone;
 * one the integration error of sbmlsim-core explains (`sensitive`) is marked as such and no failure.
 */
function difference(value, passed, sensitive = false) {
  const text = formatNumber(value);
  if (passed === false && sensitive) {
    return `${escape(text)} <span title="beyond the bound, within the integration error of sbmlsim-core" aria-label="within the integration error">≈</span>`;
  }
  if (passed === false) return `<span class="fail-text">${escape(text)} <span aria-label="failed">✕</span></span>`;
  return escape(text);
}

/** A multiple of a bound or of an error, e.g. `73.1×`, `-` without one. */
function errorText(value) {
  return value == null || !Number.isFinite(value) ? "-" : `${formatNumber(value)}×`;
}

function modelHref(row) {
  return stateToSearch({ ...state, model: { dataset: row.dataset, id: row.model }, page: 1 }) || "?";
}

function sortHeader(key, label, numeric = false) {
  const active = state.sort === key;
  const dir = active ? state.dir : null;
  const arrow = active ? (dir === "asc" ? "▲" : "▼") : "";
  const sort = active ? (dir === "asc" ? "ascending" : "descending") : "none";
  return `<th scope="col" class="${numeric ? "num" : ""}" aria-sort="${sort}"><button type="button" class="sort" data-sort="${escape(key)}">${escape(label)}<span class="arrow" aria-hidden="true">${arrow}</span></button></th>`;
}

function leadColumns(showDataset) {
  return [
    { key: "model", label: "Model" },
    { key: "engine", label: "Engine" },
    { key: "path", label: "Path" },
    { key: "result", label: "Result" },
    ...(showDataset ? [{ key: "dataset", label: "Corpus" }] : []),
  ];
}

function leadCells(row, showDataset) {
  return [
    `<td class="model"><a class="model-link" href="${escape(modelHref(row))}" data-dataset="${escape(row.dataset)}" data-model="${escape(row.model)}" title="${escape(row.model)}">${escape(row.model)}</a></td>`,
    `<td>${engineCell(row.engine)}</td>`,
    `<td>${escape(row.path)}</td>`,
    `<td>${badge(row.result)}</td>`,
    showDataset ? `<td>${escape(datasetLabel(row.dataset))}</td>` : "",
  ].join("");
}

/** The agreements the rows have, in the order of the columns. */
function agreementGroups(rows) {
  const groups = [
    { name: "core", label: "Against sbmlsim-core" },
    { name: "reference", label: "Against the reference" },
    { name: "python", label: "Against the Python path" },
  ];
  return groups.filter((g) => rows.some((r) => r[`${g.name}_passed`] != null));
}

function agreementTable(rows, all, showDataset) {
  const groups = agreementGroups(all);
  const lead = leadColumns(showDataset);
  const head1 = [
    ...lead.map(() => '<th scope="col"></th>'),
    ...groups.map((g) => `<th scope="colgroup" colspan="${g.name === "reference" || g.name === "python" ? 2 : 4}">${escape(g.label)}</th>`),
    '<th scope="col"></th>',
  ].join("");
  const head2 = [
    ...lead.map((c) => sortHeader(c.key, c.label)),
    ...groups.flatMap((g) => [
      sortHeader(`${g.name}_rel`, "max rel.", true),
      sortHeader(`${g.name}_abs`, "max abs.", true),
      ...(g.name === "core" ? [sortHeader("core_error", "core error", true), sortHeader("core_worst", "worst column")] : []),
    ]),
    sortHeader("message", "Message"),
  ].join("");
  const body = rows
    .map((row) => {
      const cells = groups.flatMap((g) => [
        `<td class="num">${difference(row[`${g.name}_rel`], row[`${g.name}_passed`], g.name === "core" && row.core_sensitive === true)}</td>`,
        `<td class="num">${escape(formatNumber(row[`${g.name}_abs`]))}</td>`,
        ...(g.name === "core"
          ? [`<td class="num" title="the integration error of sbmlsim-core over the bound of the agreement">${escape(errorText(row.core_error))}</td>`, `<td class="mono">${escape(row.core_worst ?? "-")}</td>`]
          : []),
      ]);
      return `<tr>${leadCells(row, showDataset)}${cells.join("")}<td class="message-short" title="${escape(row.message ?? "")}">${escape(row.message ?? "")}</td></tr>`;
    })
    .join("");
  const span = lead.length + groups.reduce((n, g) => n + (g.name === "core" ? 4 : 2), 0) + 1;
  return `<table class="table" id="table"><thead><tr class="group">${head1}</tr><tr>${head2}</tr></thead><tbody>${
    body || `<tr><td colspan="${span}" class="empty">No measurement matches the filters.</td></tr>`
  }</tbody></table>`;
}

/** A time relative to sbmlsim-core, e.g. `1.69×`, `-` without one. */
// ------------------------------------------------------------------------------------------------
// the comparison of the run times

/** A ratio with 3 significant digits and its sign of a multiple, `-` without one. */
function formatRelative(value) {
  if (value == null || !Number.isFinite(value)) return "-";
  return `${Number(value.toPrecision(3))}×`;
}

/** The results of rows as a short text, the most frequent first, e.g. `not read 35, time limit 2`. */
function resultsText(results) {
  return Object.entries(results)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([result, count]) => `${resultText(result)} ${count.toLocaleString("en")}`)
    .join(", ");
}

/** The marker of an engine and path as a symbol of the text, filled for Python, hollow for a native path. */
function seriesSymbol(group) {
  const [engine, path] = group.split("/");
  const type = ENGINE_MARKERS[engine]?.type ?? "circle";
  const filled = { circle: "●", square: "■", triangle: "▲", diamond: "◆" };
  const hollow = { circle: "○", square: "□", triangle: "△", diamond: "◇" };
  return (isNative(path) ? hollow : filled)[type] ?? "●";
}

function seriesName(group) {
  return `<span class="marker" style="color:${engineColor(group.split("/")[0], currentTheme())}" aria-hidden="true">${seriesSymbol(group)}</span>${escape(seriesLabel(group))}`;
}

/** The datasets of the run with timings: their rows with the phases and the engines and paths. */
async function timingDatasets() {
  const out = [];
  for (const dataset of sortDatasets(data.run.datasets.map((d) => d.id))) {
    const rows = await summary(data.run.id, dataset);
    const meta = data.phases.get(`${data.run.id}/${dataset}`);
    if (!rows.length || !meta) continue;
    if (!rows.some((r) => TIMING_PHASE_ORDER.some((p) => timeOf(r, p) != null))) continue;
    out.push({ id: dataset, rows, meta, groups: seriesOf(rows) });
  }
  return out;
}

/** The tooltip of a figure of the timings, in the style of the read-out of the renderer. */
function tooltipOf(container) {
  let tooltip = container.querySelector(":scope > .timing-tooltip");
  if (!tooltip) {
    tooltip = document.createElement("div");
    tooltip.className = "sbmlsim-tooltip timing-tooltip";
    tooltip.setAttribute("role", "status");
    tooltip.hidden = true;
    container.append(tooltip);
  }
  return tooltip;
}

function showTooltip(container, title, lines, event) {
  const tooltip = tooltipOf(container);
  tooltip.innerHTML = `<div class="sbmlsim-tooltip-label">${escape(title)}</div>${lines
    .map(([name, value]) => `<div class="sbmlsim-tooltip-row"><span class="sbmlsim-tooltip-name">${escape(name)}: </span>${escape(value)}</div>`)
    .join("")}`;
  tooltip.hidden = false;
  const box = container.getBoundingClientRect();
  const left = event.clientX - box.left - container.clientLeft;
  const top = event.clientY - box.top - container.clientTop;
  const width = tooltip.offsetWidth;
  const height = tooltip.offsetHeight;
  const x = left + 14 + width > container.clientWidth ? Math.max(0, left - 14 - width) : left + 14;
  const y = top - 14 - height >= 0 ? top - 14 - height : top + 14;
  tooltip.style.left = `${Math.round(x)}px`;
  tooltip.style.top = `${Math.round(y)}px`;
}

function hideTooltip(container) {
  const tooltip = container.querySelector(":scope > .timing-tooltip");
  if (tooltip) tooltip.hidden = true;
  container.classList.remove("timing-hit");
}

/**
 * The models the page highlights in every plot, by their tasks (`taskKey`): the selected one,
 * else the ones of a bin.
 */
const brushed = { models: new Set(), label: "" };

function highlighted() {
  if (brushed.models.size) return brushed.models;
  const task = selectedTask();
  return task ? new Set([task]) : new Set();
}

/**
 * The task of the selected model: `sel` of the URL is a model of the corpus shown, or of every
 * corpus together a task `<corpus>:<model>` (a model alone is its first corpus).
 */
function selectedTask() {
  const view = comparisonView;
  if (!state.sel || !view) return null;
  if (!view.pooled) return `${view.dataset}:${state.sel}`;
  if (view.tasks.has(state.sel)) return state.sel;
  const row = view.rows.find((r) => r.model === state.sel);
  return row ? taskKey(row) : null;
}

/** The `sel` of a model of the comparison: its task where every corpus is shown together. */
function selOf(item) {
  if (!item) return "";
  return comparisonView?.pooled ? item.task : item.model;
}

/**
 * The selection kept when the corpus changes: the model of a corpus stays selected in every
 * corpus together and the other way round, and is cleared in another corpus.
 */
function carriedSelection(corpus) {
  const task = selectedTask();
  if (!task) return "";
  const at = task.indexOf(":");
  const dataset = task.slice(0, at);
  if (corpus === ALL_CORPORA) return comparisonView.poolMembers.includes(dataset) ? task : "";
  return corpus === dataset ? task.slice(at + 1) : "";
}

/** The rings of a figure above which they are drawn smaller, without a halo. */
const MANY_RINGS = 40;

/** Rings the highlighted models in every figure of the timings, without drawing a figure again. */
function redrawTimings() {
  for (const figure of figures) figure.options.marked?.();
}

/**
 * Draws a figure of the timings and makes it explorable: the pointer reads out a model or a bin,
 * a click on a model selects it in every plot and a click on a bin highlights its models.
 */
function showTimingFigure(container, build, hit, describe, select, marks) {
  let geometry = null;
  // the rings of the highlighted models, an SVG over the one of the renderer in its coordinates
  let overlay = null;
  const marked = () => {
    const svg = container.querySelector(":scope > svg:not(.timing-marks)");
    if (!geometry || !svg) return;
    const rings = marks(geometry, highlighted());
    if (!overlay) {
      overlay = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      overlay.setAttribute("class", "timing-marks");
      overlay.setAttribute("aria-hidden", "true");
    }
    if (overlay.parentNode !== container || overlay !== container.lastElementChild) container.append(overlay);
    overlay.setAttribute("viewBox", `0 0 ${geometry.width} ${geometry.height}`);
    // an SVG has no offsets: its box relative to the padding box of the container
    const box = container.getBoundingClientRect();
    const at = svg.getBoundingClientRect();
    overlay.style.left = `${at.left - box.left - container.clientLeft}px`;
    overlay.style.top = `${at.top - box.top - container.clientTop}px`;
    overlay.style.width = `${at.width}px`;
    overlay.style.height = `${at.height}px`;
    // a ring on a halo of the surface, which keeps it apart from the points beneath it; the many
    // models of a bin smaller rings, which leave the points beneath them visible
    const many = rings.length > MANY_RINGS;
    overlay.classList.toggle("many", many);
    const radius = many ? RING_RADIUS - 2 : RING_RADIUS;
    overlay.innerHTML = rings
      .map((r) => {
        const at = `cx="${r.x.toFixed(2)}" cy="${r.y.toFixed(2)}" r="${radius}"`;
        return `<circle class="halo" ${at}/><circle class="ring" ${at}/>`;
      })
      .join("");
    container.dataset.marks = String(rings.length);
  };
  const at = (event) => {
    const svg = container.querySelector(":scope > svg:not(.timing-marks)");
    if (!geometry || !svg) return null;
    const rect = svg.getBoundingClientRect();
    const x = ((event.clientX - rect.left) * geometry.width) / rect.width;
    const y = ((event.clientY - rect.top) * geometry.height) / rect.height;
    return hit(geometry, x, y);
  };
  let frame = null;
  const move = (event) => {
    if (frame) cancelAnimationFrame(frame);
    const where = { clientX: event.clientX, clientY: event.clientY };
    frame = requestAnimationFrame(() => {
      frame = null;
      const found = at(where);
      if (!found) return hideTooltip(container);
      container.classList.add("timing-hit");
      const { title, lines } = describe(found);
      showTooltip(container, title, lines, where);
    });
  };
  const leave = () => hideTooltip(container);
  const click = (event) => {
    const found = at(event);
    select(found);
  };
  container.addEventListener("pointermove", move);
  container.addEventListener("pointerleave", leave);
  container.addEventListener("click", click);
  showFigure(container, build, {
    figure: { readout: false, select: false, toggle: false },
    marked,
    drawn: (renderer, spec) => {
      geometry = renderer.geometry(spec);
      // the names of the bands in the colour of their engine, which the style of the page would
      // otherwise give the colour of the text
      for (const group of container.querySelectorAll('[data-element^="tlabel/"]')) {
        const color = engineColor(group.dataset.element.slice("tlabel/".length).split("/")[0], currentTheme());
        for (const text of group.querySelectorAll("text")) text.style.fill = color;
      }
      hideTooltip(container);
      marked();
    },
    dispose: () => {
      if (frame) cancelAnimationFrame(frame);
      container.removeEventListener("pointermove", move);
      container.removeEventListener("pointerleave", leave);
      container.removeEventListener("click", click);
    },
  });
}

/** Selects a model (an item of a comparison) in every plot (`sel` of the URL), or clears the selection for `null`. */
function selectModel(item) {
  const wasBrushed = brushed.models.size > 0;
  brushed.models = new Set();
  brushed.label = "";
  const sel = selOf(item);
  if (sel === state.sel && !wasBrushed) return;
  state = { ...state, sel };
  writeUrl();
  renderSelection();
  redrawTimings();
}

/** Highlights the models of a bin of a distribution in every plot, by their tasks. */
function brushModels(tasks, label) {
  brushed.models = new Set(tasks);
  brushed.label = label;
  renderSelection();
  redrawTimings();
}

/** The current comparison, which the selection card and the figures read. */
let comparisonView = null;

/** The card of the selected model: its times in every phase per engine and path, and their ratios. */
function renderSelection() {
  const element = $("#t-selected");
  if (!element || !comparisonView) return;
  const { rows, groups, reference, definitions, pooled } = comparisonView;
  if (brushed.models.size) {
    element.hidden = false;
    element.innerHTML = `<div class="selected-head"><p><strong>${brushed.models.size.toLocaleString("en")} ${brushed.models.size === 1 ? "model" : "models"}</strong> highlighted: ${escape(brushed.label)}</p><button type="button" class="button" data-clear-selection>Clear</button></div>`;
    return;
  }
  const task = selectedTask();
  const of = task ? rows.filter((r) => taskKey(r) === task) : [];
  const model = of[0]?.model;
  const dataset = of[0]?.dataset;
  if (!model || !of.length) {
    element.hidden = true;
    element.innerHTML = "";
    return;
  }
  const byGroup = new Map(of.map((r) => [seriesKey(r.engine, r.path), r]));
  const base = byGroup.get(reference);
  const size = modelSize(of[0].size);
  const cell = (group, phase) => {
    const definition = definitions[group]?.[phase];
    if (!definition || definition.not) return `<td class="num na">${definition?.not === "separable" ? "not separable" : "not measured"}</td>`;
    const row = byGroup.get(group);
    const t = row ? timeOf(row, phase) : null;
    if (t == null) return `<td class="num">-</td>`;
    const b = base && !timingExclusion(base) && !timingExclusion(row) ? timeOf(base, phase) : null;
    const ratio = b && group !== reference ? ` <span class="ratio">${escape(formatRelative(t / b))}</span>` : "";
    return `<td class="num">${escape(formatSeconds(t))}${ratio}</td>`;
  };
  const body = groups
    .filter((g) => byGroup.has(g))
    .map((g) => `<tr><td>${seriesName(g)}${g === reference ? ' <span class="count">reference</span>' : ""}</td>${TIMING_PHASE_ORDER.map((p) => cell(g, p)).join("")}<td>${badge(byGroup.get(g).result)}</td></tr>`)
    .join("");
  const href = stateToSearch({ ...state, model: { dataset, id: model } }) || "?";
  element.hidden = false;
  element.innerHTML = `<div class="selected-head">
      <p><span class="count">Selected model</span> <strong class="mono">${escape(model)}</strong>${pooled ? ` <span class="count">in ${escape(datasetLabel(dataset))}</span>` : ""}${size ? ` <span class="count">${size.toLocaleString("en")} ${escape(SIZE_LABEL)}</span>` : ""}</p>
      <div class="selected-actions"><a class="button button-link model-link-detail" href="${escape(href)}" data-dataset="${escape(dataset)}" data-model="${escape(model)}">Time courses and agreement →</a><button type="button" class="button" data-clear-selection aria-label="Clear the selection">Clear</button></div>
    </div>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Times of the selected model">
      <table class="table compact"><thead><tr><th scope="col">Engine and path</th>${TIMING_PHASE_ORDER.map((p) => `<th scope="col" class="num">${escape(PHASE_LABELS[p])}</th>`).join("")}<th scope="col">Result</th></tr></thead><tbody>${body}</tbody></table>
    </div>`;
}

/** The read-out of a hit of a distribution. */
function describeDistribution(found, view) {
  const ref = seriesLabel(view.reference);
  if (found.kind === "point") {
    const { item, band } = found;
    return {
      title: item.model,
      lines: [
        ...(view.pooled ? [["corpus", datasetLabel(item.dataset)]] : []),
        ["engine and path", seriesLabel(band.group)],
        [PHASE_LABELS[view.phase], formatSeconds(item.seconds)],
        [`÷ ${ref}`, formatRelative(item.ratio)],
        [ref, formatSeconds(item.seconds / item.ratio)],
        ...(item.size ? [[SIZE_LABEL, item.size.toLocaleString("en")]] : []),
      ],
    };
  }
  if (found.kind === "box") {
    const { band } = found;
    const { q1, median, q3, low, high, outliers } = band.box;
    return {
      title: seriesLabel(band.group),
      lines: [
        ["median", formatRatio(median)],
        ["quartiles", `${formatRatio(q1)} to ${formatRatio(q3)}`],
        ["whiskers", `${formatRatio(low)} to ${formatRatio(high)}`],
        ["outliers", `${outliers.length.toLocaleString("en")} of ${band.ratioItems.length.toLocaleString("en")} models`],
        ["click", "highlight the models of the box"],
      ],
    };
  }
  const { band, bin } = found;
  const low = 10 ** view.distribution.edges[bin];
  const high = 10 ** view.distribution.edges[bin + 1];
  const members = band.members[bin];
  const names = members.slice(0, 5).map((i) => i.model).join(", ");
  return {
    title: seriesLabel(band.group),
    lines: [
      [`÷ ${ref}`, `${formatRatio(low)} to ${formatRatio(high)}`],
      ["models", `${members.length.toLocaleString("en")} (${((100 * members.length) / band.ratioItems.length).toFixed(1)} %)`],
      ...(view.pooled ? [["corpora", corpusCounts(members)]] : []),
      ["e.g.", `${names}${members.length > 5 ? ", …" : ""}`],
      ["click", "highlight them in every plot"],
    ],
  };
}

/** The models of a bin per corpus, the most first, e.g. `BioModels 12, SBML Test Suite 3`. */
function corpusCounts(items) {
  const counts = new Map();
  for (const item of items) counts.set(item.dataset, (counts.get(item.dataset) ?? 0) + 1);
  const sorted = [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const shown = sorted.slice(0, 3).map(([d, n]) => `${datasetLabel(d)} ${n.toLocaleString("en")}`);
  return `${shown.join(", ")}${sorted.length > 3 ? `, ${sorted.length - 3} more` : ""}`;
}

/** The read-out of a point of a scatter plot. */
function describeScatter(found, view, model) {
  const { point, series } = found;
  const { item } = point;
  const lines = [
    ...(view.pooled ? [["corpus", datasetLabel(item.dataset)]] : []),
    ["engine and path", seriesLabel(series.group)],
    [PHASE_LABELS[view.phase], formatSeconds(item.seconds)],
  ];
  if (item.ratio != null && series.group !== view.reference) lines.push([`÷ ${seriesLabel(view.reference)}`, formatRelative(item.ratio)]);
  if (model.scale === "overhead") lines.push(["Python ÷ native", formatRelative(point.y)]);
  lines.push([SIZE_LABEL, item.size.toLocaleString("en")], ["result", resultText(item.row.result)]);
  return { title: item.model, lines };
}

/** The labels of the scales of the scatter plots. */
const SCALE_LABELS = { seconds: "Seconds", relative: "÷ reference", overhead: "Python ÷ native" };

/**
 * A group of buttons, one of which is pressed. `unavailable` is a Set of the values which
 * have nothing to show, or a Map of each to the reason, which its button then carries where
 * it is: a greyed phase says why it is greyed without a reader having to look elsewhere.
 */
function segmented(name, label, values, current, labels, unavailable = new Set()) {
  return `<div class="segmented" role="group" aria-label="${escape(label)}">${values
    .map((v) => {
      const na = unavailable.has(v);
      const why =
        (typeof unavailable.get === "function" ? unavailable.get(v) : "") ||
        "no engine and path of the choice has a time of its own in this corpus";
      return `<button type="button" class="segment${na ? " is-na" : ""}" data-${name}="${escape(v)}" aria-pressed="${v === current}"${na ? ` title="${escape(labels[v])}: ${escape(why)}"` : ""}>${escape(labels[v])}</button>`;
    })
    .join("")}</div>`;
}

/** The figures of a phase, a distribution and a scatter plot, into their containers. */
function showPhaseFigures(view, comparison, distId, scatterId, compact) {
  const hidden = new Set(state.hide);
  const reference = seriesLabel(view.reference);
  const phaseLabel = PHASE_LABELS[comparison.phase];
  const distribution = distributions(comparison, hidden);
  const plotView = { ...view, phase: comparison.phase, distribution };
  const dist = document.getElementById(distId);
  if (dist) {
    if (!distribution) {
      dist.innerHTML = `<p class="figure-placeholder">${
        comparison.referenceAvailable
          ? "No other engine and path of the choice has a time of this phase on the models of the reference."
          : `${escape(reference)} has no time of this phase, so nothing is relative to it; choose another reference.`
      }</p>`;
    } else {
      showTimingFigure(
        dist,
        (width, theme) =>
          distributionSpec(distribution, width, theme, {
            compact,
            referenceLabel: reference,
            phaseLabel,
            height: width < 560 ? 0 : figureHeight(view, compact),
          }),
        (geometry, x, y) => hitDistribution(geometry, distribution, x, y),
        (found) => describeDistribution(found, plotView),
        (found) => {
          if (!found) return selectModel(null);
          if (found.kind === "point") return selectModel(found.item);
          if (found.kind === "box") {
            const { q1, q3 } = found.band.box;
            const within = found.band.ratioItems.filter((i) => i.ratio >= q1 && i.ratio <= q3);
            return brushModels(
              within.map((i) => i.task),
              `${seriesLabel(found.band.group)}, the middle half ${formatRatio(q1)} to ${formatRatio(q3)} of ${reference} (${phaseLabel.toLowerCase()})`,
            );
          }
          const members = found.band.members[found.bin];
          brushModels(
            members.map((i) => i.task),
            `${seriesLabel(found.band.group)}, ${formatRatio(10 ** distribution.edges[found.bin])} to ${formatRatio(10 ** distribution.edges[found.bin + 1])} of ${reference} (${phaseLabel.toLowerCase()})`,
          );
        },
        (geometry, highlight) => distributionMarks(geometry, distribution, highlight),
      );
    }
  }
  // Binding overhead pairs Python and native timings of the same engine and corpus task.
  let scatterComparison = comparison;
  if (state.timing === "overhead" && state.paths === "native") {
    const source = view.paired;
    const visibleEngines = new Set(view.shown.filter((g) => !hidden.has(g)).map((g) => g.split("/")[0]));
    const paired = source.groups.filter((g) => visibleEngines.has(g.split("/")[0]));
    scatterComparison = comparePhase(source.rows, source.meta.definitions, comparison.phase, {
      groups: paired, reference: view.reference, byDataset: source.meta.byDataset,
    });
  }
  const scatterModel = scatter(scatterComparison, hidden, state.timing);
  const sc = document.getElementById(scatterId);
  if (sc) {
    if (!scatterModel) {
      sc.innerHTML = `<p class="figure-placeholder">${
        state.timing === "overhead"
          ? "No Python path of the choice has a native path of its engine on its models: the native benchmark measures both."
          : "No measurement of the choice has a time of this phase and a size of its model."
      }</p>`;
    } else {
      showTimingFigure(
        sc,
        (width, theme) => {
          const height = width < 560 ? 380 : figureHeight(view, compact) - 44;
          return scatterSpec(scatterModel, width, height, theme, {
            referenceLabel: reference,
            phaseLabel: `${phaseLabel.toLowerCase()}`,
          });
        },
        (geometry, x, y) => hitScatter(geometry, scatterModel, x, y),
        (found) => describeScatter(found, plotView, scatterModel),
        (found) => selectModel(found ? found.point.item : null),
        (geometry, highlight) => scatterMarks(geometry, scatterModel, highlight),
      );
      const legend = document.createElement("ul");
      legend.className = "scatter-legend";
      legend.setAttribute("aria-label", "Engines and paths with the slope of their trend");
      legend.innerHTML = scatterModel.series
        .map((s) => `<li>${swatchSvg(s.group, currentTheme(), Boolean(s.fit))}<span>${escape(seriesLabel(s.group))}</span><span class="count">${escape(slopeText(s.fit))}</span></li>`)
        .join("");
      sc.after(legend);
    }
  }
}

/** The table of a phase per engine and path: models, times, relative times and the trend. */
function statsTable(comparison, view) {
  const ref = view.reference;
  const hidden = new Set(state.hide);
  const body = comparison.series
    .map((s) => {
      const failed = Object.values(s.failed).reduce((n, c) => n + c, 0);
      const isRef = s.group === ref;
      return `<tr class="${hidden.has(s.group) ? "is-hidden" : ""}"><td>${seriesName(s.group)}${isRef ? ' <span class="count">reference</span>' : ""}</td>
        <td class="num">${s.items.length.toLocaleString("en")}</td>
        <td class="num">${escape(formatSeconds(s.seconds))}</td>
        <td class="num">${isRef ? "1×" : escape(formatRelative(s.relative.geometric_mean))}</td>
        <td class="num">${isRef ? "1×" : escape(formatRelative(s.relative.median))}</td>
        <td class="num">${isRef || s.faster == null ? "-" : `${(100 * s.faster).toFixed(0)} %`}</td>
        <td class="num">${s.fit ? escape(s.fit.slope.toFixed(2)) : "-"}</td>
        <td class="others">${failed ? escape(resultsText(s.failed)) : "-"}</td></tr>`;
    })
    .join("");
  const na = comparison.unavailable
    .map((u) => `<tr class="is-na"><td>${seriesName(u.group)}</td><td colspan="7" class="na">${u.not === "separable" ? "not separable" : "not measured"}: ${escape(u.why)}</td></tr>`)
    .join("");
  return `<div class="table-wrap" tabindex="0" role="region" aria-labelledby="t-stats-heading">
    <table class="table compact" id="t-stats"><thead><tr><th scope="col">Engine and path</th><th scope="col" class="num">Models</th><th scope="col" class="num">Median time</th><th scope="col" class="num">÷ reference, geometric mean</th><th scope="col" class="num">÷ reference, median</th><th scope="col" class="num">Faster than the reference</th><th scope="col" class="num">Trend slope</th><th scope="col">Not drawn</th></tr></thead>
    <tbody>${body}${na}</tbody></table></div>`;
}

/**
 * The table of every corpus of a pool per engine and path: the geometric mean of the times
 * relative to the reference on the same tasks, with the models it is taken on, the models
 * without a time of the reference and the ones not drawn.
 */
function corpusTable(comparison, view) {
  const ref = view.reference;
  const hidden = new Set(state.hide);
  const series = comparison.series;
  const head = series
    .map((s) => `<th scope="col" class="num${hidden.has(s.group) ? " is-hidden" : ""}">${seriesName(s.group)}${s.group === ref ? ' <span class="count">reference</span>' : ""}</th>`)
    .join("");
  const cell = (s, c) => {
    const cls = `num corpus-cell${hidden.has(s.group) ? " is-hidden" : ""}`;
    if (!c || (!c.items.length && !c.failed)) return `<td class="${cls}"><span class="na">-</span></td>`;
    const notes = [];
    const withoutReference = s.group === ref || !comparison.referenceAvailable ? 0 : c.items.length - c.ratios.length;
    if (withoutReference) notes.push(`${withoutReference.toLocaleString("en")} without reference`);
    if (c.failed) notes.push(`${c.failed.toLocaleString("en")} not drawn`);
    // the reference is 1× on its models, every other engine and path its ratio on the models of both
    const isRef = s.group === ref;
    const n = isRef || !comparison.referenceAvailable ? c.items.length : c.ratios.length;
    const ratio = isRef ? "1×" : comparison.referenceAvailable ? formatRelative(c.relative.geometric_mean) : "-";
    const models = `${n.toLocaleString("en")} ${n === 1 ? "model" : "models"}`;
    return `<td class="${cls}">${escape(ratio)}<span class="sub">${escape([models, ...notes].join(" · "))}</span></td>`;
  };
  const body = view.poolMembers
    .map((dataset) => `<tr><th scope="row">${escape(datasetLabel(dataset))}</th>${series.map((s) => cell(s, s.corpora.find((c) => c.dataset === dataset))).join("")}</tr>`)
    .join("");
  return `<div class="table-wrap" tabindex="0" role="region" aria-labelledby="t-corpora-heading">
    <table class="table compact corpus-table" id="t-corpora"><thead><tr><th scope="col">Corpus</th>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

/** What every phase of every engine and path of the dataset measures. */
function definitionsTable(view) {
  const entryText = (group, phase) => {
    const d = view.definitions[group]?.[phase];
    if (!d) return "-";
    if (d.not) return `<span class="na">${d.not === "separable" ? "not separable" : "not measured"}</span>: ${escape(d.why)}`;
    return d.sum.map((s) => `<code>${escape(s)}</code>`).join(" + ");
  };
  const body = view.groups
    .map((g) => `<tr><td>${seriesName(g)}</td>${TIMING_PHASE_ORDER.map((p) => `<td class="message">${entryText(g, p)}</td>`).join("")}</tr>`)
    .join("");
  return `<div class="table-wrap" tabindex="0" role="region" aria-label="What the phases measure">
    <table class="table compact"><thead><tr><th scope="col">Engine and path</th>${TIMING_PHASE_ORDER.map((p) => `<th scope="col">${escape(PHASE_LABELS[p])}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>`;
}

/** The table of the measurements of the dataset: its phases and the measured phases. */
function timingTable(rows, view) {
  const raw = phasesOf(view.rows);
  const head = [
    sortHeader("model", "Model"),
    ...(view.pooled ? [sortHeader("dataset", "Corpus")] : []),
    sortHeader("engine", "Engine"),
    sortHeader("path", "Path"),
    sortHeader("result", "Result"),
    ...TIMING_PHASE_ORDER.map((p) => sortHeader(`p:${p}`, PHASE_LABELS[p], true)),
    ...raw.map((p) => sortHeader(`t:${p}`, `measured ${p.replaceAll("_", " ")}`, true)),
  ].join("");
  const body = rows
    .map(
      (row) =>
        `<tr><td><a class="model-link" href="${escape(modelHref(row))}" data-dataset="${escape(row.dataset)}" data-model="${escape(row.model)}">${escape(row.model)}</a></td>${view.pooled ? `<td>${escape(datasetLabel(row.dataset))}</td>` : ""}<td>${engineCell(row.engine)}</td><td>${escape(row.path)}</td><td>${badge(row.result)}</td>${TIMING_PHASE_ORDER.map(
          (p) => {
            const d = view.definitions[seriesKey(row.engine, row.path)]?.[p];
            return d?.not ? '<td class="num na">n/a</td>' : `<td class="num">${escape(formatSeconds(row[`p:${p}`]))}</td>`;
          },
        ).join("")}${raw.map((p) => `<td class="num">${escape(formatSeconds(row[`t:${p}`]))}</td>`).join("")}</tr>`,
    )
    .join("");
  return `<table class="table" id="table"><thead><tr>${head}</tr></thead><tbody>${
    body || `<tr><td colspan="${(view.pooled ? 5 : 4) + TIMING_PHASE_ORDER.length + raw.length}" class="empty">No measurement.</td></tr>`
  }</tbody></table>`;
}

/**
 * The height of the figures of a phase side by side, the distribution and the scatter plot: as
 * high as the bands of the distribution need, and as the first screen of a desktop holds.
 */
function figureHeight(view, compact) {
  const bands = Math.max(1, view.bands);
  const band = bandHeight(window.innerWidth, compact);
  return compact ? Math.max(300, bands * band + 64) : Math.min(560, Math.max(400, bands * band + 64));
}

async function renderTimings() {
  const measured = await timingDatasets();
  if (!measured.length) {
    $("#panel").innerHTML = '<p class="empty">No measurement of this run has a time.</p>';
    comparisonView = null;
    return;
  }
  const controls = segmented("paths", "Execution mode", PATHS_FILTERS, state.paths, PATH_FILTER_LABELS);
  const datasets = datasetsForMode(measured, state.paths);
  if (!datasets.length) {
    comparisonView = null;
    $("#panel").innerHTML = `<div class="tc"><div class="tc-field"><span class="field-label">Engines</span>${controls}</div></div><p class="empty">This run has no ${PATH_FILTER_LABELS[state.paths]} measurements.</p>`;
    return;
  }
  const pool = poolDatasets(datasets);
  const source = datasets.find((d) => d.id === state.corpus) ?? pool;
  const pooled = source === pool;
  const chosen = {
    ...source,
    rows: source.rows.filter((r) => matchesPaths(seriesKey(r.engine, r.path), state.paths)),
    groups: source.groups.filter((g) => matchesPaths(g, state.paths)),
  };
  const reference = chooseReference(chosen.groups, state.ref, state.paths);
  const groups = chosen.groups;
  const hidden = new Set(state.hide);
  const view = {
    dataset: chosen.id,
    paired: source,
    rows: chosen.rows,
    groups: chosen.groups,
    shown: groups,
    reference,
    definitions: chosen.meta.definitions,
    table: chosen.meta.table,
    pooled,
    poolMembers: pool.members,
    tasks: new Set(chosen.rows.map(taskKey)),
  };
  const byDataset = chosen.meta.byDataset ?? null;
  const phase = state.phase;
  const comparison = comparePhase(chosen.rows, view.definitions, phase, { groups, reference, byDataset });
  const bands = comparison.series.filter((s) => s.group !== reference && !hidden.has(s.group)).length;
  view.bands = bands;
  comparisonView = view;
  const refLabel = reference ? seriesLabel(reference) : "the reference";
  const models = view.tasks.size;
  const corpusCount = `${pool.members.length} ${pool.members.length === 1 ? "corpus" : "corpora"}`;
  const corpusName = pooled ? (pool.members.length === 1 ? datasetLabel(pool.members[0]) : `all ${corpusCount}`) : datasetLabel(chosen.id);
  const datasetOptions = [
    `<option value="${ALL_CORPORA}"${pooled ? " selected" : ""}>All corpora</option>`,
    ...datasets.map((d) => `<option value="${escape(d.id)}"${d.id === chosen.id ? " selected" : ""}>${escape(datasetLabel(d.id))}</option>`),
  ].join("");
  const referenceOptions = chosen.groups
    .map((g) => `<option value="${escape(g)}"${g === reference ? " selected" : ""}>${escape(seriesLabel(g))}</option>`)
    .join("");
  const chips = groups
    .map((g) => {
      const on = !hidden.has(g);
      return `<button type="button" class="chip" data-series="${escape(g)}" aria-pressed="${on}" title="${on ? "Hide" : "Show"} ${escape(seriesLabel(g))} in every plot">${seriesName(g)}</button>`;
    })
    .join("");
  const phaseTitle = PHASE_LABELS[phase];
  // the phases no engine and path of the choice has a time of its own of, each with the
  // reasons of the engines which do not separate or do not measure it, so the greyed button
  // names them where it is (`segmented`) and not only in the card below
  const unavailablePhases = new Map();
  for (const p of TIMING_PHASE_ORDER) {
    if (groups.some((g) => view.definitions[g]?.[p] && !view.definitions[g][p].not)) continue;
    const reasons = new Map();
    for (const g of groups) {
      const definition = view.definitions[g]?.[p];
      if (!definition?.not || !definition.why) continue;
      const key = `${definition.not}\u0000${definition.why}`;
      if (!reasons.has(key)) reasons.set(key, { ...definition, groups: [] });
      reasons.get(key).groups.push(g);
    }
    unavailablePhases.set(
      p,
      [...reasons.values()]
        .map(
          (r) =>
            `${r.not === "separable" ? "not separable" : "not measured"} for ${r.groups
              .map((g) => seriesLabel(g))
              .join(", ")}: ${r.why}`,
        )
        .join(" · "),
    );
  }
  const compareGroups = comparison.series.map((s) => s.group);
  const others = TIMING_PHASE_ORDER.filter((p) => p !== phase).map((p) => ({
    phase: p,
    comparison: comparePhase(chosen.rows, view.definitions, p, { groups, reference, byDataset }),
  }));
  for (const other of others) other.comparison.series = other.comparison.series.filter((s) => compareGroups.includes(s.group));
  const naText = (c) => {
    const na = c.unavailable.filter((u) => groups.includes(u.group) || u.group === reference);
    if (!na.length) return "";
    // the engines and paths of one reason together, e.g. every engine of a corpus run
    const reasons = new Map();
    for (const u of na) {
      const key = `${u.not}\u0000${u.why}`;
      if (!reasons.has(key)) reasons.set(key, { ...u, groups: [] });
      reasons.get(key).groups.push(u.group);
    }
    return [...reasons.values()]
      .map((r) => `<strong>${r.not === "separable" ? "Not separable" : "Not measured"}</strong> for ${r.groups.map((g) => escape(seriesLabel(g))).join(", ")}: ${escape(r.why)}.`)
      .join(" ");
  };
  const everyPhase = others
    .map(({ phase: p, comparison: c }) => {
      const drawn = c.series.length > 0;
      return `<section class="phase-card${drawn ? "" : " phase-card-na"}" aria-labelledby="t-phase-${p}"><h3 class="section-title" id="t-phase-${p}"><button type="button" class="phase-link" data-phase="${p}" aria-label="Show ${escape(PHASE_LABELS[p])} above">${escape(PHASE_LABELS[p])}</button></h3>
      ${drawn ? `<div class="phase-figures"><div class="phase-cell"><div class="figure tfig" id="t-dist-${p}"><p class="figure-placeholder">Drawing…</p></div></div><div class="phase-cell"><div class="figure tfig" id="t-scatter-${p}"><p class="figure-placeholder">Drawing…</p></div></div></div>` : ""}
      <p class="phase-na">${naText(c)}</p></section>`;
    })
    .join("");
  const heroNa = naText(comparison);
  const sorted = sortRows(chosen.rows, state.sort, state.dir);
  const { rows: pageRows, page, pages } = pageOf(sorted, state.page);
  state.page = page;
  $("#panel").innerHTML = `${datasetNote(chosen.id)}${measuredHtml(measuredOf(chosen.id))}
    <div class="tc" role="group" aria-label="The comparison">
      <div class="tc-field"><span class="field-label" id="tc-paths-label">Engines</span>${controls}</div>
      <div class="tc-field tc-phase"><span class="field-label">Phase</span>${segmented("phase", "Phase", TIMING_PHASE_ORDER, phase, PHASE_LABELS, unavailablePhases)}</div>
      <label class="field tc-field"><span class="field-label">Reference</span><select id="tc-ref">${referenceOptions}</select></label>
      <label class="field tc-field"><span class="field-label">Corpus</span><select id="tc-dataset">${datasetOptions}</select></label>
      <div class="chips" role="group" aria-label="Engines and paths in every plot, a click hides or shows one">${chips}</div>
    </div>
    <p class="figure-caption" id="core-backend-note">${escape(coreBackendNote(chosen.rows, state.paths))}</p>
    <div class="hero" id="t-hero">
      <section class="fig-card" aria-labelledby="t-dist-title">
        <header class="fig-head"><h2 class="fig-title" id="t-dist-title">${escape(phaseTitle)} time relative to ${escape(refLabel)}</h2>
        <p class="fig-sub">Each qualified model time ÷ its qualified reference time · solid line: geometric mean · dashed: median</p></header>
        <div class="figure tfig" id="t-dist"><p class="figure-placeholder">Drawing…</p></div>
      </section>
      <section class="fig-card" aria-labelledby="t-scatter-title">
        <header class="fig-head"><div class="fig-head-row"><h2 class="fig-title" id="t-scatter-title">${escape(phaseTitle)} time over model size</h2>${segmented("timing", "Scale of the scatter plots", TIMING_SCALES, state.timing, SCALE_LABELS)}</div>
        <p class="fig-sub">${models.toLocaleString("en")} ${models === 1 ? "model" : "models"}${pooled ? ` in ${corpusCount}${pool.members.length > 1 ? ", a model of several once per corpus" : ""}` : ""} · native paths hollow · lines: least squares trends in log-log, the slope is the exponent of the size</p></header>
        <div class="figure tfig" id="t-scatter"><p class="figure-placeholder">Drawing…</p></div>
      </section>
    </div>
    <p class="phase-na hero-note" id="t-hero-na"></p>
    <section class="selected" id="t-selected" hidden aria-live="polite"></section>
    ${uncertaintyPanel(chosen.rows, phase, state.paths, groups, hidden, currentTheme())}
    <section class="t-stats" aria-labelledby="t-stats-heading">
      <h2 class="section-title" id="t-stats-heading">${escape(phaseTitle)} per engine and path <span class="count count-wrap">relative to ${escape(refLabel)}, ${escape(corpusName)}</span></h2>
      ${statsTable(comparison, view)}
    </section>
    ${
      pooled
        ? `<section class="t-stats t-corpora" aria-labelledby="t-corpora-heading">
      <h2 class="section-title" id="t-corpora-heading">${escape(phaseTitle)} per corpus <span class="count count-wrap">geometric mean of time ÷ ${escape(refLabel)} on the same models of a corpus, and the models it is taken on</span></h2>
      ${corpusTable(comparison, view)}
    </section>`
        : ""
    }
    <div class="run-notes" id="t-notes"></div>
    <section class="every-phase" aria-labelledby="t-every-heading">
      <h2 class="section-title" id="t-every-heading">The other phases <span class="count count-wrap">a title shows its phase above</span></h2>
      <div class="phase-grid">${everyPhase}</div>
    </section>
    <details class="more" id="t-definitions"><summary>What the phases measure</summary>
      <p class="more-intro">Every phase of every engine and path from the phases its measurements record (<code>${escape(view.table === "mixed" ? "each corpus uses its own phase definitions" : view.table === "warm" ? "the benchmarks, in rounds after warm ups" : "a corpus run, one load and one simulation")}</code>); a sum is the sum of the medians of its measured parts, not measured as one. A phase an engine does not separate from another, or does not measure, is not drawn.</p>
      ${definitionsTable(view)}</details>
    <details class="more" id="t-table"${state.sort || state.page > 1 ? " open" : ""}><summary>Table of the measurements <span class="count">${chosen.rows.length.toLocaleString("en")}</span></summary>
      <div class="panel-bar">${pager(page, pages, chosen.rows.length)}</div>
      <div class="table-wrap" tabindex="0" role="region" aria-label="Timings">${timingTable(pageRows, view)}</div></details>`;
  $("#t-notes").innerHTML = $("#notes").innerHTML;
  if (comparison.series.length) {
    showPhaseFigures(view, comparison, "t-dist", "t-scatter", false);
  } else {
    $("#t-hero").innerHTML = `<div class="hero-na"><p><strong>${escape(phaseTitle)}</strong> has no time of its own in ${escape(pooled ? "the corpora" : datasetLabel(chosen.id))} for the engines and paths of the choice.</p><p>${heroNa}</p></div>`;
  }
  $("#t-hero-na").innerHTML = comparison.series.length ? heroNa : "";
  for (const { phase: p, comparison: c } of others) {
    if (c.series.length) showPhaseFigures(view, c, `t-dist-${p}`, `t-scatter-${p}`, true);
  }
  renderSelection();
}

function pager(page, pages, total) {
  const first = total ? (page - 1) * 100 + 1 : 0;
  const last = Math.min(total, page * 100);
  return `<p aria-live="polite">${total.toLocaleString("en")} measurements${total > 100 ? `, ${first.toLocaleString("en")} to ${last.toLocaleString("en")}` : ""}</p>
    <div class="pager">
      <button type="button" class="button" data-page="${page - 1}" ${page <= 1 ? "disabled" : ""}>Previous</button>
      <span>Page ${page} of ${pages}</span>
      <button type="button" class="button" data-page="${page + 1}" ${page >= pages ? "disabled" : ""}>Next</button>
    </div>`;
}

function overviewHtml(rows) {
  const groups = overview(rows);
  const kinds = new Set(groups.map((g) => g.kind));
  let kind = null;
  const body = groups
    .map((g) => {
      const others = Object.entries(g.results)
        .sort((a, b) => b[1] - a[1])
        .map(([result, count]) => `<span class="result-count">${badge(result)} ${count}</span>`)
        .join("");
      // the corpus runs and the native benchmark are counted apart, each under its heading
      const heading =
        kinds.size > 1 && g.kind !== kind
          ? `<tr class="kind-row"><th scope="rowgroup" colspan="6">${escape(KIND_LABELS[g.kind])}</th></tr>`
          : "";
      kind = g.kind;
      return `${heading}<tr><td>${engineCell(g.engine)}</td><td>${escape(g.path)}</td><td class="num count-cell">${g.total.toLocaleString("en")}</td><td class="num count-cell">${g.pass.toLocaleString("en")} <span class="count">(${((100 * g.pass) / g.total).toFixed(1)} %)</span></td><td class="others">${others ? `<div class="result-counts">${others}</div>` : "-"}</td><td class="num">${escape(formatSeconds(g.simulate))}</td></tr>`;
    })
    .join("");
  const models = new Set(rows.map((r) => `${r.dataset}:${r.model}`)).size;
  return `<section class="overview" aria-labelledby="overview-heading">
    <h2 id="overview-heading" class="section-title">Overview <span class="count">${models.toLocaleString("en")} models, ${rows.length.toLocaleString("en")} measurements</span></h2>
    <div class="table-wrap" tabindex="0" role="region" aria-labelledby="overview-heading">
      <table class="table" id="overview"><thead><tr><th scope="col">Engine</th><th scope="col">Path</th><th scope="col" class="num">Measured</th><th scope="col" class="num">Passed</th><th scope="col">Other results</th><th scope="col" class="num">Median simulate</th></tr></thead>
      <tbody>${body || '<tr><td colspan="6" class="empty">No measurement matches the filters.</td></tr>'}</tbody></table>
    </div></section>`;
}

/** The marker of an engine as a symbol of the text, the shape the history draws it with. */
const MARKER_SYMBOLS = { circle: "●", square: "■", triangle: "▲", diamond: "◆" };

function seriesCell(engine, path) {
  const marker = MARKER_SYMBOLS[ENGINE_MARKERS[engine]?.type] ?? "●";
  const label = lineLabel(engine, path);
  return `<span class="marker" style="color:${engineColor(engine, currentTheme())}" aria-hidden="true">${marker}</span>${escape(label)}`;
}

function renderHistory() {
  const passed = (run, kind) => {
    const counts = Object.entries(run.counts ?? {})
      .filter(([dataset]) => kindOf(dataset) === kind)
      .flatMap(([, c]) => Object.values(c));
    if (!counts.length) return "-";
    return `${counts.reduce((n, c) => n + c[0], 0).toLocaleString("en")} of ${counts.reduce((n, c) => n + c[1], 0).toLocaleString("en")}`;
  };
  const table = data.runs
    .map((run) => {
      const current = run.id === data.run.id;
      return `<tr><td class="mono">${current ? "<strong>" : ""}<a href="${escape(stateToSearch({ ...DEFAULT_STATE, run: run.id, tab: "history" }) || "?")}" data-run="${escape(run.id)}">${escape(runLabel(run))}</a>${current ? "</strong>" : ""}</td><td class="num count-cell">${passed(run, "corpus")}</td><td class="num count-cell">${passed(run, "native")}</td><td class="mono">${run.commit ? escape(run.commit.slice(0, 8)) : "-"}</td><td>${run.run_url ? `<a href="${escape(run.run_url)}">workflow run</a>` : "-"}</td><td class="num">${escape(formatBytes(run.bytes))}</td><td>${run.models === false ? "summaries" : "summaries, time courses"}</td></tr>`;
    })
    .join("");
  // every series at every run (the latest 12), also the ones the figure draws on each other
  const series = historyRows(data.index, state, 12);
  let dataset = null;
  const seriesBody = series.rows
    .map((row) => {
      const heading =
        row.dataset !== dataset
          ? `<tr class="kind-row"><th scope="rowgroup" colspan="${series.runs.length + 1}">${escape(datasetLabel(row.dataset))}</th></tr>`
          : "";
      dataset = row.dataset;
      const cells = row.counts
        .map((c) => `<td class="num count-cell">${c ? `${c[0].toLocaleString("en")} <span class="count">of ${c[1].toLocaleString("en")}</span>` : "-"}</td>`)
        .join("");
      return `${heading}<tr><td>${seriesCell(row.engine, row.path)}</td>${cells}</tr>`;
    })
    .join("");
  const runHeads = series.runs.map((run) => `<th scope="col" class="num">${escape(run.created.slice(0, 10))}</th>`).join("");
  $("#panel").innerHTML = `${datasetNote(corpusFilter(state))}
    <div class="panel-bar"><p>The models which pass per engine and path in every run${corpusFilter(state) || state.engine || state.path ? ", for the filters" : ""}: a colour and a marker per engine, a line per path; the table below lists every series at every run.</p></div>
    <div class="figure" id="history-figure"><p class="figure-placeholder">Drawing the history…</p></div>
    <h3 class="section-title runs-title" id="series-heading">Passed per run</h3>
    <div class="table-wrap" tabindex="0" role="region" aria-labelledby="series-heading">
      <table class="table" id="series"><thead><tr><th scope="col">Engine</th>${runHeads}</tr></thead><tbody>${
        seriesBody || `<tr><td colspan="${series.runs.length + 1}" class="empty">No run matches the filters.</td></tr>`
      }</tbody></table>
    </div>
    <h3 class="section-title runs-title" id="runs-heading">Runs</h3>
    <div class="table-wrap" tabindex="0" role="region" aria-labelledby="runs-heading">
      <table class="table"><thead><tr><th scope="col">Run</th><th scope="col" class="num">Corpus runs passed</th><th scope="col" class="num">Native passed</th><th scope="col">Commit</th><th scope="col">Workflow</th><th scope="col" class="num">Published</th><th scope="col">Data</th></tr></thead><tbody>${table}</tbody></table>
    </div>`;
  const container = $("#history-figure");
  if (!historySpec(data.index, state, 800)) {
    container.innerHTML = '<p class="figure-placeholder">No run matches the filters.</p>';
    return;
  }
  showFigure(container, (width, theme) => historySpec(data.index, state, width, theme));
}

// ------------------------------------------------------------------------------------------------
// the sweep over the output times

/** The sweep datasets of the run shown, ascending by the count each measures. */
function sweepOfRun() {
  return data.run ? sweepDatasets(data.run.datasets) : [];
}

/** The settings of a dataset as the summary publishes them (`publish._measured_block`). */
function measuredOf(dataset) {
  return data.measured.get(`${data.run.id}/${dataset}`) ?? null;
}

/** A number as the page writes a tolerance, `1e-10`. */
function exponential(value) {
  return Number(value).toExponential().replace(/e\+?0$/, "");
}

/**
 * The block which says what the simulations of a dataset were measured with: the tolerances of the
 * timed run and of the agreement run, and the output times, scan points, repetitions, warm-ups and
 * rounds of its models, which differ between models (a large model is measured in fewer and
 * shorter rounds). A value every model shares is one number, values which differ are their range.
 */
function measuredHtml(measured, { title = "How this was measured" } = {}) {
  if (!measured) return "";
  const items = [];
  if (measured.tolerances) {
    items.push([
      "Tolerances, timed",
      `relative ${exponential(measured.tolerances.relative)}, absolute ${exponential(measured.tolerances.absolute)} per state`,
    ]);
  }
  if (measured.agreement_tolerances) {
    items.push([
      "Tolerances, agreement",
      `relative ${exponential(measured.agreement_tolerances.relative)}, absolute ${exponential(measured.agreement_tolerances.absolute)}`,
    ]);
  }
  const models = Object.values(measured.models ?? {});
  const span = (name) => {
    const values = [...new Set(models.map((m) => m[name]).filter((v) => v != null))].sort((a, b) => a - b);
    if (!values.length) return null;
    return values.length === 1 ? String(values[0]) : `${values[0]} to ${values[values.length - 1]}`;
  };
  for (const [name, label] of [
    ["output_times", "Output times"],
    ["points", "Points of the scans"],
    ["repetitions", "Timed simulations of a round"],
    ["warmups", "Warm-ups before them"],
    ["rounds", "Rounds the median is over"],
  ]) {
    const value = span(name);
    if (value) items.push([label, value]);
  }
  if (!items.length) return "";
  return `<details class="measured"><summary>${escape(title)}</summary>
    <dl class="measured-list">${items.map(([k, v]) => `<dt>${escape(k)}</dt><dd>${escape(v)}</dd>`).join("")}</dl>
    <p class="measured-note">Every engine integrates the same simulation at the same tolerances and is driven through the calls its own documentation uses; a cell is the median of the rounds, each the median of its timed simulations after the warm-ups. <a href="../benchmarks/#how-the-simulations-were-run">How the simulations were run</a> · <a href="../benchmarks/#how-fair-is-this-benchmark">How fair is this benchmark?</a></p>
  </details>`;
}

/** The table of the factors from the smallest to the largest count of the sweep. */
function scalingHtml(series, counts) {
  const [first, last] = [counts[0], counts[counts.length - 1]];
  const rows = scalingRows(series, first, last);
  if (!rows.length) return "";
  const models = [...new Set(rows.map((r) => r.model))];
  const groups = [...new Set(rows.map((r) => r.series))];
  const factor = new Map(rows.map((r) => [`${r.model}/${r.series}`, r.factor]));
  const header = groups
    .map((group) => {
      const [engine, path] = group.split("/");
      return `<th class="num"><span class="engine-swatch" style="background:${escape(engineColor(engine, currentTheme()))}" aria-hidden="true"></span>${escape(lineLabel(engine, path))}</th>`;
    })
    .join("");
  const body = models
    .map((model) => {
      const cells = groups
        .map((group) => {
          const value = factor.get(`${model}/${group}`);
          return `<td class="num">${value == null ? "-" : `${escape(value.toFixed(2))}×`}</td>`;
        })
        .join("");
      return `<tr><th scope="row" class="mono">${escape(model)}</th>${cells}</tr>`;
    })
    .join("");
  return `<h2 class="section-title">The factor from ${first} to ${last} output times</h2>
    <p class="section-note">${last / first}× the output: what the same simulation then costs. A factor near 1 is an engine whose time is the integration and not the output.</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="The factor over the sweep"><table class="table compact"><thead><tr><th scope="col">Model</th>${header}</tr></thead><tbody>${body}</tbody></table></div>`;
}

async function renderSweep() {
  const datasets = sweepOfRun();
  if (!datasets.length) {
    const other = elsewhere(data.runs, data.run).find((e) => e.what.includes("sweep"));
    const link = other
      ? ` <a href="#" data-run="${escape(other.run.id)}">Show the run which does →</a>`
      : "";
    $("#panel").innerHTML = `<p class="empty">This run measures no sweep over the output times: the sweep is measured on the benchmark machine, beside the speed benchmark.${link}</p>`;
    return;
  }
  const parts = await Promise.all(datasets.map((d) => summary(data.run.id, d.id)));
  const byCount = new Map(datasets.map((d, k) => [d.count, parts[k]]));
  const series = sweepSeries(byCount);
  const counts = datasets.map((d) => d.count);
  const measured = measuredOf(datasets.find((d) => d.count === SWEEP_BASELINE)?.id ?? datasets[0].id);
  $("#panel").innerHTML = `
    <p class="section-note lead">The timed simulation of every model of the benchmark at ${counts[0]} to ${counts[counts.length - 1]} output times, measured on the benchmark machine. It is the simulation alone: no load, no compilation and no scan, which do not depend on the output. The seconds say what a simulation costs, the second figure divides every line by its own time at ${SWEEP_BASELINE} output times and says how an engine scales whatever its constant cost.</p>
    ${measuredHtml(measured, { title: "How these simulations were measured" })}
    <h2 class="section-title">Seconds</h2>
    <div class="figure figure-wide" id="sweep-absolute"></div>
    <h2 class="section-title">Relative to ${SWEEP_BASELINE} output times</h2>
    <div class="figure figure-wide" id="sweep-relative"></div>
    ${scalingHtml(series, counts)}`;
  showFigure($("#sweep-absolute"), (width, figureTheme) => sweepSpec(series, { mode: "absolute" }, width, figureTheme));
  showFigure($("#sweep-relative"), (width, figureTheme) => sweepSpec(series, { mode: "relative", baseline: SWEEP_BASELINE }, width, figureTheme));
}

async function renderResults() {
  if (!data.run) return;
  disposeFigures();
  if (state.tab === "sweep") {
    await renderSweep();
    return;
  }
  if (state.tab === "history") {
    renderHistory();
    return;
  }
  if (state.tab === "timings") {
    await renderTimings();
    return;
  }
  const filtered = filterRows(data.rows, state);
  const sorted = sortRows(filtered, state.sort, state.dir);
  const { rows, page, pages } = pageOf(sorted, state.page);
  state.page = page;
  const showDataset = !corpusFilter(state);
  $("#panel").innerHTML = `${datasetNote(corpusFilter(state))}${overviewHtml(filtered)}
    <h2 class="section-title">Agreement</h2>
    <div class="panel-bar">${pager(page, pages, filtered.length)}</div>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Agreement">${agreementTable(rows, filtered, showDataset)}</div>`;
}

// ------------------------------------------------------------------------------------------------
// the detail of a model

function agreementLines(m) {
  return ["core", "reference", "python"]
    .map((name) => {
      const a = m.agreement?.[name];
      if (!a) return "";
      const criterion = a.criterion
        ? `${a.criterion.kind}${a.criterion.relative != null ? `, rel. ${a.criterion.relative}` : ""}${a.criterion.absolute != null ? `, abs. ${a.criterion.absolute}` : ""}`
        : "";
      const error =
        a.reference_error != null
          ? `<div class="agreement-note">${[
              a.reference_tolerances ? `reference at abs. ${a.reference_tolerances.absolute}, rel. ${a.reference_tolerances.relative}` : "",
              `integration error of ${engineName("core")} ${errorText(a.reference_error)} the bound`,
              a.error_multiple != null && m.engine?.name !== "core" ? `this result ${errorText(a.error_multiple)} that error` : "",
            ]
              .filter(Boolean)
              .map(escape)
              .join("; ")}</div>`
          : "";
      return `<div><strong>${name === "core" ? engineName(name) : name}</strong>: ${difference(a.max_rel, a.passed, a.sensitive === true)} rel., ${escape(formatNumber(a.max_abs))} abs.${a.worst ? ` in <code>${escape(a.worst)}</code>` : ""}${criterion ? ` <span class="count">(${escape(criterion)})</span>` : ""}${error}</div>`;
    })
    .join("");
}

function timingLines(m) {
  return Object.entries(m.timings ?? {})
    .map(([phase, t]) => `<div class="timing-measurement">${escape(phase.replaceAll("_", " "))}: ${escape(formatSeconds(t.median))}${timingSpread(t)}</div>`)
    .join("");
}

function measurementRows(measurements) {
  return measurements
    .map(
      (m) =>
        `<tr><td>${engineCell(m.engine.name)}</td><td>${escape(m.path)}${m.engine.name === "core" ? `<div class="figure-caption">${escape(modelBackendLabel(m.engine.model_backend))}</div>` : ""}</td><td class="mono">${escape(m.engine.version ?? "-")}</td><td>${badge(m.result)}</td><td class="message">${agreementLines(m) || "-"}</td><td>${timingLines(m) || "-"}</td><td class="message">${escape(m.status.message ?? "")}</td></tr>`,
    )
    .join("");
}

/** The measurements of a model as cards, which a phone shows instead of the table. */
function measurementCards(measurements) {
  return measurements
    .map((m) => {
      const rows = [
        ["Version", `<code>${escape(m.engine.version ?? "-")}</code>`],
        ...(m.engine.name === "core" ? [["Model backend", escape(modelBackendLabel(m.engine.model_backend))]] : []),
        ["Agreement", agreementLines(m)],
        ["Timings", timingLines(m)],
        ["Message", escape(m.status.message ?? "")],
      ].filter(([, value]) => value);
      return `<article class="card"><header class="card-head"><span>${engineCell(m.engine.name)} <span class="count">${escape(m.path)}</span></span>${badge(m.result)}</header>
        <dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl></article>`;
    })
    .join("");
}

function measurementsOfRows(rows) {
  return rows.map((row) => ({
    engine: { name: row.engine, version: null, integrator_backend: row.integrator_backend, model_backend: row.model_backend },
    path: row.path,
    result: row.result,
    status: { message: row.message },
    agreement: Object.fromEntries(
      ["core", "reference", "python"]
        .filter((name) => row[`${name}_passed`] != null)
        .map((name) => [
          name,
          {
            max_rel: row[`${name}_rel`],
            max_abs: row[`${name}_abs`],
            worst: row[`${name}_worst`],
            passed: row[`${name}_passed`],
            ...(name === "core" ? { reference_error: row.core_error, error_multiple: row.core_multiple, sensitive: row.core_sensitive } : {}),
          },
        ]),
    ),
    timings: Object.fromEntries(
      Object.entries(row)
        .filter(([k, v]) => k.startsWith("t:") && v != null)
        .map(([k, v]) => [k.slice(2), { median: v }]),
    ),
  }));
}

async function renderDetail() {
  disposeFigures();
  const { dataset, id } = state.model;
  const section = $("#detail");
  const back = stateToSearch({ ...state, model: null }) || "?";
  section.innerHTML = `<div class="detail-head"><div><h2 id="detail-heading">${escape(id)}</h2><p>${escape(datasetLabel(dataset))}</p></div>
    <a class="button button-link" href="${escape(back)}" id="back">← All results</a></div>
    <div class="figure" id="model-figure"><p class="figure-placeholder">Loading the model…</p></div>`;
  const rows = (await summary(data.run.id, dataset)).filter((r) => r.model === id);
  if (!rows.length) {
    $("#model-figure").outerHTML = `<p class="empty">The run has no model <code>${escape(id)}</code> in ${escape(datasetLabel(dataset))}.</p>`;
    return;
  }
  let model = null;
  if (data.indexEntry?.models !== false) {
    model = await fetchJson(new URL(`runs/${data.run.id}/models/${dataset}/${rows[0].key}.json`, RESULTS));
  }
  const measurements = model ? model.measurements : measurementsOfRows(rows);
  const facts = [];
  if (model) {
    const sim = model.simulation;
    facts.push(["corpus version", model.corpus.version]);
    if (model.model.source) facts.push(["file", model.model.source]);
    if (sim.kind) facts.push(["simulation", sim.kind]);
    const timeUnit = model.timecourses?.units?.time;
    if (sim.start != null && sim.end != null) {
      facts.push(["time", `${sim.start} to ${sim.end} ${timeUnit ?? "(unit of the model)"}`]);
    }
    if (sim.points != null) facts.push(["points", sim.points]);
    if (sim.tolerances) facts.push(["tolerances", `abs. ${sim.tolerances.absolute}, rel. ${sim.tolerances.relative}`]);
  }
  const tc = model?.timecourses;
  const caption = tc
    ? `${tc.columns.length} ${tc.columns.length === 1 ? "column" : "columns"}${tc.total > tc.columns.length ? ` of ${tc.total}` : ""}, the ones of the largest differences first, of ${tc.output === "timecourse" ? "the time course of the run" : `the simulation “${escape(tc.output)}” of the native benchmark`}, thinned to the points which are visibly apart. A legend entry hides or shows a line, a click on a line selects it, and the point under the pointer is read out.`
    : "";
  section.innerHTML = `<div class="detail-head"><div><h2 id="detail-heading">${escape(id)}</h2><p>${escape(datasetLabel(dataset))}</p></div>
      <a class="button button-link" href="${escape(back)}" id="back">← All results</a></div>
    ${datasetNote(dataset)}
    ${facts.length ? `<dl class="facts">${facts.map(([k, v]) => `<div><dt>${escape(k)}</dt><dd>${escape(v)}</dd></div>`).join("")}</dl>` : ""}
    <div class="cards" aria-label="Measurements of the model">${measurementCards(measurements)}</div>
    <div class="table-wrap measurements-table" tabindex="0" role="region" aria-label="Measurements of the model">
      <table class="table"><thead><tr><th scope="col">Engine</th><th scope="col">Path</th><th scope="col">Version</th><th scope="col">Result</th><th scope="col">Agreement</th><th scope="col">Timings</th><th scope="col">Message</th></tr></thead>
      <tbody>${measurementRows(measurements)}</tbody></table>
    </div>
    <h3 class="section-title">Time courses</h3>
    <div class="figure" id="model-figure">${
      tc ? '<p class="figure-placeholder">Drawing the time courses…</p>' : `<p class="figure-placeholder">${model ? "No engine simulated a time course of this model." : "The time courses of this run are no longer published."}</p>`
    }</div>
    ${caption ? `<p class="figure-caption">${caption}</p>` : ""}`;
  if (tc) showFigure($("#model-figure"), (width, theme) => timecourseSpec(model, width, theme));
}

// ------------------------------------------------------------------------------------------------
// the view

async function render() {
  syncControls();
  // before a run is shown (none published, or it could not be read) the panel keeps its message
  if (!data.run) return;
  const detail = Boolean(state.model);
  $("#detail").hidden = !detail;
  $("#results").hidden = detail;
  // the comparison of the run times has its own controls, the filters are the agreement's
  $("#filters").hidden = detail || state.tab === "timings" || state.tab === "sweep";
  renderNotes();
  // the notes of the run follow the plots of the comparison, which come first
  $("#notes").hidden = !detail && (state.tab === "timings" || state.tab === "sweep");
  if (detail) {
    await renderDetail();
    return;
  }
  data.rows = await rowsOfState();
  renderStatusOptions(data.rows);
  await renderResults();
}

/** The number of the latest call of `selectRun`, so a run read after a newer choice is dropped. */
let selecting = 0;

/**
 * Reads, checks and shows a run of the index, the latest for an id the index does not list.
 *
 * @returns {Promise<boolean>} whether the run is shown, false when a newer call overtook this one
 */
async function selectRun(id) {
  const ticket = ++selecting;
  const entry = runOf(data.runs, id);
  const unknownRun = id && id !== BENCHMARK_RUN && id !== BENCHMARK_DEVELOP_RUN && entry.id !== id ? id : null;
  const url = new URL(`runs/${entry.id}/run.json`, RESULTS);
  const run = await fetchJson(url);
  if (ticket !== selecting) return false;
  if (!run) throw new Error(`the run ${entry.id} is in the index, but its ${url.pathname} is not published`);
  const problems = runProblems(run);
  if (problems.length) throw new Error(`the run ${entry.id} (${url.pathname}) is not of the shape the dashboard reads: ${problems.join("; ")}`);
  if (run.id !== entry.id) throw new Error(`${url.pathname} is the run ${run.id}, not ${entry.id}`);
  // the notes of the datasets come with their summaries
  const notes = new Map();
  await Promise.all(
    run.datasets.map(async (d) => {
      const s = await fetchJson(new URL(`runs/${run.id}/summary/${d.id}.json`, RESULTS));
      if (s?.note) notes.set(d.id, s.note);
      if (s) data.summaries.set(`${run.id}/${d.id}`, Promise.resolve(readSummary(run.id, d.id, s)));
    }),
  );
  if (ticket !== selecting) return false;
  data.indexEntry = entry;
  data.unknownRun = unknownRun;
  data.run = run;
  data.notes = notes;
  state.run = entry.id === defaultRun(data.runs).id ? null : entry.id;
  renderRuns();
  renderRunMeta();
  renderChannels();
  renderEngineOptions();
  renderCorpusOptions();
  return true;
}

/**
 * Changes the state, writes it into the URL and shows it; the control of a selector gets the
 * focus once it is drawn again, so a keyboard keeps its place.
 */
function update(changes, push = false, focus = null) {
  state = { ...state, ...changes };
  writeUrl(push);
  return render()
    .then(() => {
      if (focus) document.querySelector(focus)?.focus();
    })
    .catch(fail);
}

/** The run controls without a run: none to choose and no versions to show. */
function showNoRun() {
  $("#run").innerHTML = "<option>No run</option>";
  $("#run").disabled = true;
  $("#versions").hidden = true;
}

function fail(error) {
  console.error(error);
  document.body.dataset.loaded = "";
  if (data.run) {
    // the run shown stays chosen, also when another one could not be read
    $("#run").value = data.run.id;
  } else {
    showNoRun();
  }
  $("#panel").innerHTML = `<p class="empty">The results could not be read: ${escape(error.message)}</p>`;
}

function bind() {
  $("#theme").addEventListener("click", () => {
    const next = THEME_ORDER[(THEME_ORDER.indexOf(chosenTheme()) + 1) % THEME_ORDER.length];
    setTheme(next);
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    redrawFigures();
    if (!state.model) renderResults().catch(fail);
  });
  $("#run").addEventListener("change", (event) => {
    selectRun(event.target.value).then((shown) => shown && update({ run: state.run, page: 1, model: null }, true), fail);
  });
  // the run which measures what this one does not (`elsewhere`), beside the header and so
  // outside the panel, whose listener reads every other `data-run` of the page
  $("#run-elsewhere").addEventListener("click", (event) => {
    const link = event.target.closest("[data-run]");
    if (!link || event.metaKey || event.ctrlKey) return;
    event.preventDefault();
    selectRun(link.dataset.run).then(
      (shown) => shown && update({ run: state.run, page: 1, model: null }, true),
      fail,
    );
  });
  $("#channels").addEventListener("click", (event) => {
    const button = event.target.closest("[data-channel-run]");
    if (!button || button.getAttribute("aria-pressed") === "true") return;
    const id = button.dataset.channelRun;
    selectRun(id).then((shown) => {
      if (!shown) return;
      update({ run: state.run, page: 1, model: null }, true);
      document.querySelector(`[data-channel-run="${CSS.escape(id)}"]`)?.focus();
    }, fail);
  });
  for (const [id, name] of [
    ["#f-corpus", "corpus"],
    ["#f-engine", "engine"],
    ["#f-path", "path"],
    ["#f-status", "status"],
  ]) {
    $(id).addEventListener("change", (event) => update({ [name]: event.target.value, page: 1 }));
  }
  let typing = null;
  $("#f-q").addEventListener("input", (event) => {
    clearTimeout(typing);
    typing = setTimeout(() => update({ q: event.target.value.trim(), page: 1 }), 150);
  });
  $("#filters").addEventListener("submit", (event) => event.preventDefault());
  $("#filters").addEventListener("reset", (event) => {
    event.preventDefault();
    update({ corpus: "", engine: "", path: "", status: "", q: "", sort: "", dir: "asc", page: 1 });
  });
  const tabs = TABS.map((t) => $(`#tab-${t}`));
  tabs.forEach((button, k) => {
    button.addEventListener("click", () => update({ tab: TABS[k], page: 1 }));
    button.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      let next = k;
      do {
        next = (next + step + TABS.length) % TABS.length;
      } while (tabs[next].hidden && next !== k);
      tabs[next].focus();
      update({ tab: TABS[next], page: 1 });
    });
  });
  $("#panel").addEventListener("click", (event) => {
    const sort = event.target.closest("[data-sort]");
    if (sort) {
      const key = sort.dataset.sort;
      const numeric = sort.closest("th").classList.contains("num");
      const dir = state.sort === key ? (state.dir === "asc" ? "desc" : "asc") : numeric ? "desc" : "asc";
      update({ sort: key, dir, page: 1 }, false, `[data-sort="${CSS.escape(key)}"]`);
      return;
    }
    // the controls of the comparison of the run times, each kept in the URL
    for (const name of ["timing", "paths", "phase"]) {
      const control = event.target.closest(`[data-${name}]`);
      if (!control) continue;
      const value = control.dataset[name];
      if (control.classList.contains("phase-link")) document.querySelector(".tc")?.scrollIntoView({ block: "start" });
      const focus = `${control.classList.contains("phase-link") ? ".tc " : ""}[data-${name}="${CSS.escape(value)}"]`;
      // a reference chosen for one choice of the paths is chosen again for another
      if (state[name] !== value) update({ [name]: value, ...(name === "paths" ? { ref: "", corpus: "", sel: "", hide: [], page: 1 } : {}) }, false, focus);
      return;
    }
    const corpusButton = event.target.closest("[data-corpus]");
    if (corpusButton) {
      update({ corpus: corpusButton.dataset.corpus, sel: "", page: 1, sort: "", dir: "asc" }, false, "#tc-dataset");
      return;
    }
    const chip = event.target.closest("[data-series]");
    if (chip) {
      const group = chip.dataset.series;
      const hide = state.hide.includes(group) ? state.hide.filter((g) => g !== group) : [...state.hide, group];
      update({ hide }, false, `[data-series="${CSS.escape(group)}"]`);
      return;
    }
    if (event.target.closest("[data-clear-selection]")) {
      selectModel(null);
      return;
    }
    const detailLink = event.target.closest(".model-link-detail");
    if (detailLink && !event.metaKey && !event.ctrlKey && !event.shiftKey && event.button === 0) {
      event.preventDefault();
      update({ model: { dataset: detailLink.dataset.dataset, id: detailLink.dataset.model } }, true);
      window.scrollTo({ top: 0 });
      return;
    }
    const page = event.target.closest("[data-page]");
    if (page && !page.disabled) {
      update({ page: Number(page.dataset.page) });
      return;
    }
    const run = event.target.closest("[data-run]");
    if (run && !event.metaKey && !event.ctrlKey) {
      event.preventDefault();
      selectRun(run.dataset.run).then((shown) => shown && update({ run: state.run, page: 1 }, true), fail);
      return;
    }
    const link = event.target.closest(".model-link");
    if (link && !event.metaKey && !event.ctrlKey && !event.shiftKey && event.button === 0) {
      event.preventDefault();
      update({ model: { dataset: link.dataset.dataset, id: link.dataset.model } }, true);
      window.scrollTo({ top: 0 });
    }
  });
  $("#panel").addEventListener("change", (event) => {
    if (event.target.id === "tc-ref") {
      update({ ref: event.target.value }, false, "#tc-ref");
    } else if (event.target.id === "tc-dataset") {
      // the highlight of a bin is of the corpus it was drawn for; a selected model is carried over
      brushed.models = new Set();
      brushed.label = "";
      update({ corpus: event.target.value, sel: carriedSelection(event.target.value), page: 1, sort: "", dir: "asc" }, false, "#tc-dataset");
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.tab === "timings" && (state.sel || highlighted().size)) selectModel(null);
  });
  $("#detail").addEventListener("click", (event) => {
    const back = event.target.closest("#back");
    if (back && !event.metaKey && !event.ctrlKey && event.button === 0) {
      event.preventDefault();
      update({ model: null }, true);
    }
  });
  window.addEventListener("popstate", () => {
    state = parseState(location.search);
    if (!data.run) {
      // nothing published or the run could not be read: only the controls follow the URL
      syncControls();
      return;
    }
    const runChanged = runOf(data.runs, state.run).id !== data.run.id;
    (runChanged ? selectRun(state.run) : Promise.resolve(true))
      .then((shown) => shown && render())
      .catch(fail);
  });
}

async function main() {
  showTheme();
  bind();
  try {
    const url = new URL("index.json", RESULTS);
    const index = await fetchJson(url);
    const problems = index ? indexProblems(index) : [];
    if (problems.length) {
      throw new Error(`the index of the published runs (${url.pathname}) is not of the shape the dashboard reads: ${problems.join("; ")}`);
    }
    if (!index || !index.runs.length) {
      showNoRun();
      $("#run-meta").textContent = "No results have been published yet: the first run of the corpora publishes them.";
      $("#panel").innerHTML = '<p class="empty">No results yet.</p>';
      document.body.dataset.loaded = "";
      return;
    }
    data.index = index;
    data.runs = [...index.runs].sort((a, b) => b.created.localeCompare(a.created) || b.id.localeCompare(a.id));
    if (!(await selectRun(state.run))) return;
    renderNotes();
    document.body.dataset.loaded = "";
    enableControls(true);
    writeUrl();
    await render();
    document.body.dataset.ready = performance.now().toFixed(0);
  } catch (error) {
    fail(error);
  }
}

fetch(new URL("./vendor/sbmlsim-core/VERSION.json", import.meta.url))
  .then((r) => r.json())
  .then((v) => {
    $("#renderer-version").textContent = v.version;
    // the release of the renderer in the line of the lab, linked to its notes
    const release = $("#core-release a");
    release.textContent = v.version;
    release.href = `https://github.com/matthiaskoenig/sbmlsim-core/releases/tag/v${encodeURIComponent(v.version)}`;
    $("#core-release").hidden = false;
  })
  .catch(() => {});

main();
