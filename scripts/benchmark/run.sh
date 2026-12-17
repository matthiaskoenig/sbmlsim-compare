#!/usr/bin/env bash
# The speed benchmarks of sbmlsim-compare on the fixed machine of the benchmark (docs/benchmarks.md,
# The run): the engines at their newest releases or at the heads of their development branches,
# the head of a branch of sbmlsim, the native paths built on the builds the Python paths run, a
# wait until the pinned CPUs are quiet, then the engine benchmark and the native benchmark of its
# five models, pinned to those CPUs, with the WebAssembly paths of the engine core in headless
# Chromium and in Node on the npm release of sbmlsim-core of the bindings.
#
#   scripts/benchmark/run.sh OUT
#
# The workflow `benchmark` runs it on the self-hosted runner of the machine; it runs by hand from
# a checkout as well. It changes `pyproject.toml`, `uv.lock` and `native/rust/Cargo.*` of the
# checkout (the versions it measures), never anything outside of the checkout but its caches and
# OUT:
#
#   OUT/benchmark/...      the measurement JSON of the engine benchmark
#   OUT/native/...         the measurement JSON of the native benchmark, with the agreements
#   OUT/tasks/...          the tasks of the native benchmark
#   OUT/native.md|.json    the equivalence check of the native paths
#   OUT/engines.json       the engines of the run (`release` or `develop`) and the exact version
#                          and source of every engine and of sbmlsim
#   OUT/conditions.json    the CPUs, the load and every look of the wait, before the measurement
#   OUT/conditions-models.json   the same before every model of the engine benchmark
#   OUT/conditions-native.json   the same before the native benchmark
#   OUT/sweep.md                 the table of the sweep over the output times
#   OUT/conditions-sweep.json    the same before every model of the sweep
#   OUT/conditions-native-cpp.json   the same before its native paths, after the AMICI harnesses
#   OUT/conditions-native-wasm.json  the same before its WebAssembly paths
#   OUT/after.json         the conditions after it
#   OUT/uv.lock, OUT/Cargo.lock   the exact versions the run measured
#
# The settings, by variables:
#
#   BENCHMARK_ENGINES   `release` (default): the newest release of every engine, every one of
#                       them from PyPI, the native paths built on them;
#                       `develop`: the head of the default branch of sbmlsim-core, of the branch
#                       `develop` of roadrunner and of the default branches of AMICI and of
#                       libOpenCOR, each built from source with its native path from the same
#                       commit; COPASI stays the newest release, which has no repository to build
#                       from, and so does sbml2cellml, the converter of OpenCOR
#   SBMLSIM_BRANCH      the trusted branch or published tag of sbmlsim, develop
#   BENCHMARK_CPUS      the CPUs the run is pinned to, one hardware thread per physical core
#   BENCHMARK_WORKERS   the workers of a parallel scan, one per pinned CPU
#   BENCHMARK_MAX_LOAD  the largest load to start a phase at: the CPUs of the machine busy on
#                       average over 30 seconds (`sbmlsim_compare.machine.busy_cpus`)
#   BENCHMARK_TIMEOUT   the seconds the run waits for a quiet machine at most, all waits together
#   BENCHMARK_BUILD_ONLY  build the engines and the native paths into the cache and measure
#                       nothing, for a cluster which compiles in one job and measures in another
#   BENCHMARK_CACHE     the builds kept between runs, each keyed by its commit and its flags: the
#                       targets of cargo per revision of sbmlsim-core, libroadrunner per commit,
#                       the harnesses of AMICI, the libraries and harnesses of OpenCOR; a build no
#                       run used for 30 days is removed; and the browsers of Playwright
#                       (`ms-playwright`) and the releases of the npm package of sbmlsim-core
#                       (`npm`) of the WebAssembly paths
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

: "${BENCHMARK_ENGINES:=release}"
: "${SBMLSIM_BRANCH:=develop}"
: "${BENCHMARK_CPUS:=120-127}"
: "${BENCHMARK_MAX_LOAD:=32}"
: "${BENCHMARK_TIMEOUT:=21600}"
: "${BENCHMARK_CACHE:=$HOME/.cache/sbmlsim-compare/benchmark}"
case "$BENCHMARK_ENGINES" in
    release | develop) ;;
    *) echo "BENCHMARK_ENGINES is release or develop, not '$BENCHMARK_ENGINES'" >&2; exit 2 ;;
esac
mkdir -p "$out" "$BENCHMARK_CACHE"
step() { echo "== $(date -u +%FT%TZ) $*"; }
# the end of the waits for a quiet machine, which all waits of the run share
deadline=$(( $(date +%s) + BENCHMARK_TIMEOUT ))
remaining() { local left=$(( deadline - $(date +%s) )); echo $(( left > 0 ? left : 0 )); }

