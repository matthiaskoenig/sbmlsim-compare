// The comparison of the run times of the engines: the phases compile, load and simulate of every
// engine and path with the sums a user waits for, the times relative to a reference engine and
// path, their distributions, and the trend of every phase over the size of the models. Plain
// functions without the DOM, so they run in a page and in Node (`tests/dashboard/timings.test.mjs`).
//
// The phases of a summary are published (`p:<phase>` and `phases` of `comparesummary/1`, see
// `sbmlsim_compare.timings`); a run published before them is read with `PHASE_TABLE`, the table of
// the package, which `tests/test_timings.py` keeps equal to it. Both compute the relative times and
// the trends alike on the vectors of `tests/data/timing_vectors.json`.
//
// A model is a task of its corpus: the comparison of all corpora of a run together (`poolDatasets`)
// draws a model of several corpora once per corpus and takes its relative time against the
// reference on the same task (`taskKey`), so a ratio never mixes two corpora.

import { ENGINES, ENGINE_MARKERS, PATHS, basePath, engineColor, engineName, formatSeconds, kindOf } from "./data.js";

/**
 * The phases of every engine and path by the measured phases: `warm` for the benchmarks, which
 * time every phase in rounds after warm ups, `cold` for the runs of the corpora, which time one
 * load and one simulation; an entry `engine/path`, else `engine/*`, else `*`. A part is the sum
 * of the medians of the measured phases it names (`sum`) or not available (`not`, `separable` or
 * `measured`); `what` is what it measures.
 */
export const PHASE_TABLE = {
  "warm": {
    "core/python": {
      "compile": {
        "sum": [
          "compile"
        ],
        "what": "one cold SBML-to-C build and shared-library load in a fresh cache; historical Wasmtime runs compiled SBML to WebAssembly"
      },
      "load": {
        "sum": [
          "load"
        ],
        "what": "load_model with compiled model code cached in the process: read the SBML and set up the model"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "Simulator.simulate: the plan, the request, the integration and the result"
      },
      "compile_load": {
        "sum": [
          "compile",
          "instantiate",
          "load"
        ],
        "what": "the compilation, the instantiation and the load"
      }
    },
    "core/rust": {
      "compile": {
        "sum": [
          "compile"
        ],
        "what": "one cold SBML-to-C build and shared-library load in a fresh cache; historical Wasmtime runs compiled SBML to WebAssembly"
      },
      "load": {
        "sum": [
          "instantiate"
        ],
        "what": "bind the native C library to a new native engine instance; historical Wasmtime runs loaded the compiled module"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the request of the simulation integrated on the native engine"
      },
      "compile_load": {
        "sum": [
          "compile",
          "instantiate"
        ],
        "what": "the compilation and the instantiation"
      }
    },
    "core/python-jit": {
      "compile": {
        "sum": [
          "compile"
        ],
        "what": "one compilation of the SBML by the JIT of sbmlsim-core (Cranelift) in a fresh runtime, which compiles the model again in every process"
      },
      "load": {
        "sum": [
          "load"
        ],
        "what": "load_model on the JIT with the model compiled in the process: read the SBML and set up the model"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "Simulator.simulate on the JIT: the plan, the request, the integration and the result"
      },
      "compile_load": {
        "sum": [
          "compile",
          "instantiate",
          "load"
        ],
        "what": "the compilation, the instantiation and the load"
      }
    },
    "core/rust-jit": {
      "compile": {
        "sum": [
          "compile"
        ],
        "what": "one compilation of the SBML by the JIT of sbmlsim-core (Cranelift) in the process, without a C compiler"
      },
      "load": {
        "sum": [
          "instantiate"
        ],
        "what": "bind the functions the JIT compiled to a new native engine instance"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the request of the simulation integrated on the native engine"
      },
      "compile_load": {
        "sum": [
          "compile",
          "instantiate"
        ],
        "what": "the compilation and the instantiation"
      }
    },
    "core/wasm-chromium": {
      "compile": {
        "sum": [
          "compile"
        ],
        "what": "one compilation of the SBML by compiler.wasm of the npm package of sbmlsim-core and of its model.wasm by V8 in headless Chromium"
      },
      "load": {
        "sum": [
          "instantiate"
        ],
        "what": "instantiate the compiled model with its description on the engine of sbmlsim-core in WebAssembly"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the request of the simulation integrated by the engine of sbmlsim-core in WebAssembly in V8 in headless Chromium"
      },
      "compile_load": {
        "sum": [
          "compile",
          "instantiate"
        ],
        "what": "the compilation and the instantiation"
      }
    },
    "core/wasm-node": {
      "compile": {
        "sum": [
          "compile"
        ],
        "what": "one compilation of the SBML by compiler.wasm of the npm package of sbmlsim-core and of its model.wasm by V8 in Node"
      },
      "load": {
        "sum": [
          "instantiate"
        ],
        "what": "instantiate the compiled model with its description on the engine of sbmlsim-core in WebAssembly"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the request of the simulation integrated by the engine of sbmlsim-core in WebAssembly in V8 in Node"
      },
      "compile_load": {
        "sum": [
          "compile",
          "instantiate"
        ],
        "what": "the compilation and the instantiation"
      }
    },
    "roadrunner/*": {
      "compile": {
        "not": "separable",
        "what": "the LLJIT of roadrunner compiles the model inside its first load"
      },
      "load": {
        "sum": [
          "load"
        ],
        "what": "the load of a model roadrunner compiled before, from its cache"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the segments of the plan integrated by roadrunner"
      },
      "compile_load": {
        "sum": [
          "first_compile"
        ],
        "what": "the first load of the model, in which the LLJIT compiles it"
      }
    },
    "copasi/*": {
      "compile": {
        "not": "separable",
        "what": "COPASI compiles the model on every load"
      },
      "load": {
        "sum": [
          "load"
        ],
        "what": "the load of the model, which compiles it"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the segments of the plan integrated by COPASI"
      },
      "compile_load": {
        "sum": [
          "load"
        ],
        "what": "the load, which compiles the model"
      }
    },
    "amici/*": {
      "compile": {
        "not": "measured",
        "what": "AMICI generates and builds the C++ of the model (minutes) before the measurement, into its cache"
      },
      "load": {
        "sum": [
          "load"
        ],
        "what": "the import of the compiled model (Python), the creation of the generated model (C++)"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the calls of the simulation into AMICI"
      },
      "compile_load": {
        "not": "measured",
        "what": "the generation and the build of the C++ of the model are not measured"
      }
    },
    "opencor/cpp": {
      "compile": {
        "not": "separable",
        "what": "libOpenCOR generates and compiles the code of the model inside its load, the instantiation of the CellML"
      },
      "load": {
        "sum": [
          "instantiate"
        ],
        "what": "the load of the CellML the Python path converted into libOpenCOR with its instantiation, which compiles the model; the conversion by sbml2cellml runs on the Python path only"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the runs of libOpenCOR of the simulation, replayed with its C++ library"
      },
      "compile_load": {
        "sum": [
          "instantiate"
        ],
        "what": "the load of the CellML, which compiles the model"
      }
    },
    "opencor/*": {
      "compile": {
        "not": "separable",
        "what": "libOpenCOR generates and compiles the code of the model inside its load, the instantiation of the CellML"
      },
      "load": {
        "sum": [
          "load"
        ],
        "what": "the conversion of the SBML to CellML by sbml2cellml (convert) and the load of the CellML in libOpenCOR with its instantiation, which compiles the model (instantiate); every load converts and compiles, there is no cache"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the segments of the plan integrated by libOpenCOR, runs of its uniform time course"
      },
      "compile_load": {
        "sum": [
          "load"
        ],
        "what": "the load, which converts and compiles the model"
      }
    },
    "*": {
      "compile": {
        "sum": [
          "compile"
        ],
        "what": "the compilation of the model"
      },
      "load": {
        "sum": [
          "load"
        ],
        "what": "the load of the model"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "one simulation of a loaded model"
      },
      "compile_load": {
        "sum": [
          "first_compile"
        ],
        "what": "the first load of the model, which compiles it"
      }
    }
  },
  "cold": {
    "opencor/*": {
      "compile": {
        "not": "separable",
        "what": "libOpenCOR generates and compiles the code of the model inside its load, the instantiation of the CellML"
      },
      "load": {
        "sum": [
          "load"
        ],
        "what": "the one load of the model: the conversion of the SBML to CellML by sbml2cellml (convert) and the load of the CellML in libOpenCOR, which compiles it (instantiate), as every load of OpenCOR"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the first simulation of the loaded model"
      },
      "compile_load": {
        "sum": [
          "load"
        ],
        "what": "the one load of the model, which converts and compiles it"
      }
    },
    "amici/*": {
      "compile": {
        "not": "separable",
        "what": "a corpus run times one load of a model, which includes its compilation"
      },
      "load": {
        "not": "separable",
        "what": "a corpus run times one load of a model, which includes its compilation"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the first simulation of the loaded model"
      },
      "compile_load": {
        "not": "measured",
        "what": "the corpora take most models of AMICI from the cache of compiled models of the workflow, so its load is no compilation"
      }
    },
    "*": {
      "compile": {
        "not": "separable",
        "what": "a corpus run times one load of a model, which includes its compilation"
      },
      "load": {
        "not": "separable",
        "what": "a corpus run times one load of a model, which includes its compilation"
      },
      "simulate": {
        "sum": [
          "simulate"
        ],
        "what": "the first simulation of the loaded model"
      },
      "compile_load": {
        "sum": [
          "load"
        ],
        "what": "the one load of the model, which compiles it"
      }
    }
  }
};
// end of PHASE_TABLE

