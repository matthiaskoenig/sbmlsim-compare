#!/bin/bash
# Collect a complete run: check its coverage, check it against the baselines
# and publish it into a clone of the branch `results`.
#
#   scripts/slurm/collect.sh [--run DIR] [--site SITE] [--allow-partial]
#                            [--push] [--results DIR]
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

# the run and the site may be arguments, so the collection runs on a login node
# without the variables a job has; they are read before the site is resolved
arguments=()
while [ $# -gt 0 ]; do
    case $1 in
        --run) RUN=${2:?--run takes the root of a run}; shift ;;
        --site) SBMLSIM_COMPARE_SITE=${2:?--site takes the name of a site}; shift ;;
        *) arguments+=("$1") ;;
    esac
    shift
done
set -- ${arguments[@]+"${arguments[@]}"}

# shellcheck source=site.sh
. "$here/site.sh" "${SBMLSIM_COMPARE_SITE:-}"

: "${RUN:?RUN is the root of the run, or --run}"
: "${RUN_ROOT:=$RUN}"
: "${CHECKOUT:=$RUN/checkout/corpora}"
: "${RESULTS:=$RUN/results}"
: "${RESULTS_URL:=https://github.com/matthiaskoenig/sbmlsim-compare.git}"

allow_partial=0
push=0
while [ $# -gt 0 ]; do
    case $1 in
        --allow-partial) allow_partial=1 ;;
        --push) push=1 ;;
        --results) RESULTS=${2:?--results takes a directory}; shift ;;
        -h | --help) sed -n '2,26p' "$0"; exit 0 ;;
        *) echo "collect.sh: $1 is no argument of it." >&2; exit 2 ;;
    esac
    shift
done

export UV_CACHE_DIR=$RUN_ROOT/cache/uv
export UV_PYTHON_INSTALL_DIR=$RUN_ROOT/tools/python
export PATH=$RUN_ROOT/tools:$PATH

step() { echo "== $(date -u +%FT%TZ) $*"; }

# The units of the run against the ones which have measurements. The plan of
# the run is the file the array ran, `$RUN/plan.tsv`, and never a fresh plan of
# the scope: a run measured with other shards (`submit.sh --shards`) is checked
# and published as it was measured. Every line carries the key of its unit (the
# name of its out), its corpus, the engines whose agreement is checked
# afterwards, which is the group of the unit and not every engine it measured
# (`core` is measured in three groups of every corpus and checked in one of
# them), and its shard.
plan=$RUN/plan.tsv
[ -d "$CHECKOUT" ] || {
    echo "collect.sh: the run $RUN has no checkout in $CHECKOUT; its bootstrap" \
        "did not finish, or its run root is another one." >&2
    exit 2
}
[ -r "$plan" ] || {
    echo "collect.sh: the run $RUN has no plan.tsv; it was not submitted by" \
        "submit.sh, or its run root is another one." >&2
    exit 2
}

plan_units=()
missing=()
measured=()
checks=()
while IFS= read -r line; do
    [ -n "$line" ] || continue
    key=$(printf '%s\n' "$line" | cut -f1)
    fields=$(printf '%s\n' "$line" | cut -f2-4)
    plan_units+=("$key")
    if [ -n "$(find "$RUN/measurements/$key" -name '*.json' -print -quit 2>/dev/null)" ]; then
        measured+=("$RUN/measurements/$key")
        checks+=("$key"$'\t'"$fields")
    else
        missing+=("$key")
    fi
done < "$plan"

cd "$CHECKOUT"

if [ "${#missing[@]}" -gt 0 ]; then
    echo "collect.sh: ${#missing[@]} of the ${#plan_units[@]} units of the run" \
        "have no measurements: ${missing[*]}" >&2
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
# a collection by hand is a run of its own: `publish` removes the directory of
# a run it publishes again, so two of them on one day must not share a name
run_id=${SLURM_JOB_ID:-$(date -u +%H%M%SZ)}
node=${SLURMD_NODENAME:-$(uname -n)}
held="The run held the whole node"
[ "${SITE_BENCHMARK_WHOLE_NODE:-0}" != 0 ] || held="The run shared the node"

# Every measured unit against the baselines, the way a job of the workflow
# checks its own row: a unit which measures a whole corpus with `--full` and
# `--corpus`, so a model the run lost is a difference, and a shard without
# them, since `--full` of a shard reports every model of the corpus the shard
# does not measure. The shards of a corpus and group are then checked once
# together with `--full`, as the job `shards` of the workflow does, which is
# the check that finds a lost or half measured shard.
step "every measured unit against the baselines"
differences=()
declare -A shard_groups=()
for check in "${checks[@]}"; do
    IFS=$'\t' read -r key corpus checked shard <<< "$check"
    [ -n "$checked" ] || continue
    full=(--full --corpus "$corpus")
    if [ -n "$shard" ]; then
        full=()
        shard_groups["$corpus"$'\t'"$checked"]+=" $RUN/measurements/$key"
    fi
    # word splitting of the engines of the group is intended
    # shellcheck disable=SC2086
    uv run --no-sync python -m sbmlsim_compare baseline "$RUN/measurements/$key" \
        --check ${full[@]+"${full[@]}"} --engines $checked ||
        differences+=("$key")
