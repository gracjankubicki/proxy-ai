#!/usr/bin/env bash

set -Eeuo pipefail

# Fake harness for scripts/recreate-proxy.sh.
#
# Each scenario runs the real activation wrapper inside an isolated temporary
# workspace. Docker, curl, file, nm, and sleep are replaced by deterministic
# stubs, so this harness cannot touch the live proxy or its runtime mounts.

script_dir=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
workspace_dir=$(CDPATH= cd -- "$script_dir/.." && pwd)
real_script="$workspace_dir/scripts/recreate-proxy.sh"

[[ -f "$real_script" ]] || {
  printf 'missing script under test: %s\n' "$real_script" >&2
  exit 1
}

temp_root=${TMPDIR:-/tmp}
temp_root=${temp_root%/}
work_root=$(CDPATH= cd -- "$(mktemp -d "$temp_root/recreate-harness.XXXXXX")" && pwd -P)
cleanup_harness() {
  rm -rf -- "$work_root"
}
trap cleanup_harness EXIT HUP INT TERM

passed=0
failed=0

check() {
  local label=$1
  local actual=$2
  local expected=$3
  if [[ "$actual" == "$expected" ]]; then
    ((passed += 1))
    printf '    ok   %s (%s)\n' "$label" "$actual"
  else
    ((failed += 1))
    printf '    FAIL %s: expected=%s actual=%s\n' "$label" "$expected" "$actual"
  fi
}

check_nonzero() {
  local label=$1
  local actual=$2
  if [[ "$actual" -ne 0 ]]; then
    ((passed += 1))
    printf '    ok   %s (status=%s)\n' "$label" "$actual"
  else
    ((failed += 1))
    printf '    FAIL %s: expected a nonzero status\n' "$label"
  fi
}

scenario_header() {
  printf '\n== %s\n' "$1"
}

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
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

write_plugin_manifest() {
  local kind=$1
  local manifest replay_file cpa_file codex_file replay_name cpa_name codex_name
  local replay_sha cpa_sha codex_sha replay_mode cpa_mode codex_mode
  local replay_size cpa_size codex_size

  if [[ "$kind" == candidate ]]; then
    manifest="$candidate_plugin_dir/candidate-plugin-manifest.json"
    replay_file="$candidate_plugin_dir/claude-responses-replay.so.next"
    cpa_file="$candidate_plugin_dir/cpa-apply-patch-v0.4.4.so"
    codex_file="$candidate_plugin_dir/codex-token-usage.so"
    replay_name=claude-responses-replay.so.next
    cpa_name=cpa-apply-patch-v0.4.4.so
    codex_name=codex-token-usage.so
  else
    manifest="$rollback_plugin_dir/rollback-plugin-manifest.json"
    replay_file="$rollback_plugin_dir/claude-responses-replay.so"
    cpa_file="$rollback_plugin_dir/cpa-apply-patch-v0.4.4.so"
    codex_file="$rollback_plugin_dir/codex-token-usage.so"
    replay_name=claude-responses-replay.so
    cpa_name=cpa-apply-patch-v0.4.4.so
    codex_name=codex-token-usage.so
  fi

  replay_sha=$(sha256_file "$replay_file")
  cpa_sha=$(sha256_file "$cpa_file")
  codex_sha=$(sha256_file "$codex_file")
  replay_mode=$(file_mode "$replay_file")
  cpa_mode=$(file_mode "$cpa_file")
  codex_mode=$(file_mode "$codex_file")
  replay_size=$(file_size "$replay_file")
  cpa_size=$(file_size "$cpa_file")
  codex_size=$(file_size "$codex_file")

  jq -n \
    --arg replay_name "$replay_name" --arg cpa_name "$cpa_name" --arg codex_name "$codex_name" \
    --arg replay_sha "$replay_sha" --arg cpa_sha "$cpa_sha" --arg codex_sha "$codex_sha" \
    --arg replay_mode "$replay_mode" --arg cpa_mode "$cpa_mode" --arg codex_mode "$codex_mode" \
    --argjson replay_size "$replay_size" --argjson cpa_size "$cpa_size" --argjson codex_size "$codex_size" \
    '{schema_version: 1, kind: "cliproxyapi-plugin-manifest",
      allowed_members: [$replay_name, $cpa_name, $codex_name],
      plugins: [
        {id: "claude-responses-replay", filename: $replay_name, mode: $replay_mode, size: $replay_size, sha256: $replay_sha, version: "0.2.0"},
        {id: "cpa-apply-patch", filename: $cpa_name, mode: $cpa_mode, size: $cpa_size, sha256: $cpa_sha, version: "0.4.4"},
        {id: "codex-token-usage", filename: $codex_name, mode: $codex_mode, size: $codex_size, sha256: $codex_sha, version: "0.1.43"}
      ]}' >"$manifest"
  chmod 0644 "$manifest"
}

write_panel_manifest() {
  local size mode sha
  size=$(file_size "$candidate_panel_path")
  mode=$(file_mode "$candidate_panel_path")
  sha=$(sha256_file "$candidate_panel_path")
  jq -n \
    --argjson size "$size" --arg mode "$mode" --arg sha "$sha" \
    '{schema_version: 1, kind: "cliproxyapi-panel-manifest", path: "management.html",
      mode: $mode, size: $size, sha256: $sha}' >"$candidate_panel_manifest"
  chmod 0644 "$candidate_panel_manifest"
}

