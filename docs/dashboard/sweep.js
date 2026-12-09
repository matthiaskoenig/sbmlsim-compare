// The sweep over the output times: how the time of a simulation grows with the number of output
// times its engine is asked for. Every count is a dataset of its own of the benchmark run
// (`sweep-8` to `sweep-1024`, `sbmlsim_compare.benchmark.SWEEP_POINTS`) and holds the timed
// simulation alone, so a line here is one model in one engine over the output alone: no load, no
// compilation and no scan, which depend on other things.
//
// Two readings of the same numbers: the seconds, which say what a simulation costs, and the
// seconds divided by the ones at `SWEEP_BASELINE` output times, which say how an engine scales and
// puts every engine on one axis whatever its constant cost. A reader needs both, so the tab draws
// both.

import {
  ENGINE_MARKERS,
  ENGINE_WIDTHS,
  PATH_LINES,
  engineColor,
  lineLabel,
} from "./data.js";
import { compareSeries, inks, seriesKey, timeOf, timingExclusion } from "./timings.js";

/** The count a line is read against in the relative figure, the middle of the sweep. */
export const SWEEP_BASELINE = 64;

/** The phase the sweep measures; the other phases do not depend on the output. */
export const SWEEP_PHASE = "simulate";

/** The prefix of the datasets of the sweep, `sbmlsim_compare.benchmark.SWEEP_PREFIX`. */
const SWEEP_PREFIX = "sweep-";

/**
 * The sweep datasets of a run with the count each measures, ascending by that count: `sweep-8`
 * before `sweep-512`, which the names alone do not order.
 *
 * @param {{id: string}[]} datasets the datasets of a run
 * @returns {{id: string, count: number}[]} the sweep datasets in the order of their counts
 */
export function sweepDatasets(datasets) {
  return (datasets ?? [])
    .map((dataset) => ({ id: dataset.id, count: Number(dataset.id.slice(SWEEP_PREFIX.length)) }))
    .filter((entry) => entry.id.startsWith(SWEEP_PREFIX) && Number.isFinite(entry.count) && entry.count > 0)
    .sort((a, b) => a.count - b.count);
}

/**
 * The timed simulation of every model and series at every count.
 *
 * A row the timings exclude (its result differs from the engine core, it failed, its agreement is
 * missing) is left out, as it is left out of every other comparison of the dashboard, and so is a
 * row without a positive time.
 *
 * @param {Map<number, object[]>} byCount the rows of the summary of every count
 * @returns {Object<string, Object<string, Object<number, number>>>} model to series to count to seconds
 */
export function sweepSeries(byCount) {
  const series = {};
  for (const [count, rows] of byCount) {
    for (const row of rows ?? []) {
      const time = timeOf(row, SWEEP_PHASE);
      if (time == null || timingExclusion(row)) continue;
      const key = seriesKey(row.engine, row.path);
      ((series[row.model] ??= {})[key] ??= {})[count] = time;
    }
  }
  return series;
}

/**
 * The times of every series divided by its own time at the baseline count, so the lines of the
 * engines start together and their shapes are the scaling alone.
 *
 * A series without a time at the baseline has nothing to divide by and is left out rather than
 * drawn against another count, which would read as a different scaling.
 *
 * @param {object} series the series of `sweepSeries`
 * @param {number} baseline the count the lines are read against
 * @returns {object} the series of ratios, without the models which keep no line
 */
export function relativeSeries(series, baseline) {
  const relative = {};
  for (const [model, groups] of Object.entries(series)) {
    const kept = {};
    for (const [key, times] of Object.entries(groups)) {
      const base = times[baseline];
      if (!(base > 0)) continue;
      kept[key] = Object.fromEntries(Object.entries(times).map(([count, time]) => [count, time / base]));
    }
    if (Object.keys(kept).length) relative[model] = kept;
  }
  return relative;
}

