// The comparison of the run times: the phases of every engine and path, the times relative to a
// reference, their distributions and the trends, on the vectors the package checks too
// (`tests/data/timing_vectors.json`) and on the committed fixture of published results.
//
//   node --test --test-force-exit 'tests/dashboard/*.test.mjs'

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { rowsOf } from "../../docs/dashboard/data.js";
import {
  ALL_CORPORA,
  NATIVE_REFERENCE,
  DEFAULT_REFERENCE,
  PHASE_ORDER,
  boxOf,
  datasetsForMode,
  chooseReference,
  comparePhase,
  compareSeries,
  distributionMarks,
  distributionSpec,
  distributions,
  entryOf,
  formatRatio,
  hitDistribution,
  hitScatter,
  matchesPaths,
  modelSize,
  phaseTimes,
  poolDatasets,
  ratioTicks,
  relativeStats,
  relativeTimes,
  scatter,
  scatterMarks,
  scatterSpec,
  seriesLabel,
  seriesOf,
  swatchSvg,
  taskKey,
  timingExclusion,
  trend,
  withPhases,
} from "../../docs/dashboard/timings.js";
import { coreComparison } from "../../docs/dashboard/uncertainty.js";
import { loadPlot } from "../../docs/dashboard/vendor/sbmlsim-core/plot.mjs";

const VECTORS = JSON.parse(readFileSync(new URL("../data/timing_vectors.json", import.meta.url), "utf8"));
const FIXTURE = new URL("../data/published/", import.meta.url);
const read = (path) => JSON.parse(readFileSync(new URL(path, FIXTURE), "utf8"));
const latest = read("index.json").runs.at(-1);
const plot = await loadPlot(new URL("../../docs/dashboard/vendor/sbmlsim-core/plot.wasm", import.meta.url));

const close = (actual, expected, what) => {
  if (expected === null) return assert.equal(actual, null, what);
  assert.ok(Math.abs(actual - expected) <= 1e-12 * Math.abs(expected), `${what}: ${actual} != ${expected}`);
};

/** The rows of a summary of the fixture with the phases, every model of a size. */
function dataset(id, sized = true, historical = false) {
  const summary = read(`runs/${latest.id}/summary/${id}.json`);
  if (historical) {
    delete summary.phases;
    const keep = summary.columns.flatMap((name, i) => name.startsWith("p:") ? [] : [i]);
    summary.columns = keep.map(i => summary.columns[i]);
    summary.rows = summary.rows.map(row => keep.map(i => row[i]));
  }
  if (sized) summary.models = summary.models.map((m, k) => ({ ...m, size: { species: 3 + 7 * k, parameters: 2 + 11 * k, compartments: 1, reactions: 1, events: 0 } }));
  const rows = rowsOf(summary);
  return { rows, meta: withPhases(rows, summary) };
}

test("every phase is the sum of the measured phases the table names", () => {
  for (const vector of VECTORS.phases) {
    const times = phaseTimes(vector.timings, entryOf(vector.table, vector.engine, vector.path));
    assert.deepEqual(Object.keys(times), PHASE_ORDER, vector.case);
    for (const [phase, expected] of Object.entries(vector.expected)) close(times[phase], expected, `${vector.case}: ${phase}`);
  }
});

test("the relative times are taken on the models of both, with the geometric mean and the median", () => {
  const { times, reference, ratios, stats } = VECTORS.relative;
  const got = relativeTimes(times, reference);
  assert.deepEqual(Object.keys(got).sort(), Object.keys(ratios).sort());
  for (const [model, ratio] of Object.entries(ratios)) close(got[model], ratio, model);
  const s = relativeStats(Object.values(got));
  assert.equal(s.models, stats.models);
  assert.ok(Math.abs(s.geometric_mean - stats.geometric_mean) < 1e-14);
  assert.equal(s.median, stats.median);
  assert.deepEqual(relativeStats([]), { models: 0, geometric_mean: null, median: null });
});

