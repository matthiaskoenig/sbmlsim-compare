#!/usr/bin/env bash
# Resolve a trusted sbmlsim branch or a published release to one immutable commit.
set -euo pipefail
repo=https://github.com/matthiaskoenig/sbmlsim
case "$1" in
    main|develop) ref=refs/heads/$1 ;;
    *)
        [[ $1 =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Unsupported sbmlsim ref" >&2; exit 1; }
        curl -fsSL "https://api.github.com/repos/matthiaskoenig/sbmlsim/releases/tags/$1" |
            jq -e --arg tag "$1" '.tag_name == $tag and (.draft == false) and (.prerelease == false)' >/dev/null
        ref=refs/tags/$1 ;;
esac
# Prefer the peeled commit of an annotated tag over its tag object.
sha=$(git ls-remote --exit-code "$repo" "$ref" "$ref^{}" | awk -v ref="$ref" '$2==ref {direct=$1} $2==ref"^{}" {peeled=$1} END {print (peeled ? peeled : direct)}')
[[ $sha =~ ^[0-9a-f]{40}$ ]]
echo "$sha"
