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
  _site_documented=$(grep -oE '^SITE_[A-Z0-9_]+' "$_site_default" | sort -u)
  _site_keys=$(grep -oE '^SITE_[A-Z0-9_]+' "$_site_profile" | sort -u)
  _site_measurement=$(echo "$_site_keys" | grep -E '^SITE_(WORKERS|TIMEOUT)$' || true)
  if [ -n "$_site_measurement" ]; then
    echo "site.sh: $_site_profile sets $(echo "$_site_measurement" | tr '\n' ' ')," \
      "which no profile may: the workers of a measurement and the seconds a" \
      "model may take belong to sbmlsim_compare.plan, so a timing of one site" \
      "is comparable with a timing of another." >&2
    exit 2
  fi
  _site_unknown=$(comm -23 <(echo "$_site_keys") <(echo "$_site_documented"))
  if [ -n "$_site_unknown" ]; then
    echo "site.sh: $_site_profile sets $(echo "$_site_unknown" | tr '\n' ' ')," \
      "which sites/default.env does not document; a key of a profile must be" \
      "one of its keys, so a misspelled one is not silently ignored." >&2
    exit 2
  fi
  set -a
  # shellcheck disable=SC1090
  . "$_site_profile"
  set +a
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

unset _site_directory _site_default _site_name _site_profile
unset _site_documented _site_keys _site_measurement _site_unknown
unset _site_given _site_line _site_key
