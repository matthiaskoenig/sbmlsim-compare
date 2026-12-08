#!/bin/bash
#SBATCH --job-name=sbmlsim-compare-collect
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --output=%x-%j.out
# The collection of a run as a job, so it waits for the jobs it collects.
#
# It is `collect.sh` with the arguments of the run: the scope the submission
# planned, and `--allow-partial` when the submission asked for it. It publishes
# into the run root and pushes nothing (see `collect.sh`).

set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec "$here/collect.sh" --scope "${SCOPE:-full}" ${COLLECT_ARGUMENTS:-}
