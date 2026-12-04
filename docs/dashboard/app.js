// The results dashboard: reads the published results of the scheduled runs (`../results/`) and
// shows them as filters, sortable tables, the detail of a model with its time courses and the
// history of the runs. Plain ES modules, no build step; the figures are drawn by the renderer
// of sbmlsim-core (`vendor/sbmlsim-core`), the state of a view is its URL.

import { attachFigure } from "./vendor/sbmlsim-core/figure.mjs";
import { loadPlot } from "./vendor/sbmlsim-core/plot.mjs";
import {
  DEFAULT_STATE,
  ENGINE_MARKERS,
  TABS,
  cpuText,
  datasetLabel,
  engineColor,
  filterRows,
  formatBytes,
  formatNumber,
  formatSeconds,
  historyRows,
  historySpec,
  indexProblems,
  KIND_LABELS,
  kindOf,
  nearestTimingPoint,
  overview,
  pageOf,
  parseState,
  phasesOf,
  resultStyle,
  resultText,
  rowsOf,
  runProblems,
  SIZE_LABEL,
  sortDatasets,
  sortRows,
  stateToSearch,
  timecourseSpec,
  timingPlots,
  timingSpec,
  REFERENCE_LABEL,
  TIMING_SCALES,
  referenceTimes,
  relativePhases,
  BENCHMARK_RUN,
  BENCHMARK_DEVELOP_RUN,
  CHANNEL_LABELS,
  benchmarkChannels,
  channelOf,
  defaultRun,
  runOf,
  relativeTime,
  NO_OVERHEAD_LABEL,
  nativeTimes,
  overheadPhases,
  overheadRatio,
} from "./data.js";

/** Where the published results are, relative to the page. */
const RESULTS = new URL("../results/", document.baseURI);

/** The key of the theme the viewer chose. */
const THEME_KEY = "sbmlsim-compare-theme";

const $ = (selector) => document.querySelector(selector);

/** The text of a value for HTML. */
function escape(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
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
  redrawFigures();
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
  rows: [],
};

let state = parseState(location.search);

/** The summary of a dataset of a run, fetched once. */
async function summary(run, dataset) {
  const key = `${run}/${dataset}`;
  if (!data.summaries.has(key)) {
    data.summaries.set(
      key,
      fetchJson(new URL(`runs/${run}/summary/${dataset}.json`, RESULTS)).then((s) => (s ? rowsOf(s) : [])),
    );
  }
  return data.summaries.get(key);
}

