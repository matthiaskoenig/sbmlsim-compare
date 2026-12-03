#!/usr/bin/env bash
# Registers the runner of the benchmark machine with the repository and keeps it running, the step
# of the owner of the repository. The registration token is read from stdin, so it is neither an
# argument nor in the history of a shell:
#
#   gh-axi api POST /repos/matthiaskoenig/sbmlsim-compare/actions/runners/registration-token --jq .token \
#     | ssh hu-gpu /data/sbmlsim-compare/runner/register.sh
#
# The runner gets the label `hu-gpu-benchmark` only, which the workflow `benchmark` names, and
# runs as this user from a line of its crontab every five minutes under a lock (start.sh of
# setup.sh), so it needs no service of the system and no root.
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
token=$(grep -oE '[A-Za-z0-9_-]{20,}' | head -n 1 || true)
if [ -z "$token" ]; then
    echo "no registration token on stdin" >&2
    exit 2
fi
cd "$root/actions-runner"
./config.sh --unattended --replace \
    --url https://github.com/matthiaskoenig/sbmlsim-compare \
    --token "$token" \
    --name hu-gpu-benchmark \
    --labels hu-gpu-benchmark \
    --no-default-labels \
    --work "$root/work"
line="*/5 * * * * flock -n $root/runner.lock $root/start.sh >> $root/runner.log 2>&1"
{ crontab -l 2>/dev/null | grep -vF "$root/start.sh" || true; echo "$line"; } | crontab -
nohup flock -n "$root/runner.lock" "$root/start.sh" >> "$root/runner.log" 2>&1 &
echo "registered; the runner runs from the crontab of $(id -un), its log is $root/runner.log"
