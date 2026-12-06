#!/usr/bin/env bash
# The machine-installed hook admits only manual dispatches of the reviewed develop
# workflow for this runner profile. Corpus slots also restrict the job identifier.
set -euo pipefail

repository=matthiaskoenig/sbmlsim-compare
root=$(dirname "${BASH_SOURCE[0]}")
profile=$(cat "$root/profile" 2>/dev/null || echo benchmark)
reasons=()
case $profile in
    benchmark) file=benchmark ;;
    corpus-[0-7])
        case ${GITHUB_WORKFLOW_REF:-} in
            "$repository/.github/workflows/native-release-fixtures.yml@refs/heads/develop")
                # This one-off workflow checks out the separately reviewed producer.
                # Admit only its original reviewed revision and fixture job.
                file=native-release-fixtures
                [ "${GITHUB_JOB:-}" = fixtures ] || reasons+=("untrusted fixture job")
                [ "${GITHUB_SHA:-}" = 8ea8a0be63947f41385f00a5694cc36bfd0b4882 ] || reasons+=("unreviewed fixture revision") ;;
            *)
                file=corpora
                case ${GITHUB_JOB:-} in corpus|native) ;; *) reasons+=("untrusted corpus job") ;; esac ;;
        esac ;;
    *) echo "Invalid runner profile" >&2; exit 1 ;;
esac
workflow="$repository/.github/workflows/$file.yml@refs/heads/develop"
[ "${GITHUB_REPOSITORY:-}" = "$repository" ] || reasons+=("the repository is '${GITHUB_REPOSITORY:-}'")
[ "${GITHUB_REF:-}" = refs/heads/develop ] || reasons+=("the ref is '${GITHUB_REF:-}'")
[ "${GITHUB_WORKFLOW_REF:-}" = "$workflow" ] || reasons+=("the workflow is '${GITHUB_WORKFLOW_REF:-}'")
case "${GITHUB_EVENT_NAME:-}" in
    workflow_dispatch) ;;
    *) reasons+=("the event is '${GITHUB_EVENT_NAME:-}'") ;;
esac
if [ ${#reasons[@]} -gt 0 ]; then
    printf 'refused by the hook of the benchmark machine: %s\n' "$(IFS=';'; echo "${reasons[*]}")" >&2
    exit 1
fi
echo "the hook of the benchmark machine admits ${GITHUB_WORKFLOW_REF} (${GITHUB_EVENT_NAME})"
