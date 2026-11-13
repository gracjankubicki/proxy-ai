#!/usr/bin/env bash
# Izolowany kandydat v8.0.34-state na kopii config/auth: przebieg A/B przed i po
# gracefull restarcie (docker restart, SIGTERM). Produkcja na 8317 nietknieta.
# Uruchamiac z katalogu repo.
set -u
D=runtime/logs/state-persistence-2026-10-20; N=cliproxyapi-iso-state-diag; IMG=cliproxyapi-local:v8.0.34-state
R=$(mktemp -d /tmp/cpa-iso-state.XXXX); echo $R > $D/diag-isolated-root.txt
mkdir -p $R/static $R/logs
cp -p runtime/config.yaml $R/config.yaml; cp -Rp runtime/auth $R/auth; cp -Rp runtime/plugins $R/plugins; cp -p runtime/static/management.html $R/static/
# Kandydacki config: dwa nowe klucze state-file (produkcyjny config.yaml bez zmian).
python3 - "$R/config.yaml" <<'PY'
import sys
p = sys.argv[1]; s = open(p).read()
a = '    session-affinity-rebind-on: "quota"\n'
b = '            limit: 8192\n'
assert s.count(a) == 1 and s.count(b) == 1
s = s.replace(a, a + '    session-affinity-state-file: ".cliproxy-state/session-affinity.state"\n')
s = s.replace(b, b + '            state-file: ".cliproxy-state/claude-web-search-results.state"\n')
c = '    logs:\n        debug: false\n'
assert s.count(c) == 1
s = s.replace(c, c + '        request-log: true\n')
open(p, "w").write(s)
PY
diff runtime/config.yaml $R/config.yaml > $D/diag-isolated-config.diff
docker run --pull=never -d --name $N --stop-timeout 30 --env TZ=Europe/Warsaw --env MANAGEMENT_STATIC_PATH=/CLIProxyAPI/static/management.html --publish 127.0.0.1::8317 \
  --mount type=bind,src=$R/config.yaml,dst=/CLIProxyAPI/config.yaml --mount type=bind,src=$R/auth,dst=/root/.cli-proxy-api \
  --mount type=bind,src=$R/logs,dst=/CLIProxyAPI/logs --mount type=bind,src=$R/plugins,dst=/CLIProxyAPI/plugins \
  --mount type=bind,src=$R/static,dst=/CLIProxyAPI/static,readonly $IMG >/dev/null || exit 3
sleep 8
PORT=$(docker port $N 8317/tcp | sed -n 's/.*:\([0-9]*\)$/\1/p' | head -1); echo $PORT > $D/diag-isolated-port.txt
export MK=$(cat runtime/management-key.txt)
export K=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/api-keys | jq -r '.["api-keys"][0] // empty')
export PORT STATE=$R/live-state.json
H="PORT=$PORT container=$N image=$IMG"
{ echo "$H"; PHASE=before python3 $D/live_state.py; echo "LIVE_BEFORE_EXIT=$?"; } > $D/diag-live-before.log 2>&1
# Bez pauzy: ostatnia tura (<5 s) musi trafic do pliku przez zapis przy zamykaniu (A3).
ls -la $R/auth/.cliproxy-state > $D/diag-state-files-before-restart.txt 2>&1
docker logs $N > $D/diag-container-before-restart.log 2>&1
T0=$(date +%s); docker restart -t 30 $N >/dev/null; echo "RESTART_EXIT=$? seconds=$(( $(date +%s) - T0 ))" > $D/diag-restart.log
sleep 8
PORT=$(docker port $N 8317/tcp | sed -n 's/.*:\([0-9]*\)$/\1/p' | head -1); echo "port_after_restart=$PORT" >> $D/diag-restart.log
H="PORT=$PORT container=$N image=$IMG"
ls -la $R/auth/.cliproxy-state > $D/diag-state-files-after-restart.txt
docker logs --since 20s $N > $D/diag-container-after-restart-start.log 2>&1
{ echo "$H"; PHASE=after python3 $D/live_state.py; echo "LIVE_AFTER_EXIT=$?"; } > $D/diag-live-after.log 2>&1
sleep 2
docker logs $N > $D/diag-container-full.log 2>&1
DB=$R/auth/plugins/codex-token-usage/usage.db
sqlite3 -separator ' | ' $DB "select datetime(requested_at,'unixepoch','localtime'), model, auth_index, auth_id, status_code, input_tokens, cached_tokens, cache_read_tokens from usage_events where requested_at >= $T0 - 300 order by requested_at" > $D/diag-usage-events.txt
ls -la $R/auth/.cliproxy-state > $D/diag-state-files-after.txt
{ echo "=== izolowany $(date -u +%FT%TZ) $H image_id=$(docker inspect -f '{{.Image}}' $N | cut -c8-19)"
  echo "status=$(docker inspect -f '{{.State.Status}}' $N) restarts_policy=$(docker inspect -f '{{.RestartCount}}' $N)"
  echo "panic=$(grep -ci panic $D/diag-container-full.log) error_lines=$(grep -c '\[error' $D/diag-container-full.log)"
  grep -E 'persistence enabled|restore \||state file' $D/diag-container-full.log | cut -c1-220
  grep -E 'session-affinity: (cache hit|cache miss)' $D/diag-container-full.log | cut -c1-220; } > $D/diag-isolated.log
mkdir -p /tmp/cpa-diag-reqlogs; cp -Rp $R/logs/. /tmp/cpa-diag-reqlogs/; docker rm -f $N >/dev/null; find "$R" -delete
echo "ISOLATED_RUN_DONE"