test("the trend is the least squares line of the logarithms", () => {
  for (const vector of VECTORS.trends) {
    const fit = trend(vector.points);
    if (vector.expected === null) {
      assert.equal(fit, null, vector.case);
      continue;
    }
    for (const [key, value] of Object.entries(vector.expected)) {
      assert.ok(Math.abs(fit[key] - value) <= 1e-12 * Math.max(1, Math.abs(value)), `${vector.case}: ${key} ${fit[key]} != ${value}`);
    }
  }
});

test("a run published before the phases gets them from the table", () => {
  const { rows, meta } = dataset("native-benchmark", true, true);
  assert.equal(meta.published, false);
  assert.equal(meta.table, "warm");
  const core = rows.find((r) => r.engine === "core" && r.path === "python");
  close(core["p:load_simulate"], core["t:load"] + core["t:simulate"], "load + simulate");
  close(core["p:compile_load_simulate"], core["t:compile"] + core["t:instantiate"] + core["t:load"] + core["t:simulate"], "compile + load + simulate, with the instantiation the load finds done");
  const rust = rows.find((r) => r.engine === "core" && r.path === "rust");
  close(rust["p:load"], rust["t:instantiate"], "the load of the Rust path is its instantiation");
  assert.equal(meta.definitions["roadrunner/python"].compile.not, "separable");
  // roadrunner through Python measures no first load in the native benchmark
  assert.equal(meta.definitions["roadrunner/python"].compile_load_simulate.not, "measured");
  assert.deepEqual(meta.definitions["roadrunner/cpp"].compile_load_simulate, { sum: ["first_compile", "simulate"] });
  // a corpus run times one load, which compiles
  const corpus = dataset("biomodels", true, true);
  assert.equal(corpus.meta.table, "cold");
  assert.equal(corpus.meta.definitions["core/python"].load.not, "separable");
  assert.ok(corpus.rows.every((r) => r["p:load"] === null));
});

test("published phases are read as they are", () => {
  const summary = {
    contract: "comparesummary/1",
    dataset: "benchmark",
    corpus: "benchmark",
    kind: "corpus",
    columns: ["model", "engine", "path", "result", "t:simulate", ...PHASE_ORDER.map((p) => `p:${p}`)],
    models: [{ id: "a", key: "0".repeat(16), timecourses: false, size: null }],
    rows: [[0, "core", "python", "pass", 2, 1, 2, 3, 4, 5]],
    phases: { table: "warm", definitions: { "core/python": { simulate: { sum: ["simulate"] } } } },
  };
  const rows = rowsOf(summary);
  const meta = withPhases(rows, summary);
  assert.equal(meta.published, true);
  assert.equal(rows[0]["p:simulate"], 1);
  assert.deepEqual(meta.definitions, summary.phases.definitions);
});

test("the engines and paths are ordered, named and chosen by their paths", () => {
  assert.deepEqual(["opencor/python", "amici/cpp", "core/rust", "core/python", "roadrunner/cpp"].sort(compareSeries), [
    "core/python",
    "core/rust",
    "amici/cpp",
    "opencor/python",
    "roadrunner/cpp",
  ].sort(compareSeries));
  assert.deepEqual(["opencor/python", "amici/cpp", "core/rust", "core/python"].sort(compareSeries), ["core/python", "core/rust", "amici/cpp", "opencor/python"]);
  assert.equal(seriesLabel("core/rust"), "sbmlsim-core (Rust)");
  assert.equal(seriesLabel("roadrunner/cpp"), "roadrunner (C++)");
  assert.equal(seriesLabel("newengine/python"), "newengine (Python)");
  assert.ok(matchesPaths("core/rust", "native") && !matchesPaths("core/rust", "python"));
  const groups = ["core/python", "core/rust", "roadrunner/python"];
  assert.equal(chooseReference(groups, "", "python"), DEFAULT_REFERENCE);
  assert.equal(chooseReference(groups, "", "native"), NATIVE_REFERENCE);
  assert.equal(chooseReference(groups, "roadrunner/python", "native"), NATIVE_REFERENCE);
  assert.equal(chooseReference(["roadrunner/cpp"], "", "python"), null);
});

