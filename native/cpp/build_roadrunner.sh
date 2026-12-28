#!/usr/bin/env bash
# Builds and installs libroadrunner from sys-bio/roadrunner at a pinned commit, against the
# prebuilt dependencies and LLVM its own continuous integration uses
# (its `scripts/build_roadrunner.sh` and `scripts/versions.env`).
#
#   native/cpp/build_roadrunner.sh [-c commit] [-w workspace] [-p python]
#
#   -c  the commit, `ROADRUNNER_COMMIT` by default: the commit of the wheel of libroadrunner
#       the python path of sbmlsim-compare runs (`uv.lock`), so the C++ path and the python
#       path simulate with the same roadrunner; `develop` builds the head of the branch
#   -w  the folder of the source, the downloads and the install, by default
#       ~/.cache/sbmlsim-compare/roadrunner/<commit>; continuous integration caches it
#   -p  build the Python bindings as well, with this interpreter (its headers and numpy), and
#       their wheel into <workspace>/dist, so the Python path and the C++ path run one build of
#       one commit (the benchmark on the heads of the engines, scripts/benchmark/run.sh); SWIG
#       comes from PyPI into <workspace>/tools, as the continuous integration of roadrunner has it
#
# The install is <workspace>/install and LLVM <workspace>/llvm, which `native/cpp` is
# configured with (-DROADRUNNER_INSTALL_PREFIX, -DLLVM_INSTALL_PREFIX). The commit is written
# to <workspace>/install/COMMIT, the revision which was asked for (-c) to REVISION, which
# every measurement of the C++ path records, and the flags of the compilation (`FLAGS`) to
# FLAGS, which the harness is compiled with as well, and with -p the version of the interpreter
# to PYTHON. A workspace whose install has another commit, other flags or other bindings is
# built again. Needs git, curl, unzip, cmake and a C++17 compiler.
set -euo pipefail

#: the commit of the build 2.13.0.dev800 of the branch `develop` of libroadrunner, the build of
#: the lock (the release `v2.13.0.dev800` of matthiaskoenig/roadrunner-wheels)
ROADRUNNER_COMMIT=77f43098b568fe9bc00b1813479e090672dc1cee
REPOSITORY=https://github.com/sys-bio/roadrunner
#: the flags of every C and C++ compilation of libroadrunner and of the harness: no fused
#: multiply-add contracted from a multiplication and an addition, and on x86-64 the baseline of
#: every x86-64 CPU. The compiler of a hosted runner of GitHub (Ubuntu 26.04, the architecture
#: variant amd64v3) targets x86-64-v3 by default and contracts, which moved the C++ path away
#: from the wheel of the Python path (gcc 11 of manylinux at x86-64) by up to a relative 0.11
#: (issue #20); with these flags both agree bitwise on every machine
case "$(uname -m)" in
    x86_64) FLAGS="-march=x86-64 -ffp-contract=off" ;;
    *) FLAGS="-ffp-contract=off" ;;
esac

commit=$ROADRUNNER_COMMIT ws= python=
while getopts c:w:p: opt; do
    case $opt in
        c) commit=$OPTARG ;;
        w) ws=$OPTARG ;;
        p) python=$OPTARG ;;
        *) exit 2 ;;
    esac
done

# the bindings of a build: none, or the version of the interpreter they were built with
bindings=none
if [ -n "$python" ]; then
    bindings=$("$python" -c 'import platform; print("python", platform.python_version())')
fi

# whether the install of a workspace is the build of a commit with the flags and the bindings of
# this script (an install without a record of its bindings has none)
installed() {
    [ -f "$1/install/COMMIT" ] && [ "$(cat "$1/install/COMMIT")" = "$2" ] \
        && [ -f "$1/install/FLAGS" ] && [ "$(cat "$1/install/FLAGS")" = "$FLAGS" ] \
        && [ "$(cat "$1/install/PYTHON" 2> /dev/null || echo none)" = "$bindings" ] \
        && { [ "$bindings" = none ] || compgen -G "$1/dist/libroadrunner-*.whl" > /dev/null; }
}

# a full commit whose install the workspace holds needs no clone (a cached build)
if [[ $commit =~ ^[0-9a-f]{40}$ ]]; then
    cached=${ws:-$HOME/.cache/sbmlsim-compare/roadrunner/$commit}
    if installed "$cached" "$commit"; then
        echo "$commit" > "$cached/install/REVISION"
        echo "roadrunner $commit is installed in $cached/install"
        exit 0
    fi
fi

src_tmp=$(mktemp -d)
trap 'rm -rf "$src_tmp"' EXIT
git -c advice.detachedHead=false clone --quiet --filter=blob:none --no-checkout "$REPOSITORY" "$src_tmp/roadrunner"
git -C "$src_tmp/roadrunner" checkout --quiet "$commit"
resolved=$(git -C "$src_tmp/roadrunner" rev-parse HEAD)
ws=${ws:-$HOME/.cache/sbmlsim-compare/roadrunner/$resolved}

if installed "$ws" "$resolved"; then
    echo "$commit" > "$ws/install/REVISION"
    echo "roadrunner $resolved is installed in $ws/install"
    exit 0
fi
mkdir -p "$ws"
# an install of another commit, other flags or other bindings is no part of the new one
rm -rf "$ws/src" "$ws/install" "$ws/dist" "$ws/build"
mv "$src_tmp/roadrunner" "$ws/src"
# the plug-ins and the tests are no part of the C++ API the harness links, nor of the Python
# path; the python bindings are built with -p only
python_options=(-DBUILD_PYTHON=OFF)
if [ -n "$python" ]; then
    command -v uv > /dev/null || { echo "the Python bindings need uv" >&2; exit 1; }
    # the PyPI wheels of SWIG carry a prebuilt SWIG, the stable ABI of python needs 4.4.1
    uv venv --quiet --allow-existing --python "$python" "$ws/tools"
    uv pip install --quiet --python "$ws/tools/bin/python" "swig>=4.4.1"
    python_options=(-DBUILD_PYTHON=ON "-DPython_EXECUTABLE=$python" "-DSWIG_EXECUTABLE=$ws/tools/bin/swig")
fi
bash "$ws/src/scripts/build_roadrunner.sh" -t Release -w "$ws" -- \
    -DBUILD_RR_PLUGINS=OFF -DBUILD_TESTS=OFF "${python_options[@]}" \
    "-DCMAKE_C_FLAGS=$FLAGS" "-DCMAKE_CXX_FLAGS=$FLAGS"
# the build tree is several gigabytes and no part of the install
rm -rf "$ws/build"
if [ -n "$python" ]; then
    # the wheel of the install, as the continuous integration of roadrunner builds it
    # (`python -m build --wheel` in the install), into <workspace>/dist
    uv build --quiet --wheel --python "$python" --out-dir "$ws/dist" "$ws/install"
    rm -rf "$ws/install/build"
fi
echo "$resolved" > "$ws/install/COMMIT"
echo "$commit" > "$ws/install/REVISION"
echo "$FLAGS" > "$ws/install/FLAGS"
echo "$bindings" > "$ws/install/PYTHON"
echo "roadrunner $resolved is installed in $ws/install"
