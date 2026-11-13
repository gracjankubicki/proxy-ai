#!/usr/bin/env bash
# Izolowany kandydat na kopii config/auth; testy live; sprzatanie. Uruchamiac z katalogu repo.
set -u
V=v8.0.63; D=runtime/logs/upgrade-$V; N=cliproxyapi-iso-${V//./}; IMG=cliproxyapi-local:$V; C=runtime/candidates/$V-upgrade
R=$(mktemp -d /tmp/cpa-iso-${V//./}.XXXX); echo $R > $D/isolated-root.txt
mkdir -p $R/plugins $R/static $R/logs
cp -p $C/config.yaml $R/config.yaml; cp -Rp runtime/auth $R/auth
cp -p $C/plugins/cpa-apply-patch-v0.4.4.so $C/plugins/codex-token-usage.so $R/plugins/
cp -p $C/plugins/claude-responses-replay.so.next $R/plugins/claude-responses-replay.so
cp -p $C/static/management.html $R/static/
shasum -a 256 $R/config.yaml | cut -c1-16 > $D/isolated-config-before.txt
docker run --pull=never -d --name $N --env TZ=Europe/Warsaw --env MANAGEMENT_STATIC_PATH=/CLIProxyAPI/static/management.html --publish 127.0.0.1::8317 \
  --mount type=bind,src=$R/config.yaml,dst=/CLIProxyAPI/config.yaml --mount type=bind,src=$R/auth,dst=/root/.cli-proxy-api \
  --mount type=bind,src=$R/logs,dst=/CLIProxyAPI/logs --mount type=bind,src=$R/plugins,dst=/CLIProxyAPI/plugins,readonly \
  --mount type=bind,src=$R/static,dst=/CLIProxyAPI/static,readonly $IMG >/dev/null || exit 3
sleep 8
PORT=$(docker port $N 8317/tcp | sed -n 's/.*:\([0-9]*\)$/\1/p' | head -1); echo $PORT > $D/isolated-port.txt
export MK=$(cat runtime/management-key.txt)
export K=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/api-keys | jq -r '.["api-keys"][0] // empty')
export PORT
H="PORT=$PORT container=$N"
curl -s -H "Authorization: Bearer $K" http://127.0.0.1:8317/v1/models | jq -r '.data[].id' | sort > $D/models-active.txt
curl -s -H "Authorization: Bearer $K" http://127.0.0.1:$PORT/v1/models | jq -r '.data[].id' | sort > $D/models-candidate.txt
# Kandydat ma te same modele co produkcja (zmiana configu dotyczy tylko client.codex).
cp $D/models-active.txt $D/models-expected.txt
{ echo "$H"; echo "rebind_on=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/config | jq -r '.routing["session-affinity-rebind-on"] // .["session-affinity-rebind-on"] // "missing"')"; echo "session_affinity=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/config | jq -r '.routing["session-affinity"] // .["session-affinity"] // "missing"')"; echo "web_search_result_cache=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/config | jq -c '.client.codex["web-search-result-cache"] // "missing"')"; } > $D/rebind-config.log 2>&1
{ echo "$H"; for mode in endpoint trigger; do echo "== MODE=$mode"; MODE=$mode EFFORT=high NEED_REASONING=1 python3 $D/compaction_e2e.py; echo "COMPACTION_E2E_EXIT=$?"; done; } > $D/compaction-e2e-candidate.log 2>&1
{ echo "$H"; ACTIVE_MODELS=$D/models-expected.txt python3 $D/verify_candidate.py; echo "VERIFY_EXIT=$?"; } > $D/verify-candidate.log 2>&1
{ echo "$H"; python3 runtime/logs/replay-websearch-2026-09-29/codex_shape.py; echo "CODEX_SHAPE_EXIT=$?"; } > $D/codex-shape-candidate.log 2>&1
{ echo "$H"; python3 runtime/logs/replay-search-order-2026-10-05/search_order.py; echo "SEARCH_ORDER_EXIT=$?"; } > $D/search-order-candidate.log 2>&1
{ echo "$H"; for run in 1 2 3; do echo "== run $run"; python3 runtime/logs/upgrade-v8.0.16/replay-deferred/deferred_search_e2e.py; echo "E2E_EXIT=$?"; done; } > $D/e2e-candidate.log 2>&1
{ echo "$H"; for m in claude-opus-4-6-thinking claude-sonnet-4-6 gemini-3-flash gemini-3.8-flash-high; do r=$(curl -s -m 180 -H "Authorization: Bearer $K" -H 'Content-Type: application/json' http://127.0.0.1:$PORT/v1/responses -d "{\"model\":\"$m\",\"input\":\"Reply with exactly: OK\",\"stream\":false}"); echo "$m status=$(echo "$r" | jq -r '.status // .error.message // "?"' | cut -c1-120) text=$(echo "$r" | jq -r '[.output[]?|select(.type=="message")|.content[]?.text]|join("")' 2>/dev/null | cut -c1-40)"; done; } > $D/antigravity-routes.log 2>&1
{ echo "$H"; python3 runtime/logs/ts3-image-limits-2026-10-20/live_ts3.py; echo "TS3_LIVE_EXIT=$?"; } > $D/ts3-live-candidate.log 2>&1
DB=/root/.cli-proxy-api/plugins/codex-token-usage/usage.db
{ echo "$H"; echo "=== clear-block na KOPII bazy $(date -u +%FT%TZ)"; echo "prod_active_przed=$(sqlite3 runtime/auth/plugins/codex-token-usage/usage.db 'select count(*) from autoban_bans where active=1')"
  AI=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/auth-files | jq -r '[.files[]|select((.provider//.type)=="codex")][0].auth_index')
  AID=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/auth-files | jq -r --arg a "$AI" '.files[]|select(.auth_index==$a)|.id // .name')
  echo "auth_index=$AI"
  docker exec $N sqlite3 $DB "INSERT OR REPLACE INTO autoban_bans(auth_id,auth_index,source,provider,window,reason,banned_at,reset_at,active) VALUES('$AID','$AI','test','codex','primary','upgrade-$V test',strftime('%s','now'),strftime('%s','now')+3600,1);"; echo "arm_exit=$?"
  echo "active_przed=$(docker exec $N sqlite3 $DB "select count(*) from autoban_bans where active=1 and auth_index='$AI'")"
  echo "clear1 $(curl -s -w ' HTTP=%{http_code}' -H "Authorization: Bearer $MK" -H 'Content-Type: application/json' -d "{\"auth_index\":\"$AI\"}" http://127.0.0.1:$PORT/v0/management/codex-autoban/clear)"
  echo "clear2 $(curl -s -w ' HTTP=%{http_code}' -H "Authorization: Bearer $MK" -H 'Content-Type: application/json' -d "{\"auth_index\":\"$AI\"}" http://127.0.0.1:$PORT/v0/management/codex-autoban/clear)"
  echo "active_po=$(docker exec $N sqlite3 $DB "select count(*) from autoban_bans where active=1 and auth_index='$AI'")"
  echo "prod_active_po=$(sqlite3 runtime/auth/plugins/codex-token-usage/usage.db 'select count(*) from autoban_bans where active=1')"; } > $D/clear-block-positive.log 2>&1
{ echo "=== izolowany $V $(date -u +%FT%TZ) container=$N image=$(docker inspect -f '{{.Image}}' $N | cut -c8-19) port=$PORT started=$(docker inspect -f '{{.State.StartedAt}}' $N)"
  echo "status=$(docker inspect -f '{{.State.Status}}' $N) restarts=$(docker inspect -f '{{.RestartCount}}' $N) config_przed=$(cat $D/isolated-config-before.txt) config_po=$(shasum -a 256 $R/config.yaml | cut -c1-16)"
  echo "modele: produkcja=$(wc -l < $D/models-active.txt) oczekiwane=$(wc -l < $D/models-expected.txt) kandydat=$(wc -l < $D/models-candidate.txt) diff_lines=$(diff $D/models-expected.txt $D/models-candidate.txt | wc -l)"
  echo "plugins_loaded=$(docker logs $N 2>&1 | grep -c 'plugin loaded') error_lines=$(docker logs $N 2>&1 | grep -c '\[error') panic=$(docker logs $N 2>&1 | grep -ci panic) replay_unavailable=$(docker logs $N 2>&1 | grep -c 'exact replay unavailable')"
  docker logs $N 2>&1 | grep -E '\[error|panic' | cut -c1-200; } > $D/isolated.log
docker rm -f $N >/dev/null; find "$R" -delete
{ echo "=== manifest przebiegu live $(date -u +%FT%TZ)"; echo "kontener=$N obraz=$IMG ($(docker image inspect -f '{{.Id}}' $IMG | cut -c8-15)) PORT=$PORT; produkcja na 8317 = $(docker inspect -f '{{.Config.Image}}' cliproxyapi-local)"
  echo "kazdy log live zaczyna sie od linii $H"
  shasum -a 256 $D/isolated-run.sh $D/verify_candidate.py runtime/logs/replay-websearch-2026-09-29/codex_shape.py runtime/logs/replay-search-order-2026-10-05/search_order.py runtime/logs/upgrade-v8.0.16/replay-deferred/deferred_search_e2e.py $D/compaction_e2e.py $C/config.yaml | sed 's/^/  /'
  for f in models-candidate.txt compaction-e2e-candidate.log verify-candidate.log codex-shape-candidate.log search-order-candidate.log e2e-candidate.log antigravity-routes.log clear-block-positive.log isolated.log; do echo "  $(TZ=UTC stat -f '%Sm' -t '%FT%TZ' $D/$f) $f"; done; } > $D/live-run-manifest.log
# Bramka: kazdy *_EXIT musi byc 0, FAILS musi byc puste, clear-block 200/503, Antigravity bez bledow.
# Zwraca 1 przy dowolnym odstepstwie; logi i sprzatanie wyzej zostaja zachowane.
"$(dirname "$0")/check-isolated.sh" "$D"
rc=$?
echo "ISOLATED_RUN_DONE GATE_EXIT=$rc"
exit $rc