test("a comparison draws a band per engine and path but the reference and leaves out what is not separable", () => {
  const { rows, meta } = dataset("native-benchmark");
  const groups = seriesOf(rows);
  const comparison = comparePhase(rows, meta.definitions, "simulate", { groups, reference: DEFAULT_REFERENCE });
  assert.ok(comparison.referenceAvailable);
  assert.deepEqual(comparison.series.map((s) => s.group), groups);
  const rr = comparison.series.find((s) => s.group === "roadrunner/python");
  const ratios = rr.items.filter((i) => i.ratio != null);
  assert.equal(rr.relative.models, ratios.length);
  const model = distributions(comparison);
  assert.equal(rr.relative.models, 0); // Python RoadRunner has no Core check in these native fixtures.
  assert.deepEqual(model.bands.map((b) => b.group), ["core/rust", "roadrunner/cpp"]);
  // every bin edge is a multiple of the width, so 1× is an edge
  assert.ok(model.edges.some((e) => Math.abs(e) < 1e-9));
  assert.ok(model.lo <= -1 && model.hi >= 1);
  for (const band of model.bands) assert.equal(band.counts.reduce((n, c) => n + c, 0), band.ratioItems.length);
  // a hidden engine and path has no band
  assert.ok(!distributions(comparison, new Set(["core/rust"])).bands.some((b) => b.group === "core/rust"));
  const compile = comparePhase(rows, meta.definitions, "compile", { groups, reference: DEFAULT_REFERENCE });
  assert.deepEqual(compile.unavailable.map((u) => [u.group, u.not]), [["roadrunner/python", "separable"], ["roadrunner/cpp", "separable"]]);
  // a reference without a time of the phase draws no distribution
  const none = comparePhase(rows, meta.definitions, "compile", { groups, reference: "roadrunner/cpp" });
  assert.equal(none.referenceAvailable, false);
  assert.equal(distributions(none), null);
});

test("the axis of the multiples is labelled in multiples", () => {
  assert.deepEqual(ratioTicks(-1, 1).labels, ["0.1×", "0.2×", "0.5×", "1×", "2×", "5×", "10×"]);
  assert.deepEqual(ratioTicks(-2, 2).labels, ["0.01×", "0.1×", "1×", "10×", "100×"]);
  assert.deepEqual(ratioTicks(-1.5, 1.5).labels, ["0.1×", "1×", "10×"]);
  assert.equal(formatRatio(0.4213), "0.42×");
  assert.equal(formatRatio(12.34), "12.3×");
  assert.equal(formatRatio(1234), "1,234×");
  assert.equal(modelSize({ species: 3, parameters: 4 }), 7);
  assert.equal(modelSize({ species: 0, parameters: 0 }), null);
});

