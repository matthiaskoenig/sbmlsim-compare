// The sweep over the output times: the series of every model and engine, their times relative to
// the baseline count, the factors between two counts and the figures of both.
//
//   node --test --test-force-exit 'tests/dashboard/*.test.mjs'

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  SWEEP_BASELINE,
  relativeSeries,
  scalingRows,
  sweepDatasets,
  sweepSeries,
  sweepSpec,
  sweepTicks,
} from "../../docs/dashboard/sweep.js";

const row = (model, engine, path, simulate, extra = {}) => ({
  model,
  engine,
  path,
  code: "ok",
  result: "pass",
  core_passed: engine === "core" ? null : true,
  python_passed: path === "python" ? null : true,
  "p:simulate": simulate,
  ...extra,
});

const byCount = () =>
  new Map([
    [8, [row("hctz", "core", "python", 1e-3), row("hctz", "amici", "python", 2e-3)]],
    [64, [row("hctz", "core", "python", 2e-3), row("hctz", "amici", "python", 8e-3)]],
    [512, [row("hctz", "core", "python", 4e-3), row("hctz", "amici", "python", 64e-3)]],
  ]);

test("the sweep datasets are ordered by the count they measure, not by their name", () => {
  const datasets = [
    { id: "sweep-512" },
    { id: "benchmark" },
    { id: "sweep-8" },
    { id: "sweep-64" },
    { id: "native-benchmark" },
  ];
  assert.deepEqual(sweepDatasets(datasets), [
    { id: "sweep-8", count: 8 },
    { id: "sweep-64", count: 64 },
    { id: "sweep-512", count: 512 },
  ]);
});

test("a series is the simulate time of one model and engine at every count", () => {
  const series = sweepSeries(byCount());
  assert.deepEqual(Object.keys(series), ["hctz"]);
  assert.deepEqual(series.hctz["core/python"], { 8: 1e-3, 64: 2e-3, 512: 4e-3 });
  assert.deepEqual(series.hctz["amici/python"], { 8: 2e-3, 64: 8e-3, 512: 64e-3 });
});

test("a row without a time and a row whose result differs are not drawn", () => {
  const counts = new Map([
    [8, [row("m", "core", "python", 1e-3), row("m", "roadrunner", "python", null)]],
    [64, [row("m", "core", "python", 2e-3), row("m", "roadrunner", "python", 3e-3, { core_passed: false })]],
  ]);
  const series = sweepSeries(counts);
  assert.deepEqual(series.m["core/python"], { 8: 1e-3, 64: 2e-3 });
  assert.equal(series.m["roadrunner/python"], undefined);
});

test("the relative series divides every time by the one at the baseline", () => {
  const relative = relativeSeries(sweepSeries(byCount()), SWEEP_BASELINE);
  assert.deepEqual(relative.hctz["core/python"], { 8: 0.5, 64: 1, 512: 2 });
  assert.deepEqual(relative.hctz["amici/python"], { 8: 0.25, 64: 1, 512: 8 });
});

test("a series without a time at the baseline has no relative line at all", () => {
  const counts = new Map([
    [8, [row("m", "core", "python", 1e-3)]],
    [512, [row("m", "core", "python", 4e-3)]],
  ]);
  const relative = relativeSeries(sweepSeries(counts), SWEEP_BASELINE);
  assert.deepEqual(relative, {});
});

test("the scaling rows carry the factor between two counts", () => {
  const rows = scalingRows(sweepSeries(byCount()), 8, 512);
  assert.deepEqual(
    rows.map((r) => [r.model, r.series, r.factor]),
    [
      ["hctz", "core/python", 4],
      ["hctz", "amici/python", 32],
    ],
  );
});

test("a figure of the sweep has a plot per model on a logarithmic grid of the counts", () => {
  const spec = sweepSpec(sweepSeries(byCount()), { mode: "absolute" }, 1200, "light");
  assert.equal(spec.contract, "figure/1");
  assert.equal(spec.plots.length, 1);
  const [plot] = spec.plots;
  assert.equal(plot.x.scale, "log");
  assert.equal(plot.y.scale, "log");
  assert.deepEqual(plot.x.ticks, [8, 64, 512]);
  assert.deepEqual(plot.x.tick_labels, ["8", "64", "512"]);
  assert.equal(plot.title, "hctz");
  assert.equal(plot.elements.length, 2);
  assert.deepEqual(plot.elements[0].x, [8, 64, 512]);
  assert.deepEqual(plot.elements[0].y, [1e-3, 2e-3, 4e-3]);
});

test("the relative figure draws the line of the baseline and no line below it", () => {
  const spec = sweepSpec(sweepSeries(byCount()), { mode: "relative" }, 1200, "light");
  const [plot] = spec.plots;
  assert.equal(plot.y.label, `time ÷ time at ${SWEEP_BASELINE} output times`);
  const rules = (plot.elements ?? []).filter((e) => e.kind === "rule");
  assert.equal(rules.length, 1);
  assert.equal(rules[0].value, 1);
  const curve = plot.elements.find((e) => e.kind === "curve");
  assert.deepEqual(curve.y, [0.5, 1, 2]);
});

test("a sweep of no model at all is no figure", () => {
  assert.equal(sweepSpec({}, { mode: "absolute" }, 1200, "light"), null);
});

const ELEVEN = [8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192];

test("a wide plot labels every count of the sweep", () => {
  assert.deepEqual(sweepTicks(ELEVEN, 900), { ticks: ELEVEN, tick_labels: ELEVEN.map(String) });
});

test("a narrow plot labels every other count, so no two labels overlap", () => {
  // five plots beside each other on a page of 1650 pixels: 25 pixels between two counts, less
  // than a label of four digits needs
  const { ticks, tick_labels } = sweepTicks(ELEVEN, 330);
  assert.deepEqual(ticks, [8, 32, 128, 512, 2048, 8192]);
  assert.deepEqual(tick_labels, ["8", "32", "128", "512", "2048", "8192"]);
});

test("the last count is always labelled, the end of the sweep", () => {
  const counts = ELEVEN.slice(0, 10);
  const { ticks } = sweepTicks(counts, 300);
  assert.deepEqual(ticks, [16, 64, 256, 1024, 4096]);
});

test("the plots of a figure of five models on a wide page label every other count", () => {
  const byCount = new Map(
    ELEVEN.map((count) => [
      count,
      ["a", "b", "c", "d", "e"].map((model) => row(model, "core", "python", count * 1e-6)),
    ]),
  );
  const spec = sweepSpec(sweepSeries(byCount), { mode: "absolute" }, 1650, "light");
  assert.equal(spec.grid.columns, 5);
  for (const plot of spec.plots) assert.deepEqual(plot.x.ticks, [8, 32, 128, 512, 2048, 8192]);
});
