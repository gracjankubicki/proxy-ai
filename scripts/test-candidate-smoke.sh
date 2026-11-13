#!/usr/bin/env bash

set -euo pipefail

script_dir=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
workspace_dir=$(CDPATH= cd -- "$script_dir/.." && pwd -P)
candidate_root="$workspace_dir/runtime/candidates"
active_plugin_dir="$workspace_dir/runtime/plugins/linux/arm64"
active_panel_dir="$workspace_dir/runtime/static"

# Keep cleanup behavior in one sourceable helper so it can be tested without
# duplicating the complete candidate smoke lifecycle.
source "$script_dir/candidate-smoke-cleanup.sh"

image="${CANDIDATE_IMAGE:-}"
candidate_plugin_dir=""
panel_dir=""
timeout_seconds="60"
poll_interval_seconds="1"

usage() {
  cat >&2 <<'EOF'
usage: test-candidate-smoke.sh --image IMAGE --candidate-plugin-dir DIR --panel-dir DIR [options]

The plugin and panel directories must be candidate-only directories under
runtime/candidates/. The active runtime directories and separate manifest
arguments are never accepted.

options:
  --image IMAGE                    candidate image to run
  --candidate-plugin-dir DIR      candidate plugin directory
  --panel-dir DIR                 candidate panel directory
  --timeout-seconds N             bounded readiness deadline (default: 60)
  --poll-interval-seconds N       polling interval (default: 1)
  -h, --help                      show this help
EOF
}

die() {
  printf 'candidate smoke: %s\n' "$*" >&2
  exit 1
}

require_command() {
  local command_name=$1
  command -v "$command_name" >/dev/null 2>&1 || die "required command is missing: $command_name"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --image)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      image=$2
      shift 2
      ;;
    --candidate-plugin-dir)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      candidate_plugin_dir=$2
      shift 2
      ;;
    --panel-dir)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      panel_dir=$2
      shift 2
      ;;
    --timeout-seconds)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      timeout_seconds=$2
      shift 2
      ;;
    --poll-interval-seconds)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      poll_interval_seconds=$2
      shift 2
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      printf 'candidate smoke: unknown argument: %s\n' "$1" >&2
      usage
      exit 2
      ;;
  esac
done

[[ -n "$image" ]] || { usage; exit 2; }
[[ -n "$candidate_plugin_dir" ]] || { usage; exit 2; }
[[ -n "$panel_dir" ]] || { usage; exit 2; }

case "$timeout_seconds" in
  ''|*[!0-9]*) die "invalid timeout seconds: $timeout_seconds" ;;
esac
(( timeout_seconds > 0 )) || die "timeout seconds must be positive"
case "$poll_interval_seconds" in
  ''|*[!0-9]*) die "invalid poll interval seconds: $poll_interval_seconds" ;;
esac

