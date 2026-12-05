#!/usr/bin/env bash
# Prepares the self-hosted runner of the benchmark machine without registering it: the runner of
# GitHub Actions (a pinned release, its sha256 checked), the hook which admits the jobs of the
# admitted trusted develop workflow for its profile (job-started.sh), its environment and the
# script which keeps it running. Registering is register.sh, which needs a registration token of
# the repository and is the step of its owner.
#
#   scripts/benchmark/runner/setup.sh [--corpus-slot 0..7] [RUNNER_ROOT]
#
# RUNNER_ROOT is /data/sbmlsim-compare/runner by default; the caches of the runs are
# RUNNER_ROOT/cache. Nothing outside of RUNNER_ROOT is changed.
set -euo pipefail

slot=
if [[ ${1:-} == --corpus-slot ]]; then
    slot=${2:-}
    [[ $slot =~ ^[0-7]$ ]] || { echo "Expected a corpus slot from 0 to 7" >&2; exit 2; }
    shift 2
fi
default=/data/sbmlsim-compare/runner
if [[ -n $slot ]]; then default=/data/sbmlsim-compare/corpora/slot-$slot; fi
[[ $# -le 1 ]] || { echo "Usage: setup.sh [--corpus-slot 0..7] [directory]" >&2; exit 2; }
root=$(realpath -m "${1:-$default}")
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
version=2.338.2
sha256=baebf204307bac6193480852732f0aba2ae97b6c5597c244f4d5558390147c40
archive="actions-runner-linux-x64-${version}.tar.gz"
profile=${slot:+corpus-$slot}
profile=${profile:-benchmark}
# Never repurpose an existing dedicated registration or another slot.
if [[ -f $root/actions-runner/.runner || -f $root/profile ]]; then
    previous=$(cat "$root/profile" 2>/dev/null || echo benchmark)
    [[ $profile == "$previous" ]] || { echo "Runner profile mismatch: $previous" >&2; exit 1; }
fi
mkdir -p "$root/actions-runner" "$root/cache"
echo "$profile" >"$root/profile"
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
python_home=$HOME/.local/share/uv/python
if [[ -n $slot ]]; then python_home=$root/data/uv/python; fi
cat > "$root/actions-runner/.env" <<ENV
PATH=$HOME/.local/bin:$HOME/.cargo/bin:/usr/local/bin:/usr/bin:/bin
LANG=C.UTF-8
ACTIONS_RUNNER_HOOK_JOB_STARTED=$root/job-started.sh
UV_CACHE_DIR=$root/cache/uv
UV_PYTHON_INSTALL_DIR=$python_home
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
if [[ -n $slot ]]; then
    cpus="$((slot*8))-$((slot*8+7))"
    mkdir -p "$root/data" "$root/tmp" "$root/tools"
    cat >> "$root/actions-runner/.env" <<ENV
XDG_CACHE_HOME=$root/cache
XDG_DATA_HOME=$root/data
CARGO_HOME=$root/cache/cargo
RUSTUP_HOME=$root/data/rustup
RUNNER_TOOL_CACHE=$root/tools
AGENT_TOOLSDIRECTORY=$root/tools
GIT_CONFIG_GLOBAL=$root/data/gitconfig
CMAKE_BUILD_PARALLEL_LEVEL=2
CARGO_BUILD_JOBS=8
OMP_NUM_THREADS=1
OPENBLAS_NUM_THREADS=1
MKL_NUM_THREADS=1
TMPDIR=$root/tmp
ENV
    cat > "$root/start.sh" <<START
#!/usr/bin/env bash
set -eu
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/usr/local/bin:/usr/bin:/bin"
cd "$root/actions-runner"
exec taskset -c "$cpus" ./run.sh
START
    cat > "$root/hu-gpu-corpora-$slot.service" <<UNIT
[Unit]
Description=SBML corpus measurements on hu-gpu slot $slot
[Service]
Type=simple
ExecStart="$root/start.sh"
WorkingDirectory=$root/actions-runner
AllowedCPUs=$cpus
MemoryMax=128G
MemorySwapMax=0
Restart=always
RestartSec=30
[Install]
WantedBy=default.target
UNIT
fi
echo "prepared $root; register it with register.sh and a registration token"
