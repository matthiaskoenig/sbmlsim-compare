#!/usr/bin/env bash
# Builds COPASI from the source of the wheel the Python path of sbmlsim-compare runs, with the
# recipe of that wheel, so the C++ path and the Python path run one source and one compiler.
#
#   native/copasi/build_copasi.sh [-v version] [-w workspace] [-p python] [-n]
#
#   -v  the version of python-copasi to build, the installed one by default (the one the
#       Python path of COPASI runs, `uv.lock`)
#   -w  the folder of the source, the dependencies and the build, by default
#       ~/.cache/sbmlsim-compare/copasi/<version>; continuous integration caches it
#   -p  the interpreter which has sbmlsim-compare, for the lookup of the source distribution;
#       $PYTHON, the virtual environment of the shell or python3 by default
#   -n  a dry run: print what would be built and exit, without the network and without building
#
# COPASI has no release of its source next to the wheel: a tag of copasi/COPASI is not the thing
# the wheel was built from, and the version is not a property of the source either (the CMake of
# COPASI takes COPASI_OVERRIDE_VERSION and falls back to 4.12.65). The source distribution of
# python-copasi carries the complete `copasi_source` and `copasi-dependencies` of the build and
# the generated `copasi/CopasiVersion.h`, so the build takes it from there
# (`sbmlsim_compare.native.copasi_build`): one source for both paths by construction, and the
# version of the wheel without being told. `createLinux.sh` of copasi-dependencies is not the
# path to use (it builds `src/expat` where the source is `src/libexpat/expat`, installs into
# `lib` while looking in `lib64`, and builds crossguid, which needs a libuuid the wheel does not
# build at all): the dependencies are built through their top level CMakeLists with the flags of
# the wheel, read from the `setup.py` of the source distribution.
#
# The workspace holds <workspace>/source (the unpacked distribution), <workspace>/dependencies
# (their install), <workspace>/build (the build tree of COPASI, which holds
# copasi/libCOPASISE.a) and <workspace>/install, which records VERSION, SDIST (the sha256 of the
# source distribution) and FLAGS. `native/copasi` is configured with -DCOPASI_WORKSPACE and every
# measurement of the C++ path records the version. A workspace of another version, another
# distribution or other flags is built again. Needs curl, cmake, make and a C++17 compiler.
set -euo pipefail

#: the flags of every C and C++ compilation of COPASI and of the harness, the ones of
#: `native/cpp/build_roadrunner.sh`: no fused multiply-add contracted from a multiplication and
#: an addition, and on x86-64 the baseline of every x86-64 CPU, which is what the manylinux
#: image of the wheel compiles for. A compiler which targets x86-64-v3 by default (Ubuntu 26.04,
#: the architecture variant amd64v3) contracts and would move the C++ path away from the wheel
case "$(uname -m)" in
    x86_64) FLAGS="-march=x86-64 -ffp-contract=off" ;;
    *) FLAGS="-ffp-contract=off" ;;
esac

#: the JIT of COPASI, which the wheel enables on x86-64 and on no other architecture (the
#: `enable_jit` of its `setup.py`): the compiler of the maths of a model, so a harness built
#: without it where the wheel has it would run another compiler and the comparison of the two
#: paths would measure that
case "$(uname -m)" in
    x86_64 | amd64 | AMD64) JIT=ON ;;
    *) JIT=OFF ;;
esac

version= ws= python_bin=${PYTHON:-} given_python= dry=
while getopts v:w:p:n opt; do
    case $opt in
        v) version=$OPTARG ;;
        w) ws=$OPTARG ;;
        p) python_bin=$OPTARG ; given_python=1 ;;
        n) dry=1 ;;
        *) exit 2 ;;
    esac
done

if [ -z "$python_bin" ]; then
    if [ -n "${VIRTUAL_ENV:-}" ] && [ -x "$VIRTUAL_ENV/bin/python" ]; then
        python_bin=$VIRTUAL_ENV/bin/python
    elif [ -x "./.venv/bin/python" ]; then
        python_bin=./.venv/bin/python
    else
        python_bin=$(command -v python3)
    fi
fi
# the lookup of the source distribution runs in sbmlsim-compare, so an interpreter which cannot
# import it is no interpreter for it: a job which calls this script outside the environment, e.g.
# `scripts/benchmark/run.sh` before `uv run`, would otherwise fail in the middle of the build
if ! "$python_bin" -c 'import sbmlsim_compare' > /dev/null 2>&1; then
    if [ -z "$given_python" ] && command -v uv > /dev/null 2>&1 && [ -d .venv ]; then
        python_bin=$(uv run --no-sync python -c 'import sys; print(sys.executable)')
    fi
    "$python_bin" -c 'import sbmlsim_compare' > /dev/null 2>&1 || {
        echo "the interpreter '$python_bin' cannot import sbmlsim_compare: name one with -p" >&2
        exit 1
    }
fi
if [ -z "$version" ]; then
    version=$("$python_bin" -c \
        'from sbmlsim_compare.native import copasi_build; print(copasi_build.installed_version())')
