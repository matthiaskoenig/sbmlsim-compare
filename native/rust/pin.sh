#!/usr/bin/env bash
# Pin the native benchmark to a release tag, branch, or full commit of sbmlsim-core.
set -euo pipefail
exec python3 "$(dirname "${BASH_SOURCE[0]}")/pin.py" "$@"
