#!/bin/bash
# Submit a complete run of sbmlsim-compare on a slurm cluster: one command.
#
#   scripts/slurm/submit.sh --site hu-hpc --scope full [--channels release develop]
#                           [--run-root DIR] [--run DIR] [--only JOB]
#                           [--shards CORPUS:GROUP=N] [--resume] [--dry-run]
#
# It makes a run root, writes the plan of the run into it, and submits the
# bootstrap, the job array of the corpora, the benchmark of the channels and a
# collection which waits for all of them. Every value which belongs to the
# cluster comes from the profile of the site (`sites/`), and every value which
# belongs to a measurement comes from `sbmlsim_compare.plan`.
#
#   --resume   the array keeps the units which have measurements and runs
#              the ones which are missing, e.g. after a unit failed
#   --only bootstrap|corpora|benchmark|fixtures|collect   submit one job alone
#   --run DIR    join the run of an earlier submission instead of making one,
#                which is how the steps of a run are submitted one at a time
#   --dry-run    print the `sbatch` command lines and submit nothing
#
# The scope `native-fixtures` has no units, and its run records the fixtures of
# the native paths instead of measuring the corpora.

set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source_checkout=$(cd -- "$here/../.." && pwd)

site=${SBMLSIM_COMPARE_SITE:-default}
scope=full
channels=(release develop)
only=
join=
resume=
dry=0
shards=()
run_root=

while [ $# -gt 0 ]; do
    case $1 in
        --site) site=${2:?--site takes the name of a site} ; shift ;;
        --scope) scope=${2:?--scope takes the name of a scope} ; shift ;;
        --run-root) run_root=${2:?--run-root takes a directory} ; shift ;;
        --run) join=${2:?--run takes the root of a run} ; shift ;;
        --only) only=${2:?--only takes the name of a job} ; shift ;;
        --resume) resume=1 ;;
        --dry-run) dry=1 ;;
        --channels)
            channels=()
            while [ $# -gt 1 ] && [[ $2 != --* ]]; do channels+=("$2"); shift; done
            ;;
        --shards)
            while [ $# -gt 1 ] && [[ $2 != --* ]]; do shards+=("$2"); shift; done
            ;;
        -h | --help) sed -n '2,22p' "$0"; exit 0 ;;
        *) echo "submit.sh: $1 is no argument of it; --help lists them." >&2; exit 2 ;;
    esac
    shift
done

# shellcheck source=site.sh
. "$here/site.sh" "$site"

: "${run_root:=$SITE_RUN_ROOT}"
if [ -n "$join" ]; then
    [ -d "$join" ] || {
        echo "submit.sh: $join is no run of this site; submit the bootstrap" \
            "first, or leave --run out to make a run." >&2
        exit 2
    }
    run=$(cd -- "$join" && pwd)
    run_root=$(dirname -- "$run")
else
    run=$run_root/$(date -u +%Y%m%dT%H%M%SZ)-$scope
fi

# the plan of the run: `lines` is what every task of the array reads its line
# of, `hours` the largest hint of its units
of_the_run() {
    "$SITE_PYTHON" - "$source_checkout" "$1" "$scope" "${@:2}" <<'PLAN'
import importlib.util
import sys

root, what, scope, *shards = sys.argv[1:]
specification = importlib.util.spec_from_file_location(
    "_plan", f"{root}/src/sbmlsim_compare/plan.py"
)
module = importlib.util.module_from_spec(specification)
# `dataclasses` with `slots=True` resolves the module of the class, so it must
# be in `sys.modules` before the module is executed
sys.modules["_plan"] = module
specification.loader.exec_module(module)
try:
    units = module.plan(scope, shards=module.parse_shards(shards) or None)
except ValueError as error:
    raise SystemExit(f"submit.sh: {error}")
if what == "hours":
    print(max((unit.hours for unit in units), default=1))
elif what == "cpus":
    print(max((unit.cpus for unit in units), default=module.CPUS))
elif what == "memory":
    print(max((unit.memory_gb for unit in units), default=module.MEMORY_GB))
else:
    print("\n".join(module.slurm_lines(units)))
PLAN
}

