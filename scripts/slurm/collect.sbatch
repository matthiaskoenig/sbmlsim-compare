#!/bin/bash
#SBATCH --job-name=sbmlsim-compare-collect
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --output=%x-%j.out
# The collection of a run as a job, so it waits for the jobs it collects.
#
# It is `collect.sh` with the arguments of the run, `--allow-partial` when the
# submission asked for it. It publishes into the run root and pushes nothing
# (see `collect.sh`). The scope is no argument of it: a run is checked against
# the `plan.tsv` its array ran and never against a fresh plan of a scope, so a
# run measured with other shards is collected as it was measured.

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
exec "$here/collect.sh" ${COLLECT_ARGUMENTS:-}
