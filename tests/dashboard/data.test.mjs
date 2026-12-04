// The data of the dashboard: the rows of a summary, the filters, the sorting, the state in the
// URL and the figures, on the committed fixture of published results.
//
//   node --test --test-force-exit 'tests/dashboard/*.test.mjs'

import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { test } from "node:test";

import {
  BENCHMARK_RUN,
  BENCHMARK_DEVELOP_RUN,
  benchmarkChannels,
  channelOf,
  defaultRun,
  runOf,
  DEFAULT_STATE,
  NATIVE_PATHS,
  NO_OVERHEAD_LABEL,
  OVERHEAD_LABEL,
  nativePhase,
  nativeTimes,
  overheadPhases,
  overheadRatio,
  REFERENCE_LABEL,
  RELATIVE_LABEL,
  geometricMean,
  referenceTimes,
  relativePhases,
  relativeTime,
  datasetLabel,
  decode,
  filterRows,
  formatNumber,
  formatSeconds,
  historyRows,
  historySpec,
  indexProblems,
  modelSize,
  nearestTimingPoint,
  overview,
  pageOf,
  parseState,
  phasesOf,
  resultStyle,
  cpuText,
  rowsOf,
  runProblems,
  sortDatasets,
  sortRows,
  stateToSearch,
  timecourseSpec,
  timingPlotHeight,
  timingPlots,
  timingPoints,
  timingSpec,
} from "../../docs/dashboard/data.js";
import { loadPlot } from "../../docs/dashboard/vendor/sbmlsim-core/plot.mjs";

const FIXTURE = new URL("../data/published/", import.meta.url);
const read = (path) => JSON.parse(readFileSync(new URL(path, FIXTURE), "utf8"));
const index = read("index.json");
const latest = index.runs.at(-1);
const run = read(`runs/${latest.id}/run.json`);
const rows = run.datasets.flatMap((d) => rowsOf(read(`runs/${run.id}/summary/${d.id}.json`)));
const plot = await loadPlot(new URL("../../docs/dashboard/vendor/sbmlsim-core/plot.wasm", import.meta.url));

test("the fixture has every engine and path", () => {
  const pairs = new Set(rows.map((r) => `${r.engine}/${r.path}`));
  for (const pair of ["core/python", "roadrunner/python", "copasi/python", "amici/python", "core/rust", "roadrunner/cpp"]) {
    assert.ok(pairs.has(pair), pair);
  }
  assert.ok(new Set(rows.map((r) => r.dataset)).size >= 5);
});

test("a row has its model, dataset, result and criterion values", () => {
  const row = rows.find((r) => r.dataset === "sbml-testsuite" && r.engine === "roadrunner");
  assert.equal(typeof row.model, "string");
  assert.equal(row.key.length, 16);
  assert.equal(typeof row.result, "string");
  assert.equal(typeof row.core_passed, "boolean");
  assert.equal(typeof row.reference_passed, "boolean");
  assert.ok(row["t:simulate"] > 0);
});

test("the state of a view goes into its URL and back", () => {
  const state = { ...DEFAULT_STATE, corpus: "biomodels", engine: "copasi", status: "fail", q: "BIOMD 10", tab: "timings", sort: "core_rel", dir: "desc", page: 3, model: { dataset: "petab-testsuite", id: "sbml/0001" } };
  const search = stateToSearch(state);
  assert.deepEqual(parseState(search), state);
  assert.equal(stateToSearch(DEFAULT_STATE), "");
  assert.deepEqual(parseState("?engine=nonsense&path=java&tab=x&page=-2"), DEFAULT_STATE);
});

