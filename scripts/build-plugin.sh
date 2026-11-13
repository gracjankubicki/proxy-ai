#!/usr/bin/env bash

set -euo pipefail

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
workspace_dir=$(CDPATH= cd -- "$script_dir/.." && pwd -P)
active_plugin_dir="$workspace_dir/runtime/plugins/linux/arm64"
output_dir="${CLIPROXY_PLUGIN_OUTPUT_DIR:-}"
go_image="${CLIPROXY_GO_IMAGE:-golang:1.26-bookworm}"
replay_version="${CLIPROXY_REPLAY_PLUGIN_VERSION:-0.2.0}"
cpa_version="${CLIPROXY_CPA_PLUGIN_VERSION:-0.4.4}"
codex_token_version="${CLIPROXY_CODEX_TOKEN_PLUGIN_VERSION:-0.1.43}"

usage() {
  cat >&2 <<'EOF'
usage: build-plugin.sh --output-dir RUNTIME_CANDIDATE_PLUGIN_DIR

The output directory must be under runtime/candidates/. The active runtime
plugin directory is never a valid output directory.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --output-dir)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      output_dir=$2
      shift 2
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      echo "unknown argument: $1" >&2
      usage
      exit 2
      ;;
  esac
done

if [[ -z "$output_dir" ]]; then
  echo "an explicit candidate output directory is required" >&2
  usage
  exit 2
fi

for command_name in docker file nm jq cp chmod mv mkdir mktemp stat wc date awk grep; do
  if ! command -v "$command_name" >/dev/null 2>&1; then
    echo "required command is missing: $command_name" >&2
    exit 1
  fi
done

die_path() {
  echo "path safety: $*" >&2
  exit 1
}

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
    *"/../"*|*"/.."|*"/./"*|*"/.") die_path "traversal segments are not allowed: $1" ;;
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
    [[ ! -L "$current" ]] || die_path "symlink path component is not allowed: $current"
  done
}

canonicalize_candidate_path() {
  local label=$1 path=$2 existing parent canonical suffix
  [[ "$path" == /* ]] || path="$workspace_dir/$path"
  path=$(normalize_path_slashes "$path")
  reject_traversal "$path"

  existing=$path
  while [[ ! -e "$existing" && ! -L "$existing" ]]; do
    parent=$(dirname -- "$existing")
    [[ "$parent" != "$existing" ]] || die_path "$label has no existing parent: $path"
    existing=$parent
  done
  if [[ ! -d "$existing" ]]; then
    existing=$(dirname -- "$existing")
  fi
  [[ -d "$existing" ]] || die_path "$label parent is not a directory: $existing"
  assert_no_symlink_components "$existing"
  canonical=$(CDPATH= cd -P -- "$existing" && pwd -P)
  suffix=${path#"$existing"}
  path="$canonical$suffix"

  if [[ -e "$path" || -L "$path" ]]; then
    [[ ! -L "$path" ]] || die_path "$label must not be a symlink: $path"
    assert_no_symlink_components "$path"
    [[ -d "$path" ]] && path=$(CDPATH= cd -P -- "$path" && pwd -P)
  fi
  printf '%s\n' "$path"
}

candidate_root="$workspace_dir/runtime/candidates"
output_dir=$(canonicalize_candidate_path plugin-output "$output_dir")
case "$output_dir/" in
  "$candidate_root"/*) ;;
  *) die_path "plugin output must be under runtime/candidates: $output_dir" ;;
esac
[[ "$output_dir" != "$active_plugin_dir" ]] || die_path "refusing to write active plugin directory: $output_dir"
mkdir -p "$output_dir"
output_dir=$(canonicalize_candidate_path plugin-output "$output_dir")
[[ "$output_dir" != "$active_plugin_dir" ]] || die_path "refusing to write active plugin directory: $output_dir"

if command -v sha256sum >/dev/null 2>&1; then
  hash_file() { sha256sum "$1" | awk '{print $1}'; }
else
  command -v shasum >/dev/null 2>&1 || { echo "sha256sum or shasum is required" >&2; exit 1; }
  hash_file() { shasum -a 256 "$1" | awk '{print $1}'; }
fi

file_mode() {
  local path=$1 mode
  if mode=$(stat -c '%a' "$path" 2>/dev/null); then
    printf '%04d\n' "$((10#$mode))"
  else
    mode=$(stat -f '%Lp' "$path")
    printf '%04d\n' "$((10#$mode))"
  fi
}
file_size() { wc -c <"$1" | tr -d '[:space:]'; }

replay_candidate="$output_dir/claude-responses-replay.so.next"
cpa_candidate="$output_dir/cpa-apply-patch-v0.4.4.so"
codex_token_candidate="$output_dir/codex-token-usage.so"
manifest_path="$output_dir/candidate-plugin-manifest.json"

for member in "$replay_candidate" "$cpa_candidate" "$codex_token_candidate" "$manifest_path"; do
  [[ ! -L "$member" ]] || { echo "candidate member must not be a symlink: $member" >&2; exit 1; }
done
for member in "$output_dir"/* "$output_dir"/.[!.]* "$output_dir"/..?*; do
  [[ -e "$member" ]] || continue
  case "$member" in
    "$replay_candidate"|"$cpa_candidate"|"$codex_token_candidate"|"$manifest_path") ;;
    *) echo "unexpected existing candidate member: $member" >&2; exit 1 ;;
  esac
done

for source_file in \
  "$active_plugin_dir/cpa-apply-patch-v0.4.4.so" \
  "$active_plugin_dir/codex-token-usage.so"; do
  [[ -f "$source_file" && ! -L "$source_file" ]] || {
    echo "required active plugin artifact is missing or not regular: $source_file" >&2
    exit 1
  }
done

container_relative=${output_dir#"$workspace_dir/"}
container_output_dir="/workspace/$container_relative"
build_dir=$(mktemp -d "$output_dir/.claude-responses-replay.build.XXXXXX")
build_dir_name=${build_dir##*/}
temporary_file="$build_dir/claude-responses-replay.so"
container_build_dir="$container_output_dir/$build_dir_name"
cleanup() { rm -rf -- "$build_dir"; }
trap cleanup EXIT HUP INT TERM

docker run --rm \
  -v "$workspace_dir:/workspace" \
  -w /workspace/plugins/claude-responses-replay \
  -e CGO_ENABLED=1 -e GOOS=linux -e GOARCH=arm64 \
  -e PLUGIN_OUTPUT="$container_build_dir/claude-responses-replay.so" \
  "$go_image" \
  sh -eu -c '
    go test ./...
    go build -trimpath -buildvcs=false -buildmode=c-shared -o "$PLUGIN_OUTPUT" .
  '

[[ -f "$temporary_file" && ! -L "$temporary_file" ]] || {
  echo "build did not produce a regular candidate plugin: $temporary_file" >&2
  exit 1
}
file_output=$(file "$temporary_file")
case "$file_output" in
  *"ELF 64-bit"*"ARM aarch64"*) ;;
  *) echo "unexpected plugin platform: $file_output" >&2; exit 1 ;;
