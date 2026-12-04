#!/usr/bin/env bash
# The C++ library of a release of libOpenCOR for linux on Intel, which the C++ path of OpenCOR of
# the native benchmark is built against (CMakeLists.txt), downloaded from the release of
# libOpenCOR on GitHub and checked against the sha256 GitHub records for the asset:
#
#   native/opencor/fetch_libopencor.sh VERSION DIRECTORY
#
# VERSION is the version of the installed package `libopencor` of the Python path, e.g.
# 2.20261202.0; the library is unpacked into DIRECTORY/libOpenCOR-VERSION-Linux-Intel-Shared,
# which is kept and not downloaded again. The path of the directory is printed. The variable
# GITHUB_TOKEN, when set (the token of a workflow), authorizes the request to the API of GitHub,
# whose anonymous limit a shared runner reaches.
set -euo pipefail
if [ $# -ne 2 ]; then
    echo "usage: $0 VERSION DIRECTORY" >&2
    exit 2
fi
version=$1
directory=$(realpath -m "$2")
name="libOpenCOR-${version}-Linux-Intel-Shared"
if [ -f "$directory/$name/lib/libOpenCOR.so" ]; then
    echo "$directory/$name"
    exit 0
fi
mkdir -p "$directory"
archive="$directory/$name.tar.gz"
release="https://api.github.com/repos/opencor/libopencor/releases/tags/v${version}"
auth=()
if [ -n "${GITHUB_TOKEN:-}" ]; then
    auth=(-H "Authorization: Bearer $GITHUB_TOKEN")
fi
digest=$(curl -fsSL --retry 3 "${auth[@]}" "$release" | python3 -c "
import json, sys
for asset in json.load(sys.stdin)['assets']:
    if asset['name'] == '$name.tar.gz':
        print(asset['digest'].removeprefix('sha256:'))
")
if [ -z "$digest" ]; then
    echo "the release v$version of libOpenCOR has no $name.tar.gz" >&2
    exit 1
fi
curl -fsSL --retry 3 -o "$archive" "https://github.com/opencor/libopencor/releases/download/v${version}/$name.tar.gz"
echo "$digest  $archive" | sha256sum -c - >&2
tar -xzf "$archive" -C "$directory"
rm "$archive"
echo "$directory/$name"
