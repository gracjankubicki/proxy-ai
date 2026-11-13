#!/usr/bin/env bash

# Zdejmuje lokalna blokade konta Codex z prywatnej bazy pluginu codex-token-usage.
#
# Po co to istnieje: panel wystawia przycisk "Clear local block", ktory wola
# POST /v0/management/reset-quota. Ten endpoint czysci wylacznie stan rdzenia i
# nie dotyka tabeli autoban_bans nalezacej do pluginu. Plugin nie implementuje
# QuotaProvider (supports_quota=false), wiec sciezka /plugins/:id/quota/reset
# konczy sie bledem "quota provider not found for plugin". Do czasu, az autor
# pluginu doda ten interfejs, jedynym dzialajacym sposobem jest zapis do bazy.
#
# Blokada bywa nieaktualna: plugin zapisuje ja przy 429 i trzyma az do
# wyliczonego reset_at, a przy quota_trigger_enabled=false nigdy nie sprawdza,
# czy limit u dostawcy juz wrocil.

set -euo pipefail

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
workspace_dir=$(CDPATH= cd -- "$script_dir/.." && pwd -P)
plugin_state_dir="$workspace_dir/runtime/auth/plugins/codex-token-usage"
database_path="$plugin_state_dir/usage.db"
backup_root="$workspace_dir/runtime/backups"

usage() {
  cat >&2 <<'EOF'
usage: clear-codex-autoban.sh --list
       clear-codex-autoban.sh --account SUBSTRING [--dry-run]
       clear-codex-autoban.sh --all [--dry-run]

  --list             pokaz wszystkie blokady i zakoncz
  --account          fragment auth_id konta, np. de5f1699 albo graca.kubicki
  --all              zdejmij wszystkie aktywne blokady
  --dry-run          pokaz co zostaloby zmienione, bez zapisu

Baza jest zapisywana przy dzialajacym kontenerze. Plugin czyta blokady przy
wyborze konta, wiec zmiana dziala bez restartu.
EOF
}

die() {
  printf 'error: %s\n' "$1" >&2
  exit 1
}

mode=""
account=""
dry_run=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --list)
      mode=list
      shift
      ;;
    --account)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      mode=account
      account=$2
      shift 2
      ;;
    --all)
      mode=all
      shift
      ;;
    --dry-run)
      dry_run=1
      shift
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      printf 'unknown argument: %s\n' "$1" >&2
      usage
      exit 2
      ;;
  esac
done

[[ -n "$mode" ]] || { usage; exit 2; }
command -v sqlite3 >/dev/null 2>&1 || die "required command is missing: sqlite3"
[[ -f "$database_path" ]] || die "plugin database not found: $database_path"

show_bans() {
  sqlite3 -header -column "$database_path" \
    "SELECT substr(auth_id, 1, 44) AS account,
            datetime(banned_at, 'unixepoch', 'localtime') AS banned_at,
            datetime(reset_at, 'unixepoch', 'localtime') AS reset_at,
            active,
            CASE WHEN released_at > 0
                 THEN datetime(released_at, 'unixepoch', 'localtime')
                 ELSE '-' END AS released_at,
            CASE WHEN release_reason = '' THEN '-' ELSE release_reason END AS release_reason
       FROM autoban_bans
      ORDER BY active DESC, banned_at DESC;"
}

if [[ "$mode" == list ]]; then
  show_bans
  exit 0
fi

if [[ "$mode" == account ]]; then
  [[ -n "${account//[[:space:]]/}" ]] || die "--account requires a non-empty substring"
  # Cudzyslowy pojedyncze sa podwajane, zeby fragment od uzytkownika nie mogl
  # zamknac literalu i dopisac wlasnego SQL.
  escaped_account=${account//\'/\'\'}
  where_clause="active = 1 AND auth_id LIKE '%${escaped_account}%'"
else
  where_clause="active = 1"
fi

matched=$(sqlite3 "$database_path" "SELECT COUNT(*) FROM autoban_bans WHERE $where_clause;")
if [[ "$matched" -eq 0 ]]; then
  printf 'no active block matches the given criteria\n'
  printf '\ncurrent blocks:\n'
  show_bans
  exit 0
fi

printf 'matching active blocks: %s\n\n' "$matched"
sqlite3 -header -column "$database_path" \
  "SELECT substr(auth_id, 1, 44) AS account,
          datetime(banned_at, 'unixepoch', 'localtime') AS banned_at,
          datetime(reset_at, 'unixepoch', 'localtime') AS reset_at,
          last_status_code AS status,
          primary_used_percent AS used_pct
     FROM autoban_bans
    WHERE $where_clause;"

if [[ "$dry_run" -eq 1 ]]; then
  printf '\ndry run: nothing was written\n'
  exit 0
fi

mkdir -p "$backup_root"
backup_dir="$backup_root/codex-token-usage-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$backup_dir"
for state_file in usage.db usage.db-wal usage.db-shm; do
  if [[ -f "$plugin_state_dir/$state_file" ]]; then
    cp "$plugin_state_dir/$state_file" "$backup_dir/$state_file"
  fi
done
printf '\nbackup: %s\n' "$backup_dir"

sqlite3 "$database_path" \
  "UPDATE autoban_bans
      SET active = 0,
          released_at = strftime('%s', 'now'),
          release_reason = 'manual clear via clear-codex-autoban.sh'
    WHERE $where_clause;"

printf 'cleared blocks: %s\n\n' "$matched"
show_bans

printf '\nweryfikacja: sprobuj trasy z prefiksem konta, np.\n'
printf '  curl -s -X POST http://127.0.0.1:8317/v1/responses \\\n'
printf '    -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" \\\n'
printf '    -d '"'"'{"model":"codex-1/gpt-5.6-sol","input":"ping","stream":false}'"'"' | jq -r .status\n'
printf '\nJesli limit u dostawcy nadal jest wyczerpany, plugin zalozy blokade ponownie.\n'