test("the filters keep the rows of a corpus, engine, path, status and search", () => {
  const state = { ...DEFAULT_STATE, corpus: "biomodels", engine: "roadrunner" };
  const kept = filterRows(rows, state);
  assert.ok(kept.length > 0);
  assert.ok(kept.every((r) => r.dataset === "biomodels" && r.engine === "roadrunner"));
  const failed = filterRows(rows, { ...DEFAULT_STATE, status: "fail" });
  assert.ok(failed.length > 0 && failed.every((r) => r.result !== "pass"));
  const passed = filterRows(rows, { ...DEFAULT_STATE, status: "pass" });
  assert.equal(passed.length + failed.length, rows.length);
  const searched = filterRows(rows, { ...DEFAULT_STATE, q: "biomd 0012" });
  assert.ok(searched.length > 0 && searched.every((r) => r.model.toLowerCase().includes("biomd")));
  const native = filterRows(rows, { ...DEFAULT_STATE, path: "cpp" });
  assert.ok(native.every((r) => r.dataset.startsWith("native-")));
});

test("the rows sort by a column with the missing values last", () => {
  const sorted = sortRows(rows, "core_rel", "desc");
  const values = sorted.map((r) => r.core_rel);
  const present = values.filter((v) => v != null);
  assert.deepEqual(present, [...present].sort((a, b) => b - a));
  assert.ok(values.slice(present.length).every((v) => v == null));
  const ascending = sortRows(rows, "core_rel", "asc").map((r) => r.core_rel).filter((v) => v != null);
  assert.deepEqual(ascending, [...ascending].sort((a, b) => a - b));
  assert.equal(sortRows(rows, "", "asc")[0].dataset, sortDatasets(new Set(rows.map((r) => r.dataset))).sort()[0]);
});

test("a page of rows and the overview", () => {
  const { rows: page, pages } = pageOf(rows, 99, 10);
  assert.equal(pages, Math.ceil(rows.length / 10));
  assert.ok(page.length > 0 && page.length <= 10);
  const groups = overview(rows);
  assert.equal(groups.reduce((n, g) => n + g.total, 0), rows.length);
  assert.equal(groups[0].engine, "core");
  // the corpus runs and the native benchmark are never counted together
  assert.deepEqual([...new Set(groups.map((g) => g.kind))], ["corpus", "native"]);
  const corpusCore = groups.find((g) => g.kind === "corpus" && g.engine === "core" && g.path === "python");
  const nativeCore = groups.find((g) => g.kind === "native" && g.engine === "core" && g.path === "python");
  assert.equal(corpusCore.total, rows.filter((r) => !r.dataset.startsWith("native-") && r.engine === "core").length);
  assert.ok(nativeCore.total > 0);
});

test("the phases, labels, numbers and results as the page writes them", () => {
  assert.deepEqual(phasesOf([{ "t:simulate": 1, "t:load": 2, "t:zeta": 3, "t:compile": null }]), ["load", "simulate", "zeta"]);
  assert.equal(datasetLabel("native-biomodels"), "BioModels (native)");
  assert.deepEqual(sortDatasets(["native-benchmark", "biomodels", "sbml-testsuite"]), ["biomodels", "sbml-testsuite", "native-benchmark"]);
  assert.equal(formatNumber(1.23456e-7), "1.23e-7");
  assert.equal(formatNumber(0.012345), "0.0123");
  assert.equal(formatNumber(null), "-");
  assert.equal(formatSeconds(0.00123), "1.23 ms");
  assert.equal(formatSeconds(2.5e-5), "25 µs");
  assert.equal(resultStyle("pass").tone, "good");
  assert.notEqual(resultStyle("differs").symbol, resultStyle("pass").symbol);
  // a known difference listed unstable is not told by colour alone either
  assert.equal(resultStyle("unstable").tone, "warning");
  assert.notEqual(resultStyle("unstable").symbol, resultStyle("differs").symbol);
});

test("a time course decodes from its scale", () => {
  assert.deepEqual(decode([0, 3, null, -1], { low: 1, step: 0.5 }), [1, 2.5, null, 2]);
});

