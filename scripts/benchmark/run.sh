#!/usr/bin/env bash
# The speed benchmarks of sbmlsim-compare on the fixed machine of the benchmark (docs/benchmarks.md,
# The run): the newest release of every engine and the head of a branch of sbmlsim, the native
# paths built on the builds the Python paths run, a wait until the pinned CPUs are quiet, then the
# engine benchmark and the native benchmark of its five models, pinned to those CPUs.
#
#   scripts/benchmark/run.sh OUT
#
# The workflow `benchmark` runs it on the self-hosted runner of the machine; it runs by hand from
# a checkout as well. It changes `pyproject.toml`, `uv.lock` and `native/rust/Cargo.*` of the
# checkout (the newest versions), never anything outside of the checkout but its caches and OUT:
#
#   OUT/benchmark/...      the measurement JSON of the engine benchmark
#   OUT/native/...         the measurement JSON of the native benchmark, with the agreements
#   OUT/tasks/...          the tasks of the native benchmark
#   OUT/native.md|.json    the equivalence check of the native paths
#   OUT/conditions.json    the CPUs, the load and every look of the wait, before the measurement
#   OUT/after.json         the same after it
#   OUT/uv.lock, OUT/Cargo.lock   the exact versions the run measured
#
# The settings, by variables:
#
#   SBMLSIM_BRANCH      the branch of sbmlsim the run follows, develop
#   BENCHMARK_CPUS      the CPUs the run is pinned to, one hardware thread per physical core
#   BENCHMARK_WORKERS   the workers of a parallel scan, one per pinned CPU
#   BENCHMARK_MAX_LOAD  the largest load average of the last minute to start at
#   BENCHMARK_TIMEOUT   the seconds the run waits for a quiet machine at most
#   BENCHMARK_CACHE     the builds kept between runs: the target of cargo, libroadrunner per
#                       commit, the harnesses of AMICI
#   WASI_SDK_PATH       the wasi-sdk the engine of sbmlsim-host is built with
#
# The exit code is 0 when everything was measured and the native paths agree, 75 when the machine
# did not become quiet, and that of the first step which failed otherwise.
set -euo pipefail

if [ $# -ne 1 ]; then
    echo "usage: $0 OUT" >&2
    exit 2
fi
out=$(realpath -m "$1")
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$root"

: "${SBMLSIM_BRANCH:=develop}"
: "${BENCHMARK_CPUS:=120-127}"
: "${BENCHMARK_MAX_LOAD:=32}"
: "${BENCHMARK_TIMEOUT:=21600}"
: "${BENCHMARK_CACHE:=$HOME/.cache/sbmlsim-compare/benchmark}"
: "${WASI_SDK_PATH:?the wasi-sdk the engine of sbmlsim-host is built with}"
export WASI_SDK_PATH
export CARGO_TARGET_DIR="$BENCHMARK_CACHE/cargo-target"
mkdir -p "$out" "$BENCHMARK_CACHE"
step() { echo "== $(date -u +%FT%TZ) $*"; }

step "the newest versions: every engine, sbmlsim at the head of $SBMLSIM_BRANCH"
uv add --no-sync "sbmlsim @ git+https://github.com/matthiaskoenig/sbmlsim@${SBMLSIM_BRANCH}"
uv lock --upgrade
# AMICI is built from source, which an overloaded machine has failed once: a second try
uv sync --extra dev --extra amici || uv sync --extra dev --extra amici
uv run --no-sync python -c "import amici, roadrunner, COPASI, sbmlsim, sbmlsim_core; print('amici', amici.__version__, 'sbmlsim', sbmlsim.__version__)"
workers=${BENCHMARK_WORKERS:-$(uv run --no-sync python -c "from sbmlsim_compare.machine import parse_cpus; print(len(parse_cpus('$BENCHMARK_CPUS')))")}

step "the Rust path on the release of sbmlsim-core the bindings run"
core=$(uv run --no-sync python -c "from importlib.metadata import version; print(version('sbmlsim-core'))")
(cd native/rust && rustup toolchain install)
native/rust/pin.sh "v$core"
cargo build --release --locked --manifest-path native/rust/Cargo.toml

step "the C++ path of roadrunner on the build of the installed wheel"
commit=$(uv run --no-sync python -m sbmlsim_compare native roadrunner-commit)
workspace="$BENCHMARK_CACHE/roadrunner/$commit"
native/cpp/build_roadrunner.sh -c "$commit" -w "$workspace"
cmake -S native/cpp -B native/cpp/build -DCMAKE_BUILD_TYPE=Release \
    -DROADRUNNER_INSTALL_PREFIX="$workspace/install" -DLLVM_INSTALL_PREFIX="$workspace/llvm"
cmake --build native/cpp/build --parallel

step "the tasks of the native benchmark, and the models AMICI compiles, before the wait"
rm -rf "$out/tasks" "$out/native" "$out/benchmark"
uv run --no-sync python -m sbmlsim_compare native tasks benchmark --out "$out/tasks"

step "waiting for CPUs $BENCHMARK_CPUS and their siblings to be quiet"
status=0
uv run --no-sync python -m sbmlsim_compare.machine wait --cpus "$BENCHMARK_CPUS" \
    --max-load "$BENCHMARK_MAX_LOAD" --timeout "$BENCHMARK_TIMEOUT" --out "$out/conditions.json" || status=$?
if [ "$status" -ne 0 ]; then
    echo "the machine did not become quiet within $BENCHMARK_TIMEOUT s, nothing was measured" >&2
    exit "$status"
fi

pinned() { taskset -c "$BENCHMARK_CPUS" "$@"; }
step "the engine benchmark on $workers workers"
pinned uv run --no-sync python -m sbmlsim_compare.benchmark --workers "$workers" --measurements "$out/benchmark"

step "the native benchmark: the Python paths, Rust, the C++ of roadrunner and of AMICI"
pinned uv run --no-sync python -m sbmlsim_compare native python "$out/tasks" --out "$out/native"
pinned "$CARGO_TARGET_DIR/release/sbmlsim-compare-native" --out "$out/native" "$out/tasks"
pinned native/cpp/build/sbmlsim-compare-cpp --out "$out/native" "$out/tasks"
# the harnesses of AMICI are built before they are timed, so the build is no part of a timing
uv run --no-sync python -m sbmlsim_compare native amici "$out/tasks" --out "$out/native" \
    --build "$BENCHMARK_CACHE/amici" --build-only
pinned uv run --no-sync python -m sbmlsim_compare native amici "$out/tasks" --out "$out/native" \
    --build "$BENCHMARK_CACHE/amici"
uv run --no-sync python -m sbmlsim_compare.machine conditions --cpus "$BENCHMARK_CPUS" --out "$out/after.json"

step "the equivalence check of the native paths"
cp uv.lock "$out/uv.lock"
cp native/rust/Cargo.lock "$out/Cargo.lock"
uv run --no-sync python -m sbmlsim_compare native check "$out/native" --tasks "$out/tasks" \
    --engines core roadrunner amici --out "$out/native.md" --json "$out/native.json"
step "done"
