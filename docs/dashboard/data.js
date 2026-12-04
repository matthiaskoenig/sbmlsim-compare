// The data of the dashboard: the published results read into rows, the filters, the sorting,
// the state of a view in its URL and the figures the page draws. Plain functions without the
// DOM, so they run in a page and in Node (`tests/dashboard/data.test.mjs`).

/** The engines in the order of every table, the engine core first. */
export const ENGINES = ["core", "roadrunner", "copasi", "amici"];

/** The paths an engine is driven through. */
export const PATHS = ["python", "rust", "cpp"];

/** The rows of a table on one page. */
export const PAGE_SIZE = 100;

/** The phases in the order of the tables, others after them by name. */
export const PHASES = [
  "load",
  "first_compile",
  "compile",
  "instantiate",
  "runtime",
  "simulate",
  "scan_serial",
  "scan_parallel",
];

/** The names of the corpora as the page shows them. */
const CORPUS_LABELS = {
  "sbml-testsuite": "SBML Test Suite",
  "petab-testsuite": "PEtab test suite",
  "petab-benchmark": "PEtab benchmark collection",
  biomodels: "BioModels",
  "complex-models": "Complex models",
  benchmark: "Benchmark models",
  dosing: "Dosed simulations",
};

/** The label of a dataset: its corpus, and the native benchmark for a native one. */
export function datasetLabel(id) {
  const native = id.startsWith("native-");
  const corpus = native ? id.slice("native-".length) : id;
  const label = CORPUS_LABELS[corpus] ?? corpus;
  return native ? `${label} (native)` : label;
}

/** The order of datasets: the corpora runs first, then the native benchmark, by label. */
export function sortDatasets(ids) {
  return [...ids].sort((a, b) => {
    const na = a.startsWith("native-");
    const nb = b.startsWith("native-");
    if (na !== nb) return na ? 1 : -1;
    return datasetLabel(a).localeCompare(datasetLabel(b));
  });
}

/**
 * The presentation of a result: a symbol and a tone, so a status is never told by its colour
 * alone; the text is the result itself.
 */
export function resultStyle(result) {
  switch (result) {
    case "pass":
      return { symbol: "✓", tone: "good" };
    case "differs":
    case "tolerance":
    case "repeat":
      return { symbol: "≠", tone: "warning" };
    case "unstable":
      return { symbol: "~", tone: "warning" };
    case "time_limit":
      return { symbol: "⧗", tone: "serious" };
    case "not_read":
    case "unsupported":
    case "not_converted":
    case "conversion":
    case "no_reference":
    case "not_compared":
      return { symbol: "○", tone: "neutral" };
    default:
      return { symbol: "✕", tone: "critical" };
  }
}

/** The result of a row as the page writes it. */
export function resultText(result) {
  return String(result ?? "-").replaceAll("_", " ");
}

/**
 * The rows of a summary (`comparesummary/1`): an object per measurement with the model, the
 * dataset and every column by its name.
 *
 * @param {object} summary the summary of a dataset
 * @returns {object[]} the rows
 */
export function rowsOf(summary) {
  if (summary.contract !== "comparesummary/1") {
    throw new Error(`no comparesummary/1 but ${summary.contract}`);
  }
  const { columns, models } = summary;
  return summary.rows.map((values) => {
    const row = { dataset: summary.dataset, corpus: summary.corpus };
    columns.forEach((name, k) => {
      row[name] = values[k];
    });
    const model = models[row.model];
    row.model = model.id;
    row.key = model.key;
    row.timecourses = model.timecourses;
    row.size = model.size ?? null;
    return row;
  });
}

/** The type of a value as the problems of a published file name it. */
function typeOf(value) {
  if (value === null) return "null";
  if (Array.isArray(value)) return "array";
  return typeof value;
}

/** The problems of the fields of an object: a field missing or not of its type. */
function fieldProblems(object, fields, prefix = "") {
  const problems = [];
  for (const [path, type] of fields) {
    const value = path.split(".").reduce((o, name) => (o !== null && typeof o === "object" ? o[name] : undefined), object);
    if (value === undefined) problems.push(`${prefix}${path} is missing`);
    else if (!type.split("|").includes(typeOf(value))) {
      problems.push(`${prefix}${path} is ${typeOf(value)}, not ${type.replaceAll("|", " or ")}`);
    }
  }
  return problems;
}

/** The contract of the index of the published runs, `index.json`. */
export const INDEX_CONTRACT = "compareindex/1";

/** The contract of a published run, `runs/<id>/run.json`. */
export const RUN_CONTRACT = "comparerun/1";

/**
 * What the dashboard cannot read in the index of the published runs: nothing for an index it
 * reads, else a sentence per problem which names the field.
 *
 * @param {unknown} index the parsed `index.json`
 * @returns {string[]} the problems
 */
export function indexProblems(index) {
  if (typeOf(index) !== "object") return [`it is ${typeOf(index)}, not an object`];
  if (index.contract !== INDEX_CONTRACT) return [`it is no ${INDEX_CONTRACT} but ${index.contract ?? "has no contract"}`];
  if (!Array.isArray(index.runs)) return [`runs is ${index.runs === undefined ? "missing" : `${typeOf(index.runs)}, not array`}`];
  return index.runs.flatMap((run, k) =>
    typeOf(run) === "object"
      ? fieldProblems(
          run,
          [
            ["id", "string"],
            ["created", "string"],
          ],
          `runs[${k}].`,
        )
      : [`runs[${k}] is ${typeOf(run)}, not object`],
  );
}