write_management_response() {
  if [[ "$readiness_mode" == replay-disabled || "$readiness_mode" == replay-disabled-load-error || "$readiness_mode" == replay-disabled-fail-first ]]; then
    local replay_error=""
    [[ "$readiness_mode" == replay-disabled-load-error ]] && replay_error="boom"
    jq -n --arg err "$replay_error" '{plugins: [
      {id: "claude-responses-replay", registered: false, enabled: false, effective_enabled: false, load_error: $err, metadata: null},
      {id: "cpa-apply-patch", registered: true, enabled: true, effective_enabled: true, metadata: {version: "0.4.4"}},
      {id: "codex-token-usage", registered: true, enabled: true, effective_enabled: true, metadata: {version: "0.1.43"}}
    ]}' >"$state/management.json"
  elif [[ "$readiness_mode" == missing-first ]]; then
    jq -n '{plugins: [
      {id: "claude-responses-replay", registered: true, enabled: true, effective_enabled: true, metadata: {version: "0.2.0"}},
      {id: "cpa-apply-patch", registered: true, enabled: true, effective_enabled: true, metadata: {version: "0.4.4"}}
    ]}' >"$state/management.json"
  else
    jq -n '{plugins: [
      {id: "claude-responses-replay", registered: true, enabled: true, effective_enabled: true, metadata: {version: "0.2.0"}},
      {id: "cpa-apply-patch", registered: true, enabled: true, effective_enabled: true, metadata: {version: "0.4.4"}},
      {id: "codex-token-usage", registered: true, enabled: true, effective_enabled: true, metadata: {version: "0.1.43"}}
    ]}' >"$state/management.json"
  fi
}

setup_case() {
  local name=$1
  readiness_mode=$2
  env_dir="$work_root/$name"
  state="$env_dir/state"
  runtime="$env_dir/runtime"
  bin_dir="$env_dir/bin"
  candidate_plugin_dir="$runtime/candidates/v7.2.157/$name/plugins/linux/arm64"
  candidate_panel_dir="$runtime/candidates/v7.2.157/$name/static"
  candidate_panel_path="$candidate_panel_dir/management.html"
  candidate_panel_manifest="$candidate_panel_dir/management.manifest.json"
  active_plugin_dir="$runtime/plugins/linux/arm64"
  rollback_plugin_dir="$active_plugin_dir/.rollback-v7.2.151-5208aec"
  active_panel_path="$runtime/static/management.html"
  panel_backup_path="$runtime/backups/management.html"

  mkdir -p \
    "$env_dir/scripts" "$runtime/logs" "$runtime/static" "$runtime/backups" \
    "$candidate_plugin_dir" "$candidate_panel_dir" "$active_plugin_dir" \
    "$rollback_plugin_dir" "$bin_dir" "$state"
  cp -- "$real_script" "$env_dir/scripts/recreate-proxy.sh"

  printf 'services: {}\n' >"$runtime/docker-compose.yml"
  printf 'fake-management-key\n' >"$runtime/management-key.txt"

  printf 'candidate replay plugin bytes\n' >"$candidate_plugin_dir/claude-responses-replay.so.next"
  printf 'candidate apply-patch plugin bytes\n' >"$candidate_plugin_dir/cpa-apply-patch-v0.4.4.so"
  printf 'candidate token-usage plugin bytes\n' >"$candidate_plugin_dir/codex-token-usage.so"
  chmod 0644 "$candidate_plugin_dir/claude-responses-replay.so.next"
  chmod 0755 "$candidate_plugin_dir/cpa-apply-patch-v0.4.4.so" "$candidate_plugin_dir/codex-token-usage.so"

  printf 'rollback replay plugin bytes\n' >"$rollback_plugin_dir/claude-responses-replay.so"
  printf 'rollback apply-patch plugin bytes\n' >"$rollback_plugin_dir/cpa-apply-patch-v0.4.4.so"
  printf 'rollback token-usage plugin bytes\n' >"$rollback_plugin_dir/codex-token-usage.so"
  chmod 0644 "$rollback_plugin_dir/claude-responses-replay.so"
  chmod 0755 "$rollback_plugin_dir/cpa-apply-patch-v0.4.4.so" "$rollback_plugin_dir/codex-token-usage.so"
  cp -p "$rollback_plugin_dir/claude-responses-replay.so" "$active_plugin_dir/claude-responses-replay.so"
  cp -p "$rollback_plugin_dir/cpa-apply-patch-v0.4.4.so" "$active_plugin_dir/cpa-apply-patch-v0.4.4.so"
  cp -p "$rollback_plugin_dir/codex-token-usage.so" "$active_plugin_dir/codex-token-usage.so"

  printf 'active management panel bytes\n' >"$active_panel_path"
  chmod 0640 "$active_panel_path"
  printf 'candidate management panel bytes\n' >"$candidate_panel_path"
  chmod 0644 "$candidate_panel_path"

  write_plugin_manifest candidate
  write_plugin_manifest rollback
  write_panel_manifest
  write_management_response

  jq -n '{data: [{id: "codex-1/gpt-6-astra"}, {id: "codex-2/gpt-6-astra"}]}' >"$state/models.json"
  jq -n '{
    "1455/tcp": [{HostIp: "127.0.0.1", HostPort: "1455"}, {HostIp: "::1", HostPort: "1455"}],
    "51121/tcp": [{HostIp: "127.0.0.1", HostPort: "51121"}, {HostIp: "::1", HostPort: "51121"}],
    "54545/tcp": [{HostIp: "127.0.0.1", HostPort: "54545"}, {HostIp: "::1", HostPort: "54545"}],
    "8317/tcp": [{HostIp: "127.0.0.1", HostPort: "8317"}]
  }' >"$state/port_bindings.json"
  jq -n '[
    {Type: "bind", Source: "/fake/runtime/logs", Destination: "/CLIProxyAPI/logs", Mode: "rw", RW: true},
    {Type: "bind", Source: "/fake/runtime/plugins", Destination: "/CLIProxyAPI/plugins", Mode: "rw", RW: true},
    {Type: "bind", Source: "/fake/runtime/static", Destination: "/CLIProxyAPI/static", Mode: "ro", RW: false},
    {Type: "bind", Source: "/fake/runtime/config.yaml", Destination: "/CLIProxyAPI/config.yaml", Mode: "rw", RW: true},
    {Type: "bind", Source: "/fake/runtime/auth", Destination: "/root/.cli-proxy-api", Mode: "rw", RW: true}
  ]' >"$state/mounts.json"
  printf '0\n' >"$state/restart_count"
  printf 'unless-stopped\n' >"$state/restart_policy"
  printf '%s\n' "$active_panel_path" >"$state/active_panel_path"
  printf 'fake:target sha256:candidate\nfake:rollback sha256:stable\n' >"$state/images"
  printf 'fake:target\n' >"$state/target_tag"
  printf 'sha256:stable\n' >"$state/container_image"
  printf 'running\n' >"$state/container_status"
  printf '%s\n' "$readiness_mode" >"$state/readiness_mode"
  printf '0\n' >"$state/recreate_count"
  : >"$state/docker_calls.log"
  : >"$state/curl_configs.log"
  : >"$state/up_images.log"
  : >"$state/rollback_image_inspects"
  write_stubs

  old_panel_sha=$(sha256_file "$active_panel_path")
  old_panel_mode=$(file_mode "$active_panel_path")
  candidate_panel_sha=$(sha256_file "$candidate_panel_path")
  candidate_panel_mode=$(file_mode "$candidate_panel_path")
  rollback_replay_sha=$(sha256_file "$rollback_plugin_dir/claude-responses-replay.so")
  rollback_cpa_sha=$(sha256_file "$rollback_plugin_dir/cpa-apply-patch-v0.4.4.so")
  rollback_codex_sha=$(sha256_file "$rollback_plugin_dir/codex-token-usage.so")
  candidate_replay_sha=$(sha256_file "$candidate_plugin_dir/claude-responses-replay.so.next")
  candidate_cpa_sha=$(sha256_file "$candidate_plugin_dir/cpa-apply-patch-v0.4.4.so")
  candidate_codex_sha=$(sha256_file "$candidate_plugin_dir/codex-token-usage.so")
  rollback_manifest_sha=$(sha256_file "$rollback_plugin_dir/rollback-plugin-manifest.json")
}