/** The phases of the comparison in the order of the dashboard, the simulation first. */
export const PHASE_ORDER = ["simulate", "load_simulate", "compile_load_simulate", "compile", "load"];

/** The names of the phases as the page shows them. */
export const PHASE_LABELS = {
  simulate: "Simulate",
  load_simulate: "Load + simulate",
  compile_load_simulate: "Compile + load + simulate",
  compile: "Compile",
  load: "Load",
};

/** The parts of an entry of the table every phase is the sum of. */
const PHASE_PARTS = {
  simulate: ["simulate"],
  load_simulate: ["load", "simulate"],
  compile_load_simulate: ["compile_load", "simulate"],
  compile: ["compile"],
  load: ["load"],
};

/** Why a phase has no time of its own. */
export const NOT_SEPARABLE = "separable";
export const NOT_MEASURED = "measured";

/** The reference without a choice, and of the native paths. */
export const DEFAULT_REFERENCE = "core/python";
export const NATIVE_REFERENCE = "core/rust";

/** The execution modes offered for timing comparisons. */
export const PATH_FILTER_LABELS = { native: "Native", python: "Python" };
export const PATH_NAMES = {
  python: "Python",
  "python-jit": "Python, JIT",
  rust: "Rust",
  "rust-jit": "Rust, JIT",
  cpp: "C++",
  "wasm-chromium": "WebAssembly, Chromium",
  "wasm-node": "WebAssembly, Node",
};

/** The scales of the scatter plots: the seconds, the times relative to the reference, Python ÷ native. */
export const SCATTER_SCALES = ["seconds", "relative", "overhead"];

/** Whether a corpus is one of the sweep over the output times (`sweep-128`). */
export function isSweep(corpus) {
  return /^sweep-\d+$/.test(corpus);
}

/**
 * The table of a dataset: `warm` for the benchmarks and the counts of the sweep over
 * the output times, whose simulations are measured in rounds after warm ups as the ones
 * of the benchmark are, `cold` for the runs of the corpora.
 */
export function tableOf(corpus, kind) {
  return kind === "native" || corpus === "benchmark" || isSweep(corpus) ? "warm" : "cold";
}

/** The entry of an engine and path in a table: `engine/path`, else `engine/*`, else `*`. */
export function entryOf(table, engine, path) {
  const entries = PHASE_TABLE[table];
  return entries[`${engine}/${path}`] ?? entries[`${engine}/*`] ?? entries["*"];
}

/** The sum of the measured phases, `null` when one of them has no positive time. */
function sumOf(sources, timings) {
  let total = 0;
  for (const source of sources) {
    const value = timings[source];
    if (value == null || !Number.isFinite(value) || !(value > 0)) return null;
    total += value;
  }
  return total;
}

/**
 * The times of the phases of a measurement from its measured phases (`timings.phase_times`).
 *
 * @param {Object<string, number|null>} timings the median of every measured phase in seconds
 * @param {object} entry the entry of its engine and path (`entryOf`)
 * @returns {Object<string, number|null>} the time of every phase of `PHASE_ORDER`
 */
export function phaseTimes(timings, entry) {
  const parts = {};
  for (const [part, spec] of Object.entries(entry)) parts[part] = spec.sum ? sumOf(spec.sum, timings) : null;
  const plus = (a, b) => (a == null || b == null ? null : a + b);
  return {
    simulate: parts.simulate,
    load_simulate: plus(parts.load, parts.simulate),
    compile_load_simulate: plus(parts.compile_load, parts.simulate),
    compile: parts.compile,
    load: parts.load,
  };
}

/**
 * The definition of every phase of every engine and path of a dataset (`timings.phase_definitions`):
 * `{sum: [...]}`, or `{not, why}` when the table has no time for it or no measurement records it.
 *
 * @param {string} table `warm` or `cold`
 * @param {Map<string, Object<string, number|null>[]>} measured the measured timings by `engine/path`
 * @returns {Object<string, Object<string, object>>} the definitions by `engine/path` and phase
 */
export function phaseDefinitions(table, measured) {
  const definitions = {};
  for (const [group, timings] of measured) {
    const [engine, path] = group.split("/");
    const entry = entryOf(table, engine, path);
    const phases = {};
    for (const [phase, parts] of Object.entries(PHASE_PARTS)) {
      const sources = [];
      let missing = null;
      for (const part of parts) {
        const spec = entry[part];
        if (spec.not) {
          missing = { not: spec.not, why: spec.what };
          break;
        }
        if (!timings.some((t) => sumOf(spec.sum, t) != null)) {
          missing = { not: NOT_MEASURED, why: `no measurement records ${spec.sum.join(" and ")}` };
          break;
        }
        sources.push(...spec.sum);
      }
      phases[phase] = missing ?? { sum: sources };
    }
    definitions[group] = phases;
  }
  return definitions;
}

/** The measured phases of a row, `{phase: seconds}`. */
export function rawTimings(row) {
  const timings = {};
  for (const [name, value] of Object.entries(row)) if (name.startsWith("t:")) timings[name.slice(2)] = value;
  return timings;
}

