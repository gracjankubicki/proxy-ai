#!/usr/bin/env bash

set -Eeuo pipefail

# Focused harness for scripts/candidate-smoke-cleanup.sh. The fake Docker
# function is local to each subshell, so this test never contacts Docker.

script_dir=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
helper="$script_dir/candidate-smoke-cleanup.sh"

[[ -f "$helper" ]] || {
  printf 'missing cleanup helper: %s\n' "$helper" >&2
  exit 1
}

temp_root=$(CDPATH= cd -- "$(mktemp -d "${TMPDIR:-/tmp}/candidate-cleanup-harness.XXXXXX")" && pwd -P)
cleanup_harness() {
  rm -rf -- "$temp_root"
}
trap cleanup_harness EXIT HUP INT TERM

passed=0
failed=0

run_case() {
  local label=$1
  local scenario=$2
  local primary_rc=$3
  local expected_rc=$4
  local case_root="$temp_root/$label"
  local actual_rc=0

  mkdir -p "$case_root/smoke-root"
  printf '%s\n' fixture >"$case_root/smoke-root/fixture"

  if (
    set -Eeuo pipefail
    smoke_root="$case_root/smoke-root"
    smoke_name="candidate-cleanup-$label"
    smoke_container_started=1
    cleanup_running=0
    fake_scenario="$scenario"

    docker() {
      case "$fake_scenario:$1" in
        rm-fails-exact:rm)
          printf '%s\n' 'permission denied' >&2
          return 17
          ;;
        rm-fails-exact:inspect|rm-fails-primary:inspect|rm-succeeds-exact:inspect)
          printf 'Error response from daemon: No such container: %s\n' "$smoke_name" >&2
          return 1
          ;;
        rm-succeeds-ambiguous:rm|rm-succeeds-exact:rm|rm-fails-primary:rm)
          return 0
          ;;
        rm-succeeds-ambiguous:inspect)
          printf '%s\n' 'Error response from daemon: connection refused' >&2
          return 1
          ;;
        *)
          printf 'unexpected fake docker invocation: %s\n' "$*" >&2
          return 99
          ;;
      esac
    }

    # shellcheck source=scripts/candidate-smoke-cleanup.sh
    source "$helper"
    run_candidate_smoke_cleanup "$primary_rc"
  ); then
    actual_rc=0
  else
    actual_rc=$?
  fi

  if [[ "$actual_rc" == "$expected_rc" ]]; then
    passed=$((passed + 1))
    printf 'ok   %-24s status=%s\n' "$label" "$actual_rc"
  else
    failed=$((failed + 1))
    printf 'FAIL %-24s expected_status=%s actual_status=%s\n' \
      "$label" "$expected_rc" "$actual_rc"
  fi

  if [[ ! -e "$case_root/smoke-root" && ! -L "$case_root/smoke-root" ]]; then
    passed=$((passed + 1))
    printf 'ok   %-24s temporary_root_removed\n' "$label"
  else
    failed=$((failed + 1))
    printf 'FAIL %-24s temporary_root_still_exists\n' "$label"
  fi
}

run_case rm_failure_is_failure rm-fails-exact 0 1
run_case ambiguous_inspect_is_failure rm-succeeds-ambiguous 0 1
run_case exact_not_found_is_success rm-succeeds-exact 0 0
run_case primary_status_is_preserved rm-fails-primary 37 37

printf 'passed=%s failed=%s\n' "$passed" "$failed"
(( failed == 0 ))
