// Statistics for a single execution mode, phase and run. The caller matches successful
// measurements on the same task and identifies variants of the same model with a cluster.

const positive = (v) => Number.isFinite(v) && v > 0;
const ascending = (a, b) => a - b;

// Linear interpolation at (n - 1) * p; timing ratios are interpolated on the log scale.
function quantile(sorted, p) {
  const pos = (sorted.length - 1) * p;
  const left = Math.floor(pos);
  return sorted[left] + (pos - left) * (sorted[Math.ceil(pos)] - sorted[left]);
}

/** Spread of recorded positive round medians (seconds). Each entry represents one round. */
export function roundSpread(samples) {
  const sorted = samples.filter(positive).sort(ascending);
  const count = sorted.length;
  return { count, median: count ? quantile(sorted, 0.5) : null,
    iqr: count > 1 ? [quantile(sorted, 0.25), quantile(sorted, 0.75)] : null,
    range: count > 1 ? [sorted[0], sorted.at(-1)] : null };
}

// Lower half of the Bin(n, 1/2) CDF. Scale the PMF at its mode so 2**-n need
// never be represented. Only the far tails can underflow for large corpora.
function binomialTail(n) {
  const mid = Math.floor(n / 2);
  const tail = new Float64Array(mid + 1);
  tail[mid] = 1;
  for (let k = mid; k > 0; k--) tail[k - 1] = tail[k] * k / (n - k + 1);
  for (let k = 1; k <= mid; k++) tail[k] += tail[k - 1];
  const total = 2 * tail[mid] - (n % 2 === 0 ? 1 : 0);
  return tail.map(v => v / total);
}

// Two-sided interval from sample order statistics, with at least 95% coverage.
function rankInterval(sorted, tail) {
  const rank = tail.findLastIndex(p => p <= 0.025);
  return rank >= 0 ? [sorted[rank], sorted[sorted.length - 1 - rank]] : null;
}

/** Pointwise 95% median interval conditional on independent, identically distributed
 * observations. Supply recorded round medians only where that assumption is defensible.
 * Call counts do not enter this interval. Fewer than six observations return null.
 */
export function medianInterval(samples) {
  const sorted = samples.filter(positive).sort(ascending);
  return sorted.length < 6 ? null : rankInterval(sorted, binomialTail(sorted.length));
}

// A finite pair of seconds may have a ratio outside the representable float range.
// Keep it in the ranks and sign test, and leave an unrepresentable display value empty.
function ratioOf(logRatio) {
  const ratio = Math.exp(logRatio);
  return positive(ratio) ? ratio : null;
}

function summarize(peer, tasks) {
  const clusters = new Map();
  for (const {cluster, logRatio} of tasks.values()) {
    if (!clusters.has(cluster)) clusters.set(cluster, []);
    clusters.get(cluster).push(logRatio);
  }
  const logs = [...clusters.values()].map(v => quantile(v.sort(ascending), 0.5)).sort(ascending);
  const n = logs.length;
  const unknown = new Set([...tasks.values()].filter(v => !v.known).map(v => v.cluster)).size;
  const result = { peer, tasks: tasks.size, clusters: n, unknownClusters: unknown, median: null, iqr: null, ci: null,
    faster: 0, slower: 0, ties: 0, p: null, adjustedP: null };
  if (!n) return result;
  result.median = ratioOf(quantile(logs, 0.5));
  if (n > 1) result.iqr = [0.25, 0.75].map(p => ratioOf(quantile(logs, p)));
  result.faster = logs.filter(v => v < 0).length;
  result.slower = logs.filter(v => v > 0).length;
  result.ties = n - result.faster - result.slower;
  if (unknown || n < 6) return result;
  const tail = binomialTail(n);
  result.ci = rankInterval(logs, tail)?.map(ratioOf) ?? null;
  // The sign test conditions on non-ties. Six non-ties are required for any
  // two-sided result to attain 5%. An unavailable comparison contributes to family size.
  const nonTies = n - result.ties;
  if (nonTies >= 6) {
    const signs = nonTies === n ? tail : binomialTail(nonTies);
    result.p = Math.max(Number.MIN_VALUE, Math.min(1, 2 * signs[Math.min(result.faster, result.slower)]));
  }
  return result;
}

/**
 * Across-source median peer/core time ratio, descriptive IQR, pointwise 95% rank interval
 * and two-sided exact sign test assuming independent, exchangeable model sources.
 * The sign null is equally likely directions among non-ties. Holm controls the family's
 * error rate across peers under arbitrary dependence. Supply all peers in the mode, even
 * hidden or unmeasurable peers; one peer's missing tasks do not change another's sample.
 * For fixed benchmark collections the interval expresses model-to-model generalization,
 * separate from repeat measurement uncertainty for one task.
 *
 * pairs: {peer, task, cluster, peerTime, coreTime}[]; tasks must uniquely identify the
 * workload within the run/mode and clusters the source across variants. An absent cluster
 * falls back to the task for descriptive statistics. An absent cluster, or one starting
 * with the reserved "task:" prefix, suppresses inference for that peer. Repeated identical records count once; conflicting records for the
 * same task indicate a pairing error. Returns one summary per distinct peer in input order.
 */
export function comparePeers(pairs, peers) {
  const groups = new Map(peers.map(peer => [peer, new Map()]));
  for (const {peer, task, cluster, peerTime, coreTime} of pairs) {
    const group = groups.get(peer);
    if (!group || !task || !positive(peerTime) || !positive(coreTime)) continue;
    const ratio = peerTime / coreTime;
    const logRatio = positive(ratio) ? Math.log(ratio) : Math.log(peerTime) - Math.log(coreTime);
    const known = typeof cluster === "string" && cluster.length > 0 && !cluster.startsWith("task:");
    const source = known ? cluster : "task:" + task;
    const prev = group.get(task);
    if (prev && (prev.logRatio !== logRatio || prev.cluster !== source)) {
      throw new Error(`Conflicting paired times or sources for ${peer} on ${task}`);
    }
    group.set(task, { cluster: source, logRatio, known });
  }
  const results = [...groups].map(([peer, tasks]) => summarize(peer, tasks));
  const ranked = results.filter(r => r.p !== null).sort((a, b) => a.p - b.p);
  let previous = 0;
  ranked.forEach((r, i) => {
    previous = Math.min(1, Math.max(previous, (results.length - i) * r.p));
    r.adjustedP = previous;
  });
  return results;
}
