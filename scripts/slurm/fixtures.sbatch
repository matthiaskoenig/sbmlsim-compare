#!/bin/bash
#SBATCH --job-name=sbmlsim-compare-fixtures
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --output=%x-%j.out
# Record the two release fixtures of the native paths, the job of the scope
# `native-fixtures`.
#
# The same steps the job `native` of `.github/workflows/corpora.yml` runs for
# that scope: the tasks of the repressilator and of the repeated midazolam
# dose, measured on the Python, the Rust and the C++ path, checked to agree on
# the engines core and roadrunner, and stamped with their provenance. The
# versions are the ones of the lock of the checkout, which is where the release
# the fixtures belong to is recorded, so there is no second place to keep in
# step with it.
#
#   sbatch scripts/slurm/fixtures.sbatch
#
# By variables, which `submit.sh` sets:
#
#   RUN        the root of this run
#   SOURCE     the checkout the run was submitted from, which the
#              provenance of the fixtures names the commit of, whose `checkout/corpora` is measured
#   RUN_ROOT   the root of the runs of the site, whose `cache` holds the builds
#   OUT        where the fixtures are written, `$RUN/fixtures` without
#   LOCK       the lock the versions are read from, the one of the checkout without
#   FIXTURES_ONLY   run only one step, `versions` for the check of the versions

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
# The provenance of the fixtures is read from the source checkout, which must
# be there before the measurement and not only after it. `-e` and not `-d`: a
# git worktree has a file `.git` and not a directory.
: "${CHECKOUT:=$RUN/checkout/corpora}"
: "${SOURCE:=$CHECKOUT}"
: "${OUT:=$RUN/fixtures}"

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



if [ ! -e "$SOURCE/.git" ]; then
    echo "fixtures.sbatch: $SOURCE is no git checkout; SOURCE is the one the" \
        "run was submitted from, whose commit the provenance of the fixtures" \
        "names, and the run holds a copy without its history." >&2
    exit 2
fi

step() { echo "== $(date -u +%FT%TZ) $*"; }

cd "$CHECKOUT"

# the fixtures must be recorded at the release the lock pins, never at whatever
# happens to be installed: the versions are read from the lock and compared
step "the versions of the lock against the installed ones"
expected=$("$SITE_PYTHON" -c '
import sys, tomllib
with open(sys.argv[1], "rb") as file:
    lock = tomllib.load(file)
pinned = {package["name"]: package.get("version") for package in lock["package"]}
print(" ".join(f"{name}={pinned[name]}" for name in sys.argv[2:]))
' "${LOCK:-uv.lock}" sbmlsim sbmlsim-core libroadrunner libopencor)
uv run --no-sync python - "$expected" <<'PY'
import sys
from importlib.metadata import version

for pair in sys.argv[1].split():
    name, _, pinned = pair.partition("=")
    installed = version(name)
    if installed != pinned:
        raise SystemExit(
            f"{name} {installed} is installed and the lock pins {pinned}: "
            "the release fixtures are recorded at the versions of the lock."
        )
print("the installed versions are the ones of the lock:", sys.argv[1])
PY

if [ "${FIXTURES_ONLY:-}" = versions ]; then
    exit 0
fi

: "${CARGO_TARGET_DIR:=$CHECKOUT/native/rust/target}"
: "${NATIVE_RUST:=$CARGO_TARGET_DIR/release/sbmlsim-compare-native}"
: "${NATIVE_CPP:=$CHECKOUT/native/cpp/build/sbmlsim-compare-cpp}"
for binary in "$NATIVE_RUST" "$NATIVE_CPP"; do
    if [ ! -x "$binary" ]; then
        echo "fixtures.sbatch: $binary is not built; the bootstrap builds the native paths." >&2
        exit 2
    fi
done

rm -rf "$OUT"
step "the tasks of the two fixtures"
uv run --no-sync python -m sbmlsim_compare native tasks benchmark --models repressilator --out "$OUT/tasks"
uv run --no-sync python -m sbmlsim_compare native tasks dosing --models midazolam_repeated --out "$OUT/tasks"

step "the three paths"
uv run --no-sync python -m sbmlsim_compare native python "$OUT/tasks" --out "$OUT/measurements"
"$NATIVE_RUST" --out "$OUT/measurements" "$OUT/tasks"
"$NATIVE_CPP" --out "$OUT/measurements" "$OUT/tasks"

step "the check that the paths agree"
uv run --no-sync python -m sbmlsim_compare native check "$OUT/measurements" --tasks "$OUT/tasks" \
    --paths python rust cpp --engines core roadrunner --json "$OUT/check.json"

# The python path measures every engine of the environment, and the fixture set
# is the four official comparisons the check just made, so the engines which
# are not part of it are removed: the directory is the one to copy over
# `tests/data/native`, whose set `tests/native/test_check.py` pins.
FIXTURE_ENGINES="core roadrunner"
find "$OUT/measurements" -mindepth 2 -maxdepth 2 -type d |
    while read -r engine; do
        case " $FIXTURE_ENGINES " in
            *" $(basename -- "$engine") "*) ;;
            *) rm -rf "$engine" ;;
        esac
    done

# The checkout of a run is a copy without `.git` and the job is no workflow,
# so the provenance is told what it cannot read: the commit the copy was made
# from (`source.json` of the bootstrap), the repository that commit lives in,
# and which run recorded the fixtures.
step "the provenance of the fixtures"
commit=$("$SITE_PYTHON" - "$RUN/source.json" <<'SHA'
import json
import sys

print(json.loads(open(sys.argv[1]).read())["commit"])
SHA
)
FIXTURE_PRODUCER_SHA=$commit \
FIXTURE_SOURCE=$SOURCE \
FIXTURE_RUN="the run $(basename -- "$RUN") of the site ${SBMLSIM_COMPARE_SITE:-default}, on the node $(hostname -s)" \
    "$SITE_PYTHON" "$SOURCE/scripts/benchmark/fixture_provenance.py" "$OUT"

step "the fixtures are in $OUT; copy tasks, measurements and provenance.json over tests/data/native"