test("the distributions and the scatter plots are specs the renderer draws, and a pixel finds its model", () => {
  const { rows, meta } = dataset("native-benchmark");
  const groups = seriesOf(rows);
  for (const reference of [DEFAULT_REFERENCE, NATIVE_REFERENCE]) {
    const comparison = comparePhase(rows, meta.definitions, "simulate", { groups, reference });
    const model = distributions(comparison);
    for (const width of [390, 1440]) {
      for (const theme of ["light", "dark"]) {
        const spec = distributionSpec(model, width, theme, { referenceLabel: seriesLabel(reference) });
        const svg = plot.render(spec);
        assert.ok(svg.startsWith("<svg"));
        // the line at 1× is the reference
        assert.deepEqual(spec.plots[0].elements[0], { id: "reference", kind: "rule", orientation: "vertical", value: 1, style: spec.plots[0].elements[0].style });
        const geometry = plot.geometry(spec);
        const band = model.bands[0];
        const item = band.ratioItems[0];
        const drawn = geometry.plots[0];
        const x = drawn.rect.x + ((Math.log10(item.ratio) - model.lo) / (model.hi - model.lo)) * drawn.rect.width;
        const element = spec.plots[0].elements.find((e) => e.id === `band/${band.group}/points`);
        const y0 = element.y[0];
        const y = drawn.rect.y + drawn.rect.height * (1 - (y0 - drawn.y.low) / (drawn.y.high - drawn.y.low));
        const hit = hitDistribution(geometry, model, x, y);
        assert.equal(hit?.kind, "point");
        assert.equal(hit.item.model, item.model);
        // the ring of a highlighted model is drawn where a pixel finds it
        const [ring] = distributionMarks(geometry, model, new Set([item.task]));
        assert.equal(hitDistribution(geometry, model, ring.x, ring.y)?.item.task, item.task);
        assert.deepEqual(distributionMarks(geometry, model, new Set()), []);
      }
    }
    for (const scale of ["seconds", "relative", "overhead"]) {
      const model2 = scatter(comparison, new Set(), scale);
      assert.ok(model2, scale);
      if (scale === "overhead") assert.ok(model2.series.every((s) => !s.native));
      if (scale === "relative") assert.ok(model2.series.every((s) => s.group !== reference));
      const spec = scatterSpec(model2, 600, 420, "light");
      assert.ok(plot.render(spec).startsWith("<svg"));
      const geometry = plot.geometry(spec);
      const [series] = model2.series;
      const [point] = series.points;
      const drawn = geometry.plots[0];
      const px = drawn.rect.x + ((Math.log10(point.x) - Math.log10(drawn.x.low)) / (Math.log10(drawn.x.high) - Math.log10(drawn.x.low))) * drawn.rect.width;
      const py = drawn.rect.y + drawn.rect.height * (1 - (Math.log10(point.y) - Math.log10(drawn.y.low)) / (Math.log10(drawn.y.high) - Math.log10(drawn.y.low)));
      const hit = hitScatter(geometry, model2, px, py);
      assert.equal(hit.point.item.model, point.item.model);
      // a ring for the model of every engine and path, at its point
      const rings = scatterMarks(geometry, model2, new Set([point.item.task]));
      assert.equal(rings.length, model2.series.filter((s) => s.points.some((q) => q.item.task === point.item.task)).length);
      assert.ok(Math.abs(rings[0].x - px) < 1e-6 && Math.abs(rings[0].y - py) < 1e-6);
      // the trend of every engine and path of three sizes or more is drawn in its colour
      for (const s of model2.series.filter((s) => s.fit)) {
        const line = spec.plots[0].elements.find((e) => e.id === `scatter/${s.group}/trend`);
        assert.equal(line.x.length, 2);
      }
    }
  }
});