if [[ "$candidate_plugin_dir" != /* ]]; then
  candidate_plugin_dir="$workspace_dir/$candidate_plugin_dir"
fi
if [[ "$panel_dir" != /* ]]; then
  panel_dir="$workspace_dir/$panel_dir"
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
    *"/../"*|*"/.."|*"/./"*|*"/.") die "path contains traversal segments: $1" ;;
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

resolve_candidate_directory() {
  local label=$1 path=$2
  [[ "$path" == /* ]] || path="$workspace_dir/$path"
  path=$(normalize_path_slashes "$path")
  reject_traversal "$path"
  [[ -d "$path" ]] || die "$label is not a directory: $path"
  assert_no_symlink_components "$path"
  path=$(CDPATH= cd -P -- "$path" && pwd -P)
  if [[ "$path" == "$active_plugin_dir" || "$path" == "$active_panel_dir" ]]; then
    die "$label points at an active runtime path: $path"
  fi
  case "$path/" in
    "$candidate_root"/*) ;;
    *) die "$label must be under runtime/candidates: $path" ;;
  esac
  printf '%s\n' "$path"
}

candidate_plugin_dir=$(resolve_candidate_directory candidate-plugin-dir "$candidate_plugin_dir")
panel_dir=$(resolve_candidate_directory panel-dir "$panel_dir")

[[ "$candidate_plugin_dir" != "$active_plugin_dir" ]] || die "active plugin directory is not a candidate input"
[[ "$panel_dir" != "$active_panel_dir" ]] || die "active panel directory is not a candidate input"

for command_name in jq find stat wc tr awk sed date mktemp cp chmod mkdir rm sleep; do
  require_command "$command_name"
done
if command -v sha256sum >/dev/null 2>&1; then
  checksum_command=sha256sum
else
  require_command shasum
  checksum_command=shasum
fi

hash_file() {
  local path=$1
  if [[ "$checksum_command" == "sha256sum" ]]; then
    sha256sum "$path" | awk '{print $1}'
  else
    shasum -a 256 "$path" | awk '{print $1}'
  fi
}

file_mode() {
  local path=$1
  local mode
  if mode=$(stat -c '%a' "$path" 2>/dev/null); then
    printf '%04d\n' "$((10#$mode))"
  else
    mode=$(stat -f '%Lp' "$path")
    printf '%04d\n' "$((10#$mode))"
  fi
}

file_size() {
  wc -c <"$1" | tr -d '[:space:]'
}

reject_unexpected_members() {
  local directory=$1
  local kind=$2
  local member basename_member
  while IFS= read -r -d '' member; do
    basename_member=${member##*/}
    case "$kind:$basename_member" in
      plugin:claude-responses-replay.so.next|plugin:cpa-apply-patch-v0.4.4.so|plugin:codex-token-usage.so|plugin:candidate-plugin-manifest.json|panel:management.html|panel:management.manifest.json)
        ;;
      *)
        die "unexpected $kind candidate member: $member"
        ;;
    esac
    [[ ! -L "$member" ]] || die "candidate member must not be a symlink: $member"
  done < <(find "$directory" -mindepth 1 -maxdepth 1 -print0)
}

validate_regular_file() {
  local label=$1
  local path=$2
  [[ -f "$path" ]] || die "$label is not a regular file: $path"
  [[ ! -L "$path" ]] || die "$label must not be a symlink: $path"
}

candidate_manifest="$candidate_plugin_dir/candidate-plugin-manifest.json"
validate_regular_file candidate-plugin-manifest "$candidate_manifest"
[[ "$(file_mode "$candidate_manifest")" == "0644" ]] || die "candidate plugin manifest must have mode 0644"
reject_unexpected_members "$candidate_plugin_dir" plugin

expected_plugin_ids=(claude-responses-replay cpa-apply-patch codex-token-usage)
expected_plugin_files=(claude-responses-replay.so.next cpa-apply-patch-v0.4.4.so codex-token-usage.so)
expected_plugin_versions=(0.2.0 0.4.4 0.1.43)

jq -e \
  '(.schema_version == 1) and
   (.kind == "cliproxyapi-plugin-manifest") and
   ((.allowed_members | type) == "array") and
   ((.allowed_members | sort) == ["claude-responses-replay.so.next", "codex-token-usage.so", "cpa-apply-patch-v0.4.4.so"]) and
   ((.plugins | type) == "array") and (.plugins | length == 3) and
   (([.plugins[].id] | sort) == ["claude-responses-replay", "codex-token-usage", "cpa-apply-patch"]) and
   (all(.plugins[]; (.id | type == "string" and length > 0) and
     (.filename | type == "string" and length > 0) and
     (.mode | type == "string" and test("^[0-7]{4}$")) and
     (.size | type == "number" and . >= 0) and
     (.sha256 | type == "string" and test("^[0-9a-f]{64}$")) and
     (.version | type == "string" and length > 0)))' \
  "$candidate_manifest" >/dev/null || die "candidate plugin manifest has an invalid schema or member set"