/**
 * The phases of the rows of a summary: the published ones (`p:<phase>`, `phases`), else derived
 * with `PHASE_TABLE`, for a run published before them.
 *
 * @param {object[]} rows the rows of one summary (`rowsOf`)
 * @param {object} summary the summary
 * @returns {{table: string, definitions: object, published: boolean}} the phases of the dataset;
 *   every row gets its `p:<phase>`
 */
export function withPhases(rows, summary) {
  const table = summary.phases?.table ?? tableOf(summary.corpus, summary.kind);
  const published = Boolean(summary.phases && summary.columns.includes(`p:${PHASE_ORDER[0]}`));
  const measured = new Map();
  for (const row of rows) {
    const group = seriesKey(row.engine, row.path);
    const raw = rawTimings(row);
    if (!measured.has(group)) measured.set(group, []);
    measured.get(group).push(raw);
    if (!published) {
      const times = phaseTimes(raw, entryOf(table, row.engine, row.path));
      for (const phase of PHASE_ORDER) row[`p:${phase}`] = times[phase];
    }
  }
  const definitions = published ? summary.phases.definitions : phaseDefinitions(table, measured);
  return { table, definitions, published };
}

/** The key of an engine and path, e.g. `core/rust`. */
export function seriesKey(engine, path) {
  return `${engine}/${path}`;
}

/** Whether a path is native, every path but Python and its rows of another model backend (`python-jit`). */
export function isNative(path) {
  return basePath(path) !== "python";
}

/** The name of an engine and path, e.g. `sbmlsim-core (Rust)`. */
export function seriesLabel(group) {
  const [engine, path] = group.split("/");
  return `${engineName(engine)} (${PATH_NAMES[path] ?? path})`;
}

/** The order of the engines and paths: the engines of `ENGINES` first, then by name, Python first. */
export function compareSeries(a, b) {
  const [ea, pa] = a.split("/");
  const [eb, pb] = b.split("/");
  const rank = (list, value) => (list.includes(value) ? list.indexOf(value) : list.length);
  return rank(ENGINES, ea) - rank(ENGINES, eb) || ea.localeCompare(eb) || rank(PATHS, pa) - rank(PATHS, pb) || pa.localeCompare(pb);
}

/** The engines and paths of rows in their order. */
export function seriesOf(rows) {
  return [...new Set(rows.map((r) => seriesKey(r.engine, r.path)))].sort(compareSeries);
}

/** Whether an engine and path is of the choice of the paths. */
export function matchesPaths(group, paths) {
  return isNative(group.split("/")[1]) === (paths === "native");
}

/** The requested reference when present, otherwise sbmlsim-core or the first available series. */
export function chooseReference(groups, requested, paths) {
  const available = groups.filter((group) => matchesPaths(group, paths));
  const preferred = paths === "native" ? NATIVE_REFERENCE : DEFAULT_REFERENCE;
  return [requested, preferred].find((g) => available.includes(g)) ?? available[0] ?? null;
}

/** Corpora from the selected harness which measured the corresponding path. */
export function datasetsForMode(datasets, paths) {
  return datasets.filter((d) => (kindOf(d.id) === "native") === (paths === "native") && d.groups.some((g) => matchesPaths(g, paths)));
}

/** The choice of every corpus of a run together, `corpus=all` of the URL. */
export const ALL_CORPORA = "all";

/** The key of a model in its corpus, a task: `<dataset>:<model>`. */
export function taskKey(row) {
  return `${row.dataset}:${row.model}`;
}

/**
 * Every corpus of a run together: the rows of all of them, a model once per corpus, and the
 * definitions of the phases of every engine and path, from the first corpus which has a time of
 * the phase for it; `byDataset` keeps the definitions of every corpus, so a corpus whose engine
 * does not measure a phase leaves its rows out of that phase (`comparePhase`).
 *
 * @param {{id: string, rows: object[], meta: object, groups: string[]}[]} datasets the datasets
 *   with timings, in their order
 * @returns {object|null} a dataset of the id `ALL_CORPORA` with `members`, the ids it pools, or
 *   `null` for no corpora
 */
export function poolDatasets(members) {
  if (!members.length) return null;
  const rows = members.flatMap((d) => d.rows);
  const groups = seriesOf(rows);
  const definitions = {};
  for (const group of groups) {
    const phases = {};
    for (const phase of PHASE_ORDER) {
      const all = members.map((d) => d.meta.definitions[group]?.[phase]).filter(Boolean);
      phases[phase] = all.find((d) => !d.not) ?? all[0] ?? { not: NOT_MEASURED, why: "no measurement of the phase" };
    }
    definitions[group] = phases;
  }
  const byDataset = new Map(members.map((d) => [d.id, d.meta.definitions]));
  return {
    id: ALL_CORPORA,
    members: members.map((d) => d.id),
    rows,
    groups,
    meta: { table: members.every((d) => d.meta.table === members[0].meta.table) ? members[0].meta.table : "mixed", definitions, byDataset, published: members.every((d) => d.meta.published) },
  };
}

/** The geometric mean of positive numbers, `null` for none. */
export function geometricMean(values) {
  if (!values.length) return null;
  return Math.exp(values.reduce((sum, v) => sum + Math.log(v), 0) / values.length);
}

/** The median of numbers, `null` for none. */
export function medianOf(values) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/**
 * Give the exclusion reason for speed comparisons; raw measurement tables keep every row.
 *
 * A row which is `sensitive` is timed: its engine integrated the simulation within the measured
 * integration error of sbmlsim-core, beyond the bound of the agreement as the core itself is.
 */
export function timingExclusion(row) {
  if (row.code !== "ok") return row.result || row.code || "status unknown";
  const sensitive = row.result === "sensitive" && row.core_sensitive === true;
  if (row.reference_passed === false || row.python_passed === false || (row.core_passed === false && !sensitive)) return "differs";
  if (row.result && row.result !== "pass" && row.result !== "ok" && !sensitive) return row.result;
  if (row.path !== "python" && row.python_passed !== true) return "missing Python agreement";
  if (row.engine !== "core" && row.core_passed !== true && !sensitive) return "missing Core agreement";
  if (row.engine === "opencor" && row.opencor_timed_equivalent !== true) return "unverified physical tolerances";
  return null;
}

/** The time of a row in a phase, `null` without a positive one. */
export function timeOf(row, phase) {
  const t = row[`p:${phase}`];
  return t != null && Number.isFinite(t) && t > 0 ? t : null;
}

/**
 * The times of models relative to the reference on the same models (`timings.relative_times`).
 *
 * @param {Object<string, number|null>} times the time of every model of a series
 * @param {Object<string, number|null>} reference the time of every model of the reference
 * @returns {Object<string, number>} `time / reference time` of the models both have a positive time of
 */
export function relativeTimes(times, reference) {
  const ratios = {};
  for (const [model, time] of Object.entries(times)) {
    const base = reference[model];
    if (time != null && base != null && time > 0 && base > 0) ratios[model] = time / base;
  }
  return ratios;
}

/** The models, the geometric mean and the median of relative times (`timings.relative_stats`). */
export function relativeStats(ratios) {
  return { models: ratios.length, geometric_mean: geometricMean(ratios), median: medianOf(ratios) };
}

/** The least points a trend line is fitted to, at two sizes at least. */
export const TREND_POINTS = 3;

/**
 * The least squares line of `log10(time)` over `log10(size)` (`timings.trend`): its slope is the
 * exponent the time scales with the size of a model.
 *
 * @param {number[][]} points `[size, time]` pairs; a pair which is not positive is left out
 * @returns {{slope: number, intercept: number, points: number, low: number, high: number}|null}
 */