/**
 * The factor of every model and series from one count to another, the number the table of the tab
 * shows: how much more time the same simulation takes for that much more output.
 *
 * @param {object} series the series of `sweepSeries`
 * @param {number} from the count the factor is taken from
 * @param {number} to the count it is taken to
 * @returns {{model: string, series: string, from: number, to: number, factor: number}[]} the rows,
 *   by model and then by the order of the engines, without a series which misses an end
 */
export function scalingRows(series, from, to) {
  const rows = [];
  for (const model of Object.keys(series).sort()) {
    for (const key of Object.keys(series[model]).sort(compareSeries)) {
      const times = series[model][key];
      const [a, b] = [times[from], times[to]];
      if (!(a > 0) || !(b > 0)) continue;
      rows.push({ model, series: key, from: a, to: b, factor: b / a });
    }
  }
  return rows;
}

/** The counts any series of a sweep was measured at, ascending. */
export function sweepCounts(series) {
  const counts = new Set();
  for (const groups of Object.values(series)) {
    for (const times of Object.values(groups)) for (const count of Object.keys(times)) counts.add(Number(count));
  }
  return [...counts].sort((a, b) => a - b);
}

/** The columns of the grid of the sweep: a panel per model in one row where the width allows it. */
export function sweepColumns(width, models) {
  const fits = Math.max(1, Math.floor(width / 300));
  return Math.min(models, fits);
}

/**
 * The figure of a sweep: a plot per model, the counts on a logarithmic x axis and a line per
 * engine and path.
 *
 * @param {object} series the series of `sweepSeries`, already relative in the mode `relative`
 * @param {{mode: string, baseline?: number}} options `absolute` draws the seconds, `relative` the
 *   times divided by the one at `baseline` with a rule at 1
 * @param {number} width the width of the figure in pixels
 * @param {string} theme `light` or `dark`
 * @returns {object|null} the spec of the figure, `null` for a sweep without a line
 */
export function sweepSpec(series, options, width, theme = "light") {
  const { mode = "absolute", baseline = SWEEP_BASELINE } = options ?? {};
  const shown = mode === "relative" ? relativeSeries(series, baseline) : series;
  const models = Object.keys(shown).sort();
  if (!models.length) return null;
  const counts = sweepCounts(shown);
  if (!counts.length) return null;
  const columns = sweepColumns(width, models.length);
  const rows = Math.ceil(models.length / columns);
  const plots = models.map((model, k) => ({
    id: `sweep-${k}`,
    row: Math.floor(k / columns),
    column: k % columns,
    title: model,
    x: {
      label: "output times",
      scale: "log",
      ticks: counts,
      tick_labels: counts.map(String),
    },
    y:
      mode === "relative"
        ? { label: `time ÷ time at ${baseline} output times`, scale: "log" }
        : { label: "simulate, seconds", scale: "log" },
    elements: [
      ...(mode === "relative"
        ? [
            {
              id: `sweep-${k}-one`,
              kind: "rule",
              orientation: "horizontal",
              value: 1,
              style: { color: inks(theme).ink2, opacity: 1, line: { type: "solid", width: 1.5 } },
            },
          ]
        : []),
      ...Object.keys(shown[model])
        .sort(compareSeries)
        .map((key) => {
          const [engine, path] = key.split("/");
          const times = shown[model][key];
          const drawn = counts.filter((count) => times[count] != null);
          return {
            id: `sweep-${k}-${key}`,
            kind: "curve",
            label: lineLabel(engine, path),
            legend: key,
            x: drawn,
            y: drawn.map((count) => times[count]),
            style: {
              color: engineColor(engine, theme),
              line: { type: PATH_LINES[path] ?? "solid", width: ENGINE_WIDTHS[engine] ?? 1.5 },
              marker: ENGINE_MARKERS[engine] ?? { type: "circle", size: 7 },
            },
          };
        }),
    ],
  }));
  return {
    contract: "figure/1",
    width: Math.max(240, Math.floor(width)),
    height: rows * (width < 560 ? 230 : 260),
    grid: { rows, columns, wspace: columns > 1 ? 0.36 : 0.3, hspace: 0.62 },
    legend: { scope: "row", position: "bottom" },
    plots,
  };
}
