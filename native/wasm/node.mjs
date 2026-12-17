#!/usr/bin/env node
// The WebAssembly path of the native benchmark in Node: the tasks on the npm package of
// sbmlsim-core in the WebAssembly engine of Node (V8), measured by `harness.mjs`.
//
//   node native/wasm/node.mjs --package DIR --out FILE TASK...
//
// DIR is the unpacked package (its `package/`, `sbmlsim_compare.native.npm`), a TASK the
// `task.json` of a task, FILE the results: the runtime and the result of every task in the
// order of the command line, which `python -m sbmlsim_compare native wasm --runtime node` writes
// into measurements. The exit code is 0 when every task was measured (a model the compiler
// refuses or the engine fails on is a result of its own), 1 for a task which cannot be read and
// 2 for a bad command line.

import { readFile, writeFile } from "node:fs/promises";
import { availableParallelism } from "node:os";
import { dirname, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

import { clockResolution, createHost, measureTask, supportedFeatures } from "./harness.mjs";

const USAGE = "usage: node native/wasm/node.mjs --package DIR --out FILE TASK...";

function parse(argv) {
  const tasks = [];
  let packageDir = null;
  let out = null;
  for (let i = 0; i < argv.length; i += 1) {
    const argument = argv[i];
    if (argument === "--package") packageDir = argv[(i += 1)];
    else if (argument === "--out") out = argv[(i += 1)];
    else if (argument.startsWith("--")) return null;
    else tasks.push(argument);
  }
  if (!packageDir || !out || tasks.length === 0) return null;
  return { packageDir: resolve(packageDir), out: resolve(out), tasks: tasks.map((t) => resolve(t)) };
}

const args = parse(process.argv.slice(2));
if (args === null) {
  console.error(USAGE);
  process.exit(2);
}
const module = (name) => import(pathToFileURL(join(args.packageDir, name)).href);
const { createRuntime } = await module("loader.mjs");
const { createCompiler, CompileError } = await module("compile.mjs");
const runtimeFile = (name) => readFile(join(args.packageDir, "runtime", name));
const host = await createHost({
  createRuntime,
  createCompiler,
  engine: await runtimeFile("engine.wasm"),
  mathlib: await runtimeFile("mathlib.wasm"),
  compiler: await runtimeFile("compiler.wasm"),
});
const packageJson = JSON.parse(await readFile(join(args.packageDir, "package.json"), "utf8"));
const now = () => performance.now();
const results = [];
for (const file of args.tasks) {
  let task;
  let sbml;
  try {
    task = JSON.parse(await readFile(file, "utf8"));
    sbml = await readFile(join(dirname(file), task.sbml.file), "utf8");
  } catch (error) {
    console.error(`${file}: ${error.message}`);
    process.exit(1);
  }
  results.push(
    await measureTask({
      host,
      task,
      sbml,
      now,
      isCompileError: (error) => error instanceof CompileError,
      log: (line) => console.error(line),
    }),
  );
}
const runtime = {
  name: "node",
  version: process.versions.node,
  v8: process.versions.v8,
  user_agent: typeof navigator === "undefined" ? null : navigator.userAgent,
  hardware_concurrency: availableParallelism(),
  isolated: null,
  clock_resolution_s: clockResolution(now),
  supported_features: supportedFeatures(),
  package: { name: packageJson.name, version: packageJson.version },
  modules: { features: host.features, sha256: host.sha256 },
};
await writeFile(args.out, `${JSON.stringify({ schema: "wasmrun/1", runtime, results })}\n`);