test("a band draws the box plot of its ratios, whose models a pixel of it finds", () => {
  const items = (ratios) => ratios.map((ratio, k) => ({ ratio, task: `t${k}`, model: `m${k}`, dataset: "biomodels", seconds: ratio, size: 10 + k }));
  // the quartiles of the ratios, interpolated as the median of the band is, the whiskers at the
  // last ratio within the fence of 1.5 interquartile ranges on the logarithm, the rest outliers
  const box = boxOf(items([1.3, 1.1, 1, 100, 1.5, 1.2, 1.6, 1.4]));
  close(box.q1, 1.175, "the first quartile");
  close(box.median, 1.35, "the median");
  close(box.q3, 1.525, "the third quartile");
  assert.deepEqual([box.low, box.high], [1, 1.6]);
  assert.deepEqual(box.outliers.map((i) => i.model), ["m3"]);
  // fewer than two ratios are no box, and a band of fewer models than `HISTOGRAM_MODELS` has none
  assert.equal(boxOf(items([2])), null);

  // a band of more models than are drawn as points: its box carries its outliers
  const ratios = Array.from({ length: 80 }, (_, k) => 2 * 1.02 ** (k - 40));
  const drawnItems = items([...ratios, 0.001, 900]);
  const band = (group, native) => ({
    group, engine: group.split("/")[0], path: group.split("/")[1], native, items: group === "core/python" ? items([1]) : drawnItems,
    failed: 0, seconds: 1, relative: relativeStats((group === "core/python" ? [1] : drawnItems.map((i) => i.ratio))),
    faster: 0, withoutReference: 0, corpora: [], fit: null,
  });
  const comparison = { phase: "simulate", reference: "core/python", referenceAvailable: true, series: [band("core/python", false), band("roadrunner/python", false)] };
  const model = distributions(comparison);
  const shown = model.bands[0];
  assert.equal(shown.ratioItems.length, 82);
  assert.deepEqual(shown.box.outliers.map((i) => i.model), ["m80", "m81"]);
  const spec = distributionSpec(model, 900, "light", { referenceLabel: seriesLabel("core/python") });
  assert.ok(plot.render(spec).startsWith("<svg"));
  const element = (suffix) => spec.plots[0].elements.find((e) => e.id === `band/${shown.group}/${suffix}`);
  assert.ok(element("box") && element("box-outline") && element("whiskers"), "the box, its outline and its whiskers");
  assert.deepEqual(element("box").x, [shown.box.q1, shown.box.q3]);
  // the whiskers reach the ends of the box plot and are broken between their strokes
  assert.deepEqual(element("whiskers").x.slice(0, 5), [shown.box.low, shown.box.q1, null, shown.box.q3, shown.box.high]);
  // the models of such a band are not drawn, its outliers are
  assert.equal(element("points"), undefined);
  assert.deepEqual(element("outliers").x, shown.box.outliers.map((i) => i.ratio));
  // a pixel in the box finds it, one at an outlier finds that model
  const geometry = plot.geometry(spec);
  const drawn = geometry.plots[0];
  const at = (ratio, value) => [
    drawn.rect.x + ((Math.log10(ratio) - model.lo) / (model.hi - model.lo)) * drawn.rect.width,
    drawn.rect.y + drawn.rect.height * (1 - (value - drawn.y.low) / (drawn.y.high - drawn.y.low)),
  ];
  const middle = (element("box").from[0] + element("box").to[0]) / 2;
  const hit = hitDistribution(geometry, model, ...at(shown.box.median, middle));
  assert.equal(hit?.kind, "box");
  assert.equal(hit.band.group, shown.group);
  const outlier = hitDistribution(geometry, model, ...at(shown.box.outliers[0].ratio, middle));
  assert.equal(outlier?.kind, "point");
  assert.equal(outlier.item.model, shown.box.outliers[0].model);
  // and one in the strip of the box beyond its whiskers, away from an outlier, is nothing
  assert.equal(hitDistribution(geometry, model, ...at(shown.box.high * 1.5, middle)), null);
});

test("a native path is hollow in every swatch, the Python path filled", () => {
  assert.match(swatchSvg("core/rust", "light"), /fill="none"/);
  assert.match(swatchSvg("core/python", "light"), /fill="#1a71e6"/);
  assert.match(swatchSvg("core/rust", "light"), /stroke-dasharray/);
  assert.doesNotMatch(swatchSvg("core/python", "light", false), /<line/);
});

/** The rows of the pooled vector as rows of their summaries, a dataset each. */
function pooledVector() {
  const vector = VECTORS.pooled;
  const byDataset = new Map();
  for (const r of vector.rows) {
    const row = { dataset: r.dataset, model: r.model, engine: r.engine, path: r.path, code: "ok", result: "pass", core_passed: true, python_passed: true, size: { species: r.size, parameters: 0 } };
    for (const p of PHASE_ORDER) row[`p:${p}`] = p === vector.phase ? r.seconds : null;
    if (!byDataset.has(r.dataset)) byDataset.set(r.dataset, []);
    byDataset.get(r.dataset).push(row);
  }
  const definition = Object.fromEntries(PHASE_ORDER.map((p) => [p, p === vector.phase ? { sum: [p] } : { not: "separable", why: "a corpus run times one load" }]));
  return [...byDataset].map(([id, rows]) => {
    const groups = seriesOf(rows);
    return { id, rows, groups, meta: { table: "cold", published: true, definitions: Object.fromEntries(groups.map((g) => [g, definition])) } };
  });
}

