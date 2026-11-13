#!/usr/bin/env bash

set -Eeuo pipefail

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
workspace_dir=$(CDPATH= cd -- "$script_dir/.." && pwd -P)
runtime_dir="$workspace_dir/runtime"
compose_file="$runtime_dir/docker-compose.yml"
log_file="$runtime_dir/logs/recreate-proxy.log"
management_key_file="$runtime_dir/management-key.txt"
candidate_root="$runtime_dir/candidates"
active_plugin_dir="$runtime_dir/plugins/linux/arm64"
active_panel_dir="$runtime_dir/static"
container_name="cliproxyapi-local"

# Compose starts the image pinned in docker-compose.yml, so the default has to
# track that file. A stale literal here would make the script validate, read back
# and roll back a different image than the one actually running. Resolve it with
# compose itself rather than by scraping YAML, and fail loudly when it cannot be
# resolved: a hardcoded fallback would silently reintroduce the same drift.
compose_image=$(docker compose -p cliproxyapi -f "$compose_file" config --format json 2>/dev/null | jq -r '.services.cliproxyapi.image // empty' 2>/dev/null || true)
image="${CLIPROXY_IMAGE:-$compose_image}"
if [ -z "$image" ]; then
  printf 'recreate-proxy: cannot resolve target image; set CLIPROXY_IMAGE or fix services.cliproxyapi.image in %s\n' "$compose_file" >&2
  exit 2
fi
rollback_image="${CLIPROXY_ROLLBACK_IMAGE:-}"
candidate_plugin_dir="${CLIPROXY_CANDIDATE_PLUGIN_DIR:-}"
candidate_plugin_manifest="${CLIPROXY_CANDIDATE_PLUGIN_MANIFEST:-}"
candidate_panel_path="${CLIPROXY_CANDIDATE_PANEL_PATH:-}"
candidate_panel_manifest="${CLIPROXY_CANDIDATE_PANEL_MANIFEST:-}"
active_panel_path="${CLIPROXY_ACTIVE_PANEL_PATH:-}"
panel_backup_path="${CLIPROXY_PANEL_BACKUP_PATH:-}"
rollback_plugin_snapshot_dir="${CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR:-}"
rollback_plugin_manifest="${CLIPROXY_ROLLBACK_PLUGIN_MANIFEST:-}"
api_key="${CLIPROXY_API_KEY:-}"
management_url="${CLIPROXY_MANAGEMENT_URL:-http://127.0.0.1:8317/v0/management/plugins}"
model_url="${CLIPROXY_MODEL_URL:-http://127.0.0.1:8317/v1/models}"
root_url="${CLIPROXY_ROOT_URL:-http://127.0.0.1:8317/}"
panel_url="${CLIPROXY_PANEL_URL:-http://127.0.0.1:8317/management.html}"
readiness_attempts="${CLIPROXY_READINESS_ATTEMPTS:-30}"
force_recreate="${CLIPROXY_FORCE_RECREATE:-0}"
min_recreate_interval="${CLIPROXY_MIN_RECREATE_INTERVAL:-60}"
# Comma-separated plugin ids that config.yaml disables on purpose. Readiness
# requires them registered with the expected version and no load error, but
# enabled=false and effective_enabled=false; every other plugin must be active.
disabled_plugins="${CLIPROXY_DISABLED_PLUGINS:-}"

candidate_ids=(claude-responses-replay cpa-apply-patch codex-token-usage)
candidate_files=(claude-responses-replay.so.next cpa-apply-patch-v0.4.4.so codex-token-usage.so)
active_files=(claude-responses-replay.so cpa-apply-patch-v0.4.4.so codex-token-usage.so)
rollback_files=(claude-responses-replay.so cpa-apply-patch-v0.4.4.so codex-token-usage.so)
expected_versions=(0.2.0 0.4.4 0.1.43)

timestamp() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
die() { printf '[%s] ERROR: %s\n' "$(timestamp)" "$*" >&2; exit 1; }

case "$readiness_attempts" in
  ''|*[!0-9]*) die "invalid readiness attempts" ;;
esac
(( readiness_attempts > 0 )) || die "readiness attempts must be positive"
case ",$disabled_plugins," in
  *[!a-z0-9,-]*) die "invalid disabled plugin list" ;;
esac
for disabled_id in ${disabled_plugins//,/ }; do
  case " ${candidate_ids[*]} " in
    *" $disabled_id "*) ;;
    *) die "unknown disabled plugin: $disabled_id" ;;
  esac
done
case "$min_recreate_interval" in
  ''|*[!0-9]*) die "invalid recreate interval" ;;
esac
[[ "$force_recreate" == 0 || "$force_recreate" == 1 ]] || die "force recreate must be 0 or 1"

mkdir -p "$runtime_dir/logs"
exec >>"$log_file" 2>&1
printf '[%s] recreate requested image=%s\n' "$(timestamp)" "$image"

lock_dir="$runtime_dir/.recreate-proxy.lock"
lock_owned=0
recreate_stamp="$runtime_dir/.recreate-proxy.last"
candidate_retry_tag=""
management_response_file=""
model_response_file=""
management_curl_config=""
api_curl_config=""
plugin_stage_dir=""
panel_stage_file=""
panel_restore_stage_file=""
panel_backup_stage_file=""
panel_swapped=0
cleanup_running=0

