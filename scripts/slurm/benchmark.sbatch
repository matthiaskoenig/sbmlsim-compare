#!/bin/bash
#SBATCH --job-name=sbmlsim-compare-benchmark
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --output=%x-%j.out
# The speed benchmark of a complete run: one job which holds a whole node and
# measures every channel on it at the same time, one per slot.
#
# A slot is a set of CPUs of one NUMA node, taken from a different socket per
# slot where there is more than one and never two hardware siblings of a core
# (`cpuset.py`), so two channels share neither an L3 instance nor a memory
# controller. The node is the run's alone, so the only load on it is the run's
# own: the benchmark rests on the engines taking turns within a model, so a
# load which outlasts their turns reaches every engine of a comparison alike,
# which is what a sibling channel on the other socket is. The wall clock of the
# whole measurement is the one of a single channel.
#
#   sbatch --cpus-per-task=256 --mem=1000G scripts/slurm/benchmark.sbatch
#
# By variables, which `submit.sh` sets:
#
#   RUN        the root of this run, which holds a checkout per channel
#   RUN_ROOT   the root of the runs of the site, whose `cache` holds the builds
#   CHANNELS   the channels to measure, `release develop` without
#   BENCHMARK_ALLOWED    the CPUs of the allocation, the affinity of the job without
#   BENCHMARK_TOPOLOGY   a recorded topology, the sysfs of the node without

set -euo pipefail

# Slurm copies a batch script into the spool directory of the job and runs
# that copy, so `BASH_SOURCE` of a job names a file with nothing beside it:
# `HARNESS`, which `submit.sh` exports, is the directory of the harness. A
# script run by hand finds it beside itself.
here=${HARNESS:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)}
if [ ! -r "$here/site.sh" ]; then
    echo "$(basename -- "$0"): the harness is not at $here. Submit with" \
        "submit.sh, which exports HARNESS, or set HARNESS to the directory" \
        "of scripts/slurm." >&2
    exit 2
fi
# shellcheck source=site.sh
. "$here/site.sh" "${SBMLSIM_COMPARE_SITE:-}"

: "${RUN:?RUN is the root of the run}"
: "${RUN_ROOT:=$RUN}"
# the channels of the run, which the submission wrote into the run root
: "${CHANNELS:=$(cat "$RUN/channels.txt" 2>/dev/null || echo "release develop")}"

export UV_CACHE_DIR=$RUN_ROOT/cache/uv
export UV_PYTHON_INSTALL_DIR=$RUN_ROOT/tools/python
export PATH=$RUN_ROOT/tools:$PATH
# `scripts/benchmark/run.sh` calls `rustup` and `cargo`, which a cluster need
# not carry: the bootstrap installs the toolchain into the run root, and the
# runs of a site share it as they share the caches.
export RUSTUP_HOME=$RUN_ROOT/tools/rust
export CARGO_HOME=$RUN_ROOT/tools/rust
export PATH=$CARGO_HOME/bin:$PATH
# a benchmark channel resolves sbmlsim-core to a git revision, whose build
# compiles the engine to wasm32-wasip1 with the wasi-sdk the bootstrap put in
# the run root; a host which has one of its own keeps it
: "${WASI_SDK_VERSION:=34.0}"
if [ ! -x "${WASI_SDK_PATH:-}/bin/clang" ]; then
    export WASI_SDK_PATH=$RUN_ROOT/tools/wasi-sdk-$WASI_SDK_VERSION-x86_64-linux
fi



step() { echo "== $(date -u +%FT%TZ) $*"; }

read -r -a channels <<< "$CHANNELS"
slots=${SITE_BENCHMARK_SLOTS:-2}
if [ "${#channels[@]}" -gt "$slots" ]; then
    echo "benchmark.sbatch: ${#channels[@]} channels (${channels[*]}) need as many" \
        "slots, and the site gives $slots; raise SITE_BENCHMARK_SLOTS or measure" \
        "fewer channels at once." >&2
    exit 2
fi

for channel in "${channels[@]}"; do
    if [ ! -x "$RUN/checkout/benchmark-$channel/scripts/benchmark/run.sh" ]; then
        echo "benchmark.sbatch: $RUN/checkout/benchmark-$channel has no runner;" \
            "the bootstrap places a checkout per channel." >&2
        exit 2
    fi
done