test("the figure of a model draws every engine and path with the renderer", () => {
  const dir = new URL(`runs/${run.id}/models/native-benchmark/`, FIXTURE);
  const [file] = readdirSync(dir);
  const model = JSON.parse(readFileSync(new URL(file, dir), "utf8"));
  for (const width of [1200, 700, 350]) {
    const spec = timecourseSpec(model, width, "dark");
    assert.equal(spec.width, width);
    assert.equal(spec.plots.length, model.timecourses.columns.length);
    const svg = plot.render(spec);
    assert.ok(svg.startsWith("<svg"));
    assert.equal(spec.plots[0].x.label, "time");
    assert.ok(spec.plots[0].x.unit, "the time axis has the unit of the model");
    assert.match(spec.plots[0].title, /\[.+\]$/, "a plot title names the unit of its column");
    const groups = new Set(spec.plots.flatMap((p) => p.elements.map((e) => e.legend)));
    assert.ok(groups.has("core/rust") && groups.has("roadrunner/cpp"));
    for (const group of groups) assert.ok(svg.includes(`data-legend="${group}"`));
  }
  assert.equal(timecourseSpec({ timecourses: null }, 800), null);
  const unitless = timecourseSpec({ timecourses: { ...model.timecourses, units: {} } }, 800);
  assert.equal(unitless.plots[0].x.label, "time (unit of the model)");
});

test("the history draws the runs per dataset with the renderer", () => {
  const spec = historySpec(index, DEFAULT_STATE, 1000, "light");
  assert.ok(spec.plots.length >= 5);
  assert.ok(plot.render(spec).startsWith("<svg"));
  const filtered = historySpec(index, { ...DEFAULT_STATE, corpus: "biomodels", engine: "copasi" }, 390);
  assert.equal(filtered.plots.length, 1);
  assert.deepEqual(filtered.plots[0].elements.map((e) => e.legend), ["copasi/python"]);
  assert.equal(historySpec(index, { ...DEFAULT_STATE, corpus: "nothing" }, 800), null);
  // engines at the same count are told apart by their markers and widths, not by colour alone
  const elements = spec.plots.find((p) => p.title === "PEtab test suite").elements;
  const markers = elements.map((e) => e.style.marker.type);
  assert.equal(new Set(markers).size, elements.length);
  const sizes = elements.map((e) => e.style.marker.size);
  assert.deepEqual(sizes, [...sizes].sort((a, b) => b - a));
});

test("the history lists every series at every run", () => {
  const { runs, rows: series } = historyRows(index, DEFAULT_STATE);
  assert.equal(runs.length, index.runs.length);
  const keys = new Set(index.runs.flatMap((run) => Object.entries(run.counts).flatMap(([d, c]) => Object.keys(c).map((k) => `${d}|${k}`))));
  assert.equal(series.length, keys.size);
  const amici = series.find((r) => r.dataset === "biomodels" && r.engine === "amici");
  assert.equal(amici.counts[0], null, "AMICI was not in the first run of the fixture");
  assert.ok(amici.counts[1][1] > 0);
  const last = historyRows(index, { ...DEFAULT_STATE, engine: "copasi" }, 1);
  assert.equal(last.runs.length, 1);
  assert.ok(last.rows.every((r) => r.engine === "copasi"));
});

test("the published index and runs of the fixture have no problems", () => {
  assert.deepEqual(indexProblems(index), []);
  for (const entry of index.runs) assert.deepEqual(runProblems(read(`runs/${entry.id}/run.json`)), [], entry.id);
});

test("a run the dashboard cannot read names every field it misses", () => {
  const { notes, datasets, ...partial } = run;
  assert.deepEqual(runProblems(partial), ["datasets is missing", "notes.timings is missing", "notes.run is missing"]);
  assert.deepEqual(runProblems({ ...run, notes: { timings: 1, run: null } }), ["notes.timings is number, not string"]);
  assert.deepEqual(runProblems({ ...run, datasets: [{ id: "biomodels" }] }), [
    "datasets[0].version is missing",
    "datasets[0].models is missing",
  ]);
  assert.deepEqual(runProblems({ ...run, contract: "comparerun/2" }), ["it is no comparerun/1 but comparerun/2"]);
  assert.deepEqual(runProblems(null), ["it is null, not an object"]);
  assert.deepEqual(runProblems([]), ["it is array, not an object"]);
});

