#!/usr/bin/env bash
# The hook the runner of the benchmark machine runs before every job (ACTIONS_RUNNER_HOOK_JOB_STARTED
# of its `.env`, written by setup.sh). It refuses every job but one of the workflow `benchmark` of
# the branch `develop` of the repository, started by its schedule or by hand (workflow_dispatch),
# so the machine runs reviewed code only: a pull request, also one of a fork whose workflow names
# the label of the runner, a push of a branch and every other event fail here, before a step of
# theirs runs. The hook is a file of the machine and no part of a workflow, which cannot change it.
set -euo pipefail

repository=matthiaskoenig/sbmlsim-compare
workflow="$repository/.github/workflows/benchmark.yml@refs/heads/develop"
reasons=()
[ "${GITHUB_REPOSITORY:-}" = "$repository" ] || reasons+=("the repository is '${GITHUB_REPOSITORY:-}'")
[ "${GITHUB_REF:-}" = refs/heads/develop ] || reasons+=("the ref is '${GITHUB_REF:-}'")
[ "${GITHUB_WORKFLOW_REF:-}" = "$workflow" ] || reasons+=("the workflow is '${GITHUB_WORKFLOW_REF:-}'")
case "${GITHUB_EVENT_NAME:-}" in
    schedule | workflow_dispatch) ;;
    *) reasons+=("the event is '${GITHUB_EVENT_NAME:-}'") ;;
esac
if [ ${#reasons[@]} -gt 0 ]; then
    printf 'refused by the hook of the benchmark machine: %s\n' "$(IFS=';'; echo "${reasons[*]}")" >&2
    exit 1
fi
echo "the hook of the benchmark machine admits ${GITHUB_WORKFLOW_REF} (${GITHUB_EVENT_NAME})"
