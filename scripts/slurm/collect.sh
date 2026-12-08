#!/bin/bash
# Collect a complete run: check its coverage, check it against the baselines
# and publish it into a clone of the branch `results`.
#
#   scripts/slurm/collect.sh [--allow-partial] [--push] [--scope SCOPE]
#
# It runs on a login node after the jobs of a run are done, and it pushes
# nothing: the clone is read-only and the commit stays in the run root, so no
# credential of the published results is ever needed on the cluster. Bring the
# run root back and push from a workstation, or pass `--push` where a
# credential is in place.
#
# A run whose units have no measurements is not published, naming them;
# `--allow-partial` publishes what there is, for a run whose missing units are
# known. A benchmark channel which did not finish is a job to submit again, and
# the corpora of the same run are published without it.
#
# By variables, which `submit.sh` sets:
#
#   RUN        the root of this run
#   RUN_ROOT   the root of the runs of the site
#   CHANNELS   the benchmark channels of the run, the measured ones without
#   RESULTS    the clone of the branch `results`, `$RUN/results` without
#   RESULTS_URL   where it is cloned from

set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=site.sh
. "$here/site.sh" "${SBMLSIM_COMPARE_SITE:-}"

: "${RUN:?RUN is the root of the run}"
: "${RUN_ROOT:=$RUN}"
: "${CHECKOUT:=$RUN/checkout/corpora}"
: "${RESULTS:=$RUN/results}"
: "${RESULTS_URL:=https://github.com/matthiaskoenig/sbmlsim-compare.git}"
: "${SCOPE:=full}"

allow_partial=0
push=0
while [ $# -gt 0 ]; do
    case $1 in
        --allow-partial) allow_partial=1 ;;
        --push) push=1 ;;
        --scope) SCOPE=$2; shift ;;
        --results) RESULTS=$2; shift ;;
        -h | --help) sed -n '2,24p' "$0"; exit 0 ;;
        *) echo "collect.sh: $1 is no argument of it." >&2; exit 2 ;;
    esac
    shift
done

export UV_CACHE_DIR=$RUN_ROOT/cache/uv
export UV_PYTHON_INSTALL_DIR=$RUN_ROOT/tools/python
export PATH=$RUN_ROOT/tools:$PATH

step() { echo "== $(date -u +%FT%TZ) $*"; }

cd "$CHECKOUT"

# the units the plan expects against the ones which have measurements; the
# first field of a line of the plan is the key of its unit, which is also the
# name of its out
expected=$(uv run --no-sync python -m sbmlsim_compare plan "$SCOPE" --format slurm | cut -f1)

missing=()
measured=()
for key in $expected; do
    if [ -n "$(find "$RUN/measurements/$key" -name '*.json' -print -quit 2>/dev/null)" ]; then
        measured+=("$RUN/measurements/$key")
    else
        missing+=("$key")
    fi
done

if [ "${#missing[@]}" -gt 0 ]; then
    echo "collect.sh: ${#missing[@]} of the units of the scope $SCOPE have no" \
        "measurements: ${missing[*]}" >&2
    if [ "$allow_partial" = 0 ]; then
        echo "collect.sh: nothing was published; submit the array again with" \
            "--resume, or pass --allow-partial to publish what there is." >&2
        exit 1
    fi
    step "publishing without them, as --allow-partial asked"
fi
step "${#measured[@]} measured units and ${#missing[@]} missing"

# the channels of the benchmark which were measured
channels=()
channels_of_the_run=${CHANNELS:-$(cat "$RUN/channels.txt" 2>/dev/null || echo "release develop")}
for channel in $channels_of_the_run; do
    if [ -n "$(find "$RUN/benchmark-$channel" -name '*.json' -print -quit 2>/dev/null)" ]; then
        channels+=("$channel")
    fi
done

commit=$("$SITE_PYTHON" -c '
import json, sys

with open(sys.argv[1]) as file:
    source = json.load(file)
print(source["commit"] + (" with changes" if source.get("dirty") else ""))
' "$RUN/source.json")
run_id=${SLURM_JOB_ID:-0}
node=${SLURMD_NODENAME:-$(uname -n)}
held="The run held the whole node"
[ "${SITE_BENCHMARK_WHOLE_NODE:-0}" != 0 ] || held="The run shared the node"

step "the measurements against the baselines"
uv run --no-sync python -m sbmlsim_compare baseline "$RUN/measurements" --check --full ||
    echo "collect.sh: the baselines differ; read the report before publishing." >&2

step "the report of the run"
uv run --no-sync python -m sbmlsim_compare report "$RUN/measurements" --out "$RUN/report.md"

if [ ! -d "$RESULTS/.git" ]; then
    step "a read-only clone of the branch results into $RESULTS"
    git clone --quiet --depth 1 --branch results "$RESULTS_URL" "$RESULTS"
fi

note="The run $run_id of the site $SITE_NAME, measured with slurm on the node $node."
if [ "${#channels[@]}" -gt 0 ]; then
    note="$note $held, and ${SITE_BENCHMARK_SLOTS:-1} slots of \
${SITE_BENCHMARK_CPUS_PER_SLOT:-8} CPUs measured at the same time, one per channel."
fi

if [ "${#measured[@]}" -gt 0 ]; then
    step "the corpora of the run"
    uv run --no-sync python -m sbmlsim_compare publish "${measured[@]}" \
        --out "$RESULTS" --run "$run_id" --commit "$commit" --trigger slurm \
        --kind corpora --timings-note "$note"
fi

for channel in "${channels[@]}"; do
    step "the benchmark channel $channel"
    uv run --no-sync python -m sbmlsim_compare publish \
        "$RUN/benchmark-$channel/benchmark" "$RUN/benchmark-$channel/native" \
        --out "$RESULTS" --run "$run_id-$channel" --commit "$commit" --trigger slurm \
        --kind benchmark --channel "$channel" --timings-note "$note"
done

step "the published results in $RESULTS"
git -C "$RESULTS" add --all
git -C "$RESULTS" -c user.name="sbmlsim-compare" -c user.email="noreply@example.invalid" \
    commit --quiet -m "Results of the run $run_id of the site $SITE_NAME" || true

if [ "$push" = 0 ]; then
    step "nothing was pushed; bring $RESULTS back and push from a workstation"
else
    step "pushing the published results"
    git -C "$RESULTS" push origin HEAD:results
fi