export function trend(points) {
  const xs = [];
  const ys = [];
  for (const [x, y] of points) {
    if (x > 0 && y > 0 && Number.isFinite(x) && Number.isFinite(y)) {
      xs.push(Math.log10(x));
      ys.push(Math.log10(y));
    }
  }
  if (xs.length < TREND_POINTS) return null;
  const mx = xs.reduce((s, v) => s + v, 0) / xs.length;
  const my = ys.reduce((s, v) => s + v, 0) / ys.length;
  let sxx = 0;
  let sxy = 0;
  xs.forEach((x, k) => {
    sxx += (x - mx) ** 2;
    sxy += (x - mx) * (ys[k] - my);
  });
  if (sxx === 0) return null;
  const slope = sxy / sxx;
  return { slope, intercept: my - slope * mx, points: xs.length, low: 10 ** Math.min(...xs), high: 10 ** Math.max(...xs) };
}

/** The time of a trend line at a size. */
export function trendAt(fit, x) {
  return 10 ** (fit.intercept + fit.slope * Math.log10(x));
}

/** A relative time as a multiple, e.g. `0.42×`, `12×`. */
export function formatRatio(value) {
  if (value == null || !Number.isFinite(value)) return "-";
  if (value >= 100) return `${Math.round(value).toLocaleString("en")}×`;
  return `${Number(value.toPrecision(value >= 10 ? 3 : 2))}×`;
}

/** The label of a multiple on an axis, e.g. `0.1×`, `1×`, `10×`, `1,000×`. */
export function ratioTick(value) {
  if (value >= 1) return `${Math.round(value).toLocaleString("en")}×`;
  return `${Number(value.toPrecision(1))}×`;
}

/** The size of a model the timing plots draw it at: its species and global parameters. */
export function modelSize(size) {
  if (!size) return null;
  const n = (size.species ?? 0) + (size.parameters ?? 0);
  return n > 0 ? n : null;
}

/** The label of the size of the models. */
export const SIZE_LABEL = "species + parameters";

/**
 * The comparison of a phase on the rows of one dataset, or of the corpora of a run together: per
 * engine and path of the choice the time of every model of every corpus (a task), its time
 * relative to the reference on the same task, their statistics, the trend of the time over the
 * size of the models and the counts per corpus, and what is left out and why.
 *
 * @param {object[]} rows the rows with their phases (`withPhases`) and their `dataset`
 * @param {object} definitions the definitions of the phases (`withPhases`, `poolDatasets`)
 * @param {string} phase the phase
 * @param {{groups: string[], reference: string|null, byDataset?: Map<string, object>}} options
 *   the engines and paths shown, in their order, the reference, and the definitions of every
 *   corpus of a pool, which leave out the rows of a corpus whose engine does not time the phase
 * @returns {object} the comparison
 */
export function comparePhase(rows, definitions, phase, { groups, reference, byDataset = null }) {
  const byGroup = new Map(groups.map((g) => [g, []]));
  const referenceTimes = {};
  const timed = (row, group) => {
    if (!byDataset) return true;
    const definition = byDataset.get(row.dataset)?.[group]?.[phase];
    return Boolean(definition && !definition.not);
  };
  for (const row of rows) {
    const group = seriesKey(row.engine, row.path);
    if (!timed(row, group)) continue;
    if (group === reference && !timingExclusion(row)) {
      const t = timeOf(row, phase);
      if (t != null) referenceTimes[taskKey(row)] = t;
    }
    byGroup.get(group)?.push(row);
  }
  const referenceAvailable = reference != null && !definitions[reference]?.[phase]?.not && Object.keys(referenceTimes).length > 0;
  const series = [];
  const unavailable = [];
  for (const group of groups) {
    const definition = definitions[group]?.[phase];
    if (!definition || definition.not) {
      unavailable.push({ group, not: definition?.not ?? NOT_MEASURED, why: definition?.why ?? "no measurement of the phase" });
      continue;
    }
    const items = [];
    const failed = {};
    const corpora = new Map();
    const corpus = (dataset) => {
      if (!corpora.has(dataset)) corpora.set(dataset, { dataset, items: [], ratios: [], failed: 0 });
      return corpora.get(dataset);
    };
    for (const row of byGroup.get(group)) {
      const seconds = timeOf(row, phase);
      const exclusion = timingExclusion(row);
      if (seconds == null || exclusion) {
        const reason = exclusion || "no timing";
        failed[reason] = (failed[reason] ?? 0) + 1;
        corpus(row.dataset).failed += 1;
        continue;
      }
      const task = taskKey(row);
      const base = referenceTimes[task];
      const item = { row, model: row.model, dataset: row.dataset, task, seconds, ratio: base != null ? seconds / base : null, size: modelSize(row.size) };
      items.push(item);
      corpus(row.dataset).items.push(item);
      if (item.ratio != null && group !== reference) corpus(row.dataset).ratios.push(item.ratio);
    }
    const ratios = group === reference ? [] : items.filter((i) => i.ratio != null).map((i) => i.ratio);
    const fit = trend(items.filter((i) => i.size != null).map((i) => [i.size, i.seconds]));
    series.push({
      group,
      engine: group.split("/")[0],
      path: group.split("/")[1],
      native: isNative(group.split("/")[1]),
      items,
      failed,
      seconds: medianOf(items.map((i) => i.seconds)),
      relative: relativeStats(ratios),
      faster: ratios.length ? ratios.filter((r) => r < 1).length / ratios.length : null,
      // the models with a time but no time of the reference on the same task
      withoutReference: group === reference || !referenceAvailable ? 0 : items.length - ratios.length,
      corpora: [...corpora.values()].map((c) => ({ ...c, relative: relativeStats(c.ratios) })),
      fit,
    });
  }
  return { phase, reference, referenceAvailable, series, unavailable };
}

/** The widths of the bins of a histogram of relative times, in decades. */
const BIN_WIDTHS = [0.05, 0.1, 0.25, 0.5];

/**
 * The width of the bins of a histogram of the logarithms of relative times: the rule of Freedman
 * and Diaconis on the pooled values, rounded to the next of `BIN_WIDTHS`, so a bin edge is at 1×.
 */
export function binWidth(logs) {
  if (logs.length < 2) return 0.25;
  const sorted = [...logs].sort((a, b) => a - b);
  const q = (p) => {
    const at = (sorted.length - 1) * p;
    const lo = Math.floor(at);
    return sorted[lo] + (sorted[Math.min(lo + 1, sorted.length - 1)] - sorted[lo]) * (at - lo);
  };
  const iqr = q(0.75) - q(0.25);
  const width = iqr > 0 ? (2 * iqr) / Math.cbrt(sorted.length) : 0.1;
  return BIN_WIDTHS.find((w) => w >= width) ?? BIN_WIDTHS.at(-1);
}

/** The models below which a distribution draws no histogram and no box plot, only its models as points. */
export const HISTOGRAM_MODELS = 8;

/** The reach of the whiskers of a box plot in interquartile ranges, the rule of Tukey. */
const WHISKER_REACH = 1.5;

/** The quantile of sorted numbers at `p`, interpolated linearly; at 0.5 the median of `medianOf`. */
function quantileOf(sorted, p) {
  const at = (sorted.length - 1) * p;
  const lo = Math.floor(at);
  return sorted[lo] + (sorted[Math.min(lo + 1, sorted.length - 1)] - sorted[lo]) * (at - lo);
}