test("an index the dashboard cannot read names what it misses", () => {
  assert.deepEqual(indexProblems({ contract: "compareindex/1" }), ["runs is missing"]);
  assert.deepEqual(indexProblems({ contract: "compareindex/1", runs: [{ id: "a" }, 3] }), [
    "runs[0].created is missing",
    "runs[1] is number, not object",
  ]);
  assert.deepEqual(indexProblems({ runs: [] }), ["it is no compareindex/1 but has no contract"]);
  assert.deepEqual(indexProblems({ contract: "compareindex/1", runs: [] }), []);
});

test("a machine names its CPU with its widest vector extension", () => {
  const intel = { processor: "x86_64", cpu: { vendor: "GenuineIntel", model: "Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz", features: ["avx", "avx2", "fma", "avx512f"] } };
  assert.equal(cpuText(intel), "Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz (avx512)");
  const amd = { processor: "x86_64", cpu: { vendor: "AuthenticAMD", model: "AMD EPYC 7763 64-Core Processor", features: ["avx", "avx2"] } };
  assert.equal(cpuText(amd), "AMD EPYC 7763 64-Core Processor (avx2)");
  // a machine recorded before the CPU
  assert.equal(cpuText({ processor: "x86_64" }), "x86_64");
});

/** The rows of a summary of one dataset whose models record a size, the k-th model of k + 1 species. */
function sizedRows(dataset) {
  const summary = read(`runs/${run.id}/summary/${dataset}.json`);
  const models = summary.models.map((model, k) => ({ ...model, size: { species: k + 1, parameters: 2, compartments: 1, reactions: 0, events: 0 } }));
  return rowsOf({ ...summary, models });
}

test("the size of a model is its species and parameters, none for a model without", () => {
  assert.equal(modelSize({ species: 3, parameters: 4, compartments: 1, reactions: 2, events: 0 }), 7);
  assert.equal(modelSize({ species: 0, parameters: 0, compartments: 1, reactions: 0, events: 0 }), null);
  assert.equal(modelSize(null), null);
  // a summary of a run before the sizes has none
  assert.ok(rows.every((r) => r.size === null));
});

test("a timing plot draws every timed measurement and counts the others", () => {
  const sized = sizedRows("sbml-testsuite");
  const { series, missing, unsized, drawn } = timingPoints(sized, "simulate");
  assert.equal(unsized, 0);
  const timed = sized.filter((r) => r["t:simulate"] > 0);
  assert.equal(drawn, timed.length);
  assert.equal(drawn + missing.reduce((n, m) => n + m.count, 0), sized.length);
  // the engine core first, every point at the size of its model
  assert.equal(series[0].engine, "core");
  for (const s of series) {
    for (const p of s.points) {
      assert.equal(p.x, modelSize(p.row.size));
      assert.equal(p.y, p.row["t:simulate"]);
      assert.equal(`${p.row.engine}/${p.row.path}`, s.group);
    }
  }
  for (const m of missing) {
    assert.equal(Object.values(m.results).reduce((n, c) => n + c, 0), m.count);
  }
  // without the sizes nothing is drawn and every timed row is counted
  const bare = timingPoints(rows.filter((r) => r.dataset === "sbml-testsuite"), "simulate");
  assert.equal(bare.drawn, 0);
  assert.equal(bare.unsized, timed.length);
});