write_stubs() {
  cat >"$bin_dir/docker" <<'STUB'
#!/bin/sh
state=${FAKE_STATE:?}
images_file="$state/images"
printf 'docker %s\n' "$*" >>"$state/docker_calls.log"

resolve() {
  ref=$1
  case "$ref" in
    sha256:*)
      awk -v image_id="$ref" '$2 == image_id { found = 1 } END { exit found ? 0 : 1 }' "$images_file" || return 1
      printf '%s\n' "$ref"
      ;;
    *)
      awk -v image_ref="$ref" '$1 == image_ref { image_id = $2 } END { if (image_id == "") exit 1; print image_id }' "$images_file"
      ;;
  esac
}

replace_tag() {
  source_ref=$1
  target_ref=$2
  image_id=$(resolve "$source_ref") || return 1
  tmp="$images_file.tmp.$$"
  awk -v image_ref="$target_ref" '$1 != image_ref' "$images_file" >"$tmp"
  printf '%s %s\n' "$target_ref" "$image_id" >>"$tmp"
  mv -f "$tmp" "$images_file"
}

case "${1:-}" in
  compose)
    operation=''
    for argument in "$@"; do
      case "$argument" in
        config) operation=config ;;
        up) operation=up ;;
      esac
    done
    case "$operation" in
      config)
        exit 0
        ;;
      up)
        count=$(cat "$state/recreate_count")
        count=$((count + 1))
        printf '%s\n' "$count" >"$state/recreate_count"
        image_ref=$(cat "$state/target_tag")
        image_id=$(resolve "$image_ref") || exit 1
        printf '%s\n' "$image_id" >"$state/container_image"
        printf 'running\n' >"$state/container_status"
        printf '%s\n' "$image_id" >>"$state/up_images.log"
        printf ' Container fake-cliproxyapi Started\n'
        exit 0
        ;;
      *)
        exit 1
        ;;
    esac
    ;;
  image)
    case "${2:-}" in
      inspect)
        if image_id=$(resolve "${3:-}"); then
          if [ "${3:-}" = fake:rollback ]; then
            inspect_count=$(cat "$state/rollback_image_inspects")
            inspect_count=$((inspect_count + 1))
            printf '%s\n' "$inspect_count" >"$state/rollback_image_inspects"
            if [ "$inspect_count" -ge 2 ] && [ "${FAKE_FAIL_FINAL_IMAGE_INSPECT:-0}" = 1 ]; then
              printf 'Error response from daemon: injected final image inspect failure\n' >&2
              exit 1
            fi
            if [ "$inspect_count" -ge 2 ] && [ "${FAKE_FAIL_FINAL_PANEL_ASSERT:-0}" = 1 ] && [ ! -e "${FAKE_FAILURE_MARKER:-}" ]; then
              active_panel=$(cat "$state/active_panel_path")
              printf 'injected final panel readback failure\n' >>"$active_panel"
              : >"${FAKE_FAILURE_MARKER}"
            fi
          fi
          printf '%s\n' "$image_id"
          exit 0
        fi
        printf 'Error response from daemon: No such image: %s\n' "${3:-}" >&2
        exit 1
        ;;
      tag)
        replace_tag "${3:-}" "${4:-}"
        ;;
      rm)
        target_ref=${3:-}
        tmp="$images_file.tmp.$$"
        awk -v image_ref="$target_ref" '$1 != image_ref' "$images_file" >"$tmp"
        mv -f "$tmp" "$images_file"
        exit 0
        ;;
      *)
        exit 1
        ;;
    esac
    ;;
  inspect)
    format=${4:-}
    mode=$(cat "$state/readiness_mode")
    count=$(cat "$state/recreate_count")
    case "$format" in
      '{{.Image}}')
        cat "$state/container_image"
        ;;
      '{{.State.Status}}')
        cat "$state/container_status"
        ;;
      '{{.RestartCount}}')
        if [ "$mode" = bad-restart-count ] && [ "$count" -eq 1 ]; then
          printf '1\n'
        else
          cat "$state/restart_count"
        fi
        ;;
      '{{.HostConfig.RestartPolicy.Name}}')
        if [ "$mode" = bad-restart-policy ] && [ "$count" -eq 1 ]; then
          printf 'always\n'
        else
          cat "$state/restart_policy"
        fi
        ;;
      '{{json .HostConfig.PortBindings}}')
        if [ "$mode" = bad-port-bindings ] && [ "$count" -eq 1 ]; then
          jq -n '{
            "1455/tcp": [{HostIp: "0.0.0.0", HostPort: "1455"}],
            "51121/tcp": [{HostIp: "127.0.0.1", HostPort: "51121"}, {HostIp: "::1", HostPort: "51121"}],
            "54545/tcp": [{HostIp: "127.0.0.1", HostPort: "54545"}, {HostIp: "::1", HostPort: "54545"}],
            "8317/tcp": [{HostIp: "127.0.0.1", HostPort: "8317"}]
          }'
        else
          cat "$state/port_bindings.json"
        fi
        ;;
      '{{json .Mounts}}')
        if [ "$mode" = bad-mounts ] && [ "$count" -eq 1 ]; then
          jq -n '[
            {Type: "bind", Source: "/fake/runtime/logs", Destination: "/CLIProxyAPI/logs", Mode: "rw", RW: true},
            {Type: "bind", Source: "/fake/runtime/plugins", Destination: "/CLIProxyAPI/plugins", Mode: "rw", RW: true},
            {Type: "bind", Source: "/fake/runtime/static", Destination: "/CLIProxyAPI/static", Mode: "rw", RW: true},
            {Type: "bind", Source: "/fake/runtime/config.yaml", Destination: "/CLIProxyAPI/config.yaml", Mode: "rw", RW: true},
            {Type: "bind", Source: "/fake/runtime/auth", Destination: "/root/.cli-proxy-api", Mode: "rw", RW: true}
          ]'
        else
          cat "$state/mounts.json"
        fi
        ;;
      *)
        exit 1
        ;;
    esac
    exit 0
    ;;
  *)
    exit 1
    ;;
