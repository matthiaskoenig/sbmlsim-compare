#!/bin/bash
#SBATCH --job-name=sbmlsim-compare-bootstrap
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --output=%x-%j.out
# Prepare the run root of a complete run of sbmlsim-compare on a cluster.
#
# One job on one node which installs the tools, places a checkout per kind of
# job, installs the environments, builds every native path and every
# from-source engine the run will measure, downloads the corpora and records
# the engines. Every step is skipped when its marker exists, so a bootstrap
# which failed or was evicted resumes where it stopped.
#
# It compiles so that nothing else has to: the benchmark holds every CPU of a
# node, and a compilation is not a measurement and has no business holding
# them.
#
#   sbatch --partition=... scripts/slurm/bootstrap.sbatch
#
# By variables, which `submit.sh` sets:
#
#   RUN_ROOT   the root of the runs of the site, `$SITE_RUN_ROOT` without
#   RUN        the root of this run, `$RUN_ROOT` without
#   SOURCE     the checkout the harness was submitted from, this one without
#   CHANNELS   the benchmark channels to warm, `release develop` without
#   BOOTSTRAP_DRY_RUN   print the steps instead of running them
#   BOOTSTRAP_ONLY      run only the named steps, e.g. `checkout`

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
# The first step installs uv and a python, so this script may run before the
# host has one `site.sh` can resolve; it resolves the installed one after.
# Exported, since `site.sh` reads the keys of a site from the environment: a
# variable of this script alone would be overwritten by the default profile.
export SITE_PYTHON_OPTIONAL=1
# shellcheck source=site.sh
. "$here/site.sh" "${SBMLSIM_COMPARE_SITE:-}"

: "${RUN_ROOT:=$SITE_RUN_ROOT}"
: "${RUN:=$RUN_ROOT}"
: "${SOURCE:=$(cd -- "$here/../.." && pwd)}"
: "${CHANNELS:=release develop}"
: "${PYTHON_VERSION:=3.14}"
# the wasi-sdk the engine of sbmlsim-core is built for wasm32-wasip1 with, the
# one of the benchmark machine (`scripts/benchmark/runner/setup.sh`)
: "${WASI_SDK_VERSION:=34.0}"

markers=$RUN/markers
cache=$RUN_ROOT/cache
tools=$RUN_ROOT/tools
dry=${BOOTSTRAP_DRY_RUN:-0}

step() { echo "== $(date -u +%FT%TZ) $*"; }

# would <name> <what>: whether the step must run, and what it does; a dry run
# prints it and runs nothing, a marker of an earlier run skips it
would() {
    local name=$1 what=$2
    if [ -n "${BOOTSTRAP_ONLY:-}" ] && [[ " $BOOTSTRAP_ONLY " != *" $name "* ]]; then
        return 1
    fi
    if [ -e "$markers/$name" ]; then
        step "$name is done"
        return 1
    fi
    if [ "$dry" != 0 ]; then
        echo "would run $name: $what"
        return 1
    fi
    step "$name: $what"
    return 0
}

# done_with <name>: the marker of a step, written only after it succeeded, so a
# step which failed half way runs again
done_with() {
    mkdir -p "$markers"
    : > "$markers/$1"
    step "$1 is done"
}

if [ "$dry" = 0 ]; then
    mkdir -p "$RUN" "$cache" "$tools"
fi

export UV_INSTALL_DIR=$tools
export UV_CACHE_DIR=$cache/uv
export UV_PYTHON_INSTALL_DIR=$tools/python
export PATH=$tools:$PATH
export SBMLSIM_COMPARE_CACHE=$cache/corpora

# 1. uv and the pinned python, standalone and in the run root
if would uv "install uv and python $PYTHON_VERSION into $tools"; then
    curl -LsSf https://astral.sh/uv/install.sh | env INSTALLER_NO_MODIFY_PATH=1 sh
    "$tools/uv" python install "$PYTHON_VERSION"
    done_with uv
fi