# head_of <repository> <ref>: the commit of a branch of a repository, HEAD for its default branch
head_of() {
    local commit
    commit=$(git ls-remote "$1" "$2" | awk 'NR == 1 { print $1 }')
    if [[ ! $commit =~ ^[0-9a-f]{40}$ ]]; then
        echo "no $2 in $1" >&2
        return 1
    fi
    echo "$commit"
}

CORE_REPOSITORY=https://github.com/matthiaskoenig/sbmlsim-core
ROADRUNNER_REPOSITORY=https://github.com/sys-bio/roadrunner
AMICI_REPOSITORY=https://github.com/AMICI-dev/AMICI
LIBOPENCOR_REPOSITORY=https://github.com/opencor/libopencor
SBMLSIM_REPOSITORY=https://github.com/matthiaskoenig/sbmlsim

sbmlsim_commit=$(scripts/benchmark/runner/resolve-source.sh "$SBMLSIM_BRANCH")
step "the engines: $BENCHMARK_ENGINES, sbmlsim at $SBMLSIM_BRANCH ($sbmlsim_commit)"
uv add --no-sync "sbmlsim @ git+$SBMLSIM_REPOSITORY@$sbmlsim_commit"
if [ "$BENCHMARK_ENGINES" = develop ]; then
    core_commit=$(head_of "$CORE_REPOSITORY" HEAD)
    roadrunner_commit=$(head_of "$ROADRUNNER_REPOSITORY" refs/heads/develop)
    amici_commit=$(head_of "$AMICI_REPOSITORY" HEAD)
    libopencor_commit=$(head_of "$LIBOPENCOR_REPOSITORY" HEAD)
    echo "sbmlsim-core $core_commit, roadrunner $roadrunner_commit, AMICI $amici_commit, libOpenCOR $libopencor_commit"
    # the bindings of sbmlsim-core (maturin) and of AMICI (the sdist of its repository, with the
    # flags of `tool.uv.extra-build-variables`) are built from the commits, which uv keeps in its
    # cache by commit and flags
    uv add --no-sync "sbmlsim-core @ git+$CORE_REPOSITORY@$core_commit"
    uv add --no-sync --optional amici "amici @ git+$AMICI_REPOSITORY@$amici_commit#subdirectory=python/sdist"
    # the Python bindings of libOpenCOR (scikit-build, with the prebuilt dependencies it
    # downloads), built from the commit
    uv add --no-sync --optional opencor "libopencor @ git+$LIBOPENCOR_REPOSITORY@$libopencor_commit"
fi
uv lock --upgrade
# AMICI is built from source, which an overloaded machine has failed once: a second try
uv sync --extra dev --extra amici || uv sync --extra dev --extra amici
python=$(uv run --no-sync python -c "import sys; print(sys.executable)")

if [ "$BENCHMARK_ENGINES" = develop ]; then
    step "libroadrunner at the head of develop: the Python bindings and the C++ path of one build"
    workspace="$BENCHMARK_CACHE/roadrunner/$roadrunner_commit-python"
    native/cpp/build_roadrunner.sh -c "$roadrunner_commit" -w "$workspace" -p "$python"
    wheels=("$workspace"/dist/libroadrunner-*.whl)
    uv pip install --python "$python" --no-deps --reinstall "${wheels[0]}"
    # the wheel names no commit, the measurements record the one it was built from
    export SBMLSIM_COMPARE_SOURCES="{\"libroadrunner\": {\"url\": \"$ROADRUNNER_REPOSITORY\", \"commit\": \"$roadrunner_commit\", \"requested_revision\": \"develop\"}}"
fi
uv run --no-sync python -c "import amici, roadrunner, COPASI, sbmlsim, sbmlsim_core, libopencor; print('amici', amici.__version__, 'roadrunner', roadrunner.__version__, 'libopencor', libopencor.version_string(), 'sbmlsim', sbmlsim.__version__)"
workers=${BENCHMARK_WORKERS:-$(uv run --no-sync python -c "from sbmlsim_compare.machine import parse_cpus; print(len(parse_cpus('$BENCHMARK_CPUS')))")}

step "the Rust path on the build of sbmlsim-core the bindings run"
if [ "$BENCHMARK_ENGINES" = develop ]; then
    revision=$core_commit
else
    revision=v$(uv run --no-sync python -c "from importlib.metadata import version; print(version('sbmlsim-core'))")
fi
# Keep native engine artifacts separate across Core revisions.
export CARGO_TARGET_DIR="$BENCHMARK_CACHE/cargo-targets/$revision"
mkdir -p "$CARGO_TARGET_DIR"
touch "$CARGO_TARGET_DIR"
(cd native/rust && rustup toolchain install)
native/rust/pin.sh "$revision"
cargo build --release --locked --manifest-path native/rust/Cargo.toml

