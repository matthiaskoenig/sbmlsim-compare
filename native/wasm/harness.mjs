// The WebAssembly paths of the native benchmark of sbmlsim-compare: the tasks of the native
// benchmark (`nativetask/1`, `sbmlsim_compare.native.tasks`) on the npm package of sbmlsim-core,
// the release of the bindings of the Python path, in a browser (`page.html` and `worker.mjs`,
// driven by `python -m sbmlsim_compare native wasm`) or in Node (`node.mjs`).
//
// Plain ECMAScript without an API of Node or of a page: the host gives the modules of the
// package, the files of a task and its clock. A task is measured as the Rust path measures it
// (`native/rust/src/main.rs`):
//
// - `compile`: the SBML of the task (`model.xml`) compiled by `compiler.wasm` into `model.wasm`
//   and its description, with the options of the task (`compile`), and `model.wasm` compiled by
//   the WebAssembly engine of the host (`WebAssembly.compile`), once, the first compilation of
//   the model in the process, as the Rust path compiles its C into a private empty cache;
// - `instantiate`: a new instance of the compiled model with its engine (`runtime.instantiate`
//   of the module and the description: the instances of `mathlib.wasm`, of `model.wasm` and of
//   `engine.wasm` in a memory of their own, and the load of the description), timed `repetitions`
//   times per round without a warm-up;
// - `simulate`: the request of the timed simulation of the task (`simulations.timed.request`,
//   the request sbmlsim sends to the engine) on one instance, `warmups` untimed calls and
//   `repetitions` timed ones per round, the JSON text of the request made once, as a host which
//   keeps a request sends it, and the values copied out of the memory of the engine, as
//   `instance.simulate` gives them by default.
//
// A round is the median of its timed calls and a phase the median of its rounds, the method of
// every path. The output of every simulation of the task (the timed one first) is computed
// before the timed calls, with the statistics of the solver after it, so a request the engine
// fails on is not timed; every timed call must give the bits of that output, else the
// measurement fails. A model the compiler refuses is `unsupported`, a simulation which fails is
// `failed`, both with what was measured before.

/** The version of the result of a task, which `sbmlsim_compare.native.wasm_path` reads. */
export const RESULT_SCHEMA = "wasmresult/1";

/** The simulation of a task which every path times. */
export const TIMED = "timed";

/** The median of a list of numbers. */
export function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const n = sorted.length;
  if (n === 0) return NaN;
  return n % 2 === 1 ? sorted[(n - 1) / 2] : 0.5 * (sorted[n / 2 - 1] + sorted[n / 2]);
}

/** The bytes of a `Float64Array` as base64, every double exactly (little endian). */
export function doublesBase64(values) {
  const bytes = new Uint8Array(values.buffer, values.byteOffset, values.byteLength);
  let text = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    text += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
  }
  return btoa(text);
}

/** Whether two `Float64Array`s have the same bits. */
export function sameBits(a, b) {
  if (a.length !== b.length) return false;
  const x = new Uint8Array(a.buffer, a.byteOffset, a.byteLength);
  const y = new Uint8Array(b.buffer, b.byteOffset, b.byteLength);
  for (let i = 0; i < x.length; i += 1) if (x[i] !== y[i]) return false;
  return true;
}

