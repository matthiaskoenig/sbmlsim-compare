# shellcheck shell=bash
# Resolve the profile of a slurm site and export its keys.
#
# Sourced, never run: `. scripts/slurm/site.sh [NAME]`, where NAME is a site
# of `sites/` or the path of a profile elsewhere, and defaults to
# `$SBMLSIM_COMPARE_SITE` and then to `default`. Every `SITE_*` key of
# `sites/default.env` is exported, with the profile of the site over it.
#
# A name which names no profile, a key which `default.env` does not document
# and a key which would change a measurement end the calling script with the
# exit code 2: the harness must not run with a profile it did not understand.

_site_directory=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
_site_default=$_site_directory/sites/default.env
_site_name=${1:-${SBMLSIM_COMPARE_SITE:-default}}
_site_name=${_site_name:-default}

case $_site_name in
  */* | *.env) _site_profile=$_site_name ;;
  *) _site_profile=$_site_directory/sites/$_site_name.env ;;
esac

_site_given=
_site_leave() { [ -z "$_site_given" ] || rm -f "$_site_given"; }

if [ ! -f "$_site_profile" ]; then
  echo "site.sh: $_site_name is no site: $_site_profile is no file." >&2
  echo "site.sh: the sites of this checkout are" \
    "$(cd -- "$_site_directory/sites" && echo *.env | sed 's/\.env//g')." >&2
  exit 2
fi

# a key which the caller set in the environment is an override of this
# submission and wins over both files: the defaults are the floor, the profile
# describes the site, and the environment is what the operator asked for now
_site_given=$(mktemp)
while IFS= read -r _site_line; do
    case $_site_line in SITE_*) printf '%s\n' "$_site_line" >> "$_site_given" ;; esac
done < <(env)

set -a
# shellcheck source=sites/default.env
. "$_site_default"
set +a

if [ "$_site_profile" != "$_site_default" ]; then
  # every form `set -a` sets a key in: flush left, indented and exported, so a
  # typo is checked whichever way the profile writes it
  _site_documented=$(grep -oE '^[[:space:]]*(export[[:space:]]+)?SITE_[A-Z0-9_]+' \
    "$_site_default" | grep -oE 'SITE_[A-Z0-9_]+' | sort -u)
  _site_keys=$(grep -oE '^[[:space:]]*(export[[:space:]]+)?SITE_[A-Z0-9_]+' \
    "$_site_profile" | grep -oE 'SITE_[A-Z0-9_]+' | sort -u)
  _site_measurement=$(echo "$_site_keys" | grep -E '^SITE_(WORKERS|TIMEOUT)$' || true)
  if [ -n "$_site_measurement" ]; then
    echo "site.sh: $_site_profile sets $(echo "$_site_measurement" | tr '\n' ' ')," \
      "which no profile may: the workers of a measurement and the seconds a" \
      "model may take belong to sbmlsim_compare.plan, so a timing of one site" \
      "is comparable with a timing of another." >&2
    _site_leave
    exit 2
  fi
  _site_unknown=$(comm -23 <(echo "$_site_keys") <(echo "$_site_documented"))
  if [ -n "$_site_unknown" ]; then
    echo "site.sh: $_site_profile sets $(echo "$_site_unknown" | tr '\n' ' ')," \
      "which is no key of a site: sites/default.env does not document it, and" \
      "a misspelled key would silently keep the default." >&2
    rm -f "$_site_given"
    exit 2
  fi
  set -a
  # shellcheck disable=SC1090
  . "$_site_profile"
  set +a
fi

# A key of the environment is an override of this submission, and is checked
# the same way: a typo there would keep the default just as silently. The
# defaults are read from the file and not from the environment, which already
# carries them when a job inherits the environment of a submission.
_site_documented=$(grep -oE '^[[:space:]]*(export[[:space:]]+)?SITE_[A-Z0-9_]+' \
  "$_site_default" | grep -oE 'SITE_[A-Z0-9_]+' | sort -u)
_site_given_keys=$(sed -n 's/^\(SITE_[A-Z0-9_]*\)=.*/\1/p' "$_site_given" | sort -u)
_site_unknown=$(comm -23 <(echo "$_site_given_keys") <(echo "$_site_documented"))
if [ -n "$_site_unknown" ]; then
  echo "site.sh: the environment sets $(echo "$_site_unknown" | tr '\n' ' ')," \
    "which is no key of a site: sites/default.env does not document it, and" \
    "a misspelled key would silently keep the default." >&2
  rm -f "$_site_given"
  exit 2
fi

while IFS= read -r _site_line; do
    _site_key=${_site_line%%=*}
    export "$_site_key=${_site_line#*=}"
done < "$_site_given"
rm -f "$_site_given"