done
for group in "${!shard_groups[@]}"; do
    IFS=$'\t' read -r corpus checked <<< "$group"
    step "the shards of $checked on $corpus together"
    # `baseline` reads one directory, as the job `shards` of the workflow gives
    # it one which holds the downloaded artifacts of the eight shards. The
    # shards of a run are outs of their own, so they are gathered into one
    # directory of hard links (a copy where the filesystem makes none, and
    # never a symbolic link, which the walk of `rglob` does not follow).
    together=$RUN/checks/$corpus-${checked// /-}
    rm -rf "$together"
    mkdir -p "$together"
    # word splitting of the directories of the shards is intended
    # shellcheck disable=SC2086
    for out in ${shard_groups[$group]}; do
        cp -al "$out" "$together/$(basename -- "$out")" 2>/dev/null ||
            cp -a "$out" "$together/$(basename -- "$out")"
    done
    # word splitting of the engines of the group is intended
    # shellcheck disable=SC2086
    uv run --no-sync python -m sbmlsim_compare baseline "$together" \
        --check --full --corpus "$corpus" --engines $checked ||
        differences+=("the shards of $checked on $corpus")
done
if [ "${#differences[@]}" -gt 0 ]; then
    echo "collect.sh: ${#differences[@]} checks differ from the baselines:" \
        "${differences[*]}." >&2
    if [ "$allow_partial" = 0 ]; then
        echo "collect.sh: nothing was published; read the report and the" \
            "differences, and pass --allow-partial to publish anyway." >&2
        exit 1
    fi
    step "publishing with the differences, as --allow-partial asked"
fi

step "the report of the run"
uv run --no-sync python -m sbmlsim_compare report "$RUN/measurements" --out "$RUN/report.md"

if [ ! -d "$RESULTS/.git" ]; then
    step "a read-only clone of the branch results into $RESULTS"
    git clone --quiet --depth 1 --branch results "$RESULTS_URL" "$RESULTS"
fi

# The note says how the measurements of its own kind were produced, since that
# is what a reader of the dashboard judges their comparability by, and the two
# kinds of a run are produced differently: the corpora by the tasks of the
# array, which are allocated their CPUs and share the nodes of the partition
# with each other and with other jobs, and the benchmark by the slots of one
# held node. Neither note names the node of the collection, which measured
# nothing.
run_of="The run $run_id of the site $SITE_NAME, measured with slurm."
corpora_note="$run_of The ${#measured[@]} units of the run measured as the\
 tasks of a job array of ${#plan_units[@]} tasks, every one allocated\
 ${SITE_CPUS_PER_UNIT:-16} CPUs and ${SITE_MEMORY_PER_UNIT:-64} GB, at most\
 ${SITE_MAX_ARRAY_CONCURRENT:-1} of them at once; the tasks share the nodes of\
 the partition ${SITE_PARTITION:-standard} with each other and with the other\
 jobs of the cluster, so the wall clock of a unit is measured under the load of\
 its node."
benchmark_note="$run_of $held of the partition\
 ${SITE_BENCHMARK_PARTITION:-${SITE_PARTITION:-standard}}, and\
 ${SITE_BENCHMARK_SLOTS:-1} slots of ${SITE_BENCHMARK_CPUS_PER_SLOT:-8} CPUs,\
 each pinned to CPUs of its own, measured at the same time, one per channel."

if [ "${#measured[@]}" -gt 0 ]; then
    step "the corpora of the run"
    uv run --no-sync python -m sbmlsim_compare publish "${measured[@]}" \
        --out "$RESULTS" --run "$run_id" --commit "$commit" --trigger slurm \
        --kind corpora --timings-note "$corpora_note"
fi

for channel in "${channels[@]}"; do
    step "the benchmark channel $channel"
    uv run --no-sync python -m sbmlsim_compare publish \
        "$RUN/benchmark-$channel/benchmark" "$RUN/benchmark-$channel/native" \
        --out "$RESULTS" --run "$run_id-$channel" --commit "$commit" --trigger slurm \
        --kind benchmark --channel "$channel" --timings-note "$benchmark_note"
done

step "the published results in $RESULTS"
git -C "$RESULTS" add --all
# a commit which fails wrote nothing, which is no published run
git -C "$RESULTS" -c user.name="sbmlsim-compare" -c user.email="noreply@example.invalid" \
    commit --quiet -m "Results of the run $run_id of the site $SITE_NAME" || {
    echo "collect.sh: the results of the run are in $RESULTS and nothing was" \
        "committed; the publish wrote no change." >&2
    exit 1
}

if [ "$push" = 0 ]; then
    step "nothing was pushed; bring $RESULTS back and push from a workstation"
else
    step "pushing the published results"
    git -C "$RESULTS" push origin HEAD:results
fi