/**
 * The box plot of the relative times of a band: the quartiles of its ratios, whose median is the
 * median of the band (`medianOf`, the dashed line which crosses the box), the whiskers at the
 * last ratio within the fence of `WHISKER_REACH` interquartile ranges, taken on the logarithm,
 * which is the scale of the axis and of the histogram (a fence of the ratios themselves would
 * reach differently below 1× and above it), and the models beyond them, the outliers.
 *
 * @param {object[]} items the models of the band with a relative time (`ratio`)
 * @returns {{q1: number, median: number, q3: number, low: number, high: number, outliers: object[]}|null}
 */
export function boxOf(items) {
  const ratios = items.map((i) => i.ratio).filter((r) => r > 0 && Number.isFinite(r)).sort((a, b) => a - b);
  if (ratios.length < 2) return null;
  const q1 = quantileOf(ratios, 0.25);
  const median = quantileOf(ratios, 0.5);
  const q3 = quantileOf(ratios, 0.75);
  const fence = 10 ** (WHISKER_REACH * (Math.log10(q3) - Math.log10(q1)));
  const inside = ratios.filter((r) => r >= q1 / fence && r <= q3 * fence);
  const low = inside.length ? inside[0] : q1;
  const high = inside.length ? inside.at(-1) : q3;
  return { q1, median, q3, low, high, outliers: items.filter((i) => i.ratio < low || i.ratio > high) };
}

/** The models up to which a distribution draws every model as a point. */
export const POINT_MODELS = 60;

/** A number of a text in [0, 1), the same for the same text, which places a point in its band. */
export function jitter(text) {
  let h = 2166136261;
  for (let k = 0; k < text.length; k += 1) {
    h ^= text.charCodeAt(k);
    h = Math.imul(h, 16777619);
  }
  return ((h >>> 0) % 1000) / 1000;
}

/** Where a model (its task, `taskKey`) is drawn as a point in its band: in the strip below the box of a band which draws one, else in the middle. */
export function pointOffset(band, task) {
  return band.histogram ? POINT_STRIP[0] + (POINT_STRIP[1] - POINT_STRIP[0]) * jitter(task) : 0.12 + 0.3 * jitter(task);
}

/**
 * The distributions of a comparison: per engine and path but the reference a band of the
 * histogram of `log10(time / reference time)` over its models, in bins shared by every band, and
 * the axis of the multiples every band shares.
 *
 * @param {object} comparison the comparison of a phase (`comparePhase`)
 * @param {Set<string>} hidden the engines and paths which are hidden
 * @returns {object|null} the distributions, `null` without a relative time
 */
export function distributions(comparison, hidden = new Set()) {
  if (!comparison.referenceAvailable) return null;
  const bands = comparison.series.filter((s) => s.group !== comparison.reference && !hidden.has(s.group) && s.relative.models > 0);
  if (!bands.length) return null;
  const logs = bands.flatMap((b) => b.items.filter((i) => i.ratio != null).map((i) => Math.log10(i.ratio)));
  const width = binWidth(logs);
  // the axis in half decades around the relative times, 0.1× to 10× at least
  const lo = Math.min(-1, Math.floor((Math.min(...logs) - 0.04) * 2) / 2);
  const hi = Math.max(1, Math.ceil((Math.max(...logs) + 0.04) * 2) / 2);
  const edges = [];
  for (let k = 0; lo + k * width <= hi + 1e-9; k += 1) edges.push(Number((lo + k * width).toFixed(6)));
  let maxShare = 0;
  const shaped = bands.map((band) => {
    const items = band.items.filter((i) => i.ratio != null);
    const counts = new Array(edges.length - 1).fill(0);
    const members = counts.map(() => []);
    for (const item of items) {
      const at = Math.min(counts.length - 1, Math.max(0, Math.floor((Math.log10(item.ratio) - lo) / width + 1e-9)));
      counts[at] += 1;
      members[at].push(item);
    }
    const shares = counts.map((c) => c / items.length);
    const histogram = items.length >= HISTOGRAM_MODELS;
    if (histogram) maxShare = Math.max(maxShare, ...shares);
    return { ...band, ratioItems: items, counts, shares, members, histogram, box: histogram ? boxOf(items) : null };
  });
  return { reference: comparison.reference, phase: comparison.phase, lo, hi, width, edges, bands: shaped, maxShare: maxShare || 1 };
}

/** The neutral colours of the figures: the text, its second tone and the line at 1×. */
export function inks(theme) {
  return theme === "dark" ? { ink: "#eceef1", ink2: "#a3a9b2" } : { ink: "#191919", ink2: "#555b65" };
}

/** The line of a path, so the paths of an engine are told apart without colour. */
const PATH_LINE = {
  python: "solid",
  "python-jit": "dashdot",
  rust: "dashed",
  "rust-jit": "dashdot",
  cpp: "dotted",
  "wasm-chromium": "longdash",
  "wasm-node": "longdashdot",
};

/** The line type of an engine and path. */
export function pathLine(path) {
  return PATH_LINE[path] ?? "dashdot";
}

/** The marker of an engine and path: the shape of the engine, a native path hollow. */
export function seriesMarker(group, theme, size = 7) {
  const [engine, path] = group.split("/");
  const color = engineColor(engine, theme);
  const type = ENGINE_MARKERS[engine]?.type ?? "circle";
  const sized = type === "circle" || type === "square" ? size : size + 1.5;
  return isNative(path)
    ? { type, size: sized, fill: "none", edge: color, edge_width: 1.5 }
    : { type, size: sized, fill: color, edge: color, edge_width: 1 };
}

/** The ticks of an axis of multiples between two decades: every decade, and 2× and 5× on a short axis. */
export function ratioTicks(lo, hi) {
  const ticks = [];
  for (let e = Math.floor(lo); e <= Math.ceil(hi); e += 1) {
    for (const m of hi - lo <= 2.5 ? [1, 2, 5] : [1]) {
      const v = m * 10 ** e;
      const log = Math.log10(v);
      if (log >= lo - 1e-9 && log <= hi + 1e-9) ticks.push(Number(v.toPrecision(12)));
    }
  }
  ticks.sort((a, b) => a - b);
  return { ticks, labels: ticks.map(ratioTick) };
}

/**
 * The ticks of a log axis between two values with their labels in words of the page (`1 ms`,
 * `10×`, `1,000`) and not the powers of ten the renderer writes: every decade, and 2 and 5 times
 * it on an axis of less than two decades. A tick outside of the axis is not drawn.
 */
export function logTicks(low, high, label) {
  if (!(low > 0) || !(high > 0)) return {};
  const lo = Math.floor(Math.log10(low));
  const hi = Math.ceil(Math.log10(high));
  const steps = Math.log10(high) - Math.log10(low) < 2 ? [1, 2, 5] : [1];
  const ticks = [];
  for (let e = lo - 1; e <= hi + 1; e += 1) for (const m of steps) ticks.push(Number((m * 10 ** e).toPrecision(12)));
  return { ticks, tick_labels: ticks.map(label) };
}

/** The height of a band of a distribution, in pixels: its models, its box, its histogram and its labels. */
export function bandHeight(width, compact = false) {
  if (compact) return width < 560 ? 48 : 58;
  return width < 560 ? 62 : 80;
}

/** The room of the axis of a distribution below its bands, in pixels. */
const AXIS_ROOM = 64;

/** The share of a band its histogram reaches up to, the rest the room of its labels. */
const BAND_FILL = 0.78;