test("every corpus together takes a ratio on the same task and fits the trend to all of them", () => {
  const vector = VECTORS.pooled;
  const datasets = pooledVector();
  const pool = poolDatasets(datasets);
  assert.equal(pool.id, ALL_CORPORA);
  assert.deepEqual(pool.members, ["biomodels", "sbml-testsuite"]);
  assert.equal(pool.rows.length, vector.rows.length);
  const comparison = comparePhase(pool.rows, pool.meta.definitions, vector.phase, { groups: pool.groups, reference: DEFAULT_REFERENCE, byDataset: pool.meta.byDataset });
  for (const [group, expected] of Object.entries(vector.relative)) {
    const s = comparison.series.find((x) => x.group === group);
    assert.equal(s.relative.models, expected.models);
    close(s.relative.geometric_mean, expected.geometric_mean, `${group}: geometric mean`);
    close(s.relative.median, expected.median, `${group}: median`);
  }
  for (const [group, counts] of Object.entries(vector.counts)) {
    const s = comparison.series.find((x) => x.group === group);
    const got = Object.fromEntries(s.corpora.map((c) => [c.dataset, { models: c.items.length, relative: c.ratios.length }]));
    assert.deepEqual(got, counts, group);
  }
  // m1 is a point of each corpus, each relative to its own reference
  const rr = comparison.series.find((x) => x.group === "roadrunner/python");
  assert.deepEqual(rr.items.filter((i) => i.model === "m1").map((i) => [i.task, i.ratio]), [["biomodels:m1", 2], ["sbml-testsuite:m1", 0.5]]);
  assert.equal(rr.withoutReference, 1);
  const plotted = scatter(comparison);
  for (const [group, expected] of Object.entries(vector.trends)) {
    const fit = plotted.series.find((x) => x.group === group).fit;
    for (const [key, value] of Object.entries(expected)) close(fit[key], value, `${group}: ${key}`);
  }
  assert.equal(taskKey({ dataset: "biomodels", model: "m1" }), "biomodels:m1");
});

test("each execution mode pools its corpora, including a run with only one corpus", () => {
  const ordinary = pooledVector();
  const native = { ...dataset("native-biomodels"), id: "native-biomodels" };
  native.groups = seriesOf(native.rows);
  const benchmark = { ...ordinary[0], id: "benchmark", meta: { ...ordinary[0].meta, table: "warm" } };
  const all = [...ordinary, native, benchmark];
  assert.deepEqual(datasetsForMode(all, "python").map((d) => d.id), ["biomodels", "sbml-testsuite", "benchmark"]);
  assert.deepEqual(poolDatasets(datasetsForMode(all, "native")).members, ["native-biomodels"]);
  assert.equal(poolDatasets(datasetsForMode(ordinary, "native")), null);
  assert.equal(poolDatasets(datasetsForMode(all, "python")).meta.table, "mixed");
});