/** The rows of the datasets of the run of the state. */
async function rowsOfState() {
  const datasets = data.run.datasets.map((d) => d.id).filter((id) => !state.corpus || id === state.corpus);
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
const RUN_HEADINGS = { corpora: "Scheduled runs of the corpora", benchmark: "Speed benchmarks of the benchmark machine" };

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

  const engines = run.engines
    .map((e) => `<dt>${escape(e.engine)} (${escape(e.path)})</dt><dd>${escape(e.versions.join(", "))}</dd>`)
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
      <p class="figure-caption">Time courses thinned at ${run.thinning.tolerance} of the span of the axes of a plot, stored in steps of at most ${run.thinning.resolution} of it.</p></div>`;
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

function renderCorpusOptions() {
  const select = $("#f-corpus");
  const options = sortDatasets(data.run.datasets.map((d) => d.id));
  select.innerHTML =
    '<option value="">All corpora</option>' +
    options.map((id) => `<option value="${escape(id)}">${escape(datasetLabel(id))}</option>`).join("");
  if (state.corpus && !options.includes(state.corpus)) state.corpus = "";
  select.value = state.corpus;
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
  $("#f-corpus").value = state.corpus;
  $("#f-engine").value = state.engine;
  $("#f-path").value = state.path;
  $("#f-status").value = state.status;
  if ($("#f-q").value !== state.q) $("#f-q").value = state.q;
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
  return `<span class="engine-swatch" style="background:${engineColor(engine, currentTheme())}" aria-hidden="true"></span>${escape(engine)}`;
}

/** A difference with a mark when its agreement failed, so a failure is not told by colour alone. */
function difference(value, passed) {
  const text = formatNumber(value);
  if (passed === false) return `<span class="fail-text">${escape(text)} <span aria-label="failed">✕</span></span>`;
  return escape(text);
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
    { name: "core", label: "Against the engine core" },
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
    ...groups.map((g) => `<th scope="colgroup" colspan="${g.name === "reference" || g.name === "python" ? 2 : 3}">${escape(g.label)}</th>`),
    '<th scope="col"></th>',
  ].join("");
  const head2 = [
    ...lead.map((c) => sortHeader(c.key, c.label)),
    ...groups.flatMap((g) => [
      sortHeader(`${g.name}_rel`, "max rel.", true),
      sortHeader(`${g.name}_abs`, "max abs.", true),
      ...(g.name === "core" ? [sortHeader("core_worst", "worst column")] : []),
    ]),
    sortHeader("message", "Message"),
  ].join("");
  const body = rows
    .map((row) => {
      const cells = groups.flatMap((g) => [
        `<td class="num">${difference(row[`${g.name}_rel`], row[`${g.name}_passed`])}</td>`,
        `<td class="num">${escape(formatNumber(row[`${g.name}_abs`]))}</td>`,
        ...(g.name === "core" ? [`<td class="mono">${escape(row.core_worst ?? "-")}</td>`] : []),
      ]);
      return `<tr>${leadCells(row, showDataset)}${cells.join("")}<td class="message-short" title="${escape(row.message ?? "")}">${escape(row.message ?? "")}</td></tr>`;
    })
    .join("");
  const span = lead.length + groups.reduce((n, g) => n + (g.name === "core" ? 3 : 2), 0) + 1;
  return `<table class="table" id="table"><thead><tr class="group">${head1}</tr><tr>${head2}</tr></thead><tbody>${
    body || `<tr><td colspan="${span}" class="empty">No measurement matches the filters.</td></tr>`
  }</tbody></table>`;
}

/** A time relative to sbmlsim-core, e.g. `1.69×`, `-` without one. */
function formatRelative(value) {
  if (value == null || !Number.isFinite(value)) return "-";
  return `${Number(value.toPrecision(3))}×`;
}

function timingTable(rows, all, showDataset, scale, everything = all) {
  const phases = phasesOf(all);
  // relative to sbmlsim-core, a column after the seconds of every phase another engine has; the
  // overhead of the bindings, a column after the seconds of every phase a native path has
  const relative = scale === "relative" ? relativePhases(all) : [];
  const overhead = scale === "overhead" ? overheadPhases(everything) : [];
  const references = new Map(relative.map((p) => [p, referenceTimes(everything, p)]));
  const natives = new Map(overhead.map((p) => [p, nativeTimes(everything, p)]));
  const lead = leadColumns(showDataset);
  const head = [
    ...lead.map((c) => sortHeader(c.key, c.label)),
    ...phases.flatMap((p) => [
      sortHeader(`t:${p}`, p.replaceAll("_", " "), true),
      ...(relative.includes(p) ? [sortHeader(`r:${p}`, `${p.replaceAll("_", " ")} ÷ core`, true)] : []),
      ...(overhead.includes(p) ? [sortHeader(`o:${p}`, `${p.replaceAll("_", " ")} Python ÷ native`, true)] : []),
    ]),
  ].join("");
  const body = rows
    .map(
      (row) =>
        `<tr>${leadCells(row, showDataset)}${phases
          .map((p) => {
            const seconds = `<td class="num">${escape(formatSeconds(row[`t:${p}`]))}</td>`;
            if (overhead.includes(p)) {
              return `${seconds}<td class="num">${escape(formatRelative(overheadRatio(row, p, natives.get(p))))}</td>`;
            }
            if (!relative.includes(p)) return seconds;
            return `${seconds}<td class="num">${escape(formatRelative(relativeTime(row, p, references.get(p))))}</td>`;
          })
          .join("")}</tr>`,
    )
    .join("");
  return `<table class="table" id="table"><thead><tr>${head}</tr></thead><tbody>${
    body ||
    `<tr><td colspan="${lead.length + phases.length + relative.length + overhead.length}" class="empty">No measurement matches the filters.</td></tr>`
  }</tbody></table>`;
}

/**
 * The rows with their times relative to sbmlsim-core as `r:<phase>`, which the table sorts by;
 * the times of the core are read from every row of the run, whatever the filters.
 */
function withRelative(rows, everything) {
  const phases = relativePhases(rows);
  if (!phases.length) return rows;
  const references = new Map(phases.map((p) => [p, referenceTimes(everything, p)]));
  return rows.map((row) => {
    const out = { ...row };
    for (const p of phases) out[`r:${p}`] = relativeTime(row, p, references.get(p));
    return out;
  });
}

/** The rows with the overhead of the bindings as `o:<phase>`, which the table sorts by. */
function withOverhead(rows, everything) {
  const phases = overheadPhases(everything);
  if (!phases.length) return rows;
  const natives = new Map(phases.map((p) => [p, nativeTimes(everything, p)]));
  return rows.map((row) => {
    const out = { ...row };
    for (const p of phases) out[`o:${p}`] = overheadRatio(row, p, natives.get(p));
    return out;
  });
}

/** Milliseconds of a time, e.g. `0.412 ms`. */
function formatMilliseconds(seconds) {
  if (seconds == null || !Number.isFinite(seconds)) return "-";
  return `${Number((seconds * 1e3).toPrecision(3))} ms`;
}

/** The median of numbers, `null` for none. */
function medianOf(values) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

// ------------------------------------------------------------------------------------------------
// the timing plots

/** The results of rows as a short text, the most frequent first, e.g. `not read 35, time limit 2`. */
function resultsText(results) {
  return Object.entries(results)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([result, count]) => `${resultText(result)} ${count.toLocaleString("en")}`)
    .join(", ");
}

/** What a timing plot leaves out: the rows without a time of its phase and the models without a size. */
function timingNotes(plots) {
  return plots
    .map((plot) => {
      const { missing, unsized, drawn, uncored, uncoredRows, means } = plot.data;
      const left = [];
      if (missing.length) {
        const parts = missing.map((m) => `${lineText(m.engine, m.path)} ${m.count.toLocaleString("en")} (${resultsText(m.results)})`);
        left.push(`without a ${plot.phase} time, not drawn: ${parts.join("; ")}`);
      }
      if (unsized) left.push(`of a model without a recorded size, not drawn: ${unsized.toLocaleString("en")}`);
      const overhead = plot.scale === "overhead";
      if (uncored) {
        left.push(
          `of ${uncored.toLocaleString("en")} ${uncored === 1 ? "model" : "models"} without a ${plot.phase} time ${overhead ? "of its native path" : "of sbmlsim-core"}, not drawn: ${uncoredRows.toLocaleString("en")}`,
        );
      }
      const count = `${drawn.toLocaleString("en")} ${drawn === 1 ? "measurement" : "measurements"} drawn`;
      let average = "";
      if (means?.length && overhead) {
        // the ratio and what the bindings add, the median over the models of `python - native`
        const added = (m) =>
          medianOf(plot.data.series.find((s) => s.group === m.group).points.map((p) => p.seconds * (1 - 1 / p.y)));
        average = ` Geometric mean of Python ÷ native over the models, and the median of Python − native: ${means
          .map((m) => `${m.engine} ${formatRelative(m.mean)}, ${formatMilliseconds(added(m))}`)
          .join("; ")}.`;
      } else if (means?.length) {
        average = ` Geometric mean relative to sbmlsim-core (Python): ${means.map((m) => `${lineText(m.engine, m.path)} ${formatRelative(m.mean)}`).join(", ")}.`;
      }
      return `<li><strong>${escape(plot.title)}</strong>: ${escape([count, ...left].join("; "))}.${escape(average)}</li>`;
    })
    .join("");
}

function lineText(engine, path) {
  return path === "python" ? engine : `${engine} (${path})`;
}

/** The tooltip of a timing plot, in the style of the read-out of the renderer. */
function timingTooltip(container) {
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

function showTimingTooltip(container, hit, plot, event) {
  const tooltip = timingTooltip(container);
  const { row } = hit.point;
  const lines = [
    ["simulator", lineText(row.engine, row.path)],
    ...(plot.scale === "relative"
      ? [
          ["relative to sbmlsim-core (Python)", formatRelative(hit.point.y)],
          [plot.phase, formatSeconds(hit.point.seconds)],
          ["sbmlsim-core (Python)", formatSeconds(hit.point.seconds / hit.point.y)],
        ]
      : plot.scale === "overhead"
        ? [
            ["Python ÷ native", formatRelative(hit.point.y)],
            [`${plot.phase}, Python`, formatSeconds(hit.point.seconds)],
            [`${plot.phase}, native`, formatSeconds(hit.point.seconds / hit.point.y)],
            ["Python − native", formatMilliseconds(hit.point.seconds * (1 - 1 / hit.point.y))],
          ]
        : [[plot.phase, formatSeconds(hit.point.y)]]),
    [SIZE_LABEL, hit.point.x.toLocaleString("en")],
    ["result", resultText(row.result)],
  ];
  tooltip.innerHTML = `<div class="sbmlsim-tooltip-label">${escape(row.model)}</div>${lines
    .map(([name, value]) => `<div class="sbmlsim-tooltip-row"><span class="sbmlsim-tooltip-name">${escape(name)}: </span>${escape(value)}</div>`)
    .join("")}`;
  tooltip.hidden = false;
  const box = container.getBoundingClientRect();
  const left = event.clientX - box.left - container.clientLeft;
  const top = event.clientY - box.top - container.clientTop;
  const width = tooltip.offsetWidth;
  const height = tooltip.offsetHeight;
  const x = left + 12 + width > container.clientWidth ? Math.max(0, left - 12 - width) : left + 12;
  const y = top - 12 - height >= 0 ? top - 12 - height : top + 12;
  tooltip.style.left = `${Math.round(x)}px`;
  tooltip.style.top = `${Math.round(y)}px`;
}

/**
 * Draws a timing plot into a container: the renderer draws the figure, whose legend toggles an
 * engine and path (in the other plots of the dataset too); the page reads out the measurement
 * under the pointer (its model, simulator, time and result) and opens its model on a click.
 */
function showTimingFigure(container, plot) {
  let geometry = null;
  let figure = null;
  const hitAt = (event) => {
    const svg = container.querySelector(":scope > svg");
    if (!geometry || !svg || !figure?.handle) return null;
    const rect = svg.getBoundingClientRect();
    const x = ((event.clientX - rect.left) * geometry.width) / rect.width;
    const y = ((event.clientY - rect.top) * geometry.height) / rect.height;
    return nearestTimingPoint(geometry, [plot], x, y, new Set(figure.handle.hidden()), 8);
  };
  const hide = () => {
    const tooltip = container.querySelector(":scope > .timing-tooltip");
    if (tooltip) tooltip.hidden = true;
    container.classList.remove("timing-hit");
  };
  let frame = null;
  const move = (event) => {
    if (frame) cancelAnimationFrame(frame);
    const at = { clientX: event.clientX, clientY: event.clientY, target: event.target };
    frame = requestAnimationFrame(() => {
      frame = null;
      if (at.target.closest?.(".sbmlsim-legend-entry")) return hide();
      const hit = hitAt(at);
      if (!hit) return hide();
      container.classList.add("timing-hit");
      showTimingTooltip(container, hit, plot, at);
    });
  };
  const click = (event) => {
    if (event.target.closest?.(".sbmlsim-legend-entry")) {
      // the renderer toggled the group; the other plots of the dataset follow
      setTimeout(() => syncTimingLegends(container), 0);
      return;
    }
    const hit = hitAt(event);
    if (!hit) return;
    const { row } = hit.point;
    update({ model: { dataset: row.dataset, id: row.model } }, true);
    window.scrollTo({ top: 0 });
  };
  const key = (event) => {
    if (event.target.closest?.(".sbmlsim-legend-entry") && ["Enter", " ", "Spacebar"].includes(event.key)) {
      setTimeout(() => syncTimingLegends(container), 0);
    }
  };
  container.addEventListener("pointermove", move);
  container.addEventListener("pointerleave", hide);
  container.addEventListener("click", click);
  container.addEventListener("keydown", key);
  showFigure(container, (width, theme) => timingSpec(plot, width, theme), {
    // the page reads out a measurement and a click opens its model, so the renderer neither
    // reads out the series nor selects one
    figure: { readout: false, select: false },
    drawn: (renderer, spec) => {
      geometry = renderer.geometry(spec);
      figure = [...figures].find((f) => f.container === container);
      hide();
    },
    dispose: () => {
      if (frame) cancelAnimationFrame(frame);
      container.removeEventListener("pointermove", move);
      container.removeEventListener("pointerleave", hide);
      container.removeEventListener("click", click);
      container.removeEventListener("keydown", key);
    },
  });
}

/** Hides and shows in the other timing plots of a dataset the groups one of them hides. */
function syncTimingLegends(source) {
  const of = (container) => [...figures].find((f) => f.container === container);
  const hidden = new Set(of(source)?.handle?.hidden() ?? []);
  for (const container of document.querySelectorAll(".timing-figure")) {
    if (container === source || container.dataset.dataset !== source.dataset.dataset) continue;
    const handle = of(container)?.handle;
    if (!handle) continue;
    const theirs = new Set(handle.hidden());
    for (const entry of container.querySelectorAll(".sbmlsim-legend-entry[data-legend]")) {
      const group = entry.dataset.legend;
      if (hidden.has(group) !== theirs.has(group)) entry.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    }
  }
}

/** The control of the scale of the timings: the seconds, or the times relative to sbmlsim-core. */
function timingScaleHtml() {
  const labels = { seconds: "Seconds", relative: "Relative to sbmlsim-core", overhead: "Python ÷ native" };
  return `<div class="segmented" role="group" aria-label="Scale of the timings">${TIMING_SCALES.map(
    (scale) =>
      `<button type="button" class="segment" data-timing="${scale}" aria-pressed="${state.timing === scale}">${escape(labels[scale])}</button>`,
  ).join("")}</div>`;
}

/**
 * The timing plots of the datasets of filtered rows: per dataset a figure per phase, the times
 * relative to sbmlsim-core read from every row of a dataset (`all`), whatever the filters.
 */
function timingPlotsHtml(rows, all = rows) {
  const datasets = sortDatasets(new Set(rows.map((r) => r.dataset)));
  if (!datasets.length) return { html: "", plots: [] };
  const shown = [];
  const sections = datasets
    .map((dataset, k) => {
      const of = rows.filter((r) => r.dataset === dataset);
      const plots = timingPlots(
        of,
        state.timing,
        all.filter((r) => r.dataset === dataset),
      ).filter((plot) => plot.data.drawn > 0);
      const sized = new Set(of.filter((r) => r.size).map((r) => r.model)).size;
      const models = new Set(of.map((r) => r.model)).size;
      const figuresHtml = plots
        .map((plot) => {
          shown.push({ id: `timing-${k}-${plot.phase}`, plot });
          return `<div class="figure timing-figure" id="timing-${k}-${plot.phase}" data-dataset="${escape(dataset)}"><p class="figure-placeholder">Drawing the ${escape(plot.title.toLowerCase())}…</p></div>`;
        })
        .join("");
      const body = plots.length
        ? `<div class="timing-figures">${figuresHtml}</div><ul class="timing-notes">${timingNotes(plots)}</ul>`
        : `<p class="empty timing-empty">${
            sized
              ? state.timing === "relative"
                ? "No measurement of the filters has a time, a size and a time of sbmlsim-core on its model."
                : state.timing === "overhead"
                  ? "No measurement of the filters has a Python path with a native path on its model: the native benchmark measures both."
                  : "No measurement of the filters has a time and a size."
              : `This run records no size of its ${models === 1 ? "model" : "models"}; the runs which record it draw their timings here.`
          }</p>`;
      return `<section class="timing-dataset" aria-labelledby="timing-heading-${k}">
        <h3 class="section-title" id="timing-heading-${k}">${escape(datasetLabel(dataset))} <span class="count">${models.toLocaleString("en")} ${models === 1 ? "model" : "models"}</span></h3>
        ${body}</section>`;
    })
    .join("");
  const html = `<section class="timing-plots" aria-labelledby="timing-plots-heading">
    <div class="timing-head"><h2 class="section-title" id="timing-plots-heading">Timings over the size of the models</h2>${timingScaleHtml()}</div>
    ${
      shown.length
        ? `<p class="timing-intro">${
            state.timing === "overhead"
              ? `The overhead of the Python bindings of every engine which has a native path: the time of its Python path over the time of its native path on the same model and phase (sbmlsim-core through sbmlsim against its Rust crates, roadrunner and AMICI through sbmlsim-compare against their C++), over the species and parameters of the model, both on log scales. 1 is no overhead, on the dashed line (${escape(NO_OVERHEAD_LABEL)}), and a point above it is that many times its native time; the load of sbmlsim-core is compared with the instantiation of its compiled module. The geometric mean of every engine over the models, the mean of ratios, and the median of what the bindings add are given below the plots; the pointer reads out both times. A model without a time of the native path is not drawn and is counted below the plots.`
              : state.timing === "relative"
              ? `The time of every measurement relative to the time of sbmlsim-core (through python) on the same model and phase, over the species and parameters of its model, both on log scales: sbmlsim-core is 1, on the dashed line (${escape(REFERENCE_LABEL)}), and a point above it is that many times slower. The geometric mean of every engine and path over the models, the mean of ratios, is given below the plots. A colour and a marker per engine, a native path hollow; the pointer reads out the ratio and both times and a click opens its model. A model without a time of sbmlsim-core, and a measurement without a time of the phase, are not drawn and are counted below the plots.`
              : "The median time of every measurement over the species and parameters of its model, both on log scales: a colour and a marker per engine, a native path hollow. A legend entry hides or shows an engine and path in the plots of its corpus; the pointer reads out a measurement and a click opens its model. A measurement without a time of the phase (it failed, timed out or was not read) is not drawn and is counted below the plots."
          }</p>`
        : ""
    }
    ${sections}</section>`;
  return { html, plots: shown };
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
  const label = path === "python" ? engine : `${engine} (${path})`;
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
  $("#panel").innerHTML = `${datasetNote(state.corpus)}
    <div class="panel-bar"><p>The models which pass per engine and path in every run${state.corpus || state.engine || state.path ? ", for the filters" : ""}: a colour and a marker per engine, a line per path; the table below lists every series at every run.</p></div>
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

async function renderResults() {
  if (!data.run) return;
  disposeFigures();
  const all = data.rows;
  const filtered = filterRows(all, state);
  if (state.tab === "history") {
    renderHistory();
    return;
  }
  const onTimings = state.tab === "timings";
  const timed =
    onTimings && state.timing === "relative"
      ? withRelative(filtered, all)
      : onTimings && state.timing === "overhead"
        ? withOverhead(filtered, all)
        : filtered;
  const sorted = sortRows(timed, state.sort, state.dir);
  const { rows, page, pages } = pageOf(sorted, state.page);
  state.page = page;
  const showDataset = !state.corpus;
  const timings = state.tab === "timings";
  const table = timings ? timingTable(rows, filtered, showDataset, state.timing, all) : agreementTable(rows, filtered, showDataset);
  const timing = timings ? timingPlotsHtml(filtered, all) : { html: "", plots: [] };
  $("#panel").innerHTML = `${datasetNote(state.corpus)}${overviewHtml(filtered)}${timing.html}
    <h2 class="section-title">${timings ? "Timings" : "Agreement"}</h2>
    <div class="panel-bar">${pager(page, pages, filtered.length)}</div>
    <div class="table-wrap" tabindex="0" role="region" aria-label="${timings ? "Timings" : "Agreement"}">${table}</div>`;
  for (const { id, plot } of timing.plots) showTimingFigure(document.getElementById(id), plot);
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
      return `<div><strong>${name}</strong>: ${difference(a.max_rel, a.passed)} rel., ${escape(formatNumber(a.max_abs))} abs.${a.worst ? ` in <code>${escape(a.worst)}</code>` : ""}${criterion ? ` <span class="count">(${escape(criterion)})</span>` : ""}</div>`;
    })
    .join("");
}