lines=$(of_the_run lines "${shards[@]+${shards[@]}}")
units=0
[ -z "$lines" ] || units=$(printf '%s\n' "$lines" | wc -l)
scale=${SITE_HOURS_SCALE:-1}
case $scale in
    *[!0-9]* | "")
        echo "submit.sh: SITE_HOURS_SCALE is $scale, which is no whole number;" \
            "the hours of a unit are multiplied by it." >&2
        exit 2
        ;;
esac
[ "$scale" -gt 0 ] || {
    echo "submit.sh: SITE_HOURS_SCALE is 0; a unit would get no time." >&2
    exit 2
}
hours=$(( $(of_the_run hours "${shards[@]+${shards[@]}}") * scale ))
# the hours of the benchmark job, which the site states: a job which runs into
# its limit loses every measurement it took
benchmark_hours=${SITE_BENCHMARK_HOURS:-12}
case $benchmark_hours in
    *[!0-9]* | "")
        echo "submit.sh: SITE_BENCHMARK_HOURS is $benchmark_hours, which is no" \
            "whole number of hours; the benchmark job is given that many." >&2
        exit 2
        ;;
esac
[ "$benchmark_hours" -gt 0 ] || {
    echo "submit.sh: SITE_BENCHMARK_HOURS is 0; the benchmark would get no" \
        "time." >&2
    exit 2
}
# the CPUs and the memory of a unit, which the plan states and a site replaces
cpus=${SITE_CPUS_PER_UNIT:-$(of_the_run cpus)}
memory=${SITE_MEMORY_PER_UNIT:-$(of_the_run memory)}

# A dry run writes nothing: it prints the submissions it would make, and a run
# root with a plan which no job ever runs is not one of them.
if [ "$dry" = 0 ]; then
    mkdir -p "$run"
    # a run which is joined keeps the channels of the submission which made it,
    # which is what its bootstrap built the checkouts for
    [ -n "$join" ] && [ -s "$run/channels.txt" ] ||
        printf '%s\n' "${channels[*]}" > "$run/channels.txt"
    read -r -a channels < "$run/channels.txt"
    if [ "$units" -gt 0 ]; then
        printf '%s\n' "$lines" > "$run/plan.tsv"
    fi
elif [ -n "$join" ] && [ -s "$run/channels.txt" ]; then
    read -r -a channels < "$run/channels.txt"
fi

# the flags every `sbatch` of the site gets
common=(--parsable)
[ -z "$SITE_ACCOUNT" ] || common+=("--account=$SITE_ACCOUNT")
[ -z "$SITE_QOS" ] || common+=("--qos=$SITE_QOS")
# word splitting of the extra flags of the site is intended
# shellcheck disable=SC2206
[ -z "$SITE_SBATCH_EXTRA" ] || common+=($SITE_SBATCH_EXTRA)

# `sbatch --export` separates its assignments with commas, so a value which
# carries a separator of its own goes into the run root, where `plan.tsv` and
# `source.json` already are, and the jobs read it from there
# a resumed run keeps the units which have measurements, so the array measures
# the ones which are missing (a unit which failed, a task which was evicted)
[ -z "${resume:-}" ] || environment_resume=("RESUME=1")

environment=(
    "HARNESS=$here"
    "RUN=$run"
    "RUN_ROOT=$run_root"
    "SOURCE=$source_checkout"
    "SBMLSIM_COMPARE_SITE=$site"
    "SCOPE=$scope"
    ${environment_resume[@]+"${environment_resume[@]}"}
)

# submit <name> <script> [flags...]: the job, or its command line for a dry run
submitted=()
submit() {
    local name=$1 script=$2
    shift 2
    local line=(sbatch "${common[@]}" "$@" "--export=ALL,$(
        IFS=,
        echo "${environment[*]}"
    )" "$script")
    if [ "$dry" != 0 ]; then
        printf '%s\n' "${line[*]}"
        submitted+=("<$name>")
        return 0
    fi
    local id
    id=$("${line[@]}")
    echo "submitted $name as $id"
    submitted+=("$id")
}

wanted() { [ -z "$only" ] || [ "$only" = "$1" ]; }
after() {
    local kind=$1 ids=()
    shift
    if [ -n "$only" ]; then return 0; fi
    for one in "$@"; do [ -z "$one" ] || ids+=("$one"); done
    [ "${#ids[@]}" -gt 0 ] || return 0
    printf -- '--dependency=%s:%s' "$kind" "$(IFS=:; echo "${ids[*]}")"
}