esac
STUB

  cat >"$bin_dir/curl" <<'STUB'
#!/bin/sh
state=${FAKE_STATE:?}
output=''
config=''
url=''
while [ "$#" -gt 0 ]; do
  case "$1" in
    -o|--output)
      output=$2
      shift 2
      ;;
    --config)
      config=$2
      shift 2
      ;;
    -w|--write-out)
      shift 2
      ;;
    http://*|https://*)
      url=$1
      shift
      ;;
    *)
      shift
      ;;
  esac
done

if [ -n "$config" ]; then
  printf '%s\n' "$config" >>"$state/curl_configs.log"
fi

status=200
mode=$(cat "$state/readiness_mode")
count=$(cat "$state/recreate_count")
if { [ "$mode" = fail-first ] || [ "$mode" = replay-disabled-fail-first ]; } && [ "$count" -eq 1 ]; then
  status=503
fi

if [ -n "$output" ] && [ "$output" != /dev/null ]; then
  case "$url" in
    */v0/management/plugins)
      cp "$state/management.json" "$output"
      ;;
    */v1/models)
      if [ "$mode" = bad-model-routes ] && [ "$count" -eq 1 ]; then
        jq -n '{data: [{id: "gpt-6-astra"}, {id: "codex-1/gpt-6-astra"}]}' >"$output"
      elif [ "$mode" = shared-astra-routes ]; then
        jq -n '{data: [{id: "gpt-6-astra"}, {id: "codex-1/gpt-6-astra"}, {id: "codex-2/gpt-6-astra"}]}' >"$output"
      elif [ "$mode" = duplicate-shared-astra ] && [ "$count" -eq 1 ]; then
        jq -n '{data: [{id: "gpt-6-astra"}, {id: "gpt-6-astra"}, {id: "codex-1/gpt-6-astra"}, {id: "codex-2/gpt-6-astra"}]}' >"$output"
      else
        cp "$state/models.json" "$output"
      fi
      ;;
    *)
      : >"$output"
      ;;
  esac
fi

printf '%s' "$status"
exit 0
STUB

  cat >"$bin_dir/file" <<'STUB'
#!/bin/sh
printf '%s: ELF 64-bit LSB shared object, ARM aarch64, version 1 (SYSV), dynamically linked\n' "${1:-}"
STUB

  cat >"$bin_dir/nm" <<'STUB'
#!/bin/sh
printf '0000000000000000 T cliproxy_plugin_init\n'
STUB

  cat >"$bin_dir/sleep" <<'STUB'
#!/bin/sh
exit 0
STUB

  cat >"$bin_dir/mktemp" <<'STUB'
#!/bin/sh
if [ "${FAKE_FAIL_PLUGIN_STAGE:-0}" = 1 ] && [ "${1:-}" = -d ] && case "${2:-}" in *"/.recreate-plugins."*) true ;; *) false ;; esac && [ ! -e "${FAKE_FAILURE_MARKER:-}" ]; then
  : >"${FAKE_FAILURE_MARKER}"
  printf 'injected plugin staging failure\n' >&2
  exit 1
fi
real_path=${PATH#"$FAKE_BIN_DIR:"}
PATH=$real_path
export PATH
exec mktemp "$@"
STUB

  cat >"$bin_dir/cp" <<'STUB'
#!/bin/sh
source_path=''
destination_path=''
for argument in "$@"; do
  case "$argument" in
    -*) ;;
    *)
      if [ -z "$source_path" ]; then source_path=$argument; else destination_path=$argument; fi
      ;;
  esac
done
if [ -n "${FAKE_FAIL_PLUGIN_CP:-}" ] && case "$source_path" in *"/candidates/"*"/$FAKE_FAIL_PLUGIN_CP") true ;; *) false ;; esac && case "$destination_path" in *"/.recreate-plugins."*) true ;; *) false ;; esac && [ ! -e "${FAKE_FAILURE_MARKER:-}" ]; then
  : >"${FAKE_FAILURE_MARKER}"
  printf 'injected plugin staging copy failure\n' >&2
  exit 1
fi
real_path=${PATH#"$FAKE_BIN_DIR:"}
PATH=$real_path
export PATH
exec cp "$@"
STUB

  cat >"$bin_dir/chmod" <<'STUB'
#!/bin/sh
target_path=''
for argument in "$@"; do
  case "$argument" in
    -*) ;;
    *) target_path=$argument ;;
  esac
done
if [ -n "${FAKE_FAIL_PLUGIN_CHMOD:-}" ] && case "$target_path" in *"/.recreate-plugins."*"/$FAKE_FAIL_PLUGIN_CHMOD") true ;; *) false ;; esac && [ ! -e "${FAKE_FAILURE_MARKER:-}" ]; then
  : >"${FAKE_FAILURE_MARKER}"
  printf 'injected plugin chmod failure\n' >&2
  exit 1
