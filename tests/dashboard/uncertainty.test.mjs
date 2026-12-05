import assert from "node:assert/strict";
import { test } from "node:test";
import { coreComparison, significance, timingSpread, uncertaintyPanel } from "../../docs/dashboard/uncertainty.js";
import { rowsOf } from "../../docs/dashboard/data.js";

function row(engine, path, model, time, extra = {}) {
  return { dataset: "models", model, engine, path, code: "ok", result: "pass", core_passed: true,
    python_passed: true, cluster: `sbml:${model}`, "p:simulate": time, ...extra };
}

function models(n = 12) {
  return Array.from({ length: n }, (_, i) => [row("core", "rust", `m${i}`, 1), row("roadrunner", "cpp", `m${i}`, 2)]).flat();
}

test("each execution mode compares with its own Core, without cross-mode timings", () => {
  const rows = [...models(), ...Array.from({ length: 12 }, (_, i) => [row("core", "python", `m${i}`, 1000), row("roadrunner", "python", `m${i}`, 500)]).flat()];
  const native = coreComparison(rows, "simulate", "native", ["core/rust", "roadrunner/cpp"]);
  const python = coreComparison(rows, "simulate", "python", ["core/python", "roadrunner/python"]);
  assert.equal(native.reference, "core/rust");
  assert.equal(native.results[0].median, 2);
  assert.equal(significance(native.results[0]).kind, "good");
  assert.equal(python.reference, "core/python");
  assert.equal(python.results[0].median, 0.5);
  assert.equal(significance(python.results[0]).kind, "serious");
});

test("numerical failures, missing references and unequal OpenCOR weights never support significance", () => {
  const rows = models();
  rows.push(row("opencor", "cpp", "m0", 0.001, { opencor_timed_equivalent: false }));
  rows.push(row("opencor", "cpp", "m1", 0.001));
  rows.push(row("opencor", "cpp", "m2", 0.001, { opencor_timed_equivalent: true, core_passed: false }));
  rows.push(row("opencor", "cpp", "m3", 0.001, { opencor_timed_equivalent: true, python_passed: false }));
  rows.push(row("opencor", "cpp", "m4", 0.001, { opencor_timed_equivalent: true, reference_passed: false }));
  rows.push(row("opencor", "cpp", "absent", 0.001, { opencor_timed_equivalent: true }));
  rows.push(row("opencor", "cpp", "m5", 0.5, { opencor_timed_equivalent: true }));
  const result = coreComparison(rows, "simulate", "native", ["core/rust", "opencor/cpp"]);
  assert.equal(result.results[0].tasks, 1);
  assert.equal(result.excluded.get("opencor/cpp"), 6);
  assert.equal(result.results[0].adjustedP, null);
});

test("source variants count once and legacy identities remain descriptive", () => {
  const variants = models().map(r => ({ ...r, cluster: "sbml:one-source" }));
  const one = coreComparison(variants, "simulate", "native", ["core/rust", "roadrunner/cpp"]).results[0];
  assert.equal(one.tasks, 12);
  assert.equal(one.clusters, 1);
  assert.equal(one.ci, null);
  const old = coreComparison(models().map(r => ({ ...r, cluster: null })), "simulate", "native", ["core/rust", "roadrunner/cpp"]).results[0];
  assert.equal(old.unknownClusters, 12);
  assert.equal(old.ci, null);
  assert.equal(old.p, null);
  assert.equal(old.median, 2);
});

test("hiding peers does not make the correction or confidence scale more favorable", () => {
  const rows = models(6);
  const family = ["core/rust", "roadrunner/cpp", "amici/cpp", "opencor/cpp"];
  const result = coreComparison(rows, "simulate", "native", family).results[0];
  assert.ok(Math.abs(result.p - 0.03125) < 1e-14);
  assert.ok(Math.abs(result.adjustedP - 0.09375) < 1e-14);
  assert.equal(significance(result).text, "Inconclusive");
  const visible = uncertaintyPanel(rows, "simulate", "native", family);
  const hidden = uncertaintyPanel(rows, "simulate", "native", family, new Set(["amici/cpp", "opencor/cpp"]));
  assert.match(visible, /0\.093[78]/);
  assert.match(hidden, /0\.093[78]/);
  assert.match(hidden, /95% CI: 2× to 2×/);
  assert.match(hidden, /Inconclusive/);
});

test("a failed Core check removes the matching workload and an absent Core cannot fall back", () => {
  const rows = models(6);
  rows[0].reference_passed = false;
  const result = coreComparison(rows, "simulate", "native", ["core/rust", "roadrunner/cpp"]);
  assert.equal(result.results[0].tasks, 5);
  assert.equal(result.results[0].ci, null);
  const absent = uncertaintyPanel(rows.filter(r => r.engine !== "core"), "simulate", "native", ["roadrunner/cpp"]);
  assert.match(absent, /has no comparable timing/);
  assert.doesNotMatch(absent, /uncertainty-result good/);
});

test("published source cluster is retained by the dashboard decoder", () => {
  const [decoded] = rowsOf({ contract: "comparesummary/1", dataset: "models", corpus: "models", columns: ["model", "engine", "path", "code", "result"], models: [{ id: "m", key: "k", cluster: "sbml:verified" }], rows: [[0, "core", "python", "ok", "pass"]] });
  assert.equal(decoded.cluster, "sbml:verified");
});

test("single calls and calls within a round are not invented as independent timing samples", () => {
  assert.match(timingSpread({ median: 1, rounds: [1], calls: 1000 }), /Single observation/);
  const few = timingSpread({ median: 3, rounds: [1, 2, 3, 4, 5], calls: 20 });
  assert.match(few, /5 recorded round medians/);
  assert.match(few, /20 calls per round/);
  assert.match(few, /needs at least six independent rounds/);
  const enough = timingSpread({ median: 3.5, rounds: [1, 2, 3, 4, 5, 6], calls: 1 });
  assert.match(enough, /assuming independent rounds/);
  assert.match(enough, /IQR:/);
  assert.match(enough, /range:/);
});

test("interval rendering is accessible and escapes unknown engine labels", () => {
  const peer = '<img src=x onerror="bad()">';
  const rows = models().filter(r => r.engine === "core");
  rows.push(...Array.from({ length: 12 }, (_, i) => row(peer, "cpp", `m${i}`, 2)));
  const panel = uncertaintyPanel(rows, "simulate", "native", ["core/rust", `${peer}/cpp`]);
  assert.match(panel, /role="img"/);
  assert.match(panel, /95% confidence interval/);
  assert.match(panel, /sbmlsim-core faster/);
  assert.doesNotMatch(panel, /<img src=x/);
  assert.match(panel, /&lt;img/);
});

test("close ratio bounds remain distinguishable in the table and accessible glyph", () => {
  const rows = Array.from({ length: 12 }, (_, i) => [
    row("core", "python", `m${i}`, 1),
    row("opencor", "python", `m${i}`, i % 2 ? 1.473 : 1.525, { opencor_timed_equivalent: true }),
  ]).flat();
  const panel = uncertaintyPanel(rows, "simulate", "python", ["core/python", "opencor/python"]);
  assert.match(panel, /95% CI: 1\.473× to 1\.525×/);
  assert.match(panel, /IQR: 1\.473× to 1\.525×/);
  assert.match(panel, /95% confidence interval 1\.473× to 1\.525×/);
  assert.match(uncertaintyPanel(models(), "simulate", "native", ["core/rust", "roadrunner/cpp"]), /95% CI: 2× to 2×/);
});
