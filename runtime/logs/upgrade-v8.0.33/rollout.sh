#!/usr/bin/env bash
# Rollout v8.0.28 -> v8.0.33. Config i katalog Codexa bez zmian; plugin replay przebudowany (te same zrodla).
# URUCHAMIAC WYLACZNIE po slowie uzytkownika "restartuj". Z katalogu repo.
# Sukces = scisly readback (nowy start kontenera, obraz, sha pluginu, 3 pluginy, modele == kandydat,
# config i katalog niezmienione), nie exit code recreate. Przy bledzie: exit 1, wskazowka recznego rollbacku.
# Zmienne do testow: ROOT, CODEX_DIR, RECREATE, EXPECTED_IMAGE_ID, READBACK_DELAY, ROLLOUT_LOG.
set -uo pipefail
V=v8.0.33
ROOT=${ROOT:-$PWD}
CODEX_DIR=${CODEX_DIR:-$HOME/.codex}
RECREATE=${RECREATE:-$ROOT/scripts/recreate-proxy.sh}
D=$ROOT/runtime/logs/upgrade-$V; C=$ROOT/runtime/candidates/$V-upgrade
SNAP=$ROOT/runtime/plugins/linux/arm64/.rollback-v8.0.28-e9893a18
OLD_IMAGE=cliproxyapi-local:v8.0.28; NEW_IMAGE=cliproxyapi-local:$V
EXPECTED_REPLAY=${EXPECTED_REPLAY:-$(shasum -a 256 "$C/plugins/claude-responses-replay.so.next" | cut -c1-8)}
TS=$(date -u +%Y%m%dT%H%M%SZ); START_EPOCH=$(date -u +%s)
LOG=${ROLLOUT_LOG:-$D/rollout.log}
exec > >(tee -a "$LOG") 2>&1
fail() { echo "ROLLOUT_FAILED: $*"; echo "reczny rollback: CLIPROXY_IMAGE=$OLD_IMAGE z pluginami ze snapshotu $SNAP (compose: backup w $D/compose-backup-path.txt)"; exit 1; }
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
EXPECTED_IMAGE_ID=${EXPECTED_IMAGE_ID:-$(docker image inspect -f '{{.Id}}' "$NEW_IMAGE")}
[ -n "$EXPECTED_IMAGE_ID" ] || fail "brak obrazu $NEW_IMAGE"
[ -s "$D/models-candidate.txt" ] || fail "brak models-candidate.txt"
cmp -s "$ROOT/runtime/config.yaml" "$C/config.yaml" || fail "config.yaml rozni sie od kandydata (zmiana po przygotowaniu?)"
MK=$(cat "$ROOT/runtime/management-key.txt")
API_KEY=$(curl -fsS -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/api-keys | jq -r '.["api-keys"][0]')
[ -n "$API_KEY" ] && [ "$API_KEY" != null ] || fail "brak klucza API"
fp() { shasum -a 256 "$ROOT/runtime/config.yaml" "$CODEX_DIR/model_catalog.json" | cut -c1-64; }
FP_BEFORE=$(fp) || fail "brak config.yaml lub katalogu Codexa"
echo "fingerprint przed: $(echo $FP_BEFORE | tr '\n' ' ')"

# 1. Odtworzenie kontenera; FORCE omija limit czestotliwosci (jawny rollout).
CLIPROXY_FORCE_RECREATE=1 \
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

# 2. Scisly readback.
sleep "${READBACK_DELAY:-5}"
img_id=$(docker inspect -f '{{.Image}}' cliproxyapi-local)
started=$(docker inspect -f '{{.State.StartedAt}}' cliproxyapi-local)
started_epoch=$(date -u -j -f '%Y-%m-%dT%H:%M:%S' "${started%%.*}" +%s 2>/dev/null || date -u -d "$started" +%s 2>/dev/null || echo 0)
replay=$(shasum -a 256 "$ROOT/runtime/plugins/linux/arm64/claude-responses-replay.so" | cut -c1-8)
plugins=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/plugins | jq -c '[.plugins[]|select(.effective_enabled==true and ((.load_error // "")==""))|.id]|sort')
curl -s -H "Authorization: Bearer $API_KEY" http://127.0.0.1:8317/v1/models | jq -r '.data[].id' | sort > "$D/models-post-activation.txt"
echo "readback image_id=${img_id:7:12} started=$started replay=$replay plugins=$plugins models=$(wc -l < "$D/models-post-activation.txt" | tr -d ' ')"
[ "$img_id" = "$EXPECTED_IMAGE_ID" ] || fail "obraz kontenera $img_id != $EXPECTED_IMAGE_ID"
(( started_epoch >= START_EPOCH )) || fail "kontener nie zostal odtworzony (start $started)"
[ "$replay" = "$EXPECTED_REPLAY" ] || fail "plugin replay $replay != $EXPECTED_REPLAY"
[ "$plugins" = '["claude-responses-replay","codex-token-usage","cpa-apply-patch"]' ] || fail "pluginy: $plugins"
diff -q "$D/models-candidate.txt" "$D/models-post-activation.txt" >/dev/null || fail "lista modeli rozna od kandydata"
[ "$(fp)" = "$FP_BEFORE" ] || fail "config.yaml lub katalog Codexa zmienil sie w trakcie rolloutu"
echo "ROLLOUT_OK $V $(date -u +%FT%TZ)"