fi
real_path=${PATH#"$FAKE_BIN_DIR:"}
PATH=$real_path
export PATH
exec chmod "$@"
STUB

  cat >"$bin_dir/mv" <<'STUB'
#!/bin/sh
source_path=''
destination_path=''
for argument in "$@"; do
  case "$argument" in
    -*) ;;
    *)
      if [ -z "$source_path" ]; then source_path=$argument; else destination_path=$argument; fi
      ;;
  esac
done
if [ -n "${FAKE_FAIL_PLUGIN_MOVE:-}" ] && case "$source_path" in *"/.recreate-plugins."*"/$FAKE_FAIL_PLUGIN_MOVE") true ;; *) false ;; esac && case "$destination_path" in *"/plugins/linux/arm64/$FAKE_FAIL_PLUGIN_MOVE") true ;; *) false ;; esac && [ ! -e "${FAKE_FAILURE_MARKER:-}" ]; then
  : >"${FAKE_FAILURE_MARKER}"
  printf 'injected plugin move failure\n' >&2
  exit 1
fi
real_path=${PATH#"$FAKE_BIN_DIR:"}
PATH=$real_path
export PATH
if [ "${FAKE_CORRUPT_PANEL_SWAP:-0}" = 1 ] && case "$source_path" in *"/.management.html.candidate."*) true ;; *) false ;; esac && case "$destination_path" in *"/static/management.html") true ;; *) false ;; esac && [ ! -e "${FAKE_FAILURE_MARKER:-}" ]; then
  mv "$@"
  move_rc=$?
  if [ "$move_rc" -ne 0 ]; then exit "$move_rc"; fi
  printf 'injected panel swap readback failure\n' >>"$destination_path"
  : >"${FAKE_FAILURE_MARKER}"
  exit 0
fi
if [ -n "${FAKE_CORRUPT_PLUGIN_READBACK:-}" ] && case "$source_path" in *"/.recreate-plugins."*) true ;; *) false ;; esac && case "$destination_path" in *"/plugins/linux/arm64/$FAKE_CORRUPT_PLUGIN_READBACK") true ;; *) false ;; esac && [ ! -e "${FAKE_FAILURE_MARKER:-}" ]; then
  mv "$@"
  move_rc=$?
  if [ "$move_rc" -ne 0 ]; then exit "$move_rc"; fi
  printf 'injected plugin readback failure\n' >>"$destination_path"
  : >"${FAKE_FAILURE_MARKER}"
  exit 0
fi
exec mv "$@"
STUB

  chmod +x "$bin_dir/docker" "$bin_dir/curl" "$bin_dir/file" "$bin_dir/nm" "$bin_dir/sleep" \
    "$bin_dir/mktemp" "$bin_dir/cp" "$bin_dir/chmod" "$bin_dir/mv"
}

run_script() {
  local env_dir_local=$1
  shift
  local scenario_name
  scenario_name=$(basename -- "$env_dir_local")
  (
    export PATH="$env_dir_local/bin:$PATH"
    export FAKE_BIN_DIR="$env_dir_local/bin"
    export FAKE_STATE="$env_dir_local/state"
    export FAKE_FAILURE_MARKER="$env_dir_local/state/failure-injection-fired"
    export CLIPROXY_IMAGE=fake:target
    export CLIPROXY_CANDIDATE_PLUGIN_DIR="$env_dir_local/runtime/candidates/v7.2.157/$scenario_name/plugins/linux/arm64"
    export CLIPROXY_CANDIDATE_PLUGIN_MANIFEST="$CLIPROXY_CANDIDATE_PLUGIN_DIR/candidate-plugin-manifest.json"
    export CLIPROXY_CANDIDATE_PANEL_PATH="$env_dir_local/runtime/candidates/v7.2.157/$scenario_name/static/management.html"
    export CLIPROXY_CANDIDATE_PANEL_MANIFEST="$env_dir_local/runtime/candidates/v7.2.157/$scenario_name/static/management.manifest.json"
    export CLIPROXY_ACTIVE_PANEL_PATH="$env_dir_local/runtime/static/management.html"
    export CLIPROXY_PANEL_BACKUP_PATH="$env_dir_local/runtime/backups/management.html"
    export CLIPROXY_ROLLBACK_IMAGE=fake:rollback
    export CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR="$env_dir_local/runtime/plugins/linux/arm64/.rollback-v7.2.151-5208aec"
    export CLIPROXY_ROLLBACK_PLUGIN_MANIFEST="$CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR/rollback-plugin-manifest.json"
    export CLIPROXY_API_KEY=fake-api-key
    export CLIPROXY_READINESS_ATTEMPTS=1
    export CLIPROXY_MIN_RECREATE_INTERVAL=0
    for assignment in "$@"; do
      export "$assignment"
    done
    bash "$env_dir_local/scripts/recreate-proxy.sh"
  ) >"$env_dir_local/state/script.stdout" 2>"$env_dir_local/state/script.stderr"
}

log_count() {
  local env_dir_local=$1
  local needle=$2
  local count
  count=$(grep -F -c -- "$needle" "$env_dir_local/runtime/logs/recreate-proxy.log" 2>/dev/null || true)
  printf '%s\n' "${count:-0}"
}

image_ref_id() {
  local env_dir_local=$1
  local image_ref=$2
  awk -v ref="$image_ref" '$1 == ref { id = $2 } END { print id }' "$env_dir_local/state/images"
}

check_curl_configs_removed() {
  local env_dir_local=$1
  local path status=pass
  while IFS= read -r path; do
    [[ -z "$path" ]] && continue
    if [[ -e "$path" ]]; then
      status=fail
      break
    fi
  done <"$env_dir_local/state/curl_configs.log"
  check 'temporary curl configs removed' "$status" pass
}

check_no_staging_dirs() {
  local count
  count=$(find "$active_plugin_dir" -mindepth 1 -maxdepth 1 -type d -name '.recreate-plugins.*' -print | wc -l | tr -d '[:space:]')
  check 'temporary plugin staging removed' "$count" 0
}