test("the timing plots of a dataset are the phases it has, on log axes", () => {
  const plots = timingPlots(sizedRows("native-benchmark"));
  assert.deepEqual(plots.map((p) => p.phase), ["simulate", "load"]);
  const load = plots.find((p) => p.phase === "load");
  // the Rust path has no load
  assert.ok(load.data.missing.some((m) => m.engine === "core" && m.path === "rust"));
  const spec = timingSpec(plots[0], 1200, "dark");
  const [figure] = spec.plots;
  assert.equal(figure.x.scale, "log");
  assert.equal(figure.y.scale, "log");
  assert.equal(figure.y.unit, "s");
  assert.deepEqual(figure.legend_order, plots[0].data.series.map((s) => s.group));
  // the engine core is drawn last, on top; a native path is hollow
  assert.equal(figure.elements.at(-1).legend, "core/python");
  const rust = figure.elements.find((e) => e.legend === "core/rust");
  assert.equal(rust.style.marker.fill, "none");
  assert.equal(rust.style.color, figure.elements.at(-1).style.color);
  assert.equal(spec.height, timingPlotHeight(1200, 5));
  assert.ok(spec.height < timingPlotHeight(1200));
  assert.equal(timingSpec({ ...plots[0], data: { ...plots[0].data, drawn: 0 } }, 1200), null);
});

test("every timing plot is a spec the renderer draws, and a pixel finds its measurement", () => {
  for (const dataset of run.datasets.map((d) => d.id)) {
    for (const timing of timingPlots(sizedRows(dataset)).filter((p) => p.data.drawn)) {
      for (const width of [358, 1300]) {
        const spec = timingSpec(timing, width);
        assert.match(plot.render(spec), /^<svg/);
        const geometry = plot.geometry(spec);
        // the pixel of the first point of the engine core picks it
        const [first] = timing.data.series[0].points;
        const drawn = geometry.plots[0];
        const at = (scale, value, low, length) =>
          low + ((Math.log10(value) - Math.log10(scale.low)) / (Math.log10(scale.high) - Math.log10(scale.low))) * length;
        const x = at(drawn.x, first.x, drawn.rect.x, drawn.rect.width);
        const y = drawn.rect.y + drawn.rect.height - at(drawn.y, first.y, 0, drawn.rect.height);
        const hit = nearestTimingPoint(geometry, [timing], x, y, new Set());
        assert.equal(hit.point.x, first.x);
        assert.equal(hit.point.y, first.y);
        // the renderer places it there too
        const picked = plot.pick(spec, x, y, 2);
        assert.ok(picked, `${dataset}: the renderer has a point at the pixel`);
        // a hidden group is not found
        const hidden = new Set(timing.data.series.map((s) => s.group));
        assert.equal(nearestTimingPoint(geometry, [timing], x, y, hidden), null);
      }
    }
  }
});

test("a time relative to sbmlsim-core is exactly 1 for the core and none without its time", () => {
  const sized = sizedRows("sbml-testsuite");
  const reference = referenceTimes(sized, "simulate");
  const cores = sized.filter((r) => r.engine === "core" && r.path === "python" && r["t:simulate"] > 0);
  assert.equal(reference.size, cores.length);
  for (const row of cores) assert.equal(relativeTime(row, "simulate", reference), 1);
  const other = sized.find((r) => r.engine === "roadrunner" && r["t:simulate"] > 0);
  const core = cores.find((r) => r.model === other.model);
  assert.equal(relativeTime(other, "simulate", reference), other["t:simulate"] / core["t:simulate"]);
  // a model without a time of the core, and a row without a time, have none
  assert.equal(relativeTime(other, "simulate", new Map()), null);
  assert.equal(relativeTime({ ...other, "t:simulate": null }, "simulate", reference), null);
  // only the phases the core and another engine or path both have are compared, not its runtime
  assert.deepEqual(relativePhases(sizedRows("native-benchmark")), ["load", "compile", "instantiate", "simulate"]);
});

test("the geometric mean is the mean of ratios", () => {
  assert.equal(geometricMean([2, 0.5]), 1);
  assert.equal(geometricMean([1, 1, 1]), 1);
  assert.ok(Math.abs(geometricMean([2, 8]) - 4) < 1e-15);
  assert.equal(geometricMean([]), null);
  assert.throws(() => geometricMean([1, 0]), RangeError);
  assert.throws(() => geometricMean([1, Number.NaN]), RangeError);
});