if [ "$BENCHMARK_ENGINES" = release ]; then
    step "the C++ path of roadrunner on the build of the installed wheel"
    roadrunner_commit=$(uv run --no-sync python -m sbmlsim_compare native roadrunner-commit)
    workspace="$BENCHMARK_CACHE/roadrunner/$roadrunner_commit"
    native/cpp/build_roadrunner.sh -c "$roadrunner_commit" -w "$workspace"
fi
touch "$workspace"
rm -rf native/cpp/build
cmake -S native/cpp -B native/cpp/build -DCMAKE_BUILD_TYPE=Release \
    -DROADRUNNER_INSTALL_PREFIX="$workspace/install" -DLLVM_INSTALL_PREFIX="$workspace/llvm"
cmake --build native/cpp/build --parallel

step "COPASI of the C++ path of COPASI, from the source of the wheel the Python path runs"
copasi_version=$(uv run --no-sync python -m sbmlsim_compare native copasi-version)
copasi_workspace="$BENCHMARK_CACHE/copasi/$copasi_version"
uv run --no-sync native/copasi/build_copasi.sh -v "$copasi_version" -w "$copasi_workspace"
touch "$copasi_workspace"
mkdir -p "$BENCHMARK_CACHE/copasi/build"

step "the C++ library of libOpenCOR of the C++ path of OpenCOR"
if [ "$BENCHMARK_ENGINES" = develop ]; then
    opencor_library=$(native/opencor/build_libopencor.sh "$libopencor_commit" \
        "$BENCHMARK_CACHE/opencor/libopencor/$libopencor_commit")
    touch "$BENCHMARK_CACHE/opencor/libopencor/$libopencor_commit"
    opencor_option=(--library "$opencor_library")
else
    opencor_option=(--libraries "$BENCHMARK_CACHE/opencor/libraries")
fi
mkdir -p "$BENCHMARK_CACHE/opencor/build"

# the builds no run used for 30 days
for kept in "$BENCHMARK_CACHE/cargo-targets" "$BENCHMARK_CACHE/roadrunner" \
    "$BENCHMARK_CACHE/opencor/libopencor" "$BENCHMARK_CACHE/opencor/build" \
    "$BENCHMARK_CACHE/copasi"; do
    if [ -d "$kept" ]; then
        find "$kept" -mindepth 1 -maxdepth 1 -type d -mtime +30 -exec rm -rf {} +
    fi
done

if [ "$BENCHMARK_ENGINES" = release ]; then
    step "Chromium of Playwright and the npm release of sbmlsim-core of the WebAssembly paths"
    # the browser of the release of Playwright in the lock, and the package of the release of the
    # bindings, both into the cache before a wait; a build of a commit of sbmlsim-core
    # (`develop`) has no release of npm, its run measures no WebAssembly path
    export PLAYWRIGHT_BROWSERS_PATH="$BENCHMARK_CACHE/ms-playwright"
    export SBMLSIM_COMPARE_NPM_CACHE="$BENCHMARK_CACHE/npm"
    uv run --no-sync playwright install chromium
    uv run --no-sync python -c "from sbmlsim_compare.native import npm, wasm_path; print(npm.package_dir(wasm_path.core_release())[0])"
fi

step "the engines of the run"
uv run --no-sync python -m sbmlsim_compare engines "$BENCHMARK_ENGINES" --out "$out/engines.json"

step "the tasks of the native benchmark, before the wait"
rm -rf "$out/tasks" "$out/native" "$out/benchmark"
uv run --no-sync python -m sbmlsim_compare native tasks benchmark --min-rounds 8 --out "$out/tasks"

# the builds of a run are no measurement: a cluster compiles them in a job of its own and the node
# which measures holds every CPU of a machine only for as long as it measures (scripts/slurm)
if [ "${BENCHMARK_BUILD_ONLY:-0}" != 0 ]; then
    step "the builds of $BENCHMARK_ENGINES are warm in $BENCHMARK_CACHE, nothing was measured"
    exit 0
fi

# wait_quiet FILE: until the pinned CPUs, their siblings and the machine are quiet, within what is
# left of the time of all waits; the run ends with the exit code of the wait when they are not
wait_quiet() {
    local status=0
    uv run --no-sync python -m sbmlsim_compare.machine wait --cpus "$BENCHMARK_CPUS" \
        --max-load "$BENCHMARK_MAX_LOAD" --timeout "$(remaining)" --out "$1" || status=$?
    if [ "$status" -ne 0 ]; then
        echo "the machine did not become quiet within $BENCHMARK_TIMEOUT s, nothing more was measured" >&2
        exit "$status"
    fi
}

