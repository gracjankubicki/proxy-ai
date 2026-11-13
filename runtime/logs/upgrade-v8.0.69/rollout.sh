#!/usr/bin/env bash
# Rollout v8.0.67 -> v8.0.69 (konflikty claude_executor.go i service_executors.go rozwiazane; executor Claude reuzywany przez WithConfig z hostem replay).
# Lokalnie: TS3, WebSocket response.failed (#6818), legacy /v1/completions, cache web search
# w zakresie organizacji Claude, trwala pamiec (w tym binding sesji upstream 2f6f2924).
# Config: kandydat = produkcja (bez zmian); pluginy: replay przebudowany, identyczny z aktywnym (80c2529a)
# (wylaczony w configu), pozostale identyczne z aktywnymi.
# URUCHAMIAC WYLACZNIE po slowie uzytkownika "restartuj". Z katalogu repo.
# Sukces = scisly readback (nowy start kontenera, obraz, sha pluginu, 2 aktywne pluginy, modele == kandydat,
# config == kandydat, web-search-result-cache wlaczony, oba state-file w configu, katalog niezmieniony), nie exit code recreate.
# Przy bledzie: config.yaml przywrocony z backupu, exit 1, wskazowka recznego rollbacku obrazu i pluginow.
# Zmienne do testow: ROOT, CODEX_DIR, RECREATE, EXPECTED_IMAGE_ID, READBACK_DELAY, ROLLOUT_LOG.
set -uo pipefail
V=v8.0.69
ROOT=${ROOT:-$PWD}
CODEX_DIR=${CODEX_DIR:-$HOME/.codex}
RECREATE=${RECREATE:-$ROOT/scripts/recreate-proxy.sh}
D=$ROOT/runtime/logs/upgrade-$V; C=$ROOT/runtime/candidates/$V-upgrade
SNAP=$ROOT/runtime/plugins/linux/arm64/.rollback-v8.0.67-80c2529a
OLD_IMAGE=cliproxyapi-local:v8.0.67; NEW_IMAGE=cliproxyapi-local:$V
EXPECTED_REPLAY=${EXPECTED_REPLAY:-$(shasum -a 256 "$C/plugins/claude-responses-replay.so.next" | cut -c1-8)}
TS=$(date -u +%Y%m%dT%H%M%SZ); START_EPOCH=$(date -u +%s)
CONFIG_BACKUP=$ROOT/runtime/backups/config.yaml.before-$V.$TS
LOG=${ROLLOUT_LOG:-$D/rollout.log}
exec > >(tee -a "$LOG") 2>&1
config_written=0
tmp_files=()
# Atomowa podmiana: kopia do pliku tymczasowego w tym samym katalogu, potem mv (rename).
atomic_copy() { # src dst
  local tmp="$2.rollout-tmp.$$"
  tmp_files+=("$tmp")
  cp -p "$1" "$tmp" && mv -f "$tmp" "$2"
}
fail() {
  echo "ROLLOUT_FAILED: $*"
  for t in "${tmp_files[@]+"${tmp_files[@]}"}"; do [ -e "$t" ] && find "$t" -delete; done
  if (( config_written )); then
    cp -p "$CONFIG_BACKUP" "$ROOT/runtime/config.yaml" && echo "config.yaml przywrocony z $CONFIG_BACKUP"
  fi
  echo "reczny rollback: najpierw przywroc runtime/docker-compose.yml z kopii wskazanej w $D/compose-backup-path.txt (image: $OLD_IMAGE),"
  echo "  potem recreate z CLIPROXY_IMAGE=$OLD_IMAGE i pluginami ze snapshotu $SNAP"
  exit 1
}
echo "=== rollout $V start $(date -u +%FT%TZ)"

# 0. Bramki wejsciowe, przed jakakolwiek zmiana.
lock=$ROOT/runtime/.recreate-proxy.lock
if [ -d "$lock" ]; then
  pid=$(sed -n 1p "$lock/pid" 2>/dev/null || true)
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then fail "inny recreate trwa (pid=$pid)"; fi
fi
[ "$(docker inspect -f '{{.Config.Image}}' cliproxyapi-local)" = "$OLD_IMAGE" ] || fail "obraz produkcji inny niz $OLD_IMAGE"
for f in claude-responses-replay.so codex-token-usage.so cpa-apply-patch-v0.4.4.so; do
  cmp -s "$ROOT/runtime/plugins/linux/arm64/$f" "$SNAP/$f" || fail "snapshot rozni sie dla $f"
done
grep -q "image: $NEW_IMAGE\$" "$ROOT/runtime/docker-compose.yml" || fail "compose nie wskazuje $NEW_IMAGE"
# Kopia Compose do recznego rollbacku musi wskazywac obraz produkcji sprzed rolloutu.
ROLLBACK_COMPOSE=$ROOT/$(cat "$D/compose-backup-path.txt" 2>/dev/null)
grep -q "image: $OLD_IMAGE\$" "$ROLLBACK_COMPOSE" 2>/dev/null || fail "kopia Compose do rollbacku ($ROLLBACK_COMPOSE) nie wskazuje $OLD_IMAGE"
EXPECTED_IMAGE_ID=${EXPECTED_IMAGE_ID:-$(docker image inspect -f '{{.Id}}' "$NEW_IMAGE")}
[ -n "$EXPECTED_IMAGE_ID" ] || fail "brak obrazu $NEW_IMAGE"
[ -s "$D/models-candidate.txt" ] || fail "brak models-candidate.txt"
[ -s "$C/config.yaml" ] || fail "brak config.yaml kandydata"
[ -s "$D/config-base.sha256" ] || fail "brak config-base.sha256"
[ "$(shasum -a 256 "$ROOT/runtime/config.yaml" | cut -c1-64)" = "$(cat "$D/config-base.sha256")" ] || fail "config.yaml produkcji zmienil sie po przygotowaniu kandydata"
MK=$(cat "$ROOT/runtime/management-key.txt")
API_KEY=$(curl -fsS -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/api-keys | jq -r '.["api-keys"][0]')
[ -n "$API_KEY" ] && [ "$API_KEY" != null ] || fail "brak klucza API"
catfp() { shasum -a 256 "$CODEX_DIR/model_catalog.json" | cut -c1-64; }
CAT_BEFORE=$(catfp) || fail "brak katalogu Codexa"
CAND_FP=$(shasum -a 256 "$C/config.yaml" | cut -c1-64)
echo "katalog przed: $CAT_BEFORE config kandydata: $CAND_FP"

