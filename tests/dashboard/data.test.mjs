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
  elsewhere,
  runOf,
  DEFAULT_STATE,
  corpusFilter,
  coreBackendNote,
  modelBackendLabel,
  datasetLabel,
  decode,
  filterRows,
  formatNumber,
  formatSeconds,
  historyRows,
  historySpec,
  indexProblems,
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
  // a value which is not one is the default; a parameter of the agreement keeps its tab
  assert.deepEqual(parseState("?engine=no%20engine&path=java&tab=x&page=-2"), { ...DEFAULT_STATE, tab: "agreement" });
  // an engine is any engine a run measured, e.g. one added after the dashboard
  assert.equal(parseState("?engine=opencor").engine, "opencor");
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
  // within the integration error of the core: no pass and no finding, with a symbol of its own
  assert.equal(resultStyle("sensitive").tone, "neutral");
  for (const other of ["pass", "differs", "unstable", "no_reference"]) {
    assert.notEqual(resultStyle("sensitive").symbol, resultStyle(other).symbol);
  }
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

test("the controls of the timings are kept in the URL", () => {
  const state = { ...DEFAULT_STATE, timing: "relative", paths: "native", phase: "load_simulate", ref: "roadrunner/cpp", hide: ["amici/cpp", "core/python"], sel: "hctz" };
  const search = stateToSearch(state);
  assert.equal(search, "?timing=relative&paths=native&phase=load_simulate&ref=roadrunner%2Fcpp&hide=amici%2Fcpp%2Ccore%2Fpython&sel=hctz");
  assert.deepEqual(parseState(search), state);
  assert.equal(parseState("?timing=minutes").timing, "seconds");
  assert.equal(parseState("?phase=boot").phase, "simulate");
  assert.equal(parseState("?paths=java").paths, "python");
  assert.equal(parseState("?paths=all").paths, "python");
  assert.equal(parseState("?corpus=native-biomodels").paths, "native");
  assert.equal(parseState("?ref=nonsense").ref, "");
});

test("every corpus together is corpus=all of the URL, which keeps every row of the agreement", () => {
  const state = { ...DEFAULT_STATE, corpus: "all", sel: "biomodels:BIOMD0000000012" };
  const search = stateToSearch(state);
  assert.equal(search, "?corpus=all&sel=biomodels%3ABIOMD0000000012");
  assert.deepEqual(parseState(search), state);
  // the timings stay the tab of such a link
  assert.equal(parseState(search).tab, "timings");
  assert.equal(corpusFilter(state), "");
  assert.equal(corpusFilter({ ...DEFAULT_STATE, corpus: "biomodels" }), "biomodels");
  assert.deepEqual(filterRows(rows, state), filterRows(rows, DEFAULT_STATE));
  assert.deepEqual(historyRows(index, state), historyRows(index, DEFAULT_STATE));
});

test("the timings are the view without a tab, a link of the agreement keeps the agreement", () => {
  assert.equal(parseState("").tab, "timings");
  assert.equal(parseState("?run=benchmark").tab, "timings");
  assert.equal(parseState("?corpus=biomodels").tab, "timings");
  // a link before the timings were the first tab: a filter or a sort of the agreement
  for (const search of ["?status=fail", "?q=BIOMD", "?engine=copasi", "?path=rust", "?sort=core_rel&dir=desc", "?page=2"]) {
    assert.equal(parseState(search).tab, "agreement", search);
  }
  assert.equal(parseState("?tab=timings&path=rust").paths, "native");
  assert.equal(parseState("?tab=timings&path=python").paths, "python");
  assert.equal(parseState("?tab=history").tab, "history");
  // the agreement writes its tab only where nothing else implies it
  assert.equal(stateToSearch({ ...DEFAULT_STATE, tab: "agreement" }), "?tab=agreement");
  assert.equal(stateToSearch({ ...DEFAULT_STATE, tab: "agreement", status: "fail" }), "?status=fail");
  assert.equal(stateToSearch({ ...DEFAULT_STATE, tab: "timings", status: "fail" }), "?status=fail&tab=timings");
  for (const state of [{ ...DEFAULT_STATE, tab: "agreement", status: "fail" }, { ...DEFAULT_STATE, status: "fail" }, { ...DEFAULT_STATE, tab: "history" }]) {
    assert.deepEqual(parseState(stateToSearch(state)), state);
  }
});

