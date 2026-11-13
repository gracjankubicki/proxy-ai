#!/usr/bin/env bash

set -euo pipefail

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
workspace_dir=$(CDPATH= cd -- "$script_dir/.." && pwd -P)
panel_source_dir="$workspace_dir/management-center"
staging_dir="${PROXY_PANEL_STAGING_DIR:-}"
panel_bun_image="${PROXY_PANEL_BUN_IMAGE:-oven/bun:1.3.14}"
panel_version="${PROXY_PANEL_VERSION:-v1.22.9-local-clear-block}"

usage() {
  cat >&2 <<'EOF'
usage: build-management-center.sh --output-dir RUNTIME_CANDIDATE_STATIC_DIR

The output directory must be under runtime/candidates/. The active
runtime/static/management.html is never written by this wrapper.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --output-dir)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      staging_dir=$2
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

if [[ -z "$staging_dir" ]]; then
  echo "an explicit candidate panel output directory is required" >&2
  usage
  exit 2
fi

for command_name in docker jq cp chmod mv mkdir mktemp stat wc date awk grep find; do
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
staging_dir=$(canonicalize_candidate_path panel-output "$staging_dir")
case "$staging_dir/" in
  "$candidate_root"/*) ;;
  *) die_path "panel output must be under runtime/candidates: $staging_dir" ;;
esac
[[ "$staging_dir" != "$workspace_dir/runtime/static" ]] || die_path "refusing to write active panel directory: $staging_dir"
mkdir -p "$staging_dir"
staging_dir=$(canonicalize_candidate_path panel-output "$staging_dir")
[[ "$staging_dir" != "$workspace_dir/runtime/static" ]] || die_path "refusing to write active panel directory: $staging_dir"
if ! command -v sha256sum >/dev/null 2>&1 && ! command -v shasum >/dev/null 2>&1; then
  echo "sha256sum or shasum is required" >&2
  exit 1
fi
[[ -f "$panel_source_dir/bun.lock" && -f "$panel_source_dir/package.json" ]] || {
  echo "management-center source is incomplete" >&2
  exit 1
}
if find "$panel_source_dir" -name .git -print -quit | grep -q .; then
  echo "management-center must remain a source archive without Git metadata" >&2
  exit 1
fi

panel_asset="$staging_dir/management.html"
panel_manifest="$staging_dir/management.manifest.json"
for member in "$panel_asset" "$panel_manifest"; do
  [[ ! -L "$member" ]] || { echo "candidate panel member must not be a symlink: $member" >&2; exit 1; }
done
for member in "$staging_dir"/* "$staging_dir"/.[!.]* "$staging_dir"/..?*; do
  [[ -e "$member" ]] || continue
  case "$member" in
    "$panel_asset"|"$panel_manifest") ;;
    *) echo "unexpected existing candidate panel member: $member" >&2; exit 1 ;;
  esac
done

docker run --rm --pull=missing \
  -e "VERSION=$panel_version" \
  -v "$panel_source_dir:/workspace" -w /workspace \
  "$panel_bun_image" sh -c 'bun install --frozen-lockfile && bun run verify'

panel_source_asset="$panel_source_dir/dist/index.html"
[[ -s "$panel_source_asset" ]] || {
  echo "management panel build did not produce dist/index.html" >&2
  exit 1
}

temporary_asset=$(mktemp "$staging_dir/.management.html.XXXXXX")
temporary_manifest=$(mktemp "$staging_dir/.management.manifest.json.XXXXXX")
cleanup() {
  [[ -z "${temporary_asset:-}" ]] || rm -f -- "$temporary_asset"
  [[ -z "${temporary_manifest:-}" ]] || rm -f -- "$temporary_manifest"
}
trap cleanup EXIT HUP INT TERM

cp "$panel_source_asset" "$temporary_asset"
chmod 0644 "$temporary_asset"
mv -f "$temporary_asset" "$panel_asset"
temporary_asset=''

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
if command -v sha256sum >/dev/null 2>&1; then
  hash_file() { sha256sum "$1" | awk '{print $1}'; }
else
  hash_file() { shasum -a 256 "$1" | awk '{print $1}'; }
fi

panel_size=$(file_size "$panel_asset")
panel_mode=$(file_mode "$panel_asset")
panel_sha=$(hash_file "$panel_asset")
jq -n --arg mode "$panel_mode" --arg sha256 "$panel_sha" --argjson size "$panel_size" \
  '{schema_version: 1, kind: "cliproxyapi-panel-manifest", path: "management.html", mode: $mode, size: $size, sha256: $sha256}' \
  >"$temporary_manifest"
chmod 0644 "$temporary_manifest"
mv -f "$temporary_manifest" "$panel_manifest"
temporary_manifest=''

jq -e '(.schema_version == 1) and (.kind == "cliproxyapi-panel-manifest") and
  (.path == "management.html") and (.mode | test("^[0-7]{4}$")) and
  (.size | type == "number" and . >= 1) and (.sha256 | test("^[0-9a-f]{64}$"))' \
  "$panel_manifest" >/dev/null

echo "validated candidate panel: $panel_asset"
echo "manifest: $panel_manifest"