/** The fields of a run (`comparerun/1`) which the dashboard reads, with their types. */
const RUN_FIELDS = [
  ["id", "string"],
  ["created", "string"],
  ["measured.first", "string"],
  ["measured.last", "string"],
  ["engines", "array"],
  ["packages", "object"],
  ["python", "array"],
  ["machines", "array"],
  ["datasets", "array"],
  ["thinning.tolerance", "number"],
  ["thinning.resolution", "number"],
  ["notes.timings", "string"],
  ["notes.run", "string|null"],
  ["bytes", "number"],
];

/**
 * What the dashboard cannot read in a published run: nothing for a run it reads, else a sentence
 * per problem which names the field.
 *
 * @param {unknown} run the parsed `run.json`
 * @returns {string[]} the problems
 */
export function runProblems(run) {
  if (typeOf(run) !== "object") return [`it is ${typeOf(run)}, not an object`];
  if (run.contract !== RUN_CONTRACT) return [`it is no ${RUN_CONTRACT} but ${run.contract ?? "has no contract"}`];
  const problems = fieldProblems(run, RUN_FIELDS);
  if (Array.isArray(run.datasets)) {
    run.datasets.forEach((dataset, k) => {
      problems.push(
        ...(typeOf(dataset) === "object"
          ? fieldProblems(
              dataset,
              [
                ["id", "string"],
                ["version", "string"],
                ["models", "number"],
              ],
              `datasets[${k}].`,
            )
          : [`datasets[${k}] is ${typeOf(dataset)}, not object`]),
      );
    });
  }
  return problems;
}

/** The phases of rows, in the order of `PHASES`, others after them by name. */
export function phasesOf(rows) {
  const found = new Set();
  for (const row of rows) {
    for (const name of Object.keys(row)) {
      if (name.startsWith("t:") && row[name] != null) found.add(name.slice(2));
    }
  }
  const known = PHASES.filter((p) => found.has(p));
  const others = [...found].filter((p) => !PHASES.includes(p)).sort();
  return [...known, ...others];
}

/** The state of a view without a choice: every corpus, engine, path and status. */
export const DEFAULT_STATE = Object.freeze({
  run: null,
  corpus: "",
  engine: "",
  path: "",
  status: "",
  q: "",
  tab: "agreement",
  sort: "",
  dir: "asc",
  page: 1,
  model: null,
  timing: "seconds",
});

/** The tabs of the results. */
export const TABS = ["agreement", "timings", "history"];

/** The id of a link to the latest run of the speed benchmarks on the releases, e.g. `?run=benchmark`. */
export const BENCHMARK_RUN = "benchmark";

/** The id of a link to the latest run of the speed benchmarks on the development heads of the engines. */
export const BENCHMARK_DEVELOP_RUN = "benchmark-develop";

/** The engines of a run of the benchmark (its `channel`) as the page names them. */
export const CHANNEL_LABELS = { release: "Releases", develop: "Development heads" };

/**
 * The engines a run of the speed benchmarks measured, `release` for a run which names none (every
 * run before the channels); `null` for a run of the corpora.
 *
 * @param {object} run a run of the index or its run.json
 * @returns {string|null} `release`, `develop` or `null`
 */
export function channelOf(run) {
  if (run.kind !== "benchmark") return null;
  return run.channel ?? "release";
}

/**
 * The latest run of the speed benchmarks of a channel.
 *
 * @param {object[]} runs the runs of the index, the latest first
 * @param {string} channel `release` or `develop`
 * @returns {object|undefined} the run
 */
export function latestBenchmark(runs, channel) {
  return runs.find((run) => channelOf(run) === channel);
}

/**
 * The latest run of the speed benchmarks of every channel, for the choice between the releases
 * and the development heads which a run of the benchmark offers; the run itself for its own
 * channel, so the choice shows the run which is open.
 *
 * @param {object[]} runs the runs of the index, the latest first
 * @param {object} run the run which is shown
 * @returns {{channel: string, run: object}[]} a run per channel which has one, in the order of `CHANNEL_LABELS`
 */
export function benchmarkChannels(runs, run) {
  const own = channelOf(run);
  if (own === null) return [];
  return Object.keys(CHANNEL_LABELS)
    .map((channel) => ({ channel, run: channel === own ? run : latestBenchmark(runs, channel) }))
    .filter((entry) => entry.run !== undefined);
}

/**
 * The run a view shows without a choice: the latest run of the corpora, since a run of the speed
 * benchmarks (`kind: benchmark`, the benchmark machine) measures five models only; the latest run
 * of any kind when there is no run of the corpora.
 *
 * @param {object[]} runs the runs of the index, the latest first
 * @returns {object|undefined} the run
 */
export function defaultRun(runs) {
  return runs.find((run) => run.kind !== "benchmark") ?? runs[0];
}

/**
 * The run of an id of a link: the run of the index of that id, the latest run of the speed
 * benchmarks on the releases for `BENCHMARK_RUN` (the headline of the benchmark) and on the
 * development heads for `BENCHMARK_DEVELOP_RUN`, each the latest run of the benchmark of the
 * other channel when its own has none, else the default run (`defaultRun`).
 *
 * @param {object[]} runs the runs of the index, the latest first
 * @param {string|null} id the id of the link
 * @returns {object|undefined} the run
 */
export function runOf(runs, id) {
  if (id === BENCHMARK_RUN || id === BENCHMARK_DEVELOP_RUN) {
    const channel = id === BENCHMARK_RUN ? "release" : "develop";
    return latestBenchmark(runs, channel) ?? runs.find((run) => run.kind === "benchmark") ?? defaultRun(runs);
  }
  return runs.find((run) => run.id === id) ?? defaultRun(runs);
}

/**
 * The scales of the timings: the seconds of a measurement, its time relative to the time of
 * sbmlsim-core on the same model and phase (`relativeTime`), or the overhead of the Python
 * bindings of its engine, its Python path over its native path (`overheadRatio`).
 */