/** The floor of the histogram of a band: the room below it, which its box plot and its models take. */
const BOX_ROOM = 0.37;

/** The middle of the box of a band, and the half heights of its box and of the caps of its whiskers. */
const BOX_MIDDLE = 0.26;
const BOX_HALF = 0.055;
const CAP_HALF = 0.035;

/** The strip of a band its models are drawn in, below its box (`pointOffset`). */
const POINT_STRIP = [0.035, 0.125];

/** The row of a band its name and its statistics are written in, above its histogram. */
const LABEL_ROW = 0.9;

/**
 * The figure of the distributions: one plot whose bands are the engines and paths, each the
 * histogram of its relative times (a filled step, a native path lighter and with the line of its
 * path), below it the box plot of the same ratios (`boxOf`: the box from the first to the third
 * quartile and the whiskers to the last ratio within the fence of Tukey, the outliers beyond them
 * where the band draws no models of its own), its models as points below that where they are few,
 * its geometric mean (a solid line) and median (a dashed line) in the colour of the text, which
 * reads on its fill and crosses its box at the quartile it is, and a line at 1× across every
 * band, the reference.
 *
 * @param {object} model the distributions (`distributions`)
 * @param {number} width the width in pixels
 * @param {"light"|"dark"} theme the theme
 * @param {{compact?: boolean, referenceLabel?: string, phaseLabel?: string, height?: number}} [options]
 * @returns {object|null} the `figure/1` spec
 */
export function distributionSpec(model, width, theme = "light", options = {}) {
  if (!model) return null;
  const { ink, ink2 } = inks(theme);
  const n = model.bands.length;
  const narrow = width < 560;
  const height = Math.max(options.height ?? 0, n * bandHeight(width, options.compact) + AXIS_ROOM);
  const elements = [];
  const xLow = 10 ** model.lo;
  const xHigh = 10 ** model.hi;
  const xAt = (share) => 10 ** (model.lo + share * (model.hi - model.lo));
  model.bands.forEach((band, k) => {
    const base = n - 1 - k;
    const color = engineColor(band.engine, theme);
    const fillOpacity = band.native ? 0.16 : 0.42;
    const floor = base + BOX_ROOM;
    const scale = (BAND_FILL - BOX_ROOM) / model.maxShare;
    if (band.histogram) {
      const x = [];
      const to = [];
      band.shares.forEach((share, j) => {
        x.push(10 ** model.edges[j], 10 ** model.edges[j + 1]);
        to.push(floor + share * scale, floor + share * scale);
      });
      elements.push({
        id: `band/${band.group}/area`,
        kind: "area",
        legend: band.group,
        x,
        from: x.map(() => floor),
        to,
        style: {
          color,
          fill: { color, opacity: fillOpacity },
          line: { type: "none" },
        },
      });
      elements.push({
        id: `band/${band.group}/outline`,
        kind: "curve",
        legend: band.group,
        x: [x[0], ...x, x.at(-1)],
        y: [floor, ...to, floor],
        style: { color, opacity: 1, line: { type: pathLine(band.path), width: band.native ? 1.5 : 1.25 } },
      });
    }
    // the box plot of the same ratios, below the histogram: the box of the quartiles, the
    // whiskers with their caps and, where the models are too many to be drawn, the outliers
    const box = band.box;
    if (box) {
      const middle = base + BOX_MIDDLE;
      elements.push({
        id: `band/${band.group}/box`,
        kind: "area",
        legend: band.group,
        x: [box.q1, box.q3],
        from: [middle - BOX_HALF, middle - BOX_HALF],
        to: [middle + BOX_HALF, middle + BOX_HALF],
        style: { color, fill: { color, opacity: fillOpacity }, line: { type: "none" } },
      });
      elements.push({
        id: `band/${band.group}/box-outline`,
        kind: "curve",
        legend: band.group,
        x: [box.q1, box.q3, box.q3, box.q1, box.q1],
        y: [middle - BOX_HALF, middle - BOX_HALF, middle + BOX_HALF, middle + BOX_HALF, middle - BOX_HALF],
        style: { color, opacity: 1, line: { type: pathLine(band.path), width: band.native ? 1.5 : 1.25 } },
      });
      // the two whiskers and their caps, one element of three strokes each (a null breaks a curve)
      elements.push({
        id: `band/${band.group}/whiskers`,
        kind: "curve",
        legend: band.group,
        x: [box.low, box.q1, null, box.q3, box.high, null, box.low, box.low, null, box.high, box.high],
        y: [middle, middle, null, middle, middle, null, middle - CAP_HALF, middle + CAP_HALF, null, middle - CAP_HALF, middle + CAP_HALF],
        style: { color, opacity: 1, line: { type: "solid", width: band.native ? 1.5 : 1.25 } },
      });
      if (box.outliers.length && band.ratioItems.length > POINT_MODELS) {
        elements.push({
          id: `band/${band.group}/outliers`,
          kind: "curve",
          legend: band.group,
          x: box.outliers.map((i) => i.ratio),
          y: box.outliers.map(() => middle),
          style: { color, opacity: 0.9, line: { type: "none" }, marker: seriesMarker(band.group, theme, narrow ? 5 : 6) },
        });
      }
    }
    // the models as points where they are few, in the lower part of the band
    const points = band.ratioItems.length <= POINT_MODELS ? band.ratioItems : [];
    if (points.length) {
      elements.push({
        id: `band/${band.group}/points`,
        kind: "curve",
        legend: band.group,
        x: points.map((i) => i.ratio),
        y: points.map((i) => base + pointOffset(band, i.task)),
        style: { color, opacity: 0.9, line: { type: "none" }, marker: seriesMarker(band.group, theme, narrow ? 6 : 7) },
      });
    }
    // the geometric mean and the median of the band, across its histogram, its box and its models
    const top = base + BAND_FILL + 0.06;
    if (band.relative.geometric_mean != null) {
      elements.push({
        id: `band/${band.group}/mean`,
        kind: "curve",
        legend: band.group,
        x: [band.relative.geometric_mean, band.relative.geometric_mean],
        y: [base, top],
        style: { color: ink, opacity: 1, line: { type: "solid", width: 2.5 } },
      });
      elements.push({
        id: `band/${band.group}/median`,
        kind: "curve",
        legend: band.group,
        x: [band.relative.median, band.relative.median],
        y: [base, top],
        style: { color: ink, opacity: 1, line: { type: "dashed", width: 1.5 } },
      });
    }
    // the name of the band and its statistics, above its histogram
    elements.push({
      id: `band/${band.group}/label`,
      kind: "text",
      x: xAt(0.006),
      y: base + LABEL_ROW,
      text: seriesLabel(band.group),
      anchor: "start",
      weight: "bold",
      size: narrow ? 11 : 12,
      group: `tlabel/${band.group}`,
      style: { color },
    });
    const stats = narrow
      ? `${formatRatio(band.relative.geometric_mean)}`
      : `geometric mean ${formatRatio(band.relative.geometric_mean)} · median ${formatRatio(band.relative.median)} · ${band.relative.models.toLocaleString("en")} ${band.relative.models === 1 ? "model" : "models"}`;
    elements.push({
      id: `band/${band.group}/stats`,
      kind: "text",
      x: xAt(0.994),
      y: base + LABEL_ROW,
      text: stats,
      anchor: "end",
      size: narrow ? 11 : 12,
      group: "tmuted",
      style: { color: ink2 },
    });
  });
  const ticks = ratioTicks(model.lo, model.hi);
  return {
    contract: "figure/1",
    width: Math.max(240, Math.floor(width)),
    height,
    grid: { rows: 1, columns: 1 },
    legend: { scope: "plot", position: "bottom" },
    plots: [
      {
        id: "distribution",
        row: 0,
        column: 0,
        legend: false,
        x: {
          label: narrow ? `÷ ${options.referenceLabel ?? "reference"}` : `time ÷ time of ${options.referenceLabel ?? "the reference"}  (← faster · slower →)`,
          scale: "log",
          min: xLow,
          max: xHigh,
          ticks: ticks.ticks,
          tick_labels: ticks.labels,
          grid: true,
        },
        y: { scale: "linear", min: -0.04, max: n - 0.02, ticks_visible: false, label_visible: false, line_visible: false },
        elements: [
          {
            id: "reference",
            kind: "rule",
            orientation: "vertical",
            value: 1,
            style: { color: ink2, opacity: 1, line: { type: "solid", width: 1.5 } },
          },
          ...elements,
        ],
      },
    ],
  };
}