bootstrap=
if wanted bootstrap; then
    submit bootstrap "$here/bootstrap.sbatch" \
        ${SITE_PARTITION_CORPORA:+--partition=$SITE_PARTITION_CORPORA} \
        --cpus-per-task="$cpus" \
        --mem="${memory}G" \
        --time=08:00:00
    bootstrap=${submitted[-1]}
fi

# the array runs the units of the scope and the fixtures job replaces it for a
# scope which has none; `--only` asks for one job and gets it, so long as there
# is work for it
array=
if [ "$units" -gt 0 ] && wanted corpora; then
    submit corpora "$here/corpora.sbatch" \
        ${SITE_PARTITION_CORPORA:+--partition=$SITE_PARTITION_CORPORA} \
        --array="1-$units%${SITE_MAX_ARRAY_CONCURRENT:-8}" \
        --cpus-per-task="$cpus" \
        --mem="${memory}G" \
        --time="$(printf '%02d:00:00' "$hours")" \
        $(after afterok "$bootstrap")
    array=${submitted[-1]}
fi

fixtures=
if { [ "$units" -eq 0 ] || [ "$only" = fixtures ]; } && wanted fixtures; then
    submit fixtures "$here/fixtures.sbatch" \
        ${SITE_PARTITION_CORPORA:+--partition=$SITE_PARTITION_CORPORA} \
        --cpus-per-task="$cpus" \
        --mem="${memory}G" \
        --time=04:00:00 \
        $(after afterok "$bootstrap")
    fixtures=${submitted[-1]}
fi

benchmark=
if [ "${#channels[@]}" -gt 0 ] && [ "$units" -gt 0 ] && wanted benchmark; then
    node=()
    if [ "${SITE_BENCHMARK_WHOLE_NODE:-0}" != 0 ]; then
        # a whole node, which `OverSubscribe=NO` makes de facto exclusive for a
        # cluster which refuses `--exclusive`
        node+=("--cpus-per-task=${SITE_BENCHMARK_NODE_CPUS:?SITE_BENCHMARK_NODE_CPUS is the CPUs of a node}")
        node+=("--mem=${SITE_BENCHMARK_NODE_MEMORY:?SITE_BENCHMARK_NODE_MEMORY is the memory of a node}G")
    else
        node+=("--cpus-per-task=$(( ${SITE_BENCHMARK_SLOTS:-2} * ${SITE_BENCHMARK_CPUS_PER_SLOT:-8} * 2 ))")
    fi
    [ "${SITE_BENCHMARK_EXCLUSIVE:-0}" = 0 ] || node+=(--exclusive)
    submit benchmark "$here/benchmark.sbatch" \
        ${SITE_PARTITION_BENCHMARK:+--partition=$SITE_PARTITION_BENCHMARK} \
        "${node[@]}" \
        --time="$(printf '%02d:00:00' "$benchmark_hours")" \
        $(after afterok "$bootstrap")
    benchmark=${submitted[-1]}
fi

# the collection publishes the corpora and the benchmark of the plan of the
# run, so a scope without units, whose run records the fixtures alone, has
# nothing to collect and no `plan.tsv` to collect it from
if [ "$units" -gt 0 ] && wanted collect; then
    submit collect "$here/collect.sbatch" \
        ${SITE_PARTITION_CORPORA:+--partition=$SITE_PARTITION_CORPORA} \
        --cpus-per-task=4 --mem=16G --time=02:00:00 \
        $(after afterany "$array" "$fixtures" "$benchmark")
fi

if [ "${#submitted[@]}" -eq 0 ]; then
    echo "submit.sh: nothing was submitted; the scope $scope has no work for" \
        "${only:-any job}." >&2
fi

echo
echo "the run root is $run"
echo "the plan has $units units, the array runs ${SITE_MAX_ARRAY_CONCURRENT:-8} of them at once"
echo "the site is $SITE_NAME, the channels are ${channels[*]}"
[ "$dry" = 0 ] || echo "nothing was submitted, as --dry-run asked"
