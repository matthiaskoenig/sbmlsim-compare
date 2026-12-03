#!/usr/bin/env bash
# Prepares the self-hosted runner of the benchmark machine without registering it: the runner of
# GitHub Actions (a pinned release, its sha256 checked), the hook which admits the jobs of the
# workflow `benchmark` of develop only (job-started.sh), the environment of its jobs and the
# script which keeps it running. Registering is register.sh, which needs a registration token of
# the repository and is the step of its owner.
#
#   scripts/benchmark/runner/setup.sh [RUNNER_ROOT]
#
# RUNNER_ROOT is /data/sbmlsim-compare/runner by default; the caches of the runs are
# RUNNER_ROOT/cache. Nothing outside of RUNNER_ROOT is changed.
set -euo pipefail

root=$(realpath -m "${1:-/data/sbmlsim-compare/runner}")
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
version=2.338.2
sha256=baebf204307bac6193480852732f0aba2ae97b6c5597c244f4d5558390147c40
archive="actions-runner-linux-x64-${version}.tar.gz"
mkdir -p "$root/actions-runner" "$root/cache"
if [ ! -x "$root/actions-runner/config.sh" ]; then
    curl -sSLo "$root/$archive" "https://github.com/actions/runner/releases/download/v${version}/${archive}"
    echo "${sha256}  $root/$archive" | sha256sum -c -
    tar -xzf "$root/$archive" -C "$root/actions-runner"
    rm "$root/$archive"
fi
install -m 0755 "$here/job-started.sh" "$root/job-started.sh"
install -m 0755 "$here/register.sh" "$root/register.sh"
# the environment of every job (the runner reads `.env` of its directory): the tools of the user,
# the caches on the large disk, the wasi-sdk, and the hook
cat > "$root/actions-runner/.env" <<ENV
PATH=$HOME/.local/bin:$HOME/.cargo/bin:/usr/local/bin:/usr/bin:/bin
LANG=C.UTF-8
ACTIONS_RUNNER_HOOK_JOB_STARTED=$root/job-started.sh
UV_CACHE_DIR=$root/cache/uv
UV_PYTHON_INSTALL_DIR=$HOME/.local/share/uv/python
BENCHMARK_CACHE=$root/cache
WASI_SDK_PATH=${WASI_SDK_PATH:-/data/sbmlsim-compare/tools/wasi-sdk-34.0-x86_64-linux}
ENV
# the runner in the foreground under a lock, which the crontab of register.sh starts every five
# minutes, so it runs again after a reboot or an exit without a service of the system
cat > "$root/start.sh" <<START
#!/usr/bin/env bash
cd "$root/actions-runner" && exec ./run.sh
START
chmod 0755 "$root/start.sh"
echo "prepared $root; register it with register.sh and a registration token"