test("failed HU BioModels trajectories retain raw timings and do not enter any speed statistic", () => {
  // HU BioModels artifacts 15971066512 (OpenCOR) and 15971082348 (AMICI).
  const input = JSON.parse(readFileSync(new URL("../data/hu-accuracy-comparisons.json", import.meta.url), "utf8"));
  const rows = input.map(row => ({ ...row, "p:simulate": row["t:simulate"] }));
  const groups = seriesOf(rows);
  const defs = Object.fromEntries(groups.map(g => [g, {simulate: {sum:["simulate"]}}]));
  for (const reference of groups) {
    const c = comparePhase(rows, defs, "simulate", {groups, reference});
    assert.equal(c.referenceAvailable, reference === DEFAULT_REFERENCE);
    for (const s of c.series.filter(s => s.group !== DEFAULT_REFERENCE)) {
      assert.equal(s.items.length, 0);
      assert.equal(s.relative.models, 0);
      assert.equal(s.faster, null);
      assert.equal(s.seconds, null);
      assert.equal(s.fit, null);
      assert.equal(s.failed.differs, s.engine === "amici" ? 1 : 2);
    }
  }
  const inference = coreComparison(rows, "simulate", "python", groups);
  assert.equal(inference.excluded.get("amici/python"), 1);
  assert.equal(inference.excluded.get("opencor/python"), 2);
  assert.ok(rows.every(r => r["t:simulate"] > 0));
});

test("failed references and unverified native comparisons cannot populate relative plots", () => {
  const groups = ["core/rust", "roadrunner/cpp", "opencor/cpp"];
  const rows = [
    {engine: "core", path: "rust", python_passed: true, reference_passed: false},
    {engine: "roadrunner", path: "cpp", core_passed: true, python_passed: true},
    {engine: "opencor", path: "cpp", core_passed: true, python_passed: true},
    {engine: "roadrunner", path: "cpp", core_passed: true, model: "unknown-native"},
  ].map(r => ({dataset: "native", model: "m", code: "ok", result: "pass", "p:simulate": 1, ...r}));
  const defs = Object.fromEntries(groups.map(g => [g, {simulate: {sum:["simulate"]}}]));
  const c = comparePhase(rows, defs, "simulate", {groups, reference: "core/rust"});
  assert.equal(c.referenceAvailable, false);
  assert.equal(c.series[1].relative.models, 0);
  assert.equal(c.series[1].items.length, 1);
  assert.equal(c.series[1].failed["missing Python agreement"], 1);
  assert.equal(c.series[2].items.length, 0);
  assert.equal(c.series[2].failed["unverified physical tolerances"], 1);
});

test("a row within the integration error of the core is timed, a row which differs is not", () => {
  const row = { code: "ok", engine: "roadrunner", path: "python", result: "sensitive", core_passed: false, core_sensitive: true };
  assert.equal(timingExclusion(row), null);
  assert.equal(timingExclusion({ ...row, engine: "core" }), null);
  assert.equal(timingExclusion({ ...row, result: "differs", core_sensitive: false }), "differs");
  // the word alone does not time a row whose agreement does not say so
  assert.equal(timingExclusion({ ...row, core_sensitive: false }), "differs");
  assert.equal(timingExclusion({ ...row, reference_passed: false }), "differs");
  assert.equal(timingExclusion({ ...row, result: "pass", core_passed: true, core_sensitive: false }), null);
});

test("the JIT of sbmlsim-core is a row of its path, Python or native", async () => {
  const { basePath, PATHS } = await import("../../docs/dashboard/data.js");
  const { isNative, matchesPaths, seriesLabel, compareSeries } = await import("../../docs/dashboard/timings.js");
  assert.equal(basePath("python-jit"), "python");
  assert.equal(basePath("rust-jit"), "rust");
  assert.equal(basePath("cpp"), "cpp");
  assert.equal(isNative("python-jit"), false);
  assert.equal(isNative("rust-jit"), true);
  assert.ok(matchesPaths("core/python-jit", "python"));
  assert.ok(matchesPaths("core/rust-jit", "native"));
  assert.equal(seriesLabel("core/python-jit"), "sbmlsim-core (Python, JIT)");
  assert.deepEqual(
    ["core/rust-jit", "core/python-jit", "core/rust", "core/python"].sort(compareSeries),
    ["core/python", "core/python-jit", "core/rust", "core/rust-jit"],
  );
  assert.ok(PATHS.includes("python-jit") && PATHS.includes("rust-jit"));
});