release_lock() {
  if (( lock_owned == 1 )); then
    rm -f -- "$lock_dir/pid"
    rmdir -- "$lock_dir" 2>/dev/null || true
    lock_owned=0
  fi
}

cleanup() {
  local primary_rc=$?
  local cleanup_rc=0
  if (( cleanup_running == 1 )); then return "$primary_rc"; fi
  cleanup_running=1
  trap - EXIT HUP INT TERM
  [[ -z "$management_response_file" ]] || rm -f -- "$management_response_file"
  [[ -z "$model_response_file" ]] || rm -f -- "$model_response_file"
  [[ -z "$management_curl_config" ]] || rm -f -- "$management_curl_config"
  [[ -z "$api_curl_config" ]] || rm -f -- "$api_curl_config"
  [[ -z "$panel_stage_file" ]] || rm -f -- "$panel_stage_file"
  [[ -z "$panel_restore_stage_file" ]] || rm -f -- "$panel_restore_stage_file"
  [[ -z "$panel_backup_stage_file" ]] || rm -f -- "$panel_backup_stage_file"
  if [[ -n "$plugin_stage_dir" && -d "$plugin_stage_dir" ]]; then
    if ! rm -f -- "$plugin_stage_dir"/*; then cleanup_rc=1; fi
    if ! rmdir -- "$plugin_stage_dir"; then cleanup_rc=1; fi
  fi
  release_lock
  if (( primary_rc != 0 )); then exit "$primary_rc"; fi
  exit "$cleanup_rc"
}
trap cleanup EXIT HUP INT TERM

if mkdir -- "$lock_dir" 2>/dev/null; then
  lock_owned=1
else
  lock_pid=$(sed -n '1p' "$lock_dir/pid" 2>/dev/null || true)
  case "$lock_pid" in ''|*[!0-9]*) lock_pid="" ;; esac
  if [[ -n "$lock_pid" ]] && kill -0 "$lock_pid" 2>/dev/null; then
    printf '[%s] another recreate is already running pid=%s; exiting without changes\n' "$(timestamp)" "$lock_pid"
    exit 0
  fi
  printf '[%s] clearing stale recreate lock pid=%s\n' "$(timestamp)" "${lock_pid:-unknown}"
  rm -f -- "$lock_dir/pid"
  rmdir -- "$lock_dir" 2>/dev/null || true
  mkdir -- "$lock_dir"
  lock_owned=1
fi
printf '%s\n' "$$" >"$lock_dir/pid"

if [[ "$force_recreate" != 1 && "$min_recreate_interval" -gt 0 && -f "$recreate_stamp" ]]; then
  last_recreate=$(sed -n '1p' "$recreate_stamp" 2>/dev/null || true)
  case "$last_recreate" in ''|*[!0-9]*) last_recreate="" ;; esac
  if [[ -n "$last_recreate" ]]; then
    elapsed=$(($(date -u '+%s') - last_recreate))
    if (( elapsed >= 0 && elapsed < min_recreate_interval )); then
      printf '[%s] recreate rate limited elapsed=%ss minimum=%ss\n' "$(timestamp)" "$elapsed" "$min_recreate_interval"
      exit 0
    fi
  fi
fi

required_env_names=(
  CLIPROXY_CANDIDATE_PLUGIN_DIR CLIPROXY_CANDIDATE_PLUGIN_MANIFEST
  CLIPROXY_CANDIDATE_PANEL_PATH CLIPROXY_CANDIDATE_PANEL_MANIFEST
  CLIPROXY_ACTIVE_PANEL_PATH CLIPROXY_PANEL_BACKUP_PATH
  CLIPROXY_ROLLBACK_IMAGE CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR
  CLIPROXY_ROLLBACK_PLUGIN_MANIFEST CLIPROXY_API_KEY
)
for env_name in "${required_env_names[@]}"; do
  [[ -n "${!env_name:-}" ]] || die "required rollout input is missing: $env_name"
done

for command_name in docker curl jq file nm mktemp cp mv chmod rm sleep date awk grep sed stat wc tr find mkdir rmdir; do
  command -v "$command_name" >/dev/null 2>&1 || die "required command is missing: $command_name"
done
if command -v sha256sum >/dev/null 2>&1; then
  checksum_command=sha256sum
else
  command -v shasum >/dev/null 2>&1 || die "sha256sum or shasum is required"
  checksum_command=shasum
fi

normalize_path_slashes() {
  local path=$1
  while [[ "$path" == *//* ]]; do
    path=${path//\/\//\/}
  done
  while [[ "$path" != "/" && "$path" == */ ]]; do
    path=${path%/}
  done
  printf '%s\n' "$path"
}

reject_traversal() {
  case "$1" in
    *"/../"*|*"/.."|*"/./"*|*"/.") die "path contains traversal: $1" ;;
  esac
}

