#!/usr/bin/env bash

# Shared cleanup for the candidate smoke wrapper. The caller supplies the
# original exit status so cleanup failures cannot hide an assertion failure.

is_exact_inspect_not_found() {
  local output=$1
  local object_name=${2:-}

  if [[ -n "$object_name" && "$output" == "[]"$'\n'"error: no such object: $object_name" ]]; then
    return 0
  fi
  if [[ -n "$object_name" && "$output" == "[]"$'\n'"error: no such container: $object_name" ]]; then
    return 0
  fi
  case "$output" in
    "Error response from daemon: No such container: $object_name"|"Error response from daemon: No such object: $object_name"|"Error: No such container: $object_name"|"Error: No such object: $object_name")
      [[ -n "$object_name" ]]
      ;;
    *)
      return 1
      ;;
  esac
}

run_candidate_smoke_cleanup() {
  local primary_rc=${1:-0}
  local cleanup_rc=0
  local command_status=0
  local command_output=""

  if (( cleanup_running == 1 )); then
    return "$primary_rc"
  fi
  cleanup_running=1
  trap - EXIT HUP INT TERM

  if (( smoke_container_started == 1 )); then
    command_output=""
    command_status=0
    if command_output=$(docker rm -f "$smoke_name" 2>&1); then
      command_status=0
    else
      command_status=$?
    fi
    if (( command_status != 0 )); then
      cleanup_rc=1
      printf 'candidate smoke cleanup: docker rm failed name=%s status=%s output=%s\n' \
        "$smoke_name" "$command_status" "$command_output" >&2
    fi

    command_output=""
    command_status=0
    if command_output=$(docker inspect "$smoke_name" 2>&1); then
      cleanup_rc=1
      printf 'candidate smoke cleanup: container still exists name=%s output=%s\n' \
        "$smoke_name" "$command_output" >&2
    else
      command_status=$?
      if ! is_exact_inspect_not_found "$command_output" "$smoke_name"; then
        cleanup_rc=1
        printf 'candidate smoke cleanup: ambiguous docker inspect failure name=%s status=%s output=%s\n' \
          "$smoke_name" "$command_status" "$command_output" >&2
      fi
    fi
  fi

  if [[ -n "$smoke_root" ]]; then
    command_status=0
    if ! rm -rf -- "$smoke_root"; then
      command_status=$?
      cleanup_rc=1
      printf 'candidate smoke cleanup: temporary root removal failed path=%s status=%s\n' \
        "$smoke_root" "$command_status" >&2
    fi
    if [[ -e "$smoke_root" || -L "$smoke_root" ]]; then
      cleanup_rc=1
      printf 'candidate smoke cleanup: temporary root still exists path=%s\n' "$smoke_root" >&2
    fi
  fi

  if (( primary_rc != 0 )); then
    exit "$primary_rc"
  fi
  exit "$cleanup_rc"
}
