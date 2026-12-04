#!/usr/bin/env bash
# Pins the crates of sbmlsim-core the Rust path is built on to a revision and locks it.
#
#   native/rust/pin.sh v0.51.1    # a release, the tag of the bindings the python path runs
#   native/rust/pin.sh develop    # the head of the develop branch, as the weekly run builds
#   native/rust/pin.sh 7d011dde...   # a commit (40 hex digits), the one of the bindings built
#                                    # from source (the benchmark on the heads of the engines)
#
# A revision which starts with `v` and a digit is a tag, one of 40 hexadecimal digits a commit
# (`rev`), any other one a branch. The locked
# commit is what every measurement of the Rust path records (`build.rs`).
set -euo pipefail

if [ $# -ne 1 ]; then
    echo "usage: $0 <tag or branch>" >&2
    exit 2
fi
revision=$1
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
if [[ $revision =~ ^v[0-9] ]]; then
    kind=tag
elif [[ $revision =~ ^[0-9a-f]{40}$ ]]; then
    kind=rev
else
    kind=branch
fi
# every crate of sbmlsim-core is one git source of the manifest
sed -E -i "s#(git = \"https://github.com/matthiaskoenig/sbmlsim-core\", )(tag|branch|rev) = \"[^\"]*\"#\1${kind} = \"${revision}\"#" "$here/Cargo.toml"
cargo update --manifest-path "$here/Cargo.toml" --package sbmlsim-host
grep -A2 '^name = "sbmlsim-host"' "$here/Cargo.lock" | grep '^source'