# the python of the run root, which the steps after this one and every later
# job run on; the project is built against the python of its lock in any case
if [ -x "$tools/uv" ]; then
    SITE_PYTHON=$("$tools/uv" python find ">=3.10" 2> /dev/null || echo "$SITE_PYTHON")
    export SITE_PYTHON
    step "the harness runs on $SITE_PYTHON"
fi

# 2. the rust toolchain, where the host has none. The native rust path is
#    built with cargo, and a cluster need not carry it (hu-hpc has gcc, cmake
#    and make but no cargo and no rust module). It goes into the run root and
#    not into the run, so the runs of a site share it as they share the caches.
export RUSTUP_HOME=$tools/rust
export CARGO_HOME=$tools/rust
export PATH=$CARGO_HOME/bin:$PATH
if command -v cargo > /dev/null 2>&1; then
    step "the cargo of the host is $(command -v cargo), no toolchain is installed"
elif would rust "install the rust toolchain with rustup into $tools/rust"; then
    curl -LsSf https://sh.rustup.rs |
        sh -s -- -y --no-modify-path --profile minimal --default-toolchain stable
    done_with rust
fi

# 3. the wasi-sdk, where the host has none. A benchmark channel resolves
#    sbmlsim-core to a git revision, whose build compiles the engine to
#    wasm32-wasip1 and needs it; the benchmark machine has one in the
#    environment of its runner, a cluster has none.
wasi=$tools/wasi-sdk-$WASI_SDK_VERSION-x86_64-linux
# the value is tested before it is used as a directory: unset, `${WASI_SDK_PATH:-}/bin/clang`
# is `/bin/clang`, which a host with clang installed has, and the branch would then read a
# variable which is not set at all (`set -u`, every job of CI)
host_wasi=${WASI_SDK_PATH:-}
if [ -n "$host_wasi" ] && [ -x "$host_wasi/bin/clang" ]; then
    step "the wasi-sdk of the host is $host_wasi, none is installed"
elif [ -x "$wasi/bin/clang" ]; then
    step "the wasi-sdk of this run root is $wasi"
    export WASI_SDK_PATH=$wasi
elif would wasi "install the wasi-sdk $WASI_SDK_VERSION into $tools"; then
    curl -LsSf "https://github.com/WebAssembly/wasi-sdk/releases/download/wasi-sdk-${WASI_SDK_VERSION%%.*}/wasi-sdk-$WASI_SDK_VERSION-x86_64-linux.tar.gz" |
        tar -xzf - -C "$tools"
    [ -x "$wasi/bin/clang" ] || {
        echo "bootstrap: the wasi-sdk did not unpack into $wasi." >&2
        exit 1
    }
    export WASI_SDK_PATH=$wasi
    done_with wasi
else
    # a dry run and a step which is done both reach this
    export WASI_SDK_PATH=$wasi
fi
step "the builds run with WASI_SDK_PATH=$WASI_SDK_PATH"

# 4. a checkout per kind of job: `run.sh` rewrites `pyproject.toml`, `uv.lock`
#    and `native/rust/Cargo.*` of the checkout it runs in, so the two channels
#    and the array cannot share one. The commit of the source is recorded once.
checkouts=(corpora)
for channel in $CHANNELS; do checkouts+=("benchmark-$channel"); done
if would checkout "rsync $SOURCE into $RUN/${checkouts[*]/#/checkout\/}"; then
    for name in "${checkouts[@]}"; do
        mkdir -p "$RUN/checkout/$name"
        rsync -a --delete --exclude .git --exclude .venv --exclude target \
            --exclude .superpowers --exclude results \
            "$SOURCE/" "$RUN/checkout/$name/"
    done
    commit=$(git -C "$SOURCE" rev-parse HEAD)
    dirty=false
    [ -z "$(git -C "$SOURCE" status --porcelain)" ] || dirty=true
    cat > "$RUN/source.json" <<JSON
{
  "commit": "$commit",
  "dirty": $dirty,
  "site": "$SITE_NAME",
  "source": "$SOURCE",
  "bootstrapped": "$(date -u +%FT%TZ)"
}
JSON
    done_with checkout
fi