check_active_candidate_plugins() {
  check 'replay candidate installed' "$(sha256_file "$active_plugin_dir/claude-responses-replay.so")" "$candidate_replay_sha"
  check 'apply-patch candidate installed' "$(sha256_file "$active_plugin_dir/cpa-apply-patch-v0.4.4.so")" "$candidate_cpa_sha"
  check 'token-usage candidate installed' "$(sha256_file "$active_plugin_dir/codex-token-usage.so")" "$candidate_codex_sha"
}

check_active_rollback_plugins() {
  check 'replay rollback restored' "$(sha256_file "$active_plugin_dir/claude-responses-replay.so")" "$rollback_replay_sha"
  check 'apply-patch rollback restored' "$(sha256_file "$active_plugin_dir/cpa-apply-patch-v0.4.4.so")" "$rollback_cpa_sha"
  check 'token-usage rollback restored' "$(sha256_file "$active_plugin_dir/codex-token-usage.so")" "$rollback_codex_sha"
  check 'replay rollback mode' "$(file_mode "$active_plugin_dir/claude-responses-replay.so")" 0644
  check 'apply-patch rollback mode' "$(file_mode "$active_plugin_dir/cpa-apply-patch-v0.4.4.so")" 0755
  check 'token-usage rollback mode' "$(file_mode "$active_plugin_dir/codex-token-usage.so")" 0755
}

check_snapshot_retained() {
  check 'stable replay snapshot retained' "$(sha256_file "$rollback_plugin_dir/claude-responses-replay.so")" "$rollback_replay_sha"
  check 'stable apply-patch snapshot retained' "$(sha256_file "$rollback_plugin_dir/cpa-apply-patch-v0.4.4.so")" "$rollback_cpa_sha"
  check 'stable token-usage snapshot retained' "$(sha256_file "$rollback_plugin_dir/codex-token-usage.so")" "$rollback_codex_sha"
  check 'stable rollback manifest retained' "$(sha256_file "$rollback_plugin_dir/rollback-plugin-manifest.json")" "$rollback_manifest_sha"
  check 'stable rollback image retained' "$(image_ref_id "$env_dir" fake:rollback)" sha256:stable
}

check_rollback_state() {
  local label=$1 expected_recreates=${2:-2}
  check "$label recreate count" "$(cat "$state/recreate_count")" "$expected_recreates"
  check "$label stable image restored" "$(cat "$state/container_image")" sha256:stable
  check "$label restored panel bytes" "$(sha256_file "$active_panel_path")" "$old_panel_sha"
  check "$label restored panel mode" "$(file_mode "$active_panel_path")" "$old_panel_mode"
  check_active_rollback_plugins
  check_snapshot_retained
  check_no_staging_dirs
}

run_injected_failure_case() {
  local case_name=$1 injection_name=$2 injection_value=$3 label=$4 expected_recreates=${5:-1}
  scenario_header "$label"
  setup_case "$case_name" healthy
  rc=0
  run_script "$env_dir" "$injection_name=$injection_value" || rc=$?
  check_nonzero "$label returns failure" "$rc"
  check_rollback_state "$label" "$expected_recreates"
}

check_unchanged_after_rejection() {
  check 'rejection did not recreate container' "$(cat "$state/recreate_count")" 0
  check 'rejection kept active panel' "$(sha256_file "$active_panel_path")" "$old_panel_sha"
  check 'rejection kept active panel mode' "$(file_mode "$active_panel_path")" "$old_panel_mode"
  check_active_rollback_plugins
}

scenario_header 'healthy three-plugin rollout and atomic panel swap'
setup_case healthy healthy
rc=0
run_script "$env_dir" || rc=$?
check 'healthy rollout status' "$rc" 0
check 'healthy rollout recreated once' "$(cat "$state/recreate_count")" 1
check 'healthy container uses candidate image' "$(cat "$state/container_image")" sha256:candidate
check 'candidate panel installed' "$(sha256_file "$active_panel_path")" "$candidate_panel_sha"
check 'candidate panel mode' "$(file_mode "$active_panel_path")" "$candidate_panel_mode"
check_active_candidate_plugins
check 'panel backup has original bytes' "$(sha256_file "$panel_backup_path")" "$old_panel_sha"
check 'panel backup has original mode' "$(file_mode "$panel_backup_path")" "$old_panel_mode"
check_snapshot_retained
check 'all three plugins passed readiness' "$(log_count "$env_dir" 'readiness passed phase=rollout all_plugins=true')" 1
check 'no rollback snapshot removal call' "$(grep -F -c 'remove_rollback_snapshot_tag' "$real_script" 2>/dev/null || true)" 0
check_curl_configs_removed "$env_dir"
check_no_staging_dirs

scenario_header 'post-panel-swap readiness failure restores panel and all plugins'
setup_case post-swap-failure fail-first
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'rollback scenario returns failure to caller' "$rc"
check 'rollback scenario recreated candidate and rollback' "$(cat "$state/recreate_count")" 2
check 'rollback container uses stable image' "$(cat "$state/container_image")" sha256:stable
check 'rollback restores exact panel bytes' "$(sha256_file "$active_panel_path")" "$old_panel_sha"
check 'rollback restores exact panel mode' "$(file_mode "$active_panel_path")" "$old_panel_mode"
check_active_rollback_plugins
check_snapshot_retained
check 'rollback completed after post-swap failure' "$(log_count "$env_dir" 'rollback completed stable_tag=fake:rollback snapshot_retained=true panel_restored=true')" 1
check_curl_configs_removed "$env_dir"
check_no_staging_dirs

run_injected_failure_case plugin-stage-failure FAKE_FAIL_PLUGIN_STAGE 1 \
  'injected plugin staging-directory failure rolls back the complete set'
run_injected_failure_case plugin-copy-replay-failure FAKE_FAIL_PLUGIN_CP claude-responses-replay.so.next \
  'injected replay plugin staging-copy failure rolls back the complete set'
run_injected_failure_case plugin-copy-apply-failure FAKE_FAIL_PLUGIN_CP cpa-apply-patch-v0.4.4.so \
  'injected apply-patch plugin staging-copy failure rolls back the complete set'
run_injected_failure_case plugin-copy-token-failure FAKE_FAIL_PLUGIN_CP codex-token-usage.so \
  'injected token-usage plugin staging-copy failure rolls back the complete set'