assert_no_symlink_components() {
  local path=$1
  local current=/ remainder=${path#/} component
  while [[ -n "$remainder" ]]; do
    component=${remainder%%/*}
    if [[ "$remainder" == "$component" ]]; then
      remainder=""
    else
      remainder=${remainder#*/}
    fi
    [[ -z "$component" ]] && continue
    current="${current%/}/$component"
    [[ ! -L "$current" ]] || die "symlink path component is not allowed: $current"
  done
}

to_absolute() {
  local label=$1 path=$2 existing parent canonical suffix
  [[ "$path" == /* ]] || path="$workspace_dir/$path"
  path=$(normalize_path_slashes "$path")
  reject_traversal "$path"

  existing=$path
  while [[ ! -e "$existing" && ! -L "$existing" ]]; do
    parent=$(dirname -- "$existing")
    [[ "$parent" != "$existing" ]] || die "$label has no existing parent: $path"
    existing=$parent
  done
  if [[ ! -d "$existing" ]]; then
    existing=$(dirname -- "$existing")
  fi
  [[ -d "$existing" ]] || die "$label parent is not a directory: $existing"
  assert_no_symlink_components "$existing"
  canonical=$(CDPATH= cd -P -- "$existing" && pwd -P)
  suffix=${path#"$existing"}
  path="$canonical$suffix"

  if [[ -e "$path" || -L "$path" ]]; then
    [[ ! -L "$path" ]] || die "$label must not be a symlink: $path"
    assert_no_symlink_components "$path"
    [[ -d "$path" ]] && path=$(CDPATH= cd -P -- "$path" && pwd -P)
  fi
  printf '%s\n' "$path"
}

hash_file() {
  if [[ "$checksum_command" == sha256sum ]]; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

file_mode() {
  local mode
  if mode=$(stat -c '%a' "$1" 2>/dev/null); then
    printf '%04d\n' "$((10#$mode))"
  else
    mode=$(stat -f '%Lp' "$1")
    printf '%04d\n' "$((10#$mode))"
  fi
}

file_size() {
  wc -c <"$1" | tr -d '[:space:]'
}

assert_regular() {
  [[ -f "$2" ]] || die "$1 is not a regular file: $2"
  [[ ! -L "$2" ]] || die "$1 must not be a symlink: $2"
}

assert_directory() {
  [[ -d "$2" ]] || die "$1 is not a directory: $2"
  [[ ! -L "$2" ]] || die "$1 must not be a symlink: $2"
}

assert_under() {
  case "$2/" in
    "$3"/*) ;;
    *) die "$1 is outside allowed root: $2" ;;
  esac
}

candidate_plugin_dir=$(to_absolute candidate-plugin-dir "$candidate_plugin_dir")
candidate_plugin_manifest=$(to_absolute candidate-plugin-manifest "$candidate_plugin_manifest")
candidate_panel_path=$(to_absolute candidate-panel-path "$candidate_panel_path")
candidate_panel_manifest=$(to_absolute candidate-panel-manifest "$candidate_panel_manifest")
active_panel_path=$(to_absolute active-panel-path "$active_panel_path")
panel_backup_path=$(to_absolute panel-backup-path "$panel_backup_path")
rollback_plugin_snapshot_dir=$(to_absolute rollback-plugin-snapshot-dir "$rollback_plugin_snapshot_dir")
rollback_plugin_manifest=$(to_absolute rollback-plugin-manifest "$rollback_plugin_manifest")
candidate_panel_dir=$(dirname -- "$candidate_panel_path")

assert_directory candidate-plugin-dir "$candidate_plugin_dir"
assert_directory rollback-plugin-snapshot-dir "$rollback_plugin_snapshot_dir"
assert_under candidate-plugin-dir "$candidate_plugin_dir" "$candidate_root"
assert_under candidate-plugin-manifest "$candidate_plugin_manifest" "$candidate_plugin_dir"
assert_under candidate-panel-path "$candidate_panel_path" "$candidate_root"
assert_under candidate-panel-manifest "$candidate_panel_manifest" "$candidate_panel_dir"
assert_under rollback-plugin-snapshot-dir "$rollback_plugin_snapshot_dir" "$active_plugin_dir"
assert_under rollback-plugin-manifest "$rollback_plugin_manifest" "$rollback_plugin_snapshot_dir"
assert_under active-panel-path "$active_panel_path" "$active_panel_dir"
assert_under panel-backup-path "$panel_backup_path" "$runtime_dir/backups"
[[ "$candidate_plugin_manifest" == "$candidate_plugin_dir/candidate-plugin-manifest.json" ]] || die "candidate manifest path is invalid"
[[ "$(basename -- "$candidate_panel_path")" == management.html ]] || die "candidate panel must be management.html"
[[ "$(basename -- "$candidate_panel_manifest")" == management.manifest.json ]] || die "candidate panel manifest path is invalid"
[[ "$candidate_panel_manifest" == "$candidate_panel_dir/management.manifest.json" ]] || die "candidate panel manifest path is invalid"
[[ "$(basename -- "$rollback_plugin_manifest")" == rollback-plugin-manifest.json ]] || die "rollback manifest path is invalid"
[[ "$active_panel_path" == "$active_panel_dir/management.html" ]] || die "active panel path is invalid"
[[ "$panel_backup_path" != "$active_panel_path" && "$panel_backup_path" != "$candidate_panel_path" ]] || die "panel backup path overlaps active/candidate panel"

assert_regular candidate-plugin-manifest "$candidate_plugin_manifest"
assert_regular candidate-panel "$candidate_panel_path"
assert_regular candidate-panel-manifest "$candidate_panel_manifest"
assert_regular rollback-plugin-manifest "$rollback_plugin_manifest"
assert_regular active-panel "$active_panel_path"
[[ "$(file_mode "$candidate_plugin_manifest")" == 0644 ]] || die "candidate manifest mode must be 0644"
[[ "$(file_mode "$candidate_panel_manifest")" == 0644 ]] || die "candidate panel manifest mode must be 0644"
[[ "$(file_mode "$rollback_plugin_manifest")" == 0644 ]] || die "rollback manifest mode must be 0644"

check_exact_members() {
  local directory=$1
  shift
  local member name allowed expected
  while IFS= read -r -d '' member; do
    name=$(basename -- "$member")
    allowed=0
    for expected in "$@"; do
      [[ "$name" == "$expected" ]] && allowed=1
    done
    (( allowed == 1 )) || die "unexpected member in $directory: $name"
    [[ ! -L "$member" ]] || die "symlink member is forbidden: $member"
  done < <(find "$directory" -mindepth 1 -maxdepth 1 -print0)
}

check_exact_members "$candidate_plugin_dir" \
  claude-responses-replay.so.next cpa-apply-patch-v0.4.4.so codex-token-usage.so candidate-plugin-manifest.json
check_exact_members "$rollback_plugin_snapshot_dir" \
  claude-responses-replay.so cpa-apply-patch-v0.4.4.so codex-token-usage.so rollback-plugin-manifest.json

jq -e '
 (.schema_version == 1) and (.kind == "cliproxyapi-plugin-manifest") and
 ((.allowed_members|sort) == ["claude-responses-replay.so.next","codex-token-usage.so","cpa-apply-patch-v0.4.4.so"]) and
 (.plugins|type == "array" and length == 3) and
 (([.plugins[].id]|sort) == ["claude-responses-replay","codex-token-usage","cpa-apply-patch"]) and
 (all(.plugins[]; (.id|type=="string" and length>0) and (.filename|type=="string" and length>0) and (.mode|test("^[0-7]{4}$")) and (.size|type=="number" and .>=0) and (.sha256|test("^[0-9a-f]{64}$")) and (.version|type=="string" and length>0)))
' "$candidate_plugin_manifest" >/dev/null || die "candidate plugin manifest is invalid"

jq -e '
 (.schema_version == 1) and (.kind == "cliproxyapi-plugin-manifest") and
 ((.allowed_members|sort) == ["claude-responses-replay.so","codex-token-usage.so","cpa-apply-patch-v0.4.4.so"]) and
 (.plugins|type == "array" and length == 3) and
 (([.plugins[].id]|sort) == ["claude-responses-replay","codex-token-usage","cpa-apply-patch"]) and
 (all(.plugins[]; (.id|type=="string" and length>0) and (.filename|type=="string" and length>0) and (.mode|test("^[0-7]{4}$")) and (.size|type=="number" and .>=0) and (.sha256|test("^[0-9a-f]{64}$")) and (.version|type=="string" and length>0)))
' "$rollback_plugin_manifest" >/dev/null || die "rollback plugin manifest is invalid"

jq -e '(.schema_version==1) and (.kind=="cliproxyapi-panel-manifest") and (.path=="management.html") and (.mode|test("^[0-7]{4}$")) and (.size|type=="number" and .>=1) and (.sha256|test("^[0-9a-f]{64}$"))' \
  "$candidate_panel_manifest" >/dev/null || die "candidate panel manifest is invalid"

manifest_value() {
  jq -er --arg id "$2" "first(.plugins[] | select(.id == \$id) | .$3)" "$1"
}

validate_plugin_entry() {
  local manifest=$1
  local id=$2
  local expected_file=$3
  local expected_version=$4
  local source_dir=$5
  local filename mode size sha version source_file
  filename=$(manifest_value "$manifest" "$id" filename)
  mode=$(manifest_value "$manifest" "$id" mode)
  size=$(manifest_value "$manifest" "$id" size)
  sha=$(manifest_value "$manifest" "$id" sha256)
  version=$(manifest_value "$manifest" "$id" version)
  [[ "$filename" == "$expected_file" ]] || die "plugin $id filename mismatch"
  [[ "$version" == "$expected_version" ]] || die "plugin $id version mismatch"
  source_file="$source_dir/$filename"
  assert_regular "plugin $id" "$source_file"
  [[ "$(file_mode "$source_file")" == "$mode" ]] || die "plugin $id mode mismatch"
  [[ "$(file_size "$source_file")" == "$size" ]] || die "plugin $id size mismatch"
  [[ "$(hash_file "$source_file")" == "$sha" ]] || die "plugin $id checksum mismatch"
}

for ((index=0; index<3; index++)); do
  validate_plugin_entry "$candidate_plugin_manifest" "${candidate_ids[$index]}" "${candidate_files[$index]}" "${expected_versions[$index]}" "$candidate_plugin_dir"
  validate_plugin_entry "$rollback_plugin_manifest" "${candidate_ids[$index]}" "${rollback_files[$index]}" "${expected_versions[$index]}" "$rollback_plugin_snapshot_dir"
done

candidate_panel_mode=$(jq -er '.mode' "$candidate_panel_manifest")
candidate_panel_size=$(jq -er '.size' "$candidate_panel_manifest")
candidate_panel_sha=$(jq -er '.sha256' "$candidate_panel_manifest")
[[ "$(file_mode "$candidate_panel_path")" == "$candidate_panel_mode" ]] || die "candidate panel mode mismatch"
[[ "$(file_size "$candidate_panel_path")" == "$candidate_panel_size" ]] || die "candidate panel size mismatch"
[[ "$(hash_file "$candidate_panel_path")" == "$candidate_panel_sha" ]] || die "candidate panel checksum mismatch"
active_panel_mode=$(file_mode "$active_panel_path")
active_panel_size=$(file_size "$active_panel_path")
active_panel_sha=$(hash_file "$active_panel_path")
panel_backup_dir=$(dirname -- "$panel_backup_path")
assert_under panel-backup-dir "$panel_backup_dir" "$runtime_dir/backups"
[[ ! -e "$panel_backup_dir" || ! -L "$panel_backup_dir" ]] || die "panel backup directory is a symlink"
mkdir -p -- "$panel_backup_dir"
[[ ! -e "$panel_backup_path" && ! -L "$panel_backup_path" ]] || die "panel backup path already exists"

management_key=$(sed -n '1p' "$management_key_file" 2>/dev/null || true)
[[ -n "$management_key" ]] || die "management key is missing or empty"
[[ -n "$api_key" ]] || die "CLIPROXY_API_KEY is required"

management_response_file=$(mktemp "${TMPDIR:-/tmp}/cliproxyapi-management.XXXXXX")
model_response_file=$(mktemp "${TMPDIR:-/tmp}/cliproxyapi-models.XXXXXX")
management_curl_config=$(mktemp "${TMPDIR:-/tmp}/cliproxyapi-management-curl.XXXXXX")
api_curl_config=$(mktemp "${TMPDIR:-/tmp}/cliproxyapi-api-curl.XXXXXX")
chmod 0600 "$management_curl_config" "$api_curl_config"
management_key_escaped=$(printf '%s' "$management_key" | sed 's/[\\"]/\\&/g')
api_key_escaped=$(printf '%s' "$api_key" | sed 's/[\\"]/\\&/g')
printf 'header = "X-Management-Key: %s"\n' "$management_key_escaped" >"$management_curl_config"
printf 'header = "Authorization: Bearer %s"\n' "$api_key_escaped" >"$api_curl_config"
[[ "$(file_mode "$management_curl_config")" == 0600 && "$(file_mode "$api_curl_config")" == 0600 ]] || die "curl config mode is not 0600"

docker compose -p cliproxyapi -f "$compose_file" config --quiet
target_image_id=$(docker image inspect "$image" --format '{{.Id}}' 2>/dev/null) || die "candidate image is unavailable"
previous_image_id=$(docker inspect "$container_name" --format '{{.Image}}' 2>/dev/null) || die "active container readback failed"
rollback_image_id=$(docker image inspect "$rollback_image" --format '{{.Id}}' 2>/dev/null) || die "stable rollback image unavailable"
[[ -n "$target_image_id" && -n "$previous_image_id" && -n "$rollback_image_id" ]] || die "image readback returned an empty ID"
[[ "$rollback_image_id" == "$previous_image_id" ]] || die "stable rollback image does not match active image"

for ((index=0; index<3; index++)); do
  active_file="$active_plugin_dir/${active_files[$index]}"
  rollback_file="$rollback_plugin_snapshot_dir/${rollback_files[$index]}"
  assert_regular "active plugin" "$active_file"
  rollback_mode=$(manifest_value "$rollback_plugin_manifest" "${candidate_ids[$index]}" mode)
  rollback_sha=$(manifest_value "$rollback_plugin_manifest" "${candidate_ids[$index]}" sha256)
  [[ "$(file_mode "$active_file")" == "$rollback_mode" ]] || die "active plugin mode differs from stable snapshot"
  [[ "$(hash_file "$active_file")" == "$rollback_sha" ]] || die "active plugin differs from stable snapshot"
done

assert_active_plugins() {
  local manifest=$1 source_dir=$2
  local id expected_file active_file expected_sha expected_mode
  for ((index=0; index<3; index++)); do
    id="${candidate_ids[$index]}"
    expected_file=$(manifest_value "$manifest" "$id" filename)
    active_file="$active_plugin_dir/${active_files[$index]}"
    expected_sha=$(manifest_value "$manifest" "$id" sha256)
    expected_mode=$(manifest_value "$manifest" "$id" mode)
    [[ "$expected_file" == "${candidate_files[$index]}" || "$expected_file" == "${rollback_files[$index]}" ]] || return 1
    [[ "$(hash_file "$active_file")" == "$expected_sha" ]] || return 1
    [[ "$(file_mode "$active_file")" == "$expected_mode" ]] || return 1
  done
}

assert_panel_state() {
  [[ "$(hash_file "$active_panel_path")" == "$1" ]] || return 1
  [[ "$(file_mode "$active_panel_path")" == "$2" ]] || return 1
}

readiness_once() {
  local expected_image_id=$1 expected_manifest=$2 expected_panel_sha=$3 expected_panel_mode=$4
  local root_status panel_status management_status model_status running_image_id
  local container_status restart_count restart_policy port_bindings mounts
  root_status=$(curl -sS -o /dev/null -w '%{http_code}' "$root_url" 2>/dev/null || true)
  panel_status=$(curl -sS -o /dev/null -w '%{http_code}' "$panel_url" 2>/dev/null || true)
  management_status=$(curl -sS --config "$management_curl_config" -o "$management_response_file" -w '%{http_code}' "$management_url" 2>/dev/null || true)
  model_status=$(curl -sS --config "$api_curl_config" -o "$model_response_file" -w '%{http_code}' "$model_url" 2>/dev/null || true)
  [[ "$root_status" == 200 && "$panel_status" == 200 && "$management_status" == 200 && "$model_status" == 200 ]] || return 1
  container_status=$(docker inspect "$container_name" --format '{{.State.Status}}' 2>/dev/null) || return 1
  restart_count=$(docker inspect "$container_name" --format '{{.RestartCount}}' 2>/dev/null) || return 1
  restart_policy=$(docker inspect "$container_name" --format '{{.HostConfig.RestartPolicy.Name}}' 2>/dev/null) || return 1
  port_bindings=$(docker inspect "$container_name" --format '{{json .HostConfig.PortBindings}}' 2>/dev/null) || return 1
  mounts=$(docker inspect "$container_name" --format '{{json .Mounts}}' 2>/dev/null) || return 1
  [[ "$container_status" == running && "$restart_count" == 0 && "$restart_policy" == unless-stopped ]] || return 1
  jq -e '
    (type == "object") and
    ((keys | sort) == ["1455/tcp", "51121/tcp", "54545/tcp", "8317/tcp"]) and
    (([.["1455/tcp"][] | {HostIp, HostPort}] | sort_by([.HostIp, .HostPort])) ==
      [{HostIp: "127.0.0.1", HostPort: "1455"}, {HostIp: "::1", HostPort: "1455"}]) and
    (([.["51121/tcp"][] | {HostIp, HostPort}] | sort_by([.HostIp, .HostPort])) ==
      [{HostIp: "127.0.0.1", HostPort: "51121"}, {HostIp: "::1", HostPort: "51121"}]) and
    (([.["54545/tcp"][] | {HostIp, HostPort}] | sort_by([.HostIp, .HostPort])) ==
      [{HostIp: "127.0.0.1", HostPort: "54545"}, {HostIp: "::1", HostPort: "54545"}]) and
    (([.["8317/tcp"][] | {HostIp, HostPort}] | sort_by([.HostIp, .HostPort])) ==
      [{HostIp: "127.0.0.1", HostPort: "8317"}])
  ' <<<"$port_bindings" >/dev/null 2>&1 || return 1
  jq -e '
    (type == "array" and length == 5) and
    (([.[].Destination] | sort) ==
      ["/CLIProxyAPI/config.yaml", "/CLIProxyAPI/logs", "/CLIProxyAPI/plugins", "/CLIProxyAPI/static", "/root/.cli-proxy-api"]) and
    (all(.[]; .Type == "bind")) and
    (all(.[];
      if .Destination == "/CLIProxyAPI/static" then .RW == false and .Mode == "ro"
      else .RW == true and .Mode == "rw"
      end))
  ' <<<"$mounts" >/dev/null 2>&1 || return 1
  jq -e --slurpfile expected "$expected_manifest" --arg disabled "$disabled_plugins" '
    (.plugins // []) as $plugins | ($expected[0].plugins // []) as $wanted |
    ($disabled | split(",") | map(select(length > 0))) as $off |
    (($plugins | map(select(.id=="claude-responses-replay" or .id=="cpa-apply-patch" or .id=="codex-token-usage")) | length)==3) and
    (all($wanted[]; . as $want | ($off | index([$want.id]) != null) as $isoff |
      any($plugins[]; .id==$want.id and ((.load_error? // .error? // "")=="") and
        (if $isoff
          # A plugin disabled in config is skipped at load time, so the API lists
          # it unregistered and without metadata; its file is still checked by
          # assert_active_plugins.
          then (.enabled==false and .effective_enabled==false and .registered!=true)
          else (.registered==true and .enabled==true and .effective_enabled==true and (.metadata.version? // "")==$want.version)
        end))))
  ' "$management_response_file" >/dev/null 2>&1 || return 1
  # Both prefixed Astra routes are mandatory. The shared gpt-6-astra route is
  # allowed (since 2026-10-02 Astra is no longer account-specific) but optional,
  # so a rollback to an older image without it still passes readiness.
  jq -e '
    (.data|type=="array" and length>0) and
    (all(.data[]; (.id|type=="string" and length>0))) and
    (([.data[].id]|length)==([.data[].id]|unique|length)) and
    (([.data[].id | select(test("/gpt-6-astra$"))] | sort) ==
      ["codex-1/gpt-6-astra", "codex-2/gpt-6-astra"]) and
    (([.data[].id | select(. == "gpt-6-astra")] | length) <= 1)
  ' "$model_response_file" >/dev/null 2>&1 || return 1
  assert_active_plugins "$expected_manifest" "${expected_manifest%/*}" || return 1
  assert_panel_state "$expected_panel_sha" "$expected_panel_mode" || return 1
  running_image_id=$(docker inspect "$container_name" --format '{{.Image}}' 2>/dev/null || true)
  [[ "$running_image_id" == "$expected_image_id" ]]
}

wait_for_readiness() {
  local attempt=1
  while (( attempt <= readiness_attempts )); do
    if readiness_once "$1" "$2" "$3" "$4"; then
      printf '[%s] readiness passed phase=%s all_plugins=true disabled_plugins=%s\n' "$(timestamp)" "$5" "${disabled_plugins:-none}"
      return 0
    fi
    sleep 1
    ((attempt++))
  done
  printf '[%s] readiness failed phase=%s attempts=%s\n' "$(timestamp)" "$5" "$readiness_attempts" >&2
  return 1
}


clear_plugin_stage() {
  local stage_dir=$plugin_stage_dir
  local clear_rc=0
  if [[ -n "$stage_dir" && -d "$stage_dir" ]]; then
    if ! rm -f -- "$stage_dir"/*; then clear_rc=1; fi
    if ! rmdir -- "$stage_dir"; then clear_rc=1; fi
  fi
  if (( clear_rc == 0 )); then
    plugin_stage_dir=""
  fi
  return "$clear_rc"
}

install_plugins_atomically() {
  local source_dir=$1
  local manifest=$2
  local source_name active_name source_file staged_file expected_mode expected_sha
  local index
  local -a source_names active_names expected_modes expected_shas
  if ! clear_plugin_stage; then return 1; fi

  # Resolve and validate the complete source set before creating or swapping any
  # active artifact. The caller owns rollback once the panel has been swapped.
  for ((index=0; index<3; index++)); do
    if ! source_names[$index]=$(manifest_value "$manifest" "${candidate_ids[$index]}" filename); then return 1; fi
    if ! expected_modes[$index]=$(manifest_value "$manifest" "${candidate_ids[$index]}" mode); then return 1; fi
    if ! expected_shas[$index]=$(manifest_value "$manifest" "${candidate_ids[$index]}" sha256); then return 1; fi
    active_names[$index]="${active_files[$index]}"
    source_file="$source_dir/${source_names[$index]}"
    if [[ ! -f "$source_file" || -L "$source_file" ]]; then return 1; fi
    if [[ "${source_names[$index]}" != "${candidate_files[$index]}" && "${source_names[$index]}" != "${rollback_files[$index]}" ]]; then
      return 1
    fi
  done

  if ! plugin_stage_dir=$(mktemp -d "$active_plugin_dir/.recreate-plugins.XXXXXX"); then
    plugin_stage_dir=""
    return 1
  fi
  if [[ ! -d "$plugin_stage_dir" || -L "$plugin_stage_dir" ]]; then
    clear_plugin_stage || true
    return 1
  fi

  for ((index=0; index<3; index++)); do
    source_name="${source_names[$index]}"
    active_name="${active_names[$index]}"
    source_file="$source_dir/$source_name"
    staged_file="$plugin_stage_dir/$active_name"
    expected_mode="${expected_modes[$index]}"
    expected_sha="${expected_shas[$index]}"
    if ! cp -p "$source_file" "$staged_file"; then
      clear_plugin_stage || true
      return 1
    fi
    if [[ ! -f "$staged_file" || -L "$staged_file" ]]; then
      clear_plugin_stage || true
      return 1
    fi
    if ! chmod "$expected_mode" "$staged_file"; then
      clear_plugin_stage || true
      return 1
    fi
    if [[ "$(hash_file "$staged_file")" != "$expected_sha" || "$(file_mode "$staged_file")" != "$expected_mode" ]]; then
      clear_plugin_stage || true
      return 1
    fi
  done

  for ((index=0; index<3; index++)); do
    active_name="${active_names[$index]}"
    if ! mv -f "$plugin_stage_dir/$active_name" "$active_plugin_dir/$active_name"; then
      clear_plugin_stage || true
      return 1
    fi
  done
  if ! clear_plugin_stage; then return 1; fi
}

backup_panel_atomically() {
  if ! panel_backup_stage_file=$(mktemp "$panel_backup_dir/.management.html.backup.XXXXXX"); then return 1; fi
  if ! cp -p "$active_panel_path" "$panel_backup_stage_file"; then return 1; fi
  if ! chmod "$active_panel_mode" "$panel_backup_stage_file"; then return 1; fi
  if ! mv -f "$panel_backup_stage_file" "$panel_backup_path"; then return 1; fi
  panel_backup_stage_file=""
  if [[ "$(hash_file "$panel_backup_path")" != "$active_panel_sha" ]]; then return 1; fi
  if [[ "$(file_mode "$panel_backup_path")" != "$active_panel_mode" ]]; then return 1; fi
  printf '[%s] panel backup retained path=%s\n' "$(timestamp)" "$panel_backup_path"
}

swap_panel_atomically() {
  if ! panel_stage_file=$(mktemp "$active_panel_dir/.management.html.candidate.XXXXXX"); then return 1; fi
  if ! cp -p "$candidate_panel_path" "$panel_stage_file"; then return 1; fi
  if ! chmod "$candidate_panel_mode" "$panel_stage_file"; then return 1; fi
  if ! mv -f "$panel_stage_file" "$active_panel_path"; then return 1; fi
  panel_stage_file=""
  panel_swapped=1
  assert_panel_state "$candidate_panel_sha" "$candidate_panel_mode" || return 1
}

restore_panel_atomically() {
  if ! panel_restore_stage_file=$(mktemp "$active_panel_dir/.management.html.restore.XXXXXX"); then return 1; fi
  if ! cp -p "$panel_backup_path" "$panel_restore_stage_file"; then return 1; fi
  if ! chmod "$active_panel_mode" "$panel_restore_stage_file"; then return 1; fi
  if ! mv -f "$panel_restore_stage_file" "$active_panel_path"; then return 1; fi
  panel_restore_stage_file=""
  assert_panel_state "$active_panel_sha" "$active_panel_mode" || return 1
}

restore_image_tag() {
  local restored_image_id
  if ! docker image tag "$rollback_image_id" "$image"; then return 1; fi
  if ! restored_image_id=$(docker image inspect "$image" --format '{{.Id}}'); then return 1; fi
  [[ "$restored_image_id" == "$rollback_image_id" ]]
}

restore_candidate_tag() {
  if [[ -n "$candidate_retry_tag" ]]; then
    local restored_image_id
    if ! docker image tag "$candidate_retry_tag" "$image"; then return 1; fi
    if ! restored_image_id=$(docker image inspect "$image" --format '{{.Id}}'); then return 1; fi
    [[ "$restored_image_id" == "$target_image_id" ]]
  fi
}

recreate_container() {
  date -u '+%s' >"$recreate_stamp" 2>/dev/null || true
  docker compose -p cliproxyapi -f "$compose_file" up -d --no-build --force-recreate
}

rollback_after_failure() {
  local rollback_rc=0
  if (( panel_swapped == 1 )); then restore_panel_atomically || rollback_rc=1; fi
  install_plugins_atomically "$rollback_plugin_snapshot_dir" "$rollback_plugin_manifest" || rollback_rc=1
  restore_image_tag || rollback_rc=1
  if (( rollback_rc == 0 )); then
    if ! recreate_container || ! wait_for_readiness "$rollback_image_id" "$rollback_plugin_manifest" "$active_panel_sha" "$active_panel_mode" rollback; then
      rollback_rc=1
    fi
  fi
  restore_candidate_tag || rollback_rc=1
  if (( rollback_rc == 0 )); then
    printf '[%s] rollback completed stable_tag=%s snapshot_retained=true panel_restored=true\n' "$(timestamp)" "$rollback_image"
  else
    printf '[%s] rollback failed\n' "$(timestamp)" >&2
  fi
  return "$rollback_rc"
}

fail_activation() {
  local reason=$1
  local rollback_rc=0
  printf '[%s] activation failed reason=%s\n' "$(timestamp)" "$reason" >&2
  if (( panel_swapped == 1 )); then
    if ! rollback_after_failure; then rollback_rc=1; fi
  else
    printf '[%s] no post-swap rollback required\n' "$(timestamp)" >&2
  fi
  if (( rollback_rc != 0 )); then
    printf '[%s] controlled rollback failed after reason=%s\n' "$(timestamp)" "$reason" >&2
  fi
  exit 1
}

if [[ "$force_recreate" != 1 ]]; then
  converged_state=$(docker inspect "$container_name" --format '{{.State.Status}}' 2>/dev/null || true)
  converged_image_id=$(docker inspect "$container_name" --format '{{.Image}}' 2>/dev/null || true)
  converged_target_id=$(docker image inspect "$image" --format '{{.Id}}' 2>/dev/null || true)
  if [[ "$converged_state" == running && "$converged_image_id" == "$converged_target_id" ]] &&
     assert_active_plugins "$candidate_plugin_manifest" "$candidate_plugin_dir" &&
     assert_panel_state "$candidate_panel_sha" "$candidate_panel_mode" &&
     readiness_once "$target_image_id" "$candidate_plugin_manifest" "$candidate_panel_sha" "$candidate_panel_mode"; then
    printf '[%s] runtime already converged; skipping recreate image_id=%s\n' "$(timestamp)" "$converged_image_id"
    exit 0
  fi
fi

candidate_retry_tag="${image%:*}:retry-$(date -u '+%Y%m%d%H%M%S')-$$"
if ! docker image tag "$target_image_id" "$candidate_retry_tag"; then die "candidate retry tag creation failed"; fi
candidate_retry_image_id=$(docker image inspect "$candidate_retry_tag" --format '{{.Id}}' 2>/dev/null) || die "candidate retry tag readback failed"
[[ "$candidate_retry_image_id" == "$target_image_id" ]] || die "candidate retry tag verification failed"

if ! backup_panel_atomically; then fail_activation panel-backup; fi
if ! swap_panel_atomically; then fail_activation panel-swap; fi
if ! install_plugins_atomically "$candidate_plugin_dir" "$candidate_plugin_manifest"; then
  fail_activation plugin-install
fi
if ! assert_active_plugins "$candidate_plugin_manifest" "$candidate_plugin_dir"; then fail_activation plugin-readback; fi

rollout_ok=0
if ! recreate_container; then
  fail_activation recreate
fi
if wait_for_readiness "$target_image_id" "$candidate_plugin_manifest" "$candidate_panel_sha" "$candidate_panel_mode" rollout; then
  rollout_ok=1
fi
if (( rollout_ok == 1 )); then
  if ! docker image inspect "$rollback_image" --format '{{.Id}}' >/dev/null 2>&1; then
    fail_activation final-rollback-image-readback
  fi
  if ! assert_panel_state "$candidate_panel_sha" "$candidate_panel_mode"; then
    fail_activation final-panel-readback
  fi
  printf '[%s] recreate completed image_id=%s stable_rollback_retained=true panel_backup_retained=true\n' "$(timestamp)" "$target_image_id"
  exit 0
fi

printf '[%s] initial rollout failed; starting one controlled rollback\n' "$(timestamp)" >&2
fail_activation readiness
