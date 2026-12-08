#!/bin/bash
#SBATCH --job-name=sbmlsim-compare-corpora
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --output=%x-%A_%a.out
# One work unit of a corpus of a complete run, as a task of a slurm job array.
#
# The task reads its line of `$RUN/plan.tsv`, which `submit.sh` wrote from
# `sbmlsim_compare.plan`, and runs the arguments of its unit into an out of its
# own, so no two tasks of the array race. The workers and the timeout come from
# the plan and not from the allocation: they are measurement relevant, and the
# allocation is larger than the workers so the engines have room for their own
# threads.
#
#   sbatch --array=1-22%22 scripts/slurm/corpora.sbatch
#
# By variables, which `submit.sh` sets:
#
#   RUN        the root of this run, which holds `plan.tsv` and the checkout
#   RUN_ROOT   the root of the runs of the site, whose `cache` every job shares
#   RESUME     skip a unit whose out already holds measurements

set -euo pipefail

# Slurm copies a batch script into the spool directory of the job and runs
# that copy, so `BASH_SOURCE` of a job names a file with nothing beside it:
# `HARNESS`, which `submit.sh` exports, is the directory of the harness. A
# script run by hand finds it beside itself.
here=${HARNESS:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)}
if [ ! -r "$here/site.sh" ]; then
    echo "$(basename -- "$0"): the harness is not at $here. Submit with" \
        "submit.sh, which exports HARNESS, or set HARNESS to the directory" \
        "of scripts/slurm." >&2
    exit 2
fi
# shellcheck source=site.sh
. "$here/site.sh" "${SBMLSIM_COMPARE_SITE:-}"

: "${RUN:?RUN is the root of the run, which holds plan.tsv}"
: "${RUN_ROOT:=$RUN}"
index=${SLURM_ARRAY_TASK_ID:-}
if [ -z "$index" ]; then
    echo "corpora.sbatch: SLURM_ARRAY_TASK_ID is not set; it runs as a task of a job array." >&2
    exit 2
fi

plan=$RUN/plan.tsv
if [ ! -f "$plan" ]; then
    echo "corpora.sbatch: $plan is no file; submit.sh writes it before the array." >&2
    exit 2
fi

line=$(sed -n "${index}p" "$plan")
if [ -z "$line" ]; then
    echo "corpora.sbatch: the plan $plan has no task $index, only" \
        "$(wc -l < "$plan") of them; the plan changed after the array was submitted." >&2
    exit 2
fi

# The fields of a line of the plan: the key, the corpus, the checked group and
# the shard, which the collection reads, and from the fifth on the arguments
# which measure the unit. `cut` reads them exactly: a `read` with a tab in
# `IFS` collapses a run of tabs, and the shard of a unit which measures a whole
# corpus is empty.
key=$(printf '%s\n' "$line" | cut -f1)
mapfile -t arguments < <(printf '%s\n' "$line" | cut -f5- | tr '\t' '\n')
out=$RUN/measurements/$key

if [ -n "${RESUME:-}" ] && [ -n "$(find "$out" -name '*.json' -print -quit 2>/dev/null)" ]; then
    echo "== $key is measured already, in $out"
    exit 0
fi

export SBMLSIM_COMPARE_CACHE=$RUN_ROOT/cache/corpora
export UV_CACHE_DIR=$RUN_ROOT/cache/uv
export UV_PYTHON_INSTALL_DIR=$RUN_ROOT/tools/python
export PATH=$RUN_ROOT/tools:$PATH
export SBMLSIM_AMICI_CACHE=$RUN_ROOT/cache/amici/$key

echo "== $(date -u +%FT%TZ) the unit $key of the task $index"
echo "SBMLSIM_COMPARE_CACHE=$SBMLSIM_COMPARE_CACHE"
mkdir -p "$out" "$SBMLSIM_AMICI_CACHE"
cd "$RUN/checkout/corpora"

with_attempts "the unit $key" \
    uv run --no-sync python -m sbmlsim_compare "${arguments[@]}" --out "$out"