fi
ws=${ws:-$HOME/.cache/sbmlsim-compare/copasi/$version}
#: the name of a source distribution of PyPI is its project and its version
archive=python_copasi-$version.tar.gz

#: the dependencies of COPASI, built through their top level CMakeLists with the flags of the
#: wheel: no package of the user interface, no crossguid and no uuid (the wheel builds neither),
#: the bundled zlib and clapack, and NativeJIT where the wheel has the JIT
dependency_options=(
    -DBUILD_UI_DEPS=OFF
    -DBUILD_zlib=ON
    -DBUILD_archive=OFF
    "-DBUILD_NativeJIT=$JIT"
    -DBUILD_clapack=ON
    -DBUILD_crossguid=OFF
    -DBUILD_uuid=OFF
)
#: COPASI itself, with the flags of the wheel: no user interface, the JIT of the wheel, and
#: position independent code, which the wheel compiles with because its extension is a shared
#: object (`-DCMAKE_CXX_FLAGS=-fPIC` of its `setup.py`)
copasi_options=(
    -DBUILD_GUI=OFF
    "-DENABLE_JIT=$JIT"
    -DENABLE_PYTHON=OFF
    "-DCMAKE_CXX_FLAGS=-fPIC $FLAGS"
    "-DCMAKE_C_FLAGS=-fPIC $FLAGS"
)

if [ -n "$dry" ]; then
    echo "would build COPASI of python-copasi $version into $ws"
    echo "source: $archive of PyPI, its copasi_source and its copasi-dependencies"
    echo "flags: $FLAGS"
    echo "dependencies: cmake <source>/copasi-dependencies ${dependency_options[*]}"
    echo "copasi: cmake <source>/copasi_source ${copasi_options[*]} -DCOPASI_DEPENDENCY_DIR=$ws/dependencies"
    exit 0
fi

# whether the workspace holds the build of this version with these flags
installed() {
    [ -f "$ws/install/VERSION" ] && [ "$(cat "$ws/install/VERSION")" = "$version" ] \
        && [ -f "$ws/install/FLAGS" ] && [ "$(cat "$ws/install/FLAGS")" = "$FLAGS $JIT" ] \
        && [ -f "$ws/build/copasi/libCOPASISE.a" ]
}
if installed; then
    echo "COPASI of python-copasi $version is built in $ws"
    exit 0
fi

read -r url sha256 _ < <("$python_bin" -c "
from sbmlsim_compare.native import copasi_build
sdist = copasi_build.sdist_of('$version')
print(sdist.url, sdist.sha256, sdist.filename)
")

rm -rf "$ws/source" "$ws/dependencies" "$ws/build" "$ws/install"
mkdir -p "$ws/source" "$ws/install"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
echo "fetching $archive"
curl -fsSL -o "$tmp/$archive" "$url"
echo "$sha256  $tmp/$archive" | sha256sum --check --status \
    || { echo "the source distribution of python-copasi $version is not the one PyPI records" >&2; exit 1; }
tar xzf "$tmp/$archive" -C "$ws/source" --strip-components=1

jobs=${CMAKE_BUILD_PARALLEL_LEVEL:-$(nproc)}
echo "building the dependencies of COPASI into $ws/dependencies"
cmake -S "$ws/source/copasi-dependencies" -B "$ws/build-dependencies" \
    -DCMAKE_BUILD_TYPE=Release "-DCMAKE_INSTALL_PREFIX=$ws/dependencies" \
    "-DCMAKE_C_FLAGS=$FLAGS" "-DCMAKE_CXX_FLAGS=$FLAGS" "${dependency_options[@]}" > "$ws/install/dependencies.log"
cmake --build "$ws/build-dependencies" --parallel "$jobs" >> "$ws/install/dependencies.log"
# the headers of the bundled clapack COPASI compiles against are its own, as the wheel copies
# them over the ones the dependencies installed (`setup.py`)
for header in f2c.h blaswrap.h; do
    if [ -f "$ws/source/copasi_source/copasi/lapack/$header" ] && [ -f "$ws/dependencies/include/$header" ]; then
        cp "$ws/source/copasi_source/copasi/lapack/$header" "$ws/dependencies/include/$header"
    fi
done

echo "building COPASI into $ws/build"
cmake -S "$ws/source/copasi_source" -B "$ws/build" -DCMAKE_BUILD_TYPE=Release \
    "-DCOPASI_DEPENDENCY_DIR=$ws/dependencies" "${copasi_options[@]}" > "$ws/install/copasi.log"
cmake --build "$ws/build" --target libCOPASISE-static --parallel "$jobs" >> "$ws/install/copasi.log"

[ -f "$ws/build/copasi/libCOPASISE.a" ] \
    || { echo "the build of COPASI wrote no $ws/build/copasi/libCOPASISE.a" >&2; exit 1; }
# the build tree of the dependencies is gigabytes and no part of what the harness links
rm -rf "$ws/build-dependencies"
echo "$version" > "$ws/install/VERSION"
echo "$sha256" > "$ws/install/SDIST"
echo "$FLAGS $JIT" > "$ws/install/FLAGS"
echo "COPASI of python-copasi $version is built in $ws"