/**
 * The points of a scatter plot of a comparison: the time of every model over its size, in
 * seconds, relative to the reference or as the overhead of the Python bindings of its engine
 * (Python ÷ native on the same model), with the trend line of every engine and path fitted to
 * what is drawn.
 *
 * @param {object} comparison the comparison of a phase (`comparePhase`)
 * @param {Set<string>} hidden the engines and paths which are hidden
 * @param {string} scale one of `SCATTER_SCALES`
 * @returns {object|null} the scatter, `null` without a point
 */
export function scatter(comparison, hidden = new Set(), scale = "seconds") {
  const natives = new Map();
  if (scale === "overhead") {
    for (const s of comparison.series) {
      if (!s.native) continue;
      for (const i of s.items) natives.set(`${s.engine}\u0000${i.task}`, i.seconds);
    }
  }
  const series = [];
  let unsized = 0;
  for (const s of comparison.series) {
    if (hidden.has(s.group)) continue;
    if (scale === "overhead" && s.native) continue;
    if (scale === "relative" && (s.group === comparison.reference || !comparison.referenceAvailable)) continue;
    const points = [];
    for (const item of s.items) {
      if (item.size == null) {
        unsized += 1;
        continue;
      }
      let y = item.seconds;
      if (scale === "relative") y = item.ratio;
      if (scale === "overhead") {
        const native = natives.get(`${s.engine}\u0000${item.task}`);
        y = native ? item.seconds / native : null;
      }
      if (y == null || !(y > 0)) continue;
      points.push({ x: item.size, y, item });
    }
    if (!points.length) continue;
    series.push({ ...s, points, fit: trend(points.map((p) => [p.x, p.y])) });
  }
  if (!series.length) return null;
  return { phase: comparison.phase, reference: comparison.reference, scale, series, unsized };
}

/** The label of the slope of a trend line, the exponent of the size. */
export function slopeText(fit) {
  return fit ? `slope ${fit.slope.toFixed(2)}` : "no trend";
}

/**
 * The figure of a scatter plot: the time over the size of the models on log axes, a colour and a
 * marker per engine (a native path hollow), the trend line of every engine and path in its colour
 * and the line of its path, with its slope in the legend, and a line at 1 for a relative scale.
 *
 * @param {object} model the scatter (`scatter`)
 * @param {number} width the width in pixels
 * @param {number} height the height in pixels
 * @param {"light"|"dark"} theme the theme
 * @param {{referenceLabel?: string, phaseLabel?: string}} [options]
 * @returns {object|null} the `figure/1` spec
 */
export function scatterSpec(model, width, height, theme = "light", options = {}) {
  if (!model) return null;
  const { ink2 } = inks(theme);
  const narrow = width < 560;
  const relative = model.scale !== "seconds";
  const elements = [];
  if (relative) {
    elements.push({
      id: "one",
      kind: "rule",
      orientation: "horizontal",
      value: 1,
      style: { color: ink2, opacity: 1, line: { type: "solid", width: 1.5 } },
    });
  }
  const swatches = {};
  // the engine core last, so it is drawn on top
  for (const s of [...model.series].reverse()) {
    const color = engineColor(s.engine, theme);
    const many = model.series.reduce((n, x) => n + x.points.length, 0) > 400;
    const marker = seriesMarker(s.group, theme, narrow || many ? 5 : 7);
    elements.push({
      id: `scatter/${s.group}/points`,
      kind: "curve",
      label: `${seriesLabel(s.group)}, ${slopeText(s.fit)}`,
      legend: s.group,
      x: s.points.map((p) => p.x),
      y: s.points.map((p) => p.y),
      style: { color, opacity: many ? 0.55 : 0.85, line: { type: "none" }, marker },
    });
    if (s.fit) {
      const xs = [s.fit.low, s.fit.high];
      elements.push({
        id: `scatter/${s.group}/trend`,
        kind: "curve",
        legend: s.group,
        x: xs,
        y: xs.map((x) => trendAt(s.fit, x)),
        style: { color, opacity: 1, line: { type: pathLine(s.path), width: 2.25 } },
      });
    }
    swatches[s.group] = { color, line: { type: s.fit ? pathLine(s.path) : "none", width: 2.25 }, marker };
  }
  const xs = model.series.flatMap((s) => s.points.map((p) => p.x));
  const ys = model.series.flatMap((s) => [...s.points.map((p) => p.y), ...(s.fit ? [trendAt(s.fit, s.fit.low), trendAt(s.fit, s.fit.high)] : [])]);
  const xTicks = logTicks(Math.min(...xs), Math.max(...xs), (v) => Math.round(v).toLocaleString("en"));
  const yTicks = logTicks(Math.min(...ys), Math.max(...ys), relative ? ratioTick : (v) => formatSeconds(v));
  const yLabel =
    model.scale === "relative"
      ? `time ÷ time of ${options.referenceLabel ?? "the reference"}`
      : model.scale === "overhead"
        ? "Python ÷ native of the engine"
        : `${options.phaseLabel ?? "time"}, seconds`;
  return {
    contract: "figure/1",
    width: Math.max(240, Math.floor(width)),
    height,
    grid: { rows: 1, columns: 1 },
    legend: { scope: "plot", position: "bottom" },
    plots: [
      {
        id: "scatter",
        row: 0,
        column: 0,
        // the legend of the page (`scatterLegend`) names every engine and path with its slope
        legend: false,
        legend_order: model.series.map((s) => s.group),
        legend_swatches: swatches,
        x: { label: SIZE_LABEL, scale: "log", max_decades: 12, grid: true, ...xTicks },
        y: { label: yLabel, scale: "log", max_decades: 12, grid: true, ...yTicks },
        elements,
      },
    ],
  };
}

/** The place of a value on a scale of the geometry of the renderer, in pixels from `low`. */
function place(scale, value, low, length) {
  if (!scale) return NaN;
  const at =
    scale.kind === "log"
      ? (Math.log10(value) - Math.log10(scale.low)) / (Math.log10(scale.high) - Math.log10(scale.low))
      : (value - scale.low) / (scale.high - scale.low);
  return low + (scale.reverse ? 1 - at : at) * length;
}

/** The value of a pixel on a scale of the geometry of the renderer. */
function valueAt(scale, pixel, low, length) {
  let at = (pixel - low) / length;
  if (scale.reverse) at = 1 - at;
  return scale.kind === "log"
    ? 10 ** (Math.log10(scale.low) + at * (Math.log10(scale.high) - Math.log10(scale.low)))
    : scale.low + at * (scale.high - scale.low);
}