run_injected_failure_case plugin-chmod-replay-failure FAKE_FAIL_PLUGIN_CHMOD claude-responses-replay.so \
  'injected replay plugin chmod failure rolls back the complete set'
run_injected_failure_case plugin-chmod-apply-failure FAKE_FAIL_PLUGIN_CHMOD cpa-apply-patch-v0.4.4.so \
  'injected apply-patch plugin chmod failure rolls back the complete set'
run_injected_failure_case plugin-chmod-token-failure FAKE_FAIL_PLUGIN_CHMOD codex-token-usage.so \
  'injected token-usage plugin chmod failure rolls back the complete set'
run_injected_failure_case plugin-move-replay-failure FAKE_FAIL_PLUGIN_MOVE claude-responses-replay.so \
  'injected replay plugin move failure rolls back the complete set'
run_injected_failure_case plugin-move-apply-failure FAKE_FAIL_PLUGIN_MOVE cpa-apply-patch-v0.4.4.so \
  'injected apply-patch plugin move failure rolls back the complete set'
run_injected_failure_case plugin-move-token-failure FAKE_FAIL_PLUGIN_MOVE codex-token-usage.so \
  'injected token-usage plugin move failure rolls back the complete set'
run_injected_failure_case panel-swap-readback-failure FAKE_CORRUPT_PANEL_SWAP 1 \
  'injected panel swap verification failure rolls back the complete set'
run_injected_failure_case plugin-readback-failure FAKE_CORRUPT_PLUGIN_READBACK codex-token-usage.so \
  'injected plugin readback failure rolls back the complete set'
run_injected_failure_case final-image-readback-failure FAKE_FAIL_FINAL_IMAGE_INSPECT 1 \
  'injected final rollback-image inspect failure rolls back the complete set' 2
run_injected_failure_case final-panel-readback-failure FAKE_FAIL_FINAL_PANEL_ASSERT 1 \
  'injected final panel assertion failure rolls back the complete set' 2

scenario_header 'missing plugin in readiness is rejected and rolled back'
setup_case missing-plugin missing-first
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'partial plugin readiness returns failure' "$rc"
check 'partial plugin readiness triggers rollback' "$(cat "$state/recreate_count")" 2
check_active_rollback_plugins
check 'partial plugin readiness does not leave candidate panel' "$(sha256_file "$active_panel_path")" "$old_panel_sha"
check_snapshot_retained

scenario_header 'readiness rejects a restarted container and rolls back'
setup_case bad-restart-count bad-restart-count
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'restart count readiness returns failure' "$rc"
check_rollback_state 'restart count rejection'

scenario_header 'readiness rejects an unexpected restart policy and rolls back'
setup_case bad-restart-policy bad-restart-policy
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'restart policy readiness returns failure' "$rc"
check_rollback_state 'restart policy rejection'

scenario_header 'readiness rejects non-loopback port bindings and rolls back'
setup_case bad-port-bindings bad-port-bindings
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'port binding readiness returns failure' "$rc"
check_rollback_state 'port binding rejection'

scenario_header 'readiness rejects mount count or RW semantics and rolls back'
setup_case bad-mounts bad-mounts
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'mount readiness returns failure' "$rc"
check_rollback_state 'mount rejection'

scenario_header 'readiness rejects a missing prefixed Astra route and rolls back'
setup_case bad-model-routes bad-model-routes
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'Astra model route readiness returns failure' "$rc"
check_rollback_state 'Astra route rejection'

scenario_header 'readiness accepts a shared Astra route next to both prefixed routes'
setup_case shared-astra-routes shared-astra-routes
rc=0
run_script "$env_dir" || rc=$?
check 'shared Astra rollout status' "$rc" 0
check 'shared Astra container uses candidate image' "$(cat "$state/container_image")" sha256:candidate
check_active_candidate_plugins

scenario_header 'readiness rejects a duplicated shared Astra route and rolls back'
setup_case duplicate-shared-astra duplicate-shared-astra
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'duplicated shared Astra readiness returns failure' "$rc"
check_rollback_state 'duplicated shared Astra rejection'

scenario_header 'candidate validation rejects an unexpected member'
setup_case unexpected-member healthy
printf 'unexpected\n' >"$candidate_plugin_dir/unexpected.bin"
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'unexpected candidate member rejected' "$rc"
check_unchanged_after_rejection

scenario_header 'candidate validation rejects a replay artifact without .so.next'
setup_case wrong-replay-name healthy
mv -- "$candidate_plugin_dir/claude-responses-replay.so.next" "$candidate_plugin_dir/claude-responses-replay.so"
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'replay artifact with final filename rejected' "$rc"
check_unchanged_after_rejection

scenario_header 'candidate validation rejects a checksum mismatch'
setup_case bad-checksum healthy
tmp_manifest="$candidate_plugin_dir/candidate-plugin-manifest.json.tmp"
jq '.plugins[0].sha256 = ("0" * 64)' "$candidate_plugin_dir/candidate-plugin-manifest.json" >"$tmp_manifest"
mv -- "$tmp_manifest" "$candidate_plugin_dir/candidate-plugin-manifest.json"
chmod 0644 "$candidate_plugin_dir/candidate-plugin-manifest.json"
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'checksum mismatch rejected' "$rc"
check_unchanged_after_rejection

scenario_header 'candidate validation rejects a version mismatch'
setup_case bad-version healthy
tmp_manifest="$candidate_plugin_dir/candidate-plugin-manifest.json.tmp"
jq '.plugins[0].version = "9.9.9"' "$candidate_plugin_dir/candidate-plugin-manifest.json" >"$tmp_manifest"
mv -- "$tmp_manifest" "$candidate_plugin_dir/candidate-plugin-manifest.json"
chmod 0644 "$candidate_plugin_dir/candidate-plugin-manifest.json"
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'version mismatch rejected' "$rc"
check_unchanged_after_rejection

scenario_header 'candidate validation rejects a mode mismatch'
setup_case bad-mode healthy
chmod 0644 "$candidate_plugin_dir/cpa-apply-patch-v0.4.4.so"
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'mode mismatch rejected' "$rc"
check_unchanged_after_rejection

