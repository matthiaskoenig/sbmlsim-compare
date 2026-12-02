#!/usr/bin/env bash
# Builds and installs libroadrunner from sys-bio/roadrunner at a pinned commit of its develop
# branch, against the prebuilt dependencies and LLVM its own continuous integration uses
# (its `scripts/build_roadrunner.sh` and `scripts/versions.env`).
#
#   native/cpp/build_roadrunner.sh [-c commit] [-w workspace]
#
#   -c  the commit, `ROADRUNNER_COMMIT` by default: the build of the wheel of libroadrunner
#       the python path of sbmlsim-compare runs (`uv.lock`), so the C++ path and the python
#       path simulate with the same roadrunner; `develop` builds the head of the branch
#   -w  the folder of the source, the downloads and the install, by default
#       ~/.cache/sbmlsim-compare/roadrunner/<commit>; continuous integration caches it
#
# The install is <workspace>/install and LLVM <workspace>/llvm, which `native/cpp` is
# configured with (-DROADRUNNER_INSTALL_PREFIX, -DLLVM_INSTALL_PREFIX). The commit is written
# to <workspace>/install/COMMIT and the revision which was asked for (-c) to REVISION, which
# every measurement of the C++ path records. Needs git, curl, unzip, cmake and a C++17
# compiler.
set -euo pipefail

#: the commit of the build 2.12.0.dev757 of the develop branch (BuildRoadRunner run 757)
ROADRUNNER_COMMIT=edc2a7bb292cdf1879a542a613813718ce3eeb73
REPOSITORY=https://github.com/sys-bio/roadrunner

commit=$ROADRUNNER_COMMIT ws=
while getopts c:w: opt; do
    case $opt in
        c) commit=$OPTARG ;;
        w) ws=$OPTARG ;;
        *) exit 2 ;;
    esac
done

# a full commit whose install the workspace holds needs no clone (a cached build)
if [[ $commit =~ ^[0-9a-f]{40}$ ]]; then
    cached=${ws:-$HOME/.cache/sbmlsim-compare/roadrunner/$commit}
    if [ -f "$cached/install/COMMIT" ] && [ "$(cat "$cached/install/COMMIT")" = "$commit" ]; then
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

if [ -f "$ws/install/COMMIT" ] && [ "$(cat "$ws/install/COMMIT")" = "$resolved" ]; then
    echo "$commit" > "$ws/install/REVISION"
    echo "roadrunner $resolved is installed in $ws/install"
    exit 0
fi
mkdir -p "$ws"
rm -rf "$ws/src"
mv "$src_tmp/roadrunner" "$ws/src"
# the plug-ins, the tests and the python bindings are no part of the C++ API the harness links
bash "$ws/src/scripts/build_roadrunner.sh" -t Release -w "$ws" -- \
    -DBUILD_RR_PLUGINS=OFF -DBUILD_TESTS=OFF -DBUILD_PYTHON=OFF
# the build tree is several gigabytes and no part of the install
rm -rf "$ws/build"
echo "$resolved" > "$ws/install/COMMIT"
echo "$commit" > "$ws/install/REVISION"
echo "roadrunner $resolved is installed in $ws/install"
