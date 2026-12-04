#!/usr/bin/env bash
# The C++ library of libOpenCOR built from a commit of opencor/libopencor, for the C++ path of
# OpenCOR of the benchmark on the development heads of the engines (scripts/benchmark/run.sh,
# BENCHMARK_ENGINES=develop), whose Python bindings uv builds from the same commit:
#
#   native/opencor/build_libopencor.sh COMMIT WORKSPACE
#
# The source is cloned into WORKSPACE/source and the library installed into WORKSPACE/install,
# the layout of the C++ library of a release (include/, lib/), which CMakeLists.txt takes as
# LIBOPENCOR_DIR; an installed workspace is kept. libOpenCOR builds with the prebuilt
# dependencies it downloads itself (LLVM, SUNDIALS, libCellML, ...), as its own wheels do; the
# options are the ones of its setup.py but for a shared library and no bindings.
set -euo pipefail
if [ $# -ne 2 ]; then
    echo "usage: $0 COMMIT WORKSPACE" >&2
    exit 2
fi
commit=$1
workspace=$(realpath -m "$2")
if [ -f "$workspace/install/lib/libOpenCOR.so" ]; then
    echo "$workspace/install"
    exit 0
fi
mkdir -p "$workspace"
if [ ! -d "$workspace/source/.git" ]; then
    git clone --quiet https://github.com/opencor/libopencor "$workspace/source"
fi
git -C "$workspace/source" fetch --quiet origin "$commit"
git -C "$workspace/source" checkout --quiet --detach "$commit"
generator=()
if command -v ninja > /dev/null; then
    generator=(-G Ninja)
fi
cmake -S "$workspace/source" -B "$workspace/build" "${generator[@]}" \
    -DBUILD_TYPE=Release -DSHARED_LIBS=ON -DPYTHON_BINDINGS=OFF -DUNIT_TESTING=OFF \
    -DDOCUMENTATION=OFF -DCOMPILER_CACHING=OFF -DWARNINGS_AS_ERRORS=OFF \
    -DINSTALL_PREFIX="$workspace/install" >&2
cmake --build "$workspace/build" --parallel >&2
cmake --install "$workspace/build" >&2
echo "$workspace/install"