for index in "${!expected_plugin_ids[@]}"; do
  plugin_id=${expected_plugin_ids[$index]}
  expected_file=${expected_plugin_files[$index]}
  expected_version=${expected_plugin_versions[$index]}
  plugin_file="$candidate_plugin_dir/$expected_file"
  validate_regular_file "candidate plugin $plugin_id" "$plugin_file"

  manifest_file=$(jq -er --arg id "$plugin_id" 'first(.plugins[] | select(.id == $id) | .filename)' "$candidate_manifest") || die "manifest is missing plugin $plugin_id"
  manifest_version=$(jq -er --arg id "$plugin_id" 'first(.plugins[] | select(.id == $id) | .version)' "$candidate_manifest") || die "manifest is missing version for plugin $plugin_id"
  [[ "$manifest_file" == "$expected_file" ]] || die "plugin $plugin_id has unexpected filename: $manifest_file"
  [[ "$manifest_version" == "$expected_version" ]] || die "plugin $plugin_id has unexpected version: $manifest_version"

  manifest_mode=$(jq -er --arg id "$plugin_id" 'first(.plugins[] | select(.id == $id) | .mode)' "$candidate_manifest")
  manifest_size=$(jq -er --arg id "$plugin_id" 'first(.plugins[] | select(.id == $id) | .size)' "$candidate_manifest")
  manifest_sha=$(jq -er --arg id "$plugin_id" 'first(.plugins[] | select(.id == $id) | .sha256)' "$candidate_manifest")
  [[ "$(file_mode "$plugin_file")" == "$manifest_mode" ]] || die "plugin $plugin_id mode does not match manifest"
  [[ "$(file_size "$plugin_file")" == "$manifest_size" ]] || die "plugin $plugin_id size does not match manifest"
  [[ "$(hash_file "$plugin_file")" == "$manifest_sha" ]] || die "plugin $plugin_id checksum does not match manifest"
done

panel_manifest="$panel_dir/management.manifest.json"
panel_asset="$panel_dir/management.html"
validate_regular_file management-panel-manifest "$panel_manifest"
validate_regular_file management-panel "$panel_asset"
[[ "$(file_mode "$panel_manifest")" == "0644" ]] || die "management panel manifest must have mode 0644"
reject_unexpected_members "$panel_dir" panel

jq -e \
  '(.schema_version == 1) and
   (.kind == "cliproxyapi-panel-manifest") and
   (.path == "management.html") and
   (.mode | type == "string" and test("^[0-7]{4}$")) and
   (.size | type == "number" and . >= 1) and
   (.sha256 | type == "string" and test("^[0-9a-f]{64}$"))' \
  "$panel_manifest" >/dev/null || die "candidate management panel manifest has an invalid schema"

panel_mode=$(jq -er '.mode' "$panel_manifest")
panel_size=$(jq -er '.size' "$panel_manifest")
panel_sha=$(jq -er '.sha256' "$panel_manifest")
[[ "$(file_mode "$panel_asset")" == "$panel_mode" ]] || die "candidate management panel mode does not match manifest"
[[ "$(file_size "$panel_asset")" == "$panel_size" ]] || die "candidate management panel size does not match manifest"
[[ "$(hash_file "$panel_asset")" == "$panel_sha" ]] || die "candidate management panel checksum does not match manifest"

for command_name in docker curl; do
  require_command "$command_name"
done

smoke_root=""
smoke_name=""
smoke_container_started=0
cleanup_running=0

cleanup() {
  local primary_rc=$?
  run_candidate_smoke_cleanup "$primary_rc"
}

smoke_root=$(mktemp -d "${TMPDIR:-/tmp}/cliproxyapi-candidate-smoke.XXXXXX")
smoke_name="cliproxyapi-candidate-smoke-$(date -u '+%Y%m%dT%H%M%SZ')-$$-${RANDOM}"
trap cleanup EXIT HUP INT TERM

mkdir -p "$smoke_root/auth" "$smoke_root/logs" "$smoke_root/plugins" "$smoke_root/static"
chmod 0700 "$smoke_root/auth"

printf '%s\n' 'codex-fixture-1' >"$smoke_root/auth/codex-fixture-1.fixture"
printf '%s\n' 'codex-fixture-2' >"$smoke_root/auth/codex-fixture-2.fixture"