# the run root is a template of the profile; `$USER` and `$HOME` are expanded
# in it and nothing else is, so a profile cannot run a command through it
# `${USER:-}` and not `$USER`: a batch job is started with the environment the
# scheduler gives it, which need not name either, and every script of the
# harness runs under `set -u`
SITE_RUN_ROOT=${SITE_RUN_ROOT//\$USER/${USER:-}}
SITE_RUN_ROOT=${SITE_RUN_ROOT//\$HOME/${HOME:-}}
SITE_RUN_ROOT=${SITE_RUN_ROOT//\$\{USER\}/${USER:-}}
SITE_RUN_ROOT=${SITE_RUN_ROOT//\$\{HOME\}/${HOME:-}}
export SITE_RUN_ROOT

# the modules of the site, loaded here because every script of the harness
# sources this file: the system python of a cluster may be far older than the
# harness needs (hu-hpc has 3.6), and `submit.sh` runs python right after
# resolving the site. A shell which has no module system loads nothing.
if [ -n "${SITE_MODULES:-}" ]; then
    if ! type module > /dev/null 2>&1; then
        # shellcheck disable=SC1091
        . /etc/profile.d/modules.sh 2> /dev/null ||
            . /etc/profile.d/lmod.sh 2> /dev/null || true
    fi
    if type module > /dev/null 2>&1; then
        for _site_module in $SITE_MODULES; do module load "$_site_module"; done
    else
        echo "site.sh: the site $SITE_NAME asks for the modules" \
            "$SITE_MODULES, and this shell has no module command." >&2
    fi
    unset _site_module
fi

# The interpreter the scripts of the harness run on. The plan module needs
# python 3.10 or newer, and the login node of a cluster may be much older than
# its compute nodes (hu-hpc has 3.6 there, and its python modules resolve only
# on a compute node), so it is resolved rather than assumed. A value the caller
# or the profile gave is kept as it is.
# the python of the run root first: the bootstrap of a site installs uv and a
# python into it as its first step, so every job after it has one whatever the
# host carries, and the project is never built against the python of a module
if [ -z "${SITE_PYTHON:-}" ] && [ -x "$SITE_RUN_ROOT/tools/uv" ]; then
    SITE_PYTHON=$("$SITE_RUN_ROOT/tools/uv" python find '>=3.10' 2> /dev/null || true)
fi
if [ -z "${SITE_PYTHON:-}" ]; then
    for _site_candidate in python3 python3.15 python3.14 python3.13 python3.12 \
        python3.11 python3.10; do
        if "$_site_candidate" -c 'import sys; raise SystemExit(
            0 if sys.version_info >= (3, 10) else 1)' > /dev/null 2>&1; then
            SITE_PYTHON=$_site_candidate
            break
        fi
    done
fi
if [ -z "${SITE_PYTHON:-}" ] && command -v uv > /dev/null 2>&1; then
    SITE_PYTHON=$(uv python find '>=3.10' 2> /dev/null || true)
fi
if [ -z "${SITE_PYTHON:-}" ]; then
    # the bootstrap installs one as its first step, so it may run before there
    # is one; every other script needs it now
    if [ -n "${SITE_PYTHON_OPTIONAL:-}" ]; then
        echo "site.sh: this host has no python 3.10 or newer yet; the caller" \
            "said it installs one itself." >&2
    else
        echo "site.sh: the harness needs python 3.10 or newer and this host" \
            "has none ($(python3 -V 2>&1 || echo "no python3")). Install one" \
            "with \`uv python install 3.14\`, or set SITE_PYTHON to an" \
            "interpreter." >&2
        return 2 2> /dev/null || exit 2
    fi
fi
export SITE_PYTHON
unset _site_candidate

# `with_attempts <what> <command...>` runs a command and runs it again when it
# failed, up to `SITE_UNIT_ATTEMPTS` times, and answers with the code of its
# last attempt. A site removes the POSIX semaphores of the user while a job
# runs (systemd `RemoveIPC`, which is at its default `yes` on hu-hpc): the
# semaphores of a running unit vanish when another job of the user on the node
# ends, its worker pool dies at its startup with `BrokenProcessPool`, and the
# unit fails after seconds. The wipe is transient, so the attempt after it
# measures; the settings of an attempt are the ones of the plan, so a
# measurement does not depend on which attempt produced it.
with_attempts() {
    local what=$1
    shift
    local attempts=${SITE_UNIT_ATTEMPTS:-1} attempt=1 code=0
    while :; do
        echo "== $(date -u +%FT%TZ) $what, attempt $attempt of $attempts"
        "$@" && return 0
        code=$?
        [ "$attempt" -lt "$attempts" ] || break
        echo "== $what failed with $code; it is attempted again" >&2
        attempt=$((attempt + 1))
    done
    return "$code"
}

# The jobs of a site share the cache of uv, and a job waits for the lock of
# an entry another job builds: the build of sbmlsim-core from git takes longer
# than the 300 s uv waits by default, so the bootstraps of two runs submitted
# together failed on it (20261212T094127Z-full). A job waits as long as a
# build of the cache may take.
export UV_LOCK_TIMEOUT=${UV_LOCK_TIMEOUT:-7200}

unset _site_directory _site_default _site_name _site_profile
unset _site_documented _site_keys _site_measurement _site_unknown
unset _site_given _site_line _site_key
