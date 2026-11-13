#!/usr/bin/env bash
# Izolowany kontener (obraz produkcyjny) z wybranym pluginem replay; test reload_midturn.py; sprzatanie.
# Uzycie z katalogu repo: run-midturn.sh <etykieta> <sciezka .so replay>
set -u
LABEL=$1; SO=$2
D=runtime/logs/replay-reconfigure-2026-10-12; N=cliproxyapi-iso-midturn-$LABEL; IMG=cliproxyapi-local:v8.0.24-toolsearch-anchor
R=$(mktemp -d /tmp/cpa-iso-midturn.XXXX)
mkdir -p $R/plugins $R/static $R/logs
cp -p runtime/config.yaml $R/config.yaml; cp -Rp runtime/auth $R/auth
cp -p runtime/plugins/linux/arm64/cpa-apply-patch-v0.4.4.so runtime/plugins/linux/arm64/codex-token-usage.so $R/plugins/
cp -p "$SO" $R/plugins/claude-responses-replay.so
cp -p runtime/static/management.html $R/static/
docker run --pull=never -d --name $N --env TZ=Europe/Warsaw --env MANAGEMENT_STATIC_PATH=/CLIProxyAPI/static/management.html --publish 127.0.0.1::8317 \
  --mount type=bind,src=$R/config.yaml,dst=/CLIProxyAPI/config.yaml --mount type=bind,src=$R/auth,dst=/root/.cli-proxy-api \
  --mount type=bind,src=$R/logs,dst=/CLIProxyAPI/logs --mount type=bind,src=$R/plugins,dst=/CLIProxyAPI/plugins,readonly \
  --mount type=bind,src=$R/static,dst=/CLIProxyAPI/static,readonly $IMG >/dev/null || exit 3
sleep 8
PORT=$(docker port $N 8317/tcp | sed -n 's/.*:\([0-9]*\)$/\1/p' | head -1)
MK=$(cat runtime/management-key.txt)
K=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/api-keys | jq -r '.["api-keys"][0] // empty')
{ echo "label=$LABEL container=$N image=$(docker inspect -f '{{.Image}}' $N | cut -c8-19) replay=$(shasum -a 256 $SO | cut -c1-16) port=$PORT $(date -u +%FT%TZ)"
  PORT=$PORT K=$K CONFIG=$R/config.yaml python3 $D/reload_midturn.py; echo "SCRIPT_EXIT=$?"
  echo "--- container log"
  docker logs $N 2>&1 | grep -E 'config file changed|reconfigure|replay|plugin loaded|panic' | cut -c1-220
} > $D/midturn-$LABEL.log 2>&1
docker rm -f $N >/dev/null; find "$R" -delete
grep -E 'SCRIPT_EXIT|RESULT|INFO attempt' $D/midturn-$LABEL.log