step "waiting for CPUs $BENCHMARK_CPUS and their siblings to be quiet"
wait_quiet "$out/conditions.json"

pinned() { taskset -c "$BENCHMARK_CPUS" "$@"; }
step "the engine benchmark on $workers workers, a wait for a quiet machine before every model"
pinned uv run --no-sync python -m sbmlsim_compare.benchmark --min-rounds 8 --workers "$workers" --measurements "$out/benchmark" \
    --quiet "$BENCHMARK_CPUS" --max-load "$BENCHMARK_MAX_LOAD" --quiet-timeout "$(remaining)" \
    --conditions "$out/conditions-models.json"

step "the native benchmark: the Python paths, Rust, the C++ of roadrunner, of AMICI and of OpenCOR"
# the harnesses are built before a wait, so their compilation is no part of a timing and loads no
# CPU the measurement runs on: the ones of OpenCOR before the first wait, the ones of AMICI, which
# replay the calls the Python path of AMICI made and so need its measurements, after it and before
# a second wait
uv run --no-sync python -m sbmlsim_compare native opencor "$out/tasks" --out "$out/native" \
    "${opencor_option[@]}" --build "$BENCHMARK_CACHE/opencor/build" --build-only
uv run --no-sync python -m sbmlsim_compare native copasi "$out/tasks" --out "$out/native" \
    --workspace "$copasi_workspace" --build "$BENCHMARK_CACHE/copasi/build" --build-only
wait_quiet "$out/conditions-native.json"
pinned uv run --no-sync python -m sbmlsim_compare native python "$out/tasks" --out "$out/native"
uv run --no-sync python -m sbmlsim_compare native amici "$out/tasks" --out "$out/native" \
    --build "$BENCHMARK_CACHE/amici" --build-only
wait_quiet "$out/conditions-native-cpp.json"
pinned "$CARGO_TARGET_DIR/release/sbmlsim-compare-native" --out "$out/native" "$out/tasks"
pinned native/cpp/build/sbmlsim-compare-cpp --out "$out/native" "$out/tasks"
pinned uv run --no-sync python -m sbmlsim_compare native amici "$out/tasks" --out "$out/native" \
    --build "$BENCHMARK_CACHE/amici"
pinned uv run --no-sync python -m sbmlsim_compare native opencor "$out/tasks" --out "$out/native" \
    "${opencor_option[@]}" --build "$BENCHMARK_CACHE/opencor/build"
pinned uv run --no-sync python -m sbmlsim_compare native copasi "$out/tasks" --out "$out/native" \
    --workspace "$copasi_workspace" --build "$BENCHMARK_CACHE/copasi/build"
# the WebAssembly paths: the browser and Node on the pinned CPUs, their own processes and threads
# with them (the processes of Chromium inherit the affinity of the driver); a runtime which fails
# costs its own measurements, not the sweep and the check after it, and fails the run at its end
paths=(python rust cpp)
wasm_failed=0
if [ "$BENCHMARK_ENGINES" = release ]; then
    wait_quiet "$out/conditions-native-wasm.json"
    for runtime in chromium node; do
        if pinned uv run --no-sync python -m sbmlsim_compare native wasm "$out/tasks" --out "$out/native" \
            --runtime "$runtime"; then
            paths+=("wasm-$runtime")
        else
            echo "the WebAssembly path in $runtime failed" >&2
            wasm_failed=1
        fi
    done
fi
uv run --no-sync python -m sbmlsim_compare.machine conditions --cpus "$BENCHMARK_CPUS" --out "$out/after.json"

step "the sweep over the output times, the timed simulation of every model at every count"
# a corpus per count (`sweep-8` ... `sweep-1024`), `simulate` alone: the 101 output times of
# the benchmark above stay in the `benchmark` dataset, so its history is unchanged
pinned uv run --no-sync python -m sbmlsim_compare.benchmark --sweep --min-rounds 8 \
    --workers "$workers" --measurements "$out/benchmark" \
    --quiet "$BENCHMARK_CPUS" --max-load "$BENCHMARK_MAX_LOAD" --quiet-timeout "$(remaining)" \
    --conditions "$out/conditions-sweep.json" --out "$out/sweep.md"

step "the equivalence check of the native paths"
cp uv.lock "$out/uv.lock"
cp native/rust/Cargo.lock "$out/Cargo.lock"
uv run --no-sync python -m sbmlsim_compare native check "$out/native" --tasks "$out/tasks" \
    --paths "${paths[@]}" --engines core roadrunner copasi amici opencor \
    --out "$out/native.md" --json "$out/native.json"
if [ "$wasm_failed" -ne 0 ]; then
    echo "a WebAssembly path failed, see above" >&2
    exit 1
fi
step "done"