test("a relative timing plot draws the ratios with the line at 1 and counts the models without the core", () => {
  const sized = sizedRows("sbml-testsuite");
  // the core of one model is missing: its models are counted and not drawn
  const [dropped] = sized.filter((r) => r.engine === "core" && r.path === "python" && r["t:simulate"] > 0);
  const all = sized.filter((r) => r !== dropped);
  const [relative] = timingPlots(all, "relative", all);
  const seconds = timingPlots(all, "seconds", all)[0];
  assert.equal(relative.scale, "relative");
  assert.equal(relative.data.uncored, 1);
  const others = all.filter((r) => r.model === dropped.model && r["t:simulate"] > 0).length;
  assert.equal(relative.data.uncoredRows, others);
  assert.equal(relative.data.drawn, seconds.data.drawn - others);
  for (const s of relative.data.series) {
    for (const p of s.points) {
      assert.equal(p.seconds, p.row["t:simulate"]);
      if (s.group === "core/python") assert.equal(p.y, 1);
    }
  }
  // the geometric mean of every series, the core exactly 1
  const core = relative.data.means.find((m) => m.group === "core/python");
  assert.equal(core.mean, 1);
  assert.equal(core.models, relative.data.series[0].points.length);
  assert.deepEqual(seconds.data.means, []);
  // a filter of an engine keeps its times relative to the core of every row
  const roadrunner = timingPlots(all.filter((r) => r.engine === "roadrunner"), "relative", all)[0];
  assert.ok(roadrunner.data.drawn > 0);
  for (const theme of ["light", "dark"]) {
    const spec = timingSpec(relative, 1200, theme);
    const [figure] = spec.plots;
    assert.equal(figure.y.scale, "log");
    assert.equal(figure.y.unit, undefined);
    assert.ok(figure.y.label.endsWith(RELATIVE_LABEL));
    const rule = figure.elements[0];
    assert.equal(rule.kind, "rule");
    assert.equal(rule.value, 1);
    assert.equal(rule.label, REFERENCE_LABEL);
    assert.equal(figure.legend_order.at(-1), "reference");
    assert.match(plot.render(spec), /^<svg/);
    assert.match(plot.render(spec), /sbmlsim-core \(Python\) = 1/);
  }
});

test("the overhead of the bindings is the Python path over the native path of its engine", () => {
  const rows = sizedRows("native-benchmark");
  assert.equal(nativePhase("core", "load"), "instantiate");
  assert.equal(nativePhase("roadrunner", "load"), "load");
  const natives = nativeTimes(rows, "simulate");
  const python = rows.filter((r) => r.path === "python" && NATIVE_PATHS[r.engine] && r["t:simulate"] > 0);
  assert.ok(python.length > 0);
  for (const row of python) {
    const native = rows.find((r) => r.model === row.model && r.engine === row.engine && r.path === NATIVE_PATHS[row.engine]);
    if (!(native?.["t:simulate"] > 0)) continue;
    assert.equal(overheadRatio(row, "simulate", natives), row["t:simulate"] / native["t:simulate"]);
    // a native row has no overhead, nor a model without a native time
    assert.equal(overheadRatio(native, "simulate", natives), null);
    assert.equal(overheadRatio(row, "simulate", new Map()), null);
  }
  // the load of the core is compared with the instantiation of its Rust path
  const core = python.find((r) => r.engine === "core" && r["t:load"] > 0);
  const rust = rows.find((r) => r.model === core.model && r.engine === "core" && r.path === "rust");
  assert.equal(overheadRatio(core, "load", nativeTimes(rows, "load")), core["t:load"] / rust["t:instantiate"]);
  assert.ok(overheadPhases(rows).includes("simulate"));
  assert.deepEqual(overheadPhases(sizedRows("sbml-testsuite")), []);
});