esac
if ! nm -D "$temporary_file" 2>/dev/null | awk '$NF == "cliproxy_plugin_init" { found = 1 } END { exit !found }'; then
  echo "plugin ABI symbol cliproxy_plugin_init is missing: $temporary_file" >&2
  exit 1
fi

container_file="$container_build_dir/claude-responses-replay.so"
metadata=$(docker run --rm -v "$workspace_dir:/workspace:ro" "$go_image" go version -m "$container_file")
printf '%s\n' "$metadata" | grep -Eq 'build[[:space:]]+-buildmode=c-shared'
printf '%s\n' "$metadata" | grep -Eq 'build[[:space:]]+CGO_ENABLED=1'
printf '%s\n' "$metadata" | grep -Eq 'build[[:space:]]+GOARCH=arm64'
printf '%s\n' "$metadata" | grep -Eq 'build[[:space:]]+GOOS=linux'

chmod 0644 "$temporary_file"
mv -f "$temporary_file" "$replay_candidate"
cp -p "$active_plugin_dir/cpa-apply-patch-v0.4.4.so" "$cpa_candidate"
cp -p "$active_plugin_dir/codex-token-usage.so" "$codex_token_candidate"

replay_size=$(file_size "$replay_candidate")
cpa_size=$(file_size "$cpa_candidate")
codex_token_size=$(file_size "$codex_token_candidate")
replay_mode=$(file_mode "$replay_candidate")
cpa_mode=$(file_mode "$cpa_candidate")
codex_token_mode=$(file_mode "$codex_token_candidate")
replay_sha=$(hash_file "$replay_candidate")
cpa_sha=$(hash_file "$cpa_candidate")
codex_token_sha=$(hash_file "$codex_token_candidate")

jq -n \
  --arg replay_sha "$replay_sha" --arg cpa_sha "$cpa_sha" --arg codex_token_sha "$codex_token_sha" \
  --arg replay_mode "$replay_mode" --arg cpa_mode "$cpa_mode" --arg codex_token_mode "$codex_token_mode" \
  --arg replay_version "$replay_version" --arg cpa_version "$cpa_version" --arg codex_token_version "$codex_token_version" \
  --argjson replay_size "$replay_size" --argjson cpa_size "$cpa_size" --argjson codex_token_size "$codex_token_size" \
  '{schema_version: 1, kind: "cliproxyapi-plugin-manifest",
    allowed_members: ["claude-responses-replay.so.next", "cpa-apply-patch-v0.4.4.so", "codex-token-usage.so"],
    plugins: [
      {id: "claude-responses-replay", filename: "claude-responses-replay.so.next", mode: $replay_mode, size: $replay_size, sha256: $replay_sha, version: $replay_version},
      {id: "cpa-apply-patch", filename: "cpa-apply-patch-v0.4.4.so", mode: $cpa_mode, size: $cpa_size, sha256: $cpa_sha, version: $cpa_version},
      {id: "codex-token-usage", filename: "codex-token-usage.so", mode: $codex_token_mode, size: $codex_token_size, sha256: $codex_token_sha, version: $codex_token_version}
    ]}' >"$manifest_path"
chmod 0644 "$manifest_path"

jq -e '(.schema_version == 1) and (.kind == "cliproxyapi-plugin-manifest") and
  ((.allowed_members | sort) == ([.plugins[].filename] | sort)) and (.plugins | length == 3) and
  (all(.plugins[]; (.id | type == "string" and length > 0) and
    (.filename | type == "string" and length > 0) and (.mode | test("^[0-7]{4}$")) and
    (.size | type == "number" and . >= 0) and (.sha256 | test("^[0-9a-f]{64}$")) and
    (.version | type == "string" and length > 0)))' "$manifest_path" >/dev/null

echo "validated candidate plugin directory: $output_dir"
echo "manifest: $manifest_path"