# 5. the environment of every checkout, from the lock, with the extras of the
#    engine groups of the plan: `dev` brings copasi and opencor, amici its own
if would sync "uv sync --locked --extra dev --extra amici in every checkout"; then
    for name in "${checkouts[@]}"; do
        (cd "$RUN/checkout/$name" && uv sync --locked --extra dev --extra amici)
    done
    done_with sync
fi

# 6. every native path and every from-source engine into the cache, so the
#    node which measures only measures
#    The C++ path builds the commit of the wheel the python path of
#    roadrunner installed, so both run one build, and the harness of
#    `native/cpp` is a cmake project of its own next to that install; the
#    workspace of the build belongs to the run root and not to the home of
#    the user, as the cache of the workflow holds it per commit.
builds="cargo build --release, build_roadrunner.sh at the commit of"
builds="$builds \`native roadrunner-commit\` into $cache/roadrunner/<commit>,"
builds="$builds cmake --build native/cpp/build"
for channel in $CHANNELS; do
    builds="$builds, BENCHMARK_BUILD_ONLY=1 BENCHMARK_ENGINES=$channel run.sh into $cache/benchmark-$channel"
done
if would builds "$builds"; then
    (cd "$RUN/checkout/corpora/native/rust" && cargo build --release)
    (
        cd "$RUN/checkout/corpora"
        commit=$(uv run --no-sync python -m sbmlsim_compare native roadrunner-commit)
        workspace=$cache/roadrunner/$commit
        step "the C++ path builds libroadrunner $commit into $workspace"
        native/cpp/build_roadrunner.sh -c "$commit" -w "$workspace"
        cmake -S native/cpp -B native/cpp/build -DCMAKE_BUILD_TYPE=Release \
            -DROADRUNNER_INSTALL_PREFIX="$workspace/install" \
            -DLLVM_INSTALL_PREFIX="$workspace/llvm"
        cmake --build native/cpp/build --parallel "${CMAKE_BUILD_PARALLEL_LEVEL:-$(nproc)}"
    )
    for channel in $CHANNELS; do
        (
            cd "$RUN/checkout/benchmark-$channel"
            BENCHMARK_BUILD_ONLY=1 \
            BENCHMARK_ENGINES="$channel" \
            BENCHMARK_CACHE="$cache/benchmark-$channel" \
                scripts/benchmark/run.sh "$RUN/builds/benchmark-$channel"
        )
    done
    done_with builds
fi

# 7. the corpora, into the cache every job shares; `complex-models` is
#    committed in the repository, so fetching it validates its models
# the corpora of the run are the corpora of its units; `corpus-matrix.py` is
# the one program which prints the plan without an installed environment,
# which there is none of before the step `sync`
corpora=$("$SITE_PYTHON" "$SOURCE/scripts/benchmark/runner/corpus-matrix.py" full |
    "$SITE_PYTHON" -c 'import json, sys; print(" ".join(dict.fromkeys(row["corpus"] for row in json.load(sys.stdin))))')
if would corpora "fetch $corpora into $SBMLSIM_COMPARE_CACHE"; then
    (
        cd "$RUN/checkout/corpora"
        # word splitting of the corpora is intended
        # shellcheck disable=SC2086
        uv run --no-sync python -m sbmlsim_compare fetch $corpora
    )
    done_with corpora
fi

# 8. the exact versions of the engines of every environment of the run. The
#    command records one environment and names the channel it belongs to: the
#    checkout of the corpora is the release lock, and every benchmark checkout
#    is its own channel.
channel_of() { case $1 in corpora) echo release ;; benchmark-*) echo "${1#benchmark-}" ;; esac; }
recorded=""
for name in "${checkouts[@]}"; do
    recorded="$recorded, $name as $(channel_of "$name")"
done
if would engines "python -m sbmlsim_compare engines into $RUN/engines${recorded}"; then
    for name in "${checkouts[@]}"; do
        (
            cd "$RUN/checkout/$name"
            uv run --no-sync python -m sbmlsim_compare engines \
                "$(channel_of "$name")" --out "$RUN/engines/$name.json" > /dev/null
        )
        step "the engines of $name are in $RUN/engines/$name.json"
    done
    done_with engines
fi

step "the run root $RUN is ready"