test("an overhead plot draws the Python paths with the line at 1", () => {
  const rows = sizedRows("native-benchmark");
  const [overhead] = timingPlots(rows, "overhead", rows);
  assert.equal(overhead.scale, "overhead");
  assert.ok(overhead.data.drawn > 0);
  assert.ok(overhead.data.series.every((s) => s.path === "python"));
  assert.ok(overhead.data.means.every((m) => m.mean > 0));
  const spec = timingSpec(overhead, 1200, "light");
  const [figure] = spec.plots;
  assert.ok(figure.y.label.endsWith(OVERHEAD_LABEL));
  assert.equal(figure.elements[0].label, NO_OVERHEAD_LABEL);
  assert.match(plot.render(spec), /no overhead = 1/);
  const state = { ...DEFAULT_STATE, tab: "timings", timing: "overhead" };
  assert.equal(stateToSearch(state), "?tab=timings&timing=overhead");
  assert.deepEqual(parseState("?tab=timings&timing=overhead"), state);
});

test("the scale of the timings is kept in the URL", () => {
  const state = { ...DEFAULT_STATE, tab: "timings", timing: "relative" };
  assert.equal(stateToSearch(state), "?tab=timings&timing=relative");
  assert.deepEqual(parseState("?tab=timings&timing=relative"), state);
  assert.equal(parseState("?timing=minutes").timing, "seconds");
});

test("a view shows the latest run of the corpora unless a link names a run of the benchmark", () => {
  const runs = [
    { id: "2026-12-05-3", kind: "benchmark" },
    { id: "2026-12-04-2", kind: "corpora" },
    { id: "2026-12-01-1" },
  ];
  assert.equal(defaultRun(runs).id, "2026-12-04-2");
  assert.equal(runOf(runs, null).id, "2026-12-04-2");
  assert.equal(runOf(runs, BENCHMARK_RUN).id, "2026-12-05-3");
  assert.equal(runOf(runs, "2026-12-01-1").id, "2026-12-01-1");
  assert.equal(runOf(runs, "unknown").id, "2026-12-04-2");
  // only runs of the benchmark, or none of it
  assert.equal(defaultRun([runs[0]]).id, "2026-12-05-3");
  assert.equal(runOf(runs.slice(1), BENCHMARK_RUN).id, "2026-12-04-2");
});

test("a run of the benchmark measured the releases or the development heads of the engines", () => {
  const runs = [
    { id: "2026-12-07-5", kind: "benchmark", channel: "develop" },
    { id: "2026-12-06-4", kind: "benchmark", channel: "release" },
    { id: "2026-12-05-3", kind: "benchmark" },
    { id: "2026-12-04-2", kind: "corpora" },
  ];
  assert.deepEqual(runs.map(channelOf), ["develop", "release", "release", null]);
  // the link of the benchmark is the headline, the latest run of the releases
  assert.equal(runOf(runs, BENCHMARK_RUN).id, "2026-12-06-4");
  assert.equal(runOf(runs, BENCHMARK_DEVELOP_RUN).id, "2026-12-07-5");
  assert.equal(runOf(runs, null).id, "2026-12-04-2");
  // a channel without a run gives the latest run of the benchmark
  assert.equal(runOf(runs.slice(1), BENCHMARK_DEVELOP_RUN).id, "2026-12-06-4");
  assert.equal(runOf([runs[0], runs[3]], BENCHMARK_RUN).id, "2026-12-07-5");
  // the choice beside a run: the run itself for its channel, the latest of the other
  assert.deepEqual(
    benchmarkChannels(runs, runs[2]).map((e) => [e.channel, e.run.id]),
    [
      ["release", "2026-12-05-3"],
      ["develop", "2026-12-07-5"],
    ],
  );
  assert.deepEqual(benchmarkChannels(runs, runs[3]), []);
  assert.deepEqual(
    benchmarkChannels(runs.slice(1), runs[1]).map((e) => e.channel),
    ["release"],
  );
});
