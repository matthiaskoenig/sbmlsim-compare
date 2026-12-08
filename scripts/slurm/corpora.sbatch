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

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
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

key=${line%%$'\t'*}
arguments=${line#*$'\t'}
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

if [ -n "$SITE_MODULES" ]; then
    # shellcheck disable=SC1091
    . /etc/profile.d/modules.sh 2>/dev/null || true
    for one in $SITE_MODULES; do module load "$one"; done
fi

echo "== $(date -u +%FT%TZ) the unit $key of the task $index"
echo "SBMLSIM_COMPARE_CACHE=$SBMLSIM_COMPARE_CACHE"
mkdir -p "$out" "$SBMLSIM_AMICI_CACHE"
cd "$RUN/checkout/corpora"

# word splitting of the arguments of the plan is intended
# shellcheck disable=SC2086
exec uv run --no-sync python -m sbmlsim_compare $arguments --out "$out"
