import test from "node:test";
import assert from "node:assert/strict";
import { comparePeers, medianInterval, roundSpread } from "../../docs/dashboard/statistics.js";

function pairs(peer, ratios) {
  return ratios.map((peerTime, i) => ({ peer, task: `task${i}`, cluster: `source${i}`, peerTime, coreTime: 1 }));
}

test("no invented spread for one round, and no precision from call count", () => {
  assert.deepEqual(roundSpread([1]), { count: 1, median: 1, iqr: null, range: null });
  assert.deepEqual(roundSpread([1, 3, 5, 7, NaN, 0, -3, Infinity]), {
    count: 4, median: 4, iqr: [2.5, 5.5], range: [1, 7],
  });
});

test("six independent model sources are needed for finite 95% rank bounds", () => {
  for (const n of [0, 1, 5]) {
    const [r] = comparePeers(pairs("peer", Array(n).fill(2)), ["peer"]);
    assert.equal(r.ci, null);
    assert.equal(r.p, null);
  }
  const [six] = comparePeers(pairs("peer", [2, 2, 2, 2, 2, 2]), ["peer"]);
  assert.deepEqual(six.ci, [2, 2]);
  assert.ok(Math.abs(six.adjustedP - 0.03125) < 1e-14);
  const [ten] = comparePeers(pairs("peer", [1/8, 1/4, 1/2, 1, 1, 1, 1, 2, 4, 8]), ["peer"]);
  assert.deepEqual(ten.ci, [1/4, 4]);
  assert.equal(ten.ties, 4);
  assert.equal(ten.p, 1);
});

test("sources weigh equally despite repeated variants or duplicate rows", () => {
  const values = pairs("p", [1/4, 1, 4]).map(x => ({ ...x, cluster: "source" }));
  values.push(values[0], { peer: "p", task: "other", cluster: "other", peerTime: 4, coreTime: 1 });
  const [r] = comparePeers(values.reverse(), ["p"]);
  assert.equal(r.tasks, 4);
  assert.equal(r.clusters, 2);
  assert.equal(r.median, 2);
  assert.equal(r.ties, 1);
  assert.equal(r.slower, 1);
  assert.equal(r.p, null);
  assert.throws(() => comparePeers([...values, {...values[0], coreTime: 10}], ["p"]), /Conflicting/);
});

test("Holm accounts for every prespecified peer and holds adjusted p monotone", () => {
  const rows = [...pairs("f", Array(10).fill(0.5)), ...pairs("s", Array(6).fill(2)),
    ...pairs("s", [0, NaN, Infinity]), ...pairs("t", Array(10).fill(1))];
  const [fast, slow, ties, absent] = comparePeers(rows, ["f", "s", "t", "missing"]);
  assert.equal(fast.faster, 10);
  assert.ok(Math.abs(fast.adjustedP - 4 * (2/1024)) < 1e-14);
  assert.ok(Math.abs(slow.adjustedP - 3 * (2/64)) < 1e-14);
  assert.equal(ties.ties, 10);
  assert.equal(ties.p, null);
  assert.equal(absent.clusters, 0);
});

test("large corpora retain central probabilities and finite extreme-tail values", () => {
  const [r] = comparePeers(pairs("p", [...Array(2500).fill(0.5), ...Array(2500).fill(2)]), ["p"]);
  assert.ok(Math.abs(r.p - 1) < 1e-12);
  assert.deepEqual(r.ci, [0.5, 2]);
  const [extreme] = comparePeers(pairs("p", Array(5000).fill(2)), ["p"]);
  assert.ok(extreme.p > 0 && extreme.p < 1e-100);
});

test("unverified sources contribute descriptively and suppress inference for that peer", () => {
  for (const cluster of [null, undefined, "task:dataset/id"]) {
    const rows = pairs("p", Array(12).fill(2));
    rows[0].cluster = cluster;
    const [r] = comparePeers(rows, ["p"]);
    assert.equal(r.median, 2);
    assert.equal(r.unknownClusters, 1);
    assert.equal(r.ci, null);
    assert.equal(r.adjustedP, null);
  }
});

test("only recorded independent observations contribute to a finite rank interval", () => {
  assert.equal(medianInterval([1, 2, 3, 4, 5]), null);
  assert.deepEqual(medianInterval([6, 5, 4, 3, 2, 1]), [1, 6]);
  assert.deepEqual(medianInterval(Array.from({length: 10}, (_, i) => i + 1)), [2, 9]);
});

test("extreme positive finite times remain in the denominator of the sign test", () => {
  const rows = pairs("p", Array(6).fill(Number.MAX_VALUE));
  for (const r of rows) r.coreTime = Number.MIN_VALUE;
  const [large] = comparePeers(rows, ["p"]);
  assert.equal(large.slower, 6);
  assert.equal(large.median, null);
  for (const r of rows) [r.coreTime, r.peerTime] = [r.peerTime, r.coreTime];
  const [small] = comparePeers(rows, ["p"]);
  assert.equal(small.faster, 6);
  assert.equal(small.median, null);
  assert.ok(Math.abs(small.p - 1/32) < 1e-14);
});