export const TIMING_SCALES = ["seconds", "relative", "overhead"];

/**
 * The state of a view read from the query of its URL; an unknown value is the default.
 *
 * @param {string} search the query, e.g. `location.search`
 * @returns {object} the state
 */
export function parseState(search) {
  const params = new URLSearchParams(search);
  const state = { ...DEFAULT_STATE };
  for (const name of ["run", "corpus", "engine", "path", "status", "q", "sort"]) {
    const value = params.get(name);
    if (value) state[name] = value;
  }
  if (state.engine && !ENGINES.includes(state.engine)) state.engine = "";
  if (state.path && !PATHS.includes(state.path)) state.path = "";
  const tab = params.get("tab");
  if (TABS.includes(tab)) state.tab = tab;
  const timing = params.get("timing");
  if (TIMING_SCALES.includes(timing)) state.timing = timing;
  if (params.get("dir") === "desc") state.dir = "desc";
  const page = Number.parseInt(params.get("page") ?? "", 10);
  if (Number.isFinite(page) && page > 1) state.page = page;
  const model = params.get("model");
  if (model && model.includes(":")) {
    const at = model.indexOf(":");
    state.model = { dataset: model.slice(0, at), id: model.slice(at + 1) };
  }
  return state;
}

/**
 * The query of a state, without the values which are the default, so a link is short.
 *
 * @param {object} state the state
 * @returns {string} the query with its `?`, or an empty text
 */