test("a measurement which ran without an outcome passes with its agreements", () => {
  const summary = {
    contract: "comparesummary/1",
    dataset: "benchmark",
    corpus: "benchmark",
    kind: "corpus",
    columns: ["model", "engine", "path", "result", "core_passed"],
    models: [{ id: "demo", key: "0".repeat(16), timecourses: false, size: null }],
    rows: [
      [0, "core", "python", "ok", null],
      [0, "roadrunner", "python", "ok", true],
      [0, "copasi", "python", "ok", false],
    ],
  };
  assert.deepEqual(rowsOf(summary).map((r) => r.result), ["pass", "pass", "differs"]);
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

test("a run which measures no native path and no sweep says which run does", () => {
  // the default view is a run of the corpora, which measures neither, so without
  // this a reader never learns that either is published
  const runs = [
    {
      id: "2026-12-09-a",
      kind: "benchmark",
      channel: "develop",
      counts: { benchmark: {}, "native-benchmark": {}, "sweep-8": {} },
    },
    {
      id: "2026-12-09-b",
      kind: "benchmark",
      channel: "release",
      counts: { benchmark: {}, "native-benchmark": {}, "sweep-8": {}, "sweep-1024": {} },
    },
    { id: "2026-12-09-c", kind: "corpora", counts: { biomodels: {}, "sbml-testsuite": {} } },
  ];
  // the releases are named and not the development heads, which come first in the index
  assert.deepEqual(
    elsewhere(runs, runs[2]).map((e) => [e.what, e.run.id]),
    [
      ["the native paths", "2026-12-09-b"],
      ["the sweep over the output times", "2026-12-09-b"],
    ],
  );
  // a run which has them says nothing
  assert.deepEqual(elsewhere(runs, runs[1]), []);
  // and neither does one whose index has no run with them
  assert.deepEqual(elsewhere([runs[2]], runs[2]), []);
  // the datasets of a loaded run are objects of an id
  const loaded = { id: "2026-12-09-b", datasets: [{ id: "native-benchmark" }, { id: "sweep-8" }] };
  assert.deepEqual(elsewhere([loaded, runs[1]], loaded), []);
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

test("Core backend disclosure distinguishes native, JIT, historical and mixed results", () => {
  const row = {engine: "core", path: "rust", model_backend: "native-c"};
  assert.match(coreBackendNote([row], "native"), /no Wasmtime execution/);
  assert.match(coreBackendNote([{...row, model_backend: "wasmtime-jit"}], "native"), /call and copy overhead/);
  assert.match(coreBackendNote([{engine: "core", path: "rust"}], "native"), /do not establish fully native/);
  assert.match(coreBackendNote([row, {...row, model_backend: "wasmtime-jit"}], "native"), /combine different/);
  assert.equal(coreBackendNote([row], "python"), "");
  assert.equal(modelBackendLabel("native-c"), "Native compiled model");
});

test("a corpus of the sweep is labelled by its output times and ordered by them", () => {
  // the ids sort as text (1024 before 128 before 16 before 8), which reads as
  // noise beside the corpora; the label names what the count is
  assert.equal(datasetLabel("sweep-8"), "Sweep, 8 output times");
  assert.equal(datasetLabel("sweep-1024"), "Sweep, 1024 output times");
  assert.deepEqual(
    sortDatasets(["sweep-128", "sweep-8", "benchmark", "sweep-1024", "native-benchmark", "sweep-16"]),
    ["Benchmark models", "sweep-8", "sweep-16", "sweep-128", "sweep-1024", "native-benchmark"].map(
      (id) => (id === "Benchmark models" ? "benchmark" : id),
    ),
  );
});