scenario_header 'convergence guard skips an already converged runtime'
setup_case converged healthy
cp -p "$rollback_plugin_dir/claude-responses-replay.so" "$candidate_plugin_dir/claude-responses-replay.so.next"
cp -p "$rollback_plugin_dir/cpa-apply-patch-v0.4.4.so" "$candidate_plugin_dir/cpa-apply-patch-v0.4.4.so"
cp -p "$rollback_plugin_dir/codex-token-usage.so" "$candidate_plugin_dir/codex-token-usage.so"
cp -p "$active_panel_path" "$candidate_panel_path"
write_plugin_manifest candidate
write_panel_manifest
cp -p "$candidate_plugin_dir/claude-responses-replay.so.next" "$active_plugin_dir/claude-responses-replay.so"
cp -p "$candidate_plugin_dir/cpa-apply-patch-v0.4.4.so" "$active_plugin_dir/cpa-apply-patch-v0.4.4.so"
cp -p "$candidate_plugin_dir/codex-token-usage.so" "$active_plugin_dir/codex-token-usage.so"
printf 'fake:target sha256:stable\nfake:rollback sha256:stable\n' >"$state/images"
printf 'sha256:stable\n' >"$state/container_image"
rc=0
run_script "$env_dir" || rc=$?
check 'convergence guard status' "$rc" 0
check 'convergence guard avoided recreate' "$(cat "$state/recreate_count")" 0
check 'convergence guard logged' "$(log_count "$env_dir" 'runtime already converged; skipping recreate')" 1

scenario_header 'live lock is respected'
setup_case live-lock healthy
mkdir -p "$runtime/.recreate-proxy.lock"
printf '%s\n' "$$" >"$runtime/.recreate-proxy.lock/pid"
rc=0
run_script "$env_dir" || rc=$?
check 'live lock status' "$rc" 0
check 'live lock avoided recreate' "$(cat "$state/recreate_count")" 0
check 'live lock was not stolen' "$([[ -d "$runtime/.recreate-proxy.lock" ]] && printf present || printf missing)" present
check 'live lock logged' "$(log_count "$env_dir" 'another recreate is already running')" 1

scenario_header 'rate limit blocks a second invocation'
setup_case rate-limit healthy
rc=0
run_script "$env_dir" CLIPROXY_MIN_RECREATE_INTERVAL=60 || rc=$?
check 'first rate-limit invocation status' "$rc" 0
rc=0
run_script "$env_dir" CLIPROXY_MIN_RECREATE_INTERVAL=60 || rc=$?
check 'rate-limited invocation status' "$rc" 0
check 'rate limit kept one recreate' "$(cat "$state/recreate_count")" 1
check 'rate limit logged' "$(log_count "$env_dir" 'recreate rate limited')" 1

scenario_header 'stale lock is cleared before a healthy rollout'
setup_case stale-lock healthy
mkdir -p "$runtime/.recreate-proxy.lock"
printf '999999\n' >"$runtime/.recreate-proxy.lock/pid"
rc=0
run_script "$env_dir" || rc=$?
check 'stale lock rollout status' "$rc" 0
check 'stale lock rollout recreated once' "$(cat "$state/recreate_count")" 1
check 'stale lock was cleared' "$(log_count "$env_dir" 'clearing stale recreate lock')" 1

scenario_header 'replay disabled in config is accepted when declared'
setup_case replay-disabled-declared replay-disabled
rc=0
run_script "$env_dir" CLIPROXY_DISABLED_PLUGINS=claude-responses-replay || rc=$?
check 'declared disabled replay rollout status' "$rc" 0
check 'declared disabled replay recreated once' "$(cat "$state/recreate_count")" 1
check 'declared disabled replay uses candidate image' "$(cat "$state/container_image")" sha256:candidate
check_active_candidate_plugins
check 'declared disabled replay readiness logged' "$(log_count "$env_dir" 'readiness passed phase=rollout all_plugins=true disabled_plugins=claude-responses-replay')" 1

scenario_header 'rollback succeeds with replay disabled in config'
setup_case replay-disabled-rollback replay-disabled-fail-first
rc=0
run_script "$env_dir" CLIPROXY_DISABLED_PLUGINS=claude-responses-replay || rc=$?
check_nonzero 'disabled replay rollback returns failure to caller' "$rc"
check_rollback_state 'disabled replay rollback'
check 'disabled replay rollback readiness logged' "$(log_count "$env_dir" 'readiness passed phase=rollback all_plugins=true disabled_plugins=claude-responses-replay')" 1

scenario_header 'replay disabled in config is rejected when not declared'
setup_case replay-disabled-undeclared replay-disabled
rc=0
run_script "$env_dir" || rc=$?
check_nonzero 'undeclared disabled replay returns failure' "$rc"
check 'undeclared disabled replay never passed rollout readiness' "$(log_count "$env_dir" 'readiness passed phase=rollout')" 0

scenario_header 'declared disabled plugin still fails on a load error'
setup_case replay-disabled-load-error replay-disabled-load-error
rc=0
run_script "$env_dir" CLIPROXY_DISABLED_PLUGINS=claude-responses-replay || rc=$?
check_nonzero 'disabled plugin load error returns failure' "$rc"
check 'disabled plugin load error never passed rollout readiness' "$(log_count "$env_dir" 'readiness passed phase=rollout')" 0

scenario_header 'declaring an active plugin as disabled is rejected'
setup_case active-declared-disabled healthy
rc=0
run_script "$env_dir" CLIPROXY_DISABLED_PLUGINS=claude-responses-replay || rc=$?
check_nonzero 'active plugin declared disabled returns failure' "$rc"
check 'active plugin declared disabled never passed rollout readiness' "$(log_count "$env_dir" 'readiness passed phase=rollout')" 0

scenario_header 'unknown disabled plugin id is rejected before any change'
setup_case unknown-disabled healthy
rc=0
run_script "$env_dir" CLIPROXY_DISABLED_PLUGINS=no-such-plugin || rc=$?
check_nonzero 'unknown disabled plugin returns failure' "$rc"
check_unchanged_after_rejection

printf '\n== summary\npassed=%s failed=%s\n' "$passed" "$failed"
((failed == 0))