export function stateToSearch(state) {
  const params = new URLSearchParams();
  for (const name of ["run", "corpus", "engine", "path", "status", "q", "tab", "timing", "sort", "dir"]) {
    const value = state[name];
    if (value != null && value !== "" && value !== DEFAULT_STATE[name]) params.set(name, value);
  }
  if (state.page > 1) params.set("page", String(state.page));
  if (state.model) params.set("model", `${state.model.dataset}:${state.model.id}`);
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** Whether a row has the status a filter names: `pass`, `fail` (any other) or a result. */
function hasStatus(row, status) {
  if (!status) return true;
  if (status === "pass") return row.result === "pass";
  if (status === "fail") return row.result !== "pass";
  return row.result === status;
}

/**
 * The rows a state keeps: its corpus, engine, path and status, and the models whose id holds
 * every word of its search, ignoring case.
 */
export function filterRows(rows, state) {
  const words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
  return rows.filter(
    (row) =>
      (!state.corpus || row.dataset === state.corpus) &&
      (!state.engine || row.engine === state.engine) &&
      (!state.path || row.path === state.path) &&
      hasStatus(row, state.status) &&
      words.every((word) => row.model.toLowerCase().includes(word)),
  );
}

/** The order of the engines and paths, then the model and the dataset, of the default sort. */
function naturalOrder(a, b) {
  return (
    a.dataset.localeCompare(b.dataset) ||
    a.model.localeCompare(b.model, undefined, { numeric: true }) ||
    ENGINES.indexOf(a.engine) - ENGINES.indexOf(b.engine) ||
    PATHS.indexOf(a.path) - PATHS.indexOf(b.path)
  );
}

/**
 * The rows sorted by a column; a missing value goes last in either direction, and equal values
 * keep the natural order.
 *
 * @param {object[]} rows the rows
 * @param {string} key the column, `""` for the natural order
 * @param {"asc"|"desc"} dir the direction
 * @returns {object[]} a sorted copy
 */
export function sortRows(rows, key, dir = "asc") {
  const sorted = [...rows];
  if (!key) return sorted.sort(naturalOrder);
  const sign = dir === "desc" ? -1 : 1;
  return sorted.sort((a, b) => {
    const x = a[key];
    const y = b[key];
    const xMissing = x == null || x === "";
    const yMissing = y == null || y === "";
    if (xMissing || yMissing) {
      return xMissing === yMissing ? naturalOrder(a, b) : xMissing ? 1 : -1;
    }
    let order;
    if (typeof x === "number" && typeof y === "number") order = x - y;
    else if (typeof x === "boolean" && typeof y === "boolean") order = Number(x) - Number(y);
    else order = String(x).localeCompare(String(y), undefined, { numeric: true });
    return order * sign || naturalOrder(a, b);
  });
}

/** The rows of a page and the pages there are; a page beyond the last is the last. */
export function pageOf(rows, page, size = PAGE_SIZE) {
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const current = Math.min(Math.max(1, page), pages);
  return { rows: rows.slice((current - 1) * size, current * size), page: current, pages };
}

/** The kind of a dataset: `corpus` for a corpus run, `native` for the native benchmark. */
export function kindOf(dataset) {
  return dataset.startsWith("native-") ? "native" : "corpus";
}

/** The names of the kinds of datasets as the page shows them. */
export const KIND_LABELS = { corpus: "Corpus runs", native: "Native benchmark" };

/**
 * The overview of rows per kind of dataset, engine and path: the measurements, how many pass,
 * the other results and the median of the timed simulation. The corpus runs and the native
 * benchmark simulate different things, so their rows are never counted together.
 */
export function overview(rows) {
  const groups = new Map();
  for (const row of rows) {
    const kind = kindOf(row.dataset);
    const key = `${kind}/${row.engine}/${row.path}`;
    if (!groups.has(key)) {
      groups.set(key, { kind, engine: row.engine, path: row.path, total: 0, pass: 0, results: {}, simulate: [] });
    }
    const group = groups.get(key);
    group.total += 1;
    if (row.result === "pass") group.pass += 1;
    else group.results[row.result] = (group.results[row.result] ?? 0) + 1;
    if (row["t:simulate"] != null) group.simulate.push(row["t:simulate"]);
  }
  const kinds = Object.keys(KIND_LABELS);
  return [...groups.values()]
    .sort(
      (a, b) =>
        kinds.indexOf(a.kind) - kinds.indexOf(b.kind) ||
        ENGINES.indexOf(a.engine) - ENGINES.indexOf(b.engine) ||
        PATHS.indexOf(a.path) - PATHS.indexOf(b.path),
    )
    .map(({ simulate, ...group }) => ({ ...group, simulate: median(simulate) }));
}

/** The median of numbers, `null` of none. */
export function median(values) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/** A number with 3 significant digits, `-` without one. */
export function formatNumber(value) {
  if (value == null || !Number.isFinite(value)) return "-";
  if (value === 0) return "0";
  const magnitude = Math.abs(value);
  return magnitude >= 1e-3 && magnitude < 1e5
    ? String(Number(value.toPrecision(3)))
    : value.toExponential(2).replace(/\.?0+e/, "e");
}

/** A duration in seconds with its unit, `-` without one. */
export function formatSeconds(value) {
  if (value == null || !Number.isFinite(value)) return "-";
  if (value >= 1) return `${Number(value.toPrecision(3))} s`;
  if (value >= 1e-3) return `${Number((value * 1e3).toPrecision(3))} ms`;
  return `${Number((value * 1e6).toPrecision(3))} µs`;
}

/** A size in bytes, e.g. `3.2 MB`. */
export function formatBytes(size) {
  for (const [unit, scale] of [["GB", 1e9], ["MB", 1e6], ["kB", 1e3]]) {
    if (size >= scale) return `${(size / scale).toFixed(1)} ${unit}`;
  }
  return `${size} B`;
}

/** The plots in a row of a figure on a page of a width. */
export function figureColumns(width) {
  if (width >= 880) return 3;
  if (width >= 560) return 2;
  return 1;
}

/**
 * The colours of the engines, light and dark: the one definition of the site, which every figure,
 * legend, swatch and marker of the dashboard reads through `engineColor` and the static figures of
 * the documentation through `sbmlsim_compare.palette` (its light values, which a test keeps equal).
 * Each has a contrast of at least 3:1 against the surface and the page of its theme (the graphics
 * of WCAG 1.4.11), and the four stay apart under deuteranopia, protanopia and tritanopia (CIEDE2000
 * of at least 12 in light and 15 in dark between any two, simulated after Machado et al. 2009):
 * the amber of AMICI is a dark gold and the orange of roadrunner a burnt orange in light, since a
 * brighter amber has no 3:1 on white and a brighter orange is the gold to a deuteranope.
 * `tests/dashboard/palette.test.mjs` computes both.
 */
export const ENGINE_COLORS = {
  core: { light: "#1a71e6", dark: "#3580de" },
  roadrunner: { light: "#a95117", dark: "#cc6320" },
  copasi: { light: "#219d7e", dark: "#43be9c" },
  amici: { light: "#be7e09", dark: "#f3a129" },
};

/** The line of a path, so the paths of an engine are told apart without colour. */
export const PATH_LINES = { python: "solid", rust: "dashed", cpp: "dotted" };

/**
 * The width of the line of an engine in a figure of time courses: the engine core widest, each
 * later engine narrower, so lines which lie on each other stay visible as stripes.
 */
export const ENGINE_WIDTHS = { core: 4, roadrunner: 2.75, copasi: 1.75, amici: 1 };

/**
 * The marker of an engine in the history, so engines at the same count are told apart without
 * colour: each a shape of its own, the engine core largest and each later engine smaller, so
 * markers on each other stay visible as rings.
 */
export const ENGINE_MARKERS = {
  core: { type: "circle", size: 13 },
  roadrunner: { type: "square", size: 10 },
  copasi: { type: "triangle", size: 9 },
  amici: { type: "diamond", size: 6 },
};

/** The colour of an engine in a theme, `light` or `dark`. */
export function engineColor(engine, theme = "light") {
  return ENGINE_COLORS[engine]?.[theme] ?? (theme === "dark" ? "#9c9c9c" : "#666666");
}

/** The label of an engine and a path in a figure: the engine, with a native path in brackets. */
function lineLabel(engine, path) {
  return path === "python" ? engine : `${engine} (${path})`;
}

/** The height of a row of plots on a page of a width. */
function rowHeight(width) {
  return width < 560 ? 220 : 240;
}

/**
 * The values of the integers of a scale (`low + k * step`), each stored as the difference to the
 * integer of the value before it, a gap `null`.
 */
export function decode(differences, scale) {
  let k = 0;
  return differences.map((d) => {
    if (d == null) return null;
    k += d;
    return scale.low + k * scale.step;
  });
}

/**
 * The figure of the time courses of a model (`comparemodel/1`): a plot per column with the line
 * of every engine and path, the paths told apart by their line, in rows for a width.
 *
 * @param {object} model the file of the model
 * @param {number} width the width in pixels
 * @param {"light"|"dark"} theme the theme the colours are for
 * @returns {object|null} the `figure/1` spec, `null` without time courses
 */
export function timecourseSpec(model, width, theme = "light") {
  const timecourses = model.timecourses;
  if (!timecourses || !timecourses.columns.length) return null;
  const count = timecourses.columns.length;
  const columns = Math.min(figureColumns(width), count);
  const rows = Math.ceil(count / columns);
  const units = timecourses.units ?? {};
  const plots = timecourses.columns.map((name, k) => ({
    id: `p${k}`,
    row: Math.floor(k / columns),
    column: k % columns,
    title: units[name] ? `${name} [${units[name]}]` : name,
    x: units.time ? { label: "time", unit: units.time } : { label: "time (unit of the model)" },
    y: { label: name, label_visible: false },
    elements: timecourses.lines
      .filter((line) => line.points[k])
      .map((line) => {
        const [x, y] = line.points[k];
        const group = `${line.engine}/${line.path}`;
        return {
          id: `${group}/${k}`,
          kind: "curve",
          label: lineLabel(line.engine, line.path),
          legend: group,
          x: decode(x, timecourses.time),
          y: decode(y, timecourses.scales[k]),
          style: {
            color: engineColor(line.engine, theme),
            line: { type: PATH_LINES[line.path] ?? "solid", width: ENGINE_WIDTHS[line.engine] ?? 1.5 },
          },
        };
      }),
  }));
  return {
    contract: "figure/1",
    width: Math.max(240, Math.floor(width)),
    height: rows * rowHeight(width),
    grid: { rows, columns, wspace: columns > 1 ? 0.35 : 0.3, hspace: 0.6 },
    legend: { scope: "plot", position: "bottom" },
    plots,
  };
}

/**
 * The models which pass per run of every dataset, engine and path a state keeps, the read-out of
 * the history: every series at every run, also the ones a figure draws on each other.
 *
 * @param {object} index the index of the runs (`compareindex/1`)
 * @param {object} state the state of the view
 * @param {number} [last] the latest runs, every run without
 * @returns {{runs: object[], rows: {dataset: string, engine: string, path: string, counts: (number[]|null)[]}[]}}
 */
export function historyRows(index, state, last = Infinity) {
  const runs = (index.runs ?? []).slice(-last);
  const keys = new Map();
  for (const run of runs) {
    for (const [dataset, counts] of Object.entries(run.counts ?? {})) {
      if (state.corpus && dataset !== state.corpus) continue;
      for (const key of Object.keys(counts)) {
        const [engine, path] = key.split("/");
        if ((state.engine && engine !== state.engine) || (state.path && path !== state.path)) continue;
        keys.set(`${dataset}|${key}`, { dataset, engine, path });
      }
    }
  }
  const order = sortDatasets(new Set([...keys.values()].map((k) => k.dataset)));
  const rows = [...keys.values()]
    .sort(
      (a, b) =>
        order.indexOf(a.dataset) - order.indexOf(b.dataset) ||
        ENGINES.indexOf(a.engine) - ENGINES.indexOf(b.engine) ||
        PATHS.indexOf(a.path) - PATHS.indexOf(b.path),
    )
    .map((k) => ({ ...k, counts: runs.map((run) => run.counts?.[k.dataset]?.[`${k.engine}/${k.path}`] ?? null) }));
  return { runs, rows };
}

/**
 * The figure of the history of the runs: a plot per dataset with the models which pass per
 * engine and path over the runs, for the datasets, engines and paths a state keeps.
 *
 * @param {object} index the index of the runs (`compareindex/1`)
 * @param {object} state the state of the view
 * @param {number} width the width in pixels
 * @param {"light"|"dark"} theme the theme the colours are for
 * @returns {object|null} the `figure/1` spec, `null` when nothing is left
 */
export function historySpec(index, state, width, theme = "light") {
  const runs = index.runs ?? [];
  const datasets = sortDatasets(
    new Set(runs.flatMap((run) => Object.keys(run.counts ?? {}))),
  ).filter((id) => !state.corpus || id === state.corpus);
  const keep = (key) => {
    const [engine, path] = key.split("/");
    return (!state.engine || engine === state.engine) && (!state.path || path === state.path);
  };
  const shown = datasets.filter((id) => runs.some((run) => Object.keys(run.counts?.[id] ?? {}).some(keep)));
  if (!shown.length) return null;
  const columns = Math.min(figureColumns(width), shown.length);
  const rows = Math.ceil(shown.length / columns);
  const ticks = runs.map((_run, k) => k);
  const labels = runs.map((run) => run.created.slice(0, 10));
  const step = Math.max(1, Math.ceil(runs.length / (width < 560 ? 4 : 8)));
  // a count of a few models has the integers as its ticks, not halves
  const integerTicks = (id, keys) => {
    const most = Math.max(0, ...runs.flatMap((run) => keys.map((key) => run.counts?.[id]?.[key]?.[0] ?? 0)));
    return most <= 6 ? { max: Math.max(1, most) * 1.05, ticks: Array.from({ length: Math.max(1, most) + 1 }, (_v, k) => k) } : {};
  };
  const plots = shown.map((id, k) => {
    const keys = [...new Set(runs.flatMap((run) => Object.keys(run.counts?.[id] ?? {})))]
      .filter(keep)
      .sort((a, b) => {
        const [ea, pa] = a.split("/");
        const [eb, pb] = b.split("/");
        return ENGINES.indexOf(ea) - ENGINES.indexOf(eb) || PATHS.indexOf(pa) - PATHS.indexOf(pb);
      });
    return {
      id: `history-${k}`,
      row: Math.floor(k / columns),
      column: k % columns,
      title: datasetLabel(id),
      x: {
        label: "run",
        min: -0.5,
        max: Math.max(0.5, runs.length - 0.5),
        ticks: ticks.filter((t) => t % step === 0),
        tick_labels: labels.filter((_l, t) => t % step === 0),
      },
      y: { label: "models passing", min: 0, ...integerTicks(id, keys) },
      elements: keys.map((key) => {
        const [engine, path] = key.split("/");
        return {
          id: `${key}/${k}`,
          kind: "curve",
          label: lineLabel(engine, path),
          legend: key,
          x: ticks,
          y: runs.map((run) => run.counts?.[id]?.[key]?.[0] ?? null),
          style: {
            color: engineColor(engine, theme),
            line: { type: PATH_LINES[path] ?? "solid", width: ENGINE_WIDTHS[engine] ?? 1.5 },
            marker: ENGINE_MARKERS[engine] ?? { type: "circle", size: 7 },
          },
        };
      }),
    };
  });
  return {
    contract: "figure/1",
    width: Math.max(240, Math.floor(width)),
    height: rows * rowHeight(width),
    grid: { rows, columns, wspace: columns > 1 ? 0.35 : 0.3, hspace: 0.6 },
    legend: { scope: "plot", position: "bottom" },
    plots,
  };
}

/** The phases the timing plots draw, in their order, with the titles of their plots. */
export const TIMING_PHASES = [
  { phase: "simulate", title: "Simulation time" },
  { phase: "load", title: "Load time" },
];

/** The label of the x axis of the timing plots, the measure of the size of a model. */
export const SIZE_LABEL = "species + parameters";

/**
 * The size of a model the timing plots draw it at: its species and global parameters, `null`
 * for a model without a recorded size or of none, which a log axis cannot place.
 *
 * @param {object|null} size the `size` of the model of a summary
 * @returns {number|null} the size
 */
export function modelSize(size) {
  if (!size) return null;
  const n = (size.species ?? 0) + (size.parameters ?? 0);
  return n > 0 ? n : null;
}

/** The order of an engine and a path, the engine core first. */
function seriesOrder(a, b) {
  return ENGINES.indexOf(a.engine) - ENGINES.indexOf(b.engine) || PATHS.indexOf(a.path) - PATHS.indexOf(b.path);
}

/** The engine and path every time relative to sbmlsim-core is taken against. */
export const REFERENCE = { engine: "core", path: "python" };

/** The label of the line at 1 of a plot of times relative to sbmlsim-core through python. */
export const REFERENCE_LABEL = "sbmlsim-core (Python) = 1";

/** The label of the y axis of a plot of times relative to sbmlsim-core. */
export const RELATIVE_LABEL = "time relative to sbmlsim-core";

/** The key of a model of a dataset. */
function modelKey(row) {
  return `${row.dataset}\u0000${row.model}`;
}

/**
 * The times of sbmlsim-core (`REFERENCE`) of a phase by model: the time of the engine core
 * through python on every model of the rows which has a positive one.
 *
 * @param {object[]} rows the rows, of any datasets; every engine, not only the filtered ones
 * @param {string} phase the phase, e.g. `simulate`
 * @returns {Map<string, number>} the time of the core by dataset and model
 */
export function referenceTimes(rows, phase) {
  const times = new Map();
  for (const row of rows) {
    if (row.engine !== REFERENCE.engine || row.path !== REFERENCE.path) continue;
    const t = row[`t:${phase}`];
    if (t > 0 && Number.isFinite(t)) times.set(modelKey(row), t);
  }
  return times;
}

/**
 * The time of a row relative to the time of sbmlsim-core on the same model and phase:
 * `t(row) / t(sbmlsim-core)`, exactly 1 for the core itself, `null` without either time.
 *
 * @param {object} row a row
 * @param {string} phase the phase
 * @param {Map<string, number>} reference the times of the core (`referenceTimes`)
 * @returns {number|null} the ratio
 */
export function relativeTime(row, phase, reference) {
  const t = row[`t:${phase}`];
  const core = reference.get(modelKey(row));
  if (!(t > 0) || !Number.isFinite(t) || core == null) return null;
  return t / core;
}

/**
 * The geometric mean of ratios, the mean ratios are averaged with: half the time of the core on
 * one model and twice it on another is 1, where the arithmetic mean, 1.25, would make each side
 * slower than the other.
 *
 * @param {number[]} values the ratios, every one positive and finite
 * @returns {number|null} `exp(mean(log(values)))`, exactly 1 for ratios which are all 1, `null`
 *   for no ratio
 */
export function geometricMean(values) {
  if (!values.length) return null;
  if (!values.every((v) => v > 0 && Number.isFinite(v))) throw new RangeError(`no positive ratios: ${values}`);
  return Math.exp(values.reduce((sum, v) => sum + Math.log(v), 0) / values.length);
}

/** The native path of every engine which has one, which its Python path is compared with. */
export const NATIVE_PATHS = { core: "rust", roadrunner: "cpp", amici: "cpp" };

/** The label of the y axis of a plot of the overhead of the Python bindings. */
export const OVERHEAD_LABEL = "Python ÷ native";

/** The label of the line at 1 of a plot of the overhead of the Python bindings. */
export const NO_OVERHEAD_LABEL = "no overhead = 1";

/**
 * The phase of the native path of an engine which a phase of its Python path is compared with:
 * the load of sbmlsim-core through python (`load_model`, which finds the model compiled) is the
 * instantiation of the compiled module on its Rust path, every other phase is itself.
 */
export function nativePhase(engine, phase) {
  return engine === "core" && phase === "load" ? "instantiate" : phase;
}

/**
 * The times of the native paths of a phase by model and engine (`NATIVE_PATHS`, `nativePhase`).
 *
 * @param {object[]} rows the rows, every engine and path whatever the filters
 * @param {string} phase the phase of the Python path, e.g. `load`
 * @returns {Map<string, number>} the time of the native path by dataset, model and engine
 */
export function nativeTimes(rows, phase) {
  const times = new Map();
  for (const row of rows) {
    if (NATIVE_PATHS[row.engine] !== row.path) continue;
    const t = row[`t:${nativePhase(row.engine, phase)}`];
    if (t > 0 && Number.isFinite(t)) times.set(`${modelKey(row)}\u0000${row.engine}`, t);
  }
  return times;
}

/**
 * The overhead of the Python bindings of a row of a Python path: its time over the time of the
 * native path of its engine on the same model (`nativeTimes`), `null` for a native row, an engine
 * without a native path or without either time.
 *
 * @param {object} row a row
 * @param {string} phase the phase
 * @param {Map<string, number>} natives the times of the native paths
 * @returns {number|null} `t(python) / t(native)`
 */
export function overheadRatio(row, phase, natives) {
  if (row.path !== "python" || !NATIVE_PATHS[row.engine]) return null;
  const t = row[`t:${phase}`];
  const native = natives.get(`${modelKey(row)}\u0000${row.engine}`);
  if (!(t > 0) || !Number.isFinite(t) || native == null) return null;
  return t / native;
}

/** The phases of the rows which have an overhead of the Python bindings on some row. */
export function overheadPhases(rows) {
  return phasesOf(rows).filter((phase) => {
    const natives = nativeTimes(rows, phase);
    return rows.some((row) => overheadRatio(row, phase, natives) != null);
  });
}

/**
 * The phases of the rows whose times are compared with sbmlsim-core: the phases both the core
 * through python and another engine or path have a time of, e.g. not the runtime of the core.
 */
export function relativePhases(rows) {
  const isReference = (row) => row.engine === REFERENCE.engine && row.path === REFERENCE.path;
  return phasesOf(rows).filter(
    (phase) =>
      rows.some((row) => row[`t:${phase}`] != null && isReference(row)) &&
      rows.some((row) => row[`t:${phase}`] != null && !isReference(row)),
  );
}

/**
 * The points of a timing plot: per engine and path the rows which have a time of the phase and
 * a size, and the rows which are not drawn, counted by engine and path with their results, so a
 * failed or timed-out run is never mixed in silently. With the times of sbmlsim-core
 * (`referenceTimes`) a point is the time relative to the core on its model, and a model without
 * a time of the core is not drawn and counted (`uncored`, its models; `uncoredRows`, its rows).
 *
 * @param {object[]} rows the rows of one dataset (`rowsOf`)
 * @param {string} phase the phase, e.g. `simulate`
 * @param {Map<string, number>|null} [reference] the times of the core, `null` for seconds
 * @returns {{series: {engine: string, path: string, group: string, points: {x: number, y: number, seconds: number, row: object}[]}[],
 *   missing: {engine: string, path: string, count: number, results: Object<string, number>}[], unsized: number, drawn: number,
 *   uncored: number, uncoredRows: number, means: {engine: string, path: string, group: string, mean: number, models: number}[]}}
 */
export function timingPoints(rows, phase, reference = null) {
  // a ratio of a row: relative to the times of the core of a map, or of a function
  const ratioOf =
    typeof reference === "function" ? reference : reference ? (row) => relativeTime(row, phase, reference) : null;
  const series = new Map();
  const missing = new Map();
  const uncored = new Set();
  let uncoredRows = 0;
  let unsized = 0;
  let drawn = 0;
  for (const row of rows) {
    const group = `${row.engine}/${row.path}`;
    const seconds = row[`t:${phase}`];
    if (seconds == null || !(seconds > 0)) {
      if (!missing.has(group)) missing.set(group, { engine: row.engine, path: row.path, count: 0, results: {} });
      const entry = missing.get(group);
      entry.count += 1;
      entry.results[row.result] = (entry.results[row.result] ?? 0) + 1;
      continue;
    }
    const x = modelSize(row.size);
    if (x == null) {
      unsized += 1;
      continue;
    }
    const y = ratioOf ? ratioOf(row) : seconds;
    if (y == null) {
      uncored.add(row.model);
      uncoredRows += 1;
      continue;
    }
    if (!series.has(group)) series.set(group, { engine: row.engine, path: row.path, group, points: [] });
    series.get(group).points.push({ x, y, seconds, row });
    drawn += 1;
  }
  const sorted = [...series.values()].sort(seriesOrder);
  return {
    series: sorted,
    missing: [...missing.values()].sort(seriesOrder),
    unsized,
    drawn,
    uncored: uncored.size,
    uncoredRows,
    means: reference
      ? sorted.map((s) => ({
          engine: s.engine,
          path: s.path,
          group: s.group,
          mean: geometricMean(s.points.map((p) => p.y)),
          models: s.points.length,
        }))
      : [],
  };
}

/**
 * The height of a timing plot on a page of a width, its title, axes and panel; a plot of a few
 * models, e.g. the models of the native benchmark, is lower.
 */
export function timingPlotHeight(width, models = Infinity) {
  const height = width < 560 ? 460 : width < 880 ? 480 : 580;
  return models < FEW_MODELS ? Math.round(height * 0.66) : height;
}

/** The models below which a timing plot is lower. */
const FEW_MODELS = 20;

/**
 * The marker of an engine and a path in a timing plot: the shape of the engine, a native path
 * hollow, smaller on a narrow page, where the points of a corpus lie closer.
 */
function timingMarker(engine, path, theme, width) {
  const color = engineColor(engine, theme);
  const type = ENGINE_MARKERS[engine]?.type ?? "circle";
  const base = width < 560 ? 5 : width < 880 ? 6 : 7;
  // a triangle and a diamond cover less than a circle of their size
  const size = type === "circle" || type === "square" ? base : base + 1.5;
  return path === "python"
    ? { type, size, fill: color, edge: color, edge_width: 1 }
    : { type, size, fill: "none", edge: color, edge_width: 1.5 };
}

/**
 * The timing plots of the rows of one dataset: a plot per phase of `TIMING_PHASES` the rows
 * have a time of, each with its points (`timingPoints`), in seconds or relative to sbmlsim-core.
 *
 * @param {object[]} rows the rows of one dataset
 * @param {"seconds"|"relative"} [scale] the scale of the times
 * @param {object[]} [all] the rows the times of sbmlsim-core are read from, every row of the
 *   dataset whatever the filters, so a filter of an engine keeps its times relative to the core
 * @returns {{id: string, phase: string, title: string, scale: string, data: object}[]} the plots
 */
export function timingPlots(rows, scale = "seconds", all = rows) {
  // the overhead of the bindings is a ratio of the Python path of an engine with a native path
  const shown = scale === "overhead" ? rows.filter((row) => row.path === "python" && NATIVE_PATHS[row.engine]) : rows;
  return TIMING_PHASES.filter(({ phase }) => shown.some((row) => row[`t:${phase}`] != null)).map(({ phase, title }) => {
    let reference = null;
    if (scale === "relative") reference = referenceTimes(all, phase);
    if (scale === "overhead") {
      const natives = nativeTimes(all, phase);
      reference = (row) => overheadRatio(row, phase, natives);
    }
    return { id: `timing-${phase}`, phase, title, scale, data: timingPoints(shown, phase, reference) };
  });
}

/**
 * The figure of a timing plot: the time of every measurement over the size of its model, both
 * on log axes; a colour and a marker per engine, a native path hollow, the engine core drawn on
 * top and listed first.
 *
 * @param {{id: string, phase: string, title: string, data: object}} plot a plot of `timingPlots`
 * @param {number} width the width in pixels
 * @param {"light"|"dark"} theme the theme the colours are for
 * @returns {object|null} the `figure/1` spec, `null` for a plot without a point
 */
export function timingSpec(plot, width, theme = "light") {
  const { series, drawn } = plot.data;
  if (!drawn) return null;
  const overhead = plot.scale === "overhead";
  const relative = plot.scale === "relative" || overhead;
  const rule = relative
    ? [
        {
          id: `${plot.id}/reference`,
          kind: "rule",
          label: overhead ? NO_OVERHEAD_LABEL : REFERENCE_LABEL,
          legend: "reference",
          axis: "y",
          orientation: "horizontal",
          value: 1,
          style: { color: theme === "dark" ? "#a3a9b2" : "#555b65", opacity: 1, line: { type: "dashed", width: 1.25 } },
          z: -1,
        },
      ]
    : [];
  return {
    contract: "figure/1",
    width: Math.max(240, Math.floor(width)),
    height: timingPlotHeight(width, new Set(series.flatMap((s) => s.points.map((p) => p.row.model))).size),
    grid: { rows: 1, columns: 1 },
    legend: { scope: "plot", position: "bottom" },
    plots: [
      {
        id: plot.id,
        row: 0,
        column: 0,
        title: plot.title,
        legend_order: [...series.map((s) => s.group), ...(relative ? ["reference"] : [])],
        x: { label: SIZE_LABEL, scale: "log", max_decades: 12 },
        y: relative
          ? { label: `${plot.phase}, ${overhead ? OVERHEAD_LABEL : RELATIVE_LABEL}`, scale: "log", max_decades: 12 }
          : { label: plot.phase, unit: "s", scale: "log", max_decades: 12 },
        // the line at 1 beneath the points, the engine core last, so it is drawn on top
        elements: [...rule, ...[...series].reverse().map((s) => ({
          id: `${plot.id}/${s.group}`,
          kind: "curve",
          label: lineLabel(s.engine, s.path),
          legend: s.group,
          x: s.points.map((p) => p.x),
          y: s.points.map((p) => p.y),
          style: {
            color: engineColor(s.engine, theme),
            opacity: 0.85,
            line: { type: "none" },
            marker: timingMarker(s.engine, s.path, theme, width),
          },
        }))],
      },
    ],
  };
}

/**
 * The point of a timing plot nearest to a pixel within a reach: the scales of the drawn plots
 * (`geometry` of the renderer) place every point of the shown series.
 *
 * @param {{plots: object[]}} geometry the geometry of the drawn figure
 * @param {{id: string, data: object}[]} plots the plots of `timingSpec`
 * @param {number} x the pixel of the figure
 * @param {number} y the pixel of the figure
 * @param {Set<string>} hidden the legend groups which are hidden
 * @param {number} [radius] the reach in pixels
 * @returns {{plot: string, group: string, point: object}|null} the point
 */
export function nearestTimingPoint(geometry, plots, x, y, hidden, radius = 8) {
  const place = (scale, value, low, length) => {
    if (!scale) return NaN;
    const at =
      scale.kind === "log"
        ? (Math.log10(value) - Math.log10(scale.low)) / (Math.log10(scale.high) - Math.log10(scale.low))
        : (value - scale.low) / (scale.high - scale.low);
    return low + (scale.reverse ? 1 - at : at) * length;
  };
  let best = null;
  let bestDistance = radius * radius;
  for (const drawn of geometry.plots) {
    const { rect } = drawn;
    if (x < rect.x - radius || x > rect.x + rect.width + radius || y < rect.y - radius || y > rect.y + rect.height + radius) continue;
    const plot = plots.find((p) => p.id === drawn.id);
    if (!plot) continue;
    for (const s of plot.data.series) {
      if (hidden.has(s.group)) continue;
      for (const point of s.points) {
        const px = place(drawn.x, point.x, rect.x, rect.width);
        // the y axis grows upwards
        const py = rect.y + rect.height - (place(drawn.y, point.y, 0, rect.height));
        const distance = (px - x) ** 2 + (py - y) ** 2;
        if (distance <= bestDistance) {
          bestDistance = distance;
          best = { plot: plot.id, group: s.group, point };
        }
      }
    }
  }
  return best;
}

/**
 * The CPU of a machine of a run: its model name with its widest vector extension (avx512, avx2,
 * avx), which a library may pick its kernels by; the processor of a machine recorded before the CPU.
 */
export function cpuText(machine) {
  const cpu = machine.cpu;
  if (!cpu || !cpu.model) return machine.processor ?? "";
  const features = cpu.features ?? [];
  const widest = features.some((f) => f.startsWith("avx512"))
    ? "avx512"
    : ["avx2", "avx"].find((f) => features.includes(f));
  return widest ? `${cpu.model} (${widest})` : cpu.model;
}