# the CPU sets: the ones the site states by hand, else those of the topology of
# the node, one NUMA node and one socket per slot
if [ -n "${SITE_BENCHMARK_CPU_SETS:-}" ]; then
    # the sets of the site get the guarantees the derived ones have: one per
    # slot, of the size of a slot, and no CPU in two of them
    "$SITE_PYTHON" "$here/cpuset.py" --check "$SITE_BENCHMARK_CPU_SETS" \
        --slots "$slots" --cpus-per-slot "${SITE_BENCHMARK_CPUS_PER_SLOT:-8}" || {
        echo "benchmark.sbatch: SITE_BENCHMARK_CPU_SETS of the site" \
            "${SITE_NAME:-default} is $SITE_BENCHMARK_CPU_SETS, which the slots" \
            "of this node cannot be: the measurements would contend." >&2
        exit 2
    }
    IFS=';' read -r -a sets <<< "$SITE_BENCHMARK_CPU_SETS"
else
    # the exit code of the derivation, which a process substitution would drop
    derived=$RUN/benchmark-cpu-sets.txt
    "$SITE_PYTHON" "$here/cpuset.py" \
        --slots "$slots" \
        --cpus-per-slot "${SITE_BENCHMARK_CPUS_PER_SLOT:-8}" \
        ${BENCHMARK_ALLOWED:+--allowed "$BENCHMARK_ALLOWED"} \
        ${BENCHMARK_TOPOLOGY:+--topology "$BENCHMARK_TOPOLOGY"} > "$derived" || {
        echo "benchmark.sbatch: the CPU sets of the slots cannot be derived" \
            "from the topology of this node; SITE_BENCHMARK_CPU_SETS states" \
            "them by hand." >&2
        exit 2
    }
    mapfile -t sets < "$derived"
fi
if [ "${#sets[@]}" -lt "${#channels[@]}" ]; then
    echo "benchmark.sbatch: ${#sets[@]} CPU sets for ${#channels[@]} channels." >&2
    exit 2
fi

step "the node holds ${#sets[@]} slots: ${sets[*]}"

status=0
pids=()
for index in "${!channels[@]}"; do
    channel=${channels[index]}
    cpus=${sets[index]}
    out=$RUN/benchmark-$channel
    mkdir -p "$out"
    step "the channel $channel on the CPUs $cpus, into $out"
    workers=$("$SITE_PYTHON" -c '
import sys

sys.path.insert(0, sys.argv[1])
from cpuset import parse_list

print(len(parse_list(sys.argv[2])))' "$here" "$cpus")
    (
        cd "$RUN/checkout/benchmark-$channel"
        export BENCHMARK_ENGINES="$channel"
        export BENCHMARK_CPUS="$cpus"
        export BENCHMARK_WORKERS="$workers"
        export BENCHMARK_CACHE="$RUN_ROOT/cache/benchmark-$channel"
        # the node is held whole, so the load of the sibling slots is expected
        [ -z "${SITE_BENCHMARK_MAX_LOAD:-}" ] ||
            export BENCHMARK_MAX_LOAD="$SITE_BENCHMARK_MAX_LOAD"
        [ -z "${SITE_BENCHMARK_TIMEOUT:-}" ] ||
            export BENCHMARK_TIMEOUT="$SITE_BENCHMARK_TIMEOUT"
        # measured once and never attempted again: a second attempt resolves
        # the engines of its channel again and runs beside no sibling, so it
        # would measure something other than the note of the run says. A
        # channel which failed is a job to submit again, with `--only
        # benchmark`, which measures both channels as this one did.
        scripts/benchmark/run.sh "$out"
    ) > "$RUN/benchmark-$channel.log" 2>&1 &
    pids+=("$!")
done

# every channel is waited for, so one which fails does not stop the other, and
# the job ends with the code of the first which did
for index in "${!pids[@]}"; do
    channel=${channels[index]}
    code=0
    wait "${pids[index]}" || code=$?
    if [ "$code" -eq 0 ]; then
        step "the channel $channel is measured"
    else
        echo "benchmark.sbatch: the channel $channel ended with $code," \
            "its log is $RUN/benchmark-$channel.log" >&2
        [ "$status" -ne 0 ] || status=$code
    fi
    tail -n 5 "$RUN/benchmark-$channel.log" || true
done

step "every channel is done, the status is $status"
exit "$status"