/** The sha256 of bytes or of a text (UTF-8) as hex, with the Web Crypto of the host. */
export async function sha256(data) {
  const bytes = typeof data === "string" ? new TextEncoder().encode(data) : data;
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * The features of WebAssembly a module was built with: its custom section `target_features`
 * (the features LLVM enabled, each with its prefix `+` used, `-` disallowed, `=` required), the
 * used and required ones sorted; `null` for a module without the section.
 */
export function targetFeatures(module) {
  const sections = WebAssembly.Module.customSections(module, "target_features");
  if (sections.length === 0) return null;
  const bytes = new Uint8Array(sections[0]);
  let at = 0;
  const leb = () => {
    let result = 0;
    let shift = 0;
    for (;;) {
      const byte = bytes[at];
      at += 1;
      result |= (byte & 0x7f) << shift;
      if ((byte & 0x80) === 0) return result;
      shift += 7;
    }
  };
  const features = [];
  const count = leb();
  for (let i = 0; i < count; i += 1) {
    const prefix = String.fromCharCode(bytes[at]);
    at += 1;
    const length = leb();
    const name = new TextDecoder().decode(bytes.subarray(at, at + length));
    at += length;
    if (prefix !== "-") features.push(name);
  }
  return features.sort();
}

/**
 * The smallest modules of a feature of WebAssembly, which a host validates when it supports it
 * (the probes of wasm-feature-detect): the features the engine and its models use or may use.
 */
const PROBES = {
  // (func (result v128) i32.const 0 i8x16.splat i8x16.popcnt)
  simd128: [0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 10, 1, 8, 0, 65, 0, 253, 15, 253, 98, 11],
  // (func (result v128) i32.const 0 i8x16.splat i8x16.relaxed_swizzle)
  relaxed_simd: [0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 15, 1, 13, 0, 65, 1, 253, 15, 65, 2, 253, 15, 253, 128, 2, 11],
  // (memory 1) (func i32.const 0 i32.const 0 i32.const 0 memory.copy)
  bulk_memory: [0, 97, 115, 109, 1, 0, 0, 0, 1, 4, 1, 96, 0, 0, 3, 2, 1, 0, 5, 3, 1, 0, 1, 10, 14, 1, 12, 0, 65, 0, 65, 0, 65, 0, 252, 10, 0, 0, 11],
  // (func i32.const 0 i32.extend8_s drop)
  sign_extension: [0, 97, 115, 109, 1, 0, 0, 0, 1, 4, 1, 96, 0, 0, 3, 2, 1, 0, 10, 8, 1, 6, 0, 65, 0, 192, 26, 11],
  // (func f32.const 0 i32.trunc_sat_f32_s drop)
  nontrapping_float_to_int: [0, 97, 115, 109, 1, 0, 0, 0, 1, 4, 1, 96, 0, 0, 3, 2, 1, 0, 10, 12, 1, 10, 0, 67, 0, 0, 0, 0, 252, 0, 26, 11],
  // (func (result i32 i32) i32.const 0 i32.const 0)
  multi_value: [0, 97, 115, 109, 1, 0, 0, 0, 1, 6, 1, 96, 0, 2, 127, 127, 3, 2, 1, 0, 10, 8, 1, 6, 0, 65, 0, 65, 0, 11],
  // (func (result externref) ref.null extern)
  reference_types: [0, 97, 115, 109, 1, 0, 0, 0, 1, 4, 1, 96, 0, 0, 3, 2, 1, 0, 10, 7, 1, 5, 0, 208, 112, 26, 11],
  // (func return_call 0)
  tail_call: [0, 97, 115, 109, 1, 0, 0, 0, 1, 4, 1, 96, 0, 0, 3, 2, 1, 0, 10, 6, 1, 4, 0, 18, 0, 11],
  // (memory 1 1 shared) (func i32.const 0 i32.atomic.load drop)
  threads: [0, 97, 115, 109, 1, 0, 0, 0, 1, 4, 1, 96, 0, 0, 3, 2, 1, 0, 5, 4, 1, 3, 1, 1, 10, 11, 1, 9, 0, 65, 0, 254, 16, 2, 0, 26, 11],
  // (func try delegate 0)
  exceptions: [0, 97, 115, 109, 1, 0, 0, 0, 1, 4, 1, 96, 0, 0, 3, 2, 1, 0, 10, 8, 1, 6, 0, 6, 64, 25, 11, 11],
  // (memory i64 1)
  memory64: [0, 97, 115, 109, 1, 0, 0, 0, 5, 3, 1, 4, 1],
};

/**
 * The features of `PROBES` the WebAssembly engine of the host validates, sorted; `threads` also
 * needs a `SharedArrayBuffer` the host may share, which a browser gives a page isolated from other
 * origins only.
 */
export function supportedFeatures() {
  return Object.entries(PROBES)
    .filter(([name, bytes]) => {
      try {
        if (name === "threads" && typeof SharedArrayBuffer === "undefined") return false;
        return WebAssembly.validate(new Uint8Array(bytes));
      } catch {
        return false;
      }
    })
    .map(([name]) => name)
    .sort();
}

/**
 * The resolution of a clock: the smallest step between two of its readings which differ, over
 * a few thousand readings, in seconds; what a browser coarsens `performance.now()` to (5 µs in
 * Chromium for a page isolated from other origins, 100 µs otherwise).
 */
export function clockResolution(now) {
  let smallest = Infinity;
  let last = now();
  for (let i = 0; i < 20000; i += 1) {
    const t = now();
    if (t > last) {
      smallest = Math.min(smallest, t - last);
      last = t;
    }
  }
  return Number.isFinite(smallest) ? smallest / 1e3 : null;
}

/**
 * The rounds of a phase: `rounds` rounds, each `warmups` untimed calls and the
 * median of `repetitions` timed ones, in seconds.
 */
async function rounds(now, { repetitions, warmups, rounds: count }, call) {
  const medians = [];
  for (let round = 0; round < Math.max(count, 1); round += 1) {
    for (let i = 0; i < warmups; i += 1) await call();
    const times = [];
    for (let i = 0; i < Math.max(repetitions, 1); i += 1) {
      const start = now();
      const pending = call();
      // a synchronous call (a simulation) is timed without a turn of the microtasks
      if (pending instanceof Promise) await pending;
      times.push((now() - start) / 1e3);
    }
    medians.push(median(times));
  }
  return medians;
}

/** The simulations of a task, the timed one first and the others in the order of their names. */
export function ordered(task) {
  return Object.keys(task.simulations).sort((a, b) => {
    if (a === TIMED) return b === TIMED ? 0 : -1;
    if (b === TIMED) return 1;
    return a < b ? -1 : a > b ? 1 : 0;
  });
}

/**
 * The host of the paths: the runtime and the compiler of the package, made once per process.
 *
 * @param {object} options
 * @param {Function} options.createRuntime `createRuntime` of `loader.mjs`
 * @param {Function} options.createCompiler `createCompiler` of `compile.mjs`
 * @param {Uint8Array} options.engine `runtime/engine.wasm`
 * @param {Uint8Array} options.mathlib `runtime/mathlib.wasm`
 * @param {Uint8Array} options.compiler `runtime/compiler.wasm`
 */
export async function createHost({ createRuntime, createCompiler, engine, mathlib, compiler }) {
  const runtime = await createRuntime({ engine, mathlib, console: { log() {}, error() {} } });
  const compilerHost = await createCompiler({ compiler });
  return {
    runtime,
    compiler: compilerHost,
    features: {
      engine: targetFeatures(runtime.modules.engine),
      mathlib: targetFeatures(runtime.modules.mathlib),
      compiler: targetFeatures(compilerHost.module),
    },
    sha256: {
      engine: await sha256(engine),
      mathlib: await sha256(mathlib),
      compiler: await sha256(compiler),
    },
  };
}

/** The status of a result. */
function status(code, message = null) {
  const outcome = { ok: "ok", unsupported: "unsupported", failed: "error" }[code];
  return { code, message, outcome };
}

/**
 * Measures a task.
 *
 * @param {object} options
 * @param {object} options.host the host of `createHost`
 * @param {object} options.task the task (`task.json`)
 * @param {string} options.sbml the SBML of the task (`model.xml`)
 * @param {() => number} options.now the clock in milliseconds (`performance.now`)
 * @param {Function} [options.isCompileError] whether an error is a refusal of the compiler
 * @param {(line: string) => void} [options.log] progress
 * @returns {Promise<object>} the result (`wasmresult/1`): the status, the rounds of every phase,
 *   the output of every simulation (its columns, rows and values as base64 of their doubles), the
 *   statistics of the solver of every simulation and the model which was measured
 */
export async function measureTask({ host, task, sbml, now, isCompileError = () => false, log = () => {} }) {
  const result = {
    schema: RESULT_SCHEMA,
    task: { file: task.file, sha256: task.sha256 },
    status: status("ok"),
    timings: {},
    outputs: {},
    stats: {},
    model: null,
  };
  const { measure } = task;
  const fail = (code, message) => {
    result.status = status(code, message);
    return result;
  };
  let compiled;
  let module;
  const start = now();
  try {
    compiled = host.compiler.compile(sbml, {
      optimize: task.compile.optimize,
      jacobian: task.compile.jacobian,
      parameterJacobian: task.compile.parameter_jacobian,
    });
    module = await WebAssembly.compile(compiled.wasm);
  } catch (error) {
    if (isCompileError(error)) {
      return fail("unsupported", `The compiler of sbmlsim-core cannot compile '${task.model.id}': ${error.message}`);
    }
    return fail("failed", `The model '${task.model.id}' was not compiled: ${error.message}`);
  }
  result.timings.compile = { rounds: [(now() - start) / 1e3], calls: 1, warmups: 0 };
  const description = JSON.stringify(compiled.description);
  result.model = {
    wasm_sha256: await sha256(compiled.wasm),
    wasm_bytes: compiled.wasm.byteLength,
    description_sha256: await sha256(description),
    states: compiled.description.states?.length ?? null,
    features: targetFeatures(module),
  };
  let instance;
  try {
    instance = await host.runtime.instantiate(module, description);
    result.timings.instantiate = {
      rounds: await rounds(now, { ...measure, warmups: 0 }, () => host.runtime.instantiate(module, description)),
      calls: measure.repetitions,
      warmups: 0,
    };
  } catch (error) {
    return fail("failed", `The model '${task.model.id}' was not instantiated: ${error.message}`);
  }
  let reference = null;
  for (const name of ordered(task)) {
    let output;
    try {
      output = instance.simulate(JSON.stringify(task.simulations[name].request));
    } catch (error) {
      return fail("failed", `The simulation '${name}' of the model '${task.model.id}' failed: ${error.message}`);
    }
    result.outputs[name] = {
      columns: output.columns,
      n_rows: output.nRows,
      values: doublesBase64(output.values),
    };
    result.stats[name] = instance.stats();
    if (name === TIMED) reference = output.values;
  }
  const request = JSON.stringify(task.simulations[TIMED].request);
  let bitwise = true;
  try {
    result.timings.simulate = {
      rounds: await rounds(now, measure, () => {
        const { values } = instance.simulate(request);
        bitwise &&= sameBits(values, reference);
      }),
      calls: measure.repetitions,
      warmups: measure.warmups,
    };
  } catch (error) {
    return fail("failed", `The timed simulation of the model '${task.model.id}' failed: ${error.message}`);
  }
  if (!bitwise) {
    return fail("failed", `A timed simulation of the model '${task.model.id}' gave other values than its first`);
  }
  log(
    `${task.model.id}: compile ${(result.timings.compile.rounds[0] * 1e3).toFixed(2)} ms, ` +
      `instantiate ${(median(result.timings.instantiate.rounds) * 1e3).toFixed(3)} ms, ` +
      `simulate ${(median(result.timings.simulate.rounds) * 1e3).toFixed(3)} ms`,
  );
  return result;
}
