#!/usr/bin/env bash
# Registers the runner of the benchmark machine with the repository and keeps it running, the step
# of the owner of the repository. The registration token is read from stdin, so it is neither an
# argument nor in the history of a shell:
#
#   gh-axi api /repos/matthiaskoenig/sbmlsim-compare/actions/runners/registration-token -X POST --jq .token \
#     | ssh hu-gpu /data/sbmlsim-compare/runner/register.sh
#
# The dedicated runner uses its existing cron supervisor. Corpus slots use
# independent systemd user services which limit the whole job process tree.
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
token=$(grep -oE '[A-Z0-9]{20,}' | head -n 1 || true)
if [ -z "$token" ]; then
    echo "no registration token on stdin" >&2
    exit 2
fi
profile=$(cat "$root/profile" 2>/dev/null || echo benchmark)
case $profile in
    benchmark) name=hu-gpu-benchmark; label=$name ;;
    corpus-[0-7]) name=hu-gpu-corpora-${profile#corpus-}; label=hu-gpu-corpora ;;
    *) echo "Invalid runner profile" >&2; exit 1 ;;
esac
if [[ $profile != benchmark ]]; then export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"; fi
cd "$root/actions-runner"
./config.sh --unattended --replace \
    --url https://github.com/matthiaskoenig/sbmlsim-compare \
    --token "$token" \
    --name "$name" \
    --labels "$label" \
    --no-default-labels \
    --work "$root/work"
if [[ $profile != benchmark ]]; then
    systemctl --user link "$root/$name.service"
    systemctl --user daemon-reload
    systemctl --user enable --now "$name.service"
    exit
fi
line="*/5 * * * * flock -n $root/runner.lock $root/start.sh >> $root/runner.log 2>&1"
{ crontab -l 2>/dev/null | grep -vF "$root/start.sh" || true; echo "$line"; } | crontab -
nohup flock -n "$root/runner.lock" "$root/start.sh" >> "$root/runner.log" 2>&1 &
echo "registered; the runner runs from the crontab of $(id -un), its log is $root/runner.log"
