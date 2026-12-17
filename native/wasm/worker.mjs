// The WebAssembly path of the native benchmark in a browser: a dedicated worker of `page.html`,
// where a page runs its simulations (a simulation is one synchronous call, which a page keeps off
// its main thread), which measures the tasks it is sent with `harness.mjs` and the modules of the
// npm package of sbmlsim-core, every file fetched from the server of the page.
//
// It gets `{ package, tasks }`: the URL of the unpacked package and the URLs of the `task.json`
// of the tasks; it posts `{ log }` for progress and `{ result }` with the runtime and the result
// of every task, or `{ error }`.

import { clockResolution, createHost, measureTask, supportedFeatures } from "./harness.mjs";

async function bytes(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status} ${response.statusText}`);
  return new Uint8Array(await response.arrayBuffer());
}

async function text(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status} ${response.statusText}`);
  return response.text();
}

async function run({ package: packageUrl, tasks }) {
  const base = new URL(packageUrl.endsWith("/") ? packageUrl : `${packageUrl}/`, self.location.href);
  const { createRuntime } = await import(new URL("loader.mjs", base).href);
  const { createCompiler, CompileError } = await import(new URL("compile.mjs", base).href);
  const host = await createHost({
    createRuntime,
    createCompiler,
    engine: await bytes(new URL("runtime/engine.wasm", base)),
    mathlib: await bytes(new URL("runtime/mathlib.wasm", base)),
    compiler: await bytes(new URL("runtime/compiler.wasm", base)),
  });
  const packageJson = JSON.parse(await text(new URL("package.json", base)));
  const now = () => performance.now();
  const results = [];
  for (const taskUrl of tasks) {
    const url = new URL(taskUrl, self.location.href);
    const task = JSON.parse(await text(url));
    const sbml = await text(new URL(task.sbml.file, url));
    results.push(
      await measureTask({
        host,
        task,
        sbml,
        now,
        isCompileError: (error) => error instanceof CompileError,
        log: (line) => self.postMessage({ log: line }),
      }),
    );
  }
  const runtime = {
    name: "browser",
    version: null,
    v8: null,
    user_agent: navigator.userAgent,
    hardware_concurrency: navigator.hardwareConcurrency ?? null,
    // the coarse memory of the device in GiB which Chromium reports, absent in other browsers
    device_memory_gib: navigator.deviceMemory ?? null,
    isolated: self.crossOriginIsolated,
    clock_resolution_s: clockResolution(now),
    supported_features: supportedFeatures(),
    package: { name: packageJson.name, version: packageJson.version },
    modules: { features: host.features, sha256: host.sha256 },
  };
  return { schema: "wasmrun/1", runtime, results };
}

self.onmessage = async ({ data }) => {
  try {
    self.postMessage({ result: await run(data) });
  } catch (error) {
    self.postMessage({ error: `${error.name}: ${error.message}` });
  }
};