cat >"$smoke_root/config.yaml" <<'EOF'
host: "0.0.0.0"
port: 8317
tls:
  enable: false
remote-management:
  allow-remote: true
  secret-key: "smoke-management-key"
  disable-control-panel: false
  disable-auto-update-panel: true
auth-dir: "/root/.cli-proxy-api"
api-keys:
  - "smoke-api-key"
debug: false
logging-to-file: false
usage-statistics-enabled: false
plugins:
  enabled: true
  dir: "/CLIProxyAPI/plugins"
  configs:
    claude-responses-replay:
      enabled: true
      state_file: "/root/.cli-proxy-api/claude-responses-replay-smoke.json"
    cpa-apply-patch:
      enabled: true
    codex-token-usage:
      enabled: true
codex-api-key:
  - api-key: "smoke-codex-api-key-1"
    prefix: "codex-fixture-1"
    base-url: "http://127.0.0.1:9"
  - api-key: "smoke-codex-api-key-2"
    prefix: "codex-fixture-2"
    base-url: "http://127.0.0.1:9"
ws-auth: true
EOF

printf '%s\n' 'codex-fixture-1/gpt-6-astra' 'codex-fixture-2/gpt-6-astra' 'gpt-6-astra' >"$smoke_root/expected-models.lines"
jq -R -s 'split("\n") | map(select(length > 0))' "$smoke_root/expected-models.lines" >"$smoke_root/expected-models.json"

for plugin_file in "${expected_plugin_files[@]}"; do
  if [[ "$plugin_file" == "claude-responses-replay.so.next" ]]; then
    continue
  fi
  source_file="$candidate_plugin_dir/$plugin_file"
  destination_file="$smoke_root/plugins/$plugin_file"
  cp -p "$source_file" "$destination_file"
  chmod "$(jq -er --arg filename "$plugin_file" 'first(.plugins[] | select(.filename == $filename) | .mode)' "$candidate_manifest")" "$destination_file"
done
cp -p "$candidate_plugin_dir/claude-responses-replay.so.next" "$smoke_root/plugins/claude-responses-replay.so"
chmod "$(jq -er --arg filename claude-responses-replay.so.next 'first(.plugins[] | select(.filename == $filename) | .mode)' "$candidate_manifest")" "$smoke_root/plugins/claude-responses-replay.so"
cp -p "$panel_asset" "$smoke_root/static/management.html"
chmod "$panel_mode" "$smoke_root/static/management.html"

management_curl_config="$smoke_root/management.curlrc"
api_curl_config="$smoke_root/api.curlrc"
printf '%s\n' 'header = "X-Management-Key: smoke-management-key"' >"$management_curl_config"
printf '%s\n' 'header = "Authorization: Bearer smoke-api-key"' >"$api_curl_config"
chmod 0600 "$management_curl_config" "$api_curl_config"

smoke_container_started=1
docker run --pull=never -d --name "$smoke_name" \
  --env MANAGEMENT_STATIC_PATH=/CLIProxyAPI/static/management.html \
  --publish 127.0.0.1::8317 \
  --mount "type=bind,src=$smoke_root/config.yaml,dst=/CLIProxyAPI/config.yaml,readonly" \
  --mount "type=bind,src=$smoke_root/auth,dst=/root/.cli-proxy-api" \
  --mount "type=bind,src=$smoke_root/logs,dst=/CLIProxyAPI/logs" \
  --mount "type=bind,src=$smoke_root/plugins,dst=/CLIProxyAPI/plugins,readonly" \
  --mount "type=bind,src=$smoke_root/static,dst=/CLIProxyAPI/static,readonly" \
  "$image" >/dev/null

mapped_port=$(docker port "$smoke_name" 8317/tcp | sed -n 's/.*:\([0-9][0-9]*\)$/\1/p' | sed -n '1p')
[[ "$mapped_port" =~ ^[0-9]+$ ]] || die "Docker did not return a dynamic host port"
(( mapped_port > 0 )) || die "Docker returned an invalid host port"
base_url="http://127.0.0.1:$mapped_port"