function timingLines(m) {
  return Object.entries(m.timings ?? {})
    .map(([phase, t]) => `<div>${escape(phase.replaceAll("_", " "))}: ${escape(formatSeconds(t.median))}${t.rounds?.length > 1 ? ` <span class="count">(${t.rounds.length} rounds)</span>` : ""}</div>`)
    .join("");
}

function measurementRows(measurements) {
  return measurements
    .map(
      (m) =>
        `<tr><td>${engineCell(m.engine.name)}</td><td>${escape(m.path)}</td><td class="mono">${escape(m.engine.version ?? "-")}</td><td>${badge(m.result)}</td><td class="message">${agreementLines(m) || "-"}</td><td>${timingLines(m) || "-"}</td><td class="message">${escape(m.status.message ?? "")}</td></tr>`,
    )
    .join("");
}

/** The measurements of a model as cards, which a phone shows instead of the table. */
function measurementCards(measurements) {
  return measurements
    .map((m) => {
      const rows = [
        ["Version", `<code>${escape(m.engine.version ?? "-")}</code>`],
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
    engine: { name: row.engine, version: null },
    path: row.path,
    result: row.result,
    status: { message: row.message },
    agreement: Object.fromEntries(
      ["core", "reference", "python"]
        .filter((name) => row[`${name}_passed`] != null)
        .map((name) => [name, { max_rel: row[`${name}_rel`], max_abs: row[`${name}_abs`], worst: row[`${name}_worst`], passed: row[`${name}_passed`] }]),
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
  $("#filters").hidden = detail;
  renderNotes();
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
      if (s) data.summaries.set(`${run.id}/${d.id}`, Promise.resolve(rowsOf(s)));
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
  renderCorpusOptions();
  return true;
}

function update(changes, push = false) {
  state = { ...state, ...changes };
  writeUrl(push);
  render().catch(fail);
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
    if (!state.model) renderResults();
  });
  $("#run").addEventListener("change", (event) => {
    selectRun(event.target.value).then((shown) => shown && update({ run: state.run, page: 1, model: null }, true), fail);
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
      const next = (k + step + TABS.length) % TABS.length;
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
      update({ sort: key, dir, page: 1 });
      document.querySelector(`[data-sort="${CSS.escape(key)}"]`)?.focus();
      return;
    }
    const timing = event.target.closest("[data-timing]");
    if (timing) {
      const scale = timing.dataset.timing;
      // a sort by a relative column or an overhead has nothing to sort in another scale
      const drop =
        (scale !== "relative" && state.sort.startsWith("r:")) || (scale !== "overhead" && state.sort.startsWith("o:"));
      update({ timing: scale, ...(drop ? { sort: "", dir: "asc" } : {}), page: 1 });
      document.querySelector(`[data-timing="${CSS.escape(scale)}"]`)?.focus();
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
      $("#run-meta").textContent = "No results have been published yet: the first scheduled run of the corpora publishes them.";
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
  })
  .catch(() => {});

main();