# 1. Backup i zapis configu kandydata. Stary kontener moze go nie przeladowac (atomowy rename przy bind
#    mount pliku); liczy sie start nowego kontenera w kroku 2 i readback w kroku 3.
cp -p "$ROOT/runtime/config.yaml" "$CONFIG_BACKUP" || fail "backup config"
echo "backup config=$CONFIG_BACKUP"
config_written=1
atomic_copy "$C/config.yaml" "$ROOT/runtime/config.yaml" || fail "zapis config"

# 2. Odtworzenie kontenera; FORCE omija limit czestotliwosci (jawny rollout).
CLIPROXY_FORCE_RECREATE=1 \
CLIPROXY_DISABLED_PLUGINS=claude-responses-replay \
CLIPROXY_IMAGE=$NEW_IMAGE \
CLIPROXY_ROLLBACK_IMAGE=$OLD_IMAGE \
CLIPROXY_CANDIDATE_PLUGIN_DIR=$C/plugins \
CLIPROXY_CANDIDATE_PLUGIN_MANIFEST=$C/plugins/candidate-plugin-manifest.json \
CLIPROXY_CANDIDATE_PANEL_PATH=$C/static/management.html \
CLIPROXY_CANDIDATE_PANEL_MANIFEST=$C/static/management.manifest.json \
CLIPROXY_ACTIVE_PANEL_PATH=$ROOT/runtime/static/management.html \
CLIPROXY_PANEL_BACKUP_PATH=$ROOT/runtime/backups/management.html.$TS \
CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR=$SNAP \
CLIPROXY_ROLLBACK_PLUGIN_MANIFEST=$SNAP/rollback-plugin-manifest.json \
CLIPROXY_API_KEY="$API_KEY" \
  "$RECREATE"
rc=$?
echo "RECREATE_EXIT=$rc"
(( rc == 0 )) || fail "recreate exit $rc"

# 3. Scisly readback.
sleep "${READBACK_DELAY:-5}"
img_id=$(docker inspect -f '{{.Image}}' cliproxyapi-local)
started=$(docker inspect -f '{{.State.StartedAt}}' cliproxyapi-local)
started_epoch=$(date -u -j -f '%Y-%m-%dT%H:%M:%S' "${started%%.*}" +%s 2>/dev/null || date -u -d "$started" +%s 2>/dev/null || echo 0)
replay=$(shasum -a 256 "$ROOT/runtime/plugins/linux/arm64/claude-responses-replay.so" | cut -c1-8)
plugins=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/plugins | jq -c '[.plugins[]|select(.effective_enabled==true and ((.load_error // "")==""))|.id]|sort')
curl -s -H "Authorization: Bearer $API_KEY" http://127.0.0.1:8317/v1/models | jq -r '.data[].id' | sort > "$D/models-post-activation.txt"
wsrc=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/config | jq -r '.client.codex["web-search-result-cache"].enabled // "missing"')
statefiles=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/config | jq -r '[.routing["session-affinity-state-file"] // "missing", .client.codex["web-search-result-cache"]["state-file"] // "missing"]|join(",")')
echo "readback image_id=${img_id:7:12} started=$started replay=$replay plugins=$plugins models=$(wc -l < "$D/models-post-activation.txt" | tr -d ' ') web_search_result_cache=$wsrc state_files=$statefiles"
[ "$img_id" = "$EXPECTED_IMAGE_ID" ] || fail "obraz kontenera $img_id != $EXPECTED_IMAGE_ID"
(( started_epoch >= START_EPOCH )) || fail "kontener nie zostal odtworzony (start $started)"
[ "$replay" = "$EXPECTED_REPLAY" ] || fail "plugin replay $replay != $EXPECTED_REPLAY"
[ "$plugins" = '["codex-token-usage","cpa-apply-patch"]' ] || fail "pluginy: $plugins"
diff -q "$D/models-candidate.txt" "$D/models-post-activation.txt" >/dev/null || fail "lista modeli rozna od kandydata"
[ "$wsrc" = true ] || fail "web-search-result-cache.enabled=$wsrc"
[ "$statefiles" = ".cliproxy-state/session-affinity.state,.cliproxy-state/claude-web-search-results.state" ] || fail "state-file: $statefiles"
[ "$(shasum -a 256 "$ROOT/runtime/config.yaml" | cut -c1-64)" = "$CAND_FP" ] || fail "config.yaml rozni sie od kandydata po rolloucie"
[ "$(catfp)" = "$CAT_BEFORE" ] || fail "katalog Codexa zmienil sie w trakcie rolloutu"
config_written=0
echo "ROLLOUT_OK $V $(date -u +%FT%TZ)"