management_response="$smoke_root/plugins.json"
models_response="$smoke_root/models.json"
deadline=$((SECONDS + timeout_seconds))
while (( SECONDS < deadline )); do
  root_code=$(curl -sS -o /dev/null -w '%{http_code}' "$base_url/" 2>/dev/null || true)
  panel_code=$(curl -sS -o /dev/null -w '%{http_code}' "$base_url/management.html" 2>/dev/null || true)
  management_code=$(curl -sS --config "$management_curl_config" -o "$management_response" -w '%{http_code}' \
    "$base_url/v0/management/plugins" 2>/dev/null || true)
  models_code=$(curl -sS --config "$api_curl_config" -o "$models_response" -w '%{http_code}' \
    "$base_url/v1/models" 2>/dev/null || true)

  models_ok=1
  if [[ "$models_code" != "200" ]] || ! jq -e --slurpfile expected "$smoke_root/expected-models.json" '
      .data as $data |
      (($data | type) == "array" and ($data | length) > 0) and
      (([$data[] | .id] | length) == ([$data[] | .id] | unique | length)) and
      (all($expected[0][]; . as $wanted | any($data[]; .id == $wanted))) and
      (([$data[] | .id | select(. == "gpt-6-astra" or test("/gpt-6-astra$"))] | sort) ==
        ["codex-fixture-1/gpt-6-astra", "codex-fixture-2/gpt-6-astra", "gpt-6-astra"])
    ' "$models_response" >/dev/null 2>&1; then
    models_ok=0
  fi

  plugins_ok=1
  if [[ "$management_code" != "200" ]] || ! jq -e --slurpfile expected "$candidate_manifest" '
      (.plugins // []) as $plugins |
      ($expected[0].plugins // []) as $wanted |
      (($plugins | map(select(.id == "claude-responses-replay" or .id == "cpa-apply-patch" or .id == "codex-token-usage")) | length) == 3) and
      (all($wanted[]; . as $want |
        any($plugins[];
          .id == $want.id and
          .registered == true and
          .enabled == true and
          .effective_enabled == true and
          (.metadata.version? // "") == $want.version and
          ((.load_error? // .error? // "") == "")
        )))
    ' "$management_response" >/dev/null 2>&1; then
    plugins_ok=0
  fi

  if [[ "$root_code" == "200" && "$panel_code" == "200" && "$management_code" == "200" && "$models_code" == "200" ]] \
    && (( models_ok == 1 )) && (( plugins_ok == 1 )); then
    inspect_summary=$(docker inspect --format '{{.Name}}|{{.Config.Image}}|{{.Image}}|{{.State.Status}}|{{.RestartCount}}|{{.HostConfig.RestartPolicy.Name}}|{{range .Mounts}}{{.Destination}}:{{.RW}}|{{end}}' "$smoke_name")
    model_summary=$(jq -c '{astra_routes: [.data[] | select(.id == "codex-fixture-1/gpt-6-astra" or .id == "codex-fixture-2/gpt-6-astra") | .id], shared_astra: ([.data[] | select(.id == "gpt-6-astra") | .id])}' "$models_response")
    plugin_summary=$(jq -c '{plugins: [.plugins[] | select(.id == "claude-responses-replay" or .id == "cpa-apply-patch" or .id == "codex-token-usage") | {id, registered, enabled, effective_enabled, version: (.metadata.version // ""), load_error: (.load_error? // .error? // "")}]}' "$management_response")
    printf 'candidate smoke inspect=%s\n' "$inspect_summary"
    printf 'candidate smoke models=%s\n' "$model_summary"
    printf 'candidate smoke plugins=%s\n' "$plugin_summary"
    printf 'candidate smoke passed image=%s container=%s host_port=%s plugins=3 models=3\n' \
      "$image" "$smoke_name" "$mapped_port"
    exit 0
  fi
  sleep "$poll_interval_seconds"
done

printf 'candidate smoke timed out image=%s container=%s last_http=root:%s panel:%s management:%s models:%s\n' \
  "$image" "$smoke_name" "$root_code" "$panel_code" "$management_code" "$models_code" >&2
exit 1
