#!/usr/bin/env bash
# Rollout v8.0.24 -> v8.0.28 (+ replay hot-reload, rebind-on quota, bez MiMo).
# URUCHAMIAC WYLACZNIE po slowie uzytkownika "restartuj". Z katalogu repo.
# Sukces = scisly readback (obraz, start kontenera, pluginy, modele, rebind-on), nie exit code recreate.
# Przy niepowodzeniu przed PROXY_ACTIVE: przywrocenie config.yaml, katalog Codexa nietkniety, exit != 0.
# Wyjatek: blad zapisu katalogu po PROXY_ACTIVE zostawia proxy v8.0.28 z nowym configiem; katalog do recznego dokonczenia.
# Zmienne do testow (domyslnie produkcja): ROOT, CODEX_DIR, RECREATE, EXPECTED_IMAGE_ID, READBACK_DELAY, ROLLOUT_LOG.
set -uo pipefail
V=v8.0.28
ROOT=${ROOT:-$PWD}
CODEX_DIR=${CODEX_DIR:-$HOME/.codex}
RECREATE=${RECREATE:-$ROOT/scripts/recreate-proxy.sh}
D=$ROOT/runtime/logs/upgrade-$V; C=$ROOT/runtime/candidates/$V-upgrade
SNAP=$ROOT/runtime/plugins/linux/arm64/.rollback-v8.0.24-bd82f4ba
OLD_IMAGE=cliproxyapi-local:v8.0.24-toolsearch-anchor; NEW_IMAGE=cliproxyapi-local:$V
EXPECTED_REPLAY=8e28af9c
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
    echo "UWAGA: sprawdz stan kontenera; reczny rollback: CLIPROXY_IMAGE=$OLD_IMAGE z pluginami ze snapshotu $SNAP"
  fi
  echo "katalog Codexa NIE zmieniony"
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
EXPECTED_IMAGE_ID=${EXPECTED_IMAGE_ID:-$(docker image inspect -f '{{.Id}}' "$NEW_IMAGE")}
[ -n "$EXPECTED_IMAGE_ID" ] || fail "brak obrazu $NEW_IMAGE"
[ -s "$D/models-candidate.txt" ] || fail "brak models-candidate.txt"
MK=$(cat "$ROOT/runtime/management-key.txt")
# Klucz klienta z management API przed zmiana configu (pulapka: cudzyslowy w api-key).
API_KEY=$(curl -fsS -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/api-keys | jq -r '.["api-keys"][0]')
[ -n "$API_KEY" ] && [ "$API_KEY" != null ] || fail "brak klucza API"

# 1. Backupy.
cp -p "$ROOT/runtime/config.yaml" "$CONFIG_BACKUP" || fail "backup config"
cp -p "$CODEX_DIR/model_catalog.json" "$CODEX_DIR/model_catalog.json.bak-$TS" || fail "backup katalogu"
echo "backup config=$CONFIG_BACKUP catalog=$CODEX_DIR/model_catalog.json.bak-$TS"

# 2. Kandydat config.yaml (rebind-on quota, bez MiMo).
config_written=1
atomic_copy "$C/config.yaml" "$ROOT/runtime/config.yaml" || fail "zapis config"

# 3. Odtworzenie kontenera; FORCE omija limit czestotliwosci (jawny rollout).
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

# 4. Scisly readback: exit 0 recreate nie dowodzi przelaczenia (blokada, limit).
sleep "${READBACK_DELAY:-5}"
img_id=$(docker inspect -f '{{.Image}}' cliproxyapi-local)
started=$(docker inspect -f '{{.State.StartedAt}}' cliproxyapi-local)
started_epoch=$(date -u -j -f '%Y-%m-%dT%H:%M:%S' "${started%%.*}" +%s 2>/dev/null || date -u -d "$started" +%s 2>/dev/null || echo 0)
replay=$(shasum -a 256 "$ROOT/runtime/plugins/linux/arm64/claude-responses-replay.so" | cut -c1-8)
plugins=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/plugins | jq -c '[.plugins[]|select(.effective_enabled==true and ((.load_error // "")==""))|.id]|sort')
curl -s -H "Authorization: Bearer $API_KEY" http://127.0.0.1:8317/v1/models | jq -r '.data[].id' | sort > "$D/models-post-activation.txt"
rebind=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/config | jq -r '.routing["session-affinity-rebind-on"] // "missing"')
echo "readback image_id=${img_id:7:12} started=$started replay=$replay plugins=$plugins models=$(wc -l < "$D/models-post-activation.txt" | tr -d ' ') rebind_on=$rebind"
[ "$img_id" = "$EXPECTED_IMAGE_ID" ] || fail "obraz kontenera $img_id != $EXPECTED_IMAGE_ID"
(( started_epoch >= START_EPOCH )) || fail "kontener nie zostal odtworzony (start $started)"
[ "$replay" = "$EXPECTED_REPLAY" ] || fail "plugin replay $replay != $EXPECTED_REPLAY"
[ "$plugins" = '["claude-responses-replay","codex-token-usage","cpa-apply-patch"]' ] || fail "pluginy: $plugins"
diff -q "$D/models-candidate.txt" "$D/models-post-activation.txt" >/dev/null || fail "lista modeli rozna od kandydata"
[ "$rebind" = quota ] || fail "rebind-on=$rebind"
# Proxy aktywne na v8.0.28 z nowym configiem: config zatwierdzony, nie cofamy go przy bledzie katalogu.
config_written=0
echo "PROXY_ACTIVE $V (readback OK)"

# 5. Dopiero po udanym readbacku: katalog modeli Codexa bez MiMo.
atomic_copy "$C/model_catalog.json" "$CODEX_DIR/model_catalog.json" || fail "zapis katalogu Codexa"
echo "codex_catalog_models=$(jq '.models|length' "$CODEX_DIR/model_catalog.json") mimo=$(grep -ci mimo "$CODEX_DIR/model_catalog.json")"
echo "ROLLOUT_OK $V $(date -u +%FT%TZ)"