/**
 * What is under a pixel of the figure of the distributions: the model of a point within a reach
 * (an outlier of a band of too many models among them), else the box plot of a band where the
 * pointer is in its strip and between its whiskers, else the bin of the histogram of a band.
 *
 * @returns {{kind: "point", band: object, item: object}|{kind: "box", band: object}|{kind: "bin", band: object, bin: number}|null}
 */
export function hitDistribution(geometry, model, x, y, radius = 8) {
  const drawn = geometry.plots[0];
  if (!drawn) return null;
  const { rect } = drawn;
  if (x < rect.x - radius || x > rect.x + rect.width + radius || y < rect.y || y > rect.y + rect.height) return null;
  const n = model.bands.length;
  const py = (value) => rect.y + rect.height - place(drawn.y, value, 0, rect.height);
  let best = null;
  let bestDistance = radius * radius;
  model.bands.forEach((band, k) => {
    const base = n - 1 - k;
    // the models of a band of too many of them are not drawn, its outliers are
    const drawnItems = band.ratioItems.length > POINT_MODELS ? band.box?.outliers ?? [] : band.ratioItems;
    const at = band.ratioItems.length > POINT_MODELS ? () => base + BOX_MIDDLE : (item) => base + pointOffset(band, item.task);
    for (const item of drawnItems) {
      const d = (place(drawn.x, item.ratio, rect.x, rect.width) - x) ** 2 + (py(at(item)) - y) ** 2;
      if (d <= bestDistance) {
        bestDistance = d;
        best = { kind: "point", band, item };
      }
    }
  });
  if (best) return best;
  const value = valueAt(drawn.y, rect.y + rect.height - y, 0, rect.height);
  const k = n - 1 - Math.floor(value);
  const band = model.bands[k];
  if (!band || !band.histogram) return null;
  const ratio = valueAt(drawn.x, x, rect.x, rect.width);
  const floor = n - 1 - k + BOX_ROOM;
  if (value < floor) {
    const box = band.box;
    return box && ratio >= box.low && ratio <= box.high ? { kind: "box", band } : null;
  }
  const bin = Math.floor((Math.log10(ratio) - model.lo) / model.width);
  if (bin < 0 || bin >= band.counts.length || !band.counts[bin]) return null;
  const top = floor + band.shares[bin] * ((BAND_FILL - BOX_ROOM) / model.maxShare);
  if (value > Math.max(top, floor + 0.12)) return null;
  return { kind: "bin", band, bin };
}

/**
 * The point of a scatter plot nearest to a pixel within a reach.
 *
 * @returns {{series: object, point: object}|null}
 */
export function hitScatter(geometry, model, x, y, radius = 8) {
  const drawn = geometry.plots[0];
  if (!drawn) return null;
  const { rect } = drawn;
  if (x < rect.x - radius || x > rect.x + rect.width + radius || y < rect.y - radius || y > rect.y + rect.height + radius) return null;
  let best = null;
  let bestDistance = radius * radius;
  for (const s of model.series) {
    for (const point of s.points) {
      const px = place(drawn.x, point.x, rect.x, rect.width);
      const py = rect.y + rect.height - place(drawn.y, point.y, 0, rect.height);
      const d = (px - x) ** 2 + (py - y) ** 2;
      if (d <= bestDistance) {
        bestDistance = d;
        best = { series: s, point };
      }
    }
  }
  return best;
}

/** The radius of the ring of a highlighted model, in pixels of its figure. */
export const RING_RADIUS = 7;

/**
 * Where the highlighted models of a distribution are, in pixels of its figure (`geometry` of the
 * renderer, the coordinates of its SVG): every model of a band of points at its point, else at
 * the foot of its band. The page draws their rings over the figure, so a selection draws no
 * figure again, however many points it has.
 *
 * @param {object} geometry the geometry of the figure
 * @param {object} model the distributions (`distributions`)
 * @param {Set<string>} highlight the tasks highlighted (`taskKey`)
 * @returns {{x: number, y: number, task: string}[]} the rings
 */
export function distributionMarks(geometry, model, highlight) {
  const drawn = geometry.plots[0];
  if (!drawn || !highlight.size) return [];
  const { rect } = drawn;
  const n = model.bands.length;
  const marks = [];
  model.bands.forEach((band, k) => {
    const base = n - 1 - k;
    const points = band.ratioItems.length <= POINT_MODELS;
    for (const item of band.ratioItems) {
      if (!highlight.has(item.task)) continue;
      const value = base + (points ? pointOffset(band, item.task) : BOX_MIDDLE);
      marks.push({ x: place(drawn.x, item.ratio, rect.x, rect.width), y: rect.y + rect.height - place(drawn.y, value, 0, rect.height), task: item.task });
    }
  });
  return marks;
}

/**
 * Where the highlighted models of a scatter plot are, in pixels of its figure (`distributionMarks`).
 *
 * @param {object} geometry the geometry of the figure
 * @param {object} model the scatter (`scatter`)
 * @param {Set<string>} highlight the tasks highlighted (`taskKey`)
 * @returns {{x: number, y: number, task: string}[]} the rings
 */
export function scatterMarks(geometry, model, highlight) {
  const drawn = geometry.plots[0];
  if (!drawn || !highlight.size) return [];
  const { rect } = drawn;
  const marks = [];
  for (const s of model.series) {
    for (const point of s.points) {
      if (!highlight.has(point.item.task)) continue;
      marks.push({ x: place(drawn.x, point.x, rect.x, rect.width), y: rect.y + rect.height - place(drawn.y, point.y, 0, rect.height), task: point.item.task });
    }
  }
  return marks;
}

/** The dashes of the line of a path in a swatch of the page, as `stroke-dasharray`. */
const SWATCH_DASHES = { solid: "", dashed: "5 3", dotted: "1.5 2.5", dashdot: "6 2 1.5 2" };

/**
 * The swatch of an engine and path as an inline SVG: the line of its trend in the line of its
 * path and its marker, a native path hollow.
 *
 * @param {string} group the engine and path
 * @param {"light"|"dark"} theme the theme
 * @param {boolean} [line] whether to draw the line
 * @returns {string} the SVG
 */
export function swatchSvg(group, theme, line = true) {
  const [engine, path] = group.split("/");
  const color = engineColor(engine, theme);
  const type = ENGINE_MARKERS[engine]?.type ?? "circle";
  const fill = isNative(path) ? "none" : color;
  const shapes = {
    circle: '<circle cx="14" cy="7" r="4"/>',
    square: '<rect x="10" y="3" width="8" height="8"/>',
    triangle: '<path d="M14 2.5 L18.5 11 L9.5 11 Z"/>',
    diamond: '<path d="M14 2 L19 7 L14 12 L9 7 Z"/>',
  };
  const dash = SWATCH_DASHES[pathLine(path)];
  const stroke = line ? `<line x1="1" y1="7" x2="27" y2="7" stroke="${color}" stroke-width="2"${dash ? ` stroke-dasharray="${dash}"` : ""}/>` : "";
  return `<svg class="swatch" width="28" height="14" viewBox="0 0 28 14" aria-hidden="true">${stroke}<g fill="${fill}" stroke="${color}" stroke-width="1.5">${shapes[type] ?? shapes.circle}</g></svg>`;
}
