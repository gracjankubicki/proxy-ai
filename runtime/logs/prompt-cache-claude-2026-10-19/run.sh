#!/usr/bin/env bash
# Isolated v8.0.34 containers on a COPY of config/auth; production untouched. Run from repo root.
# MODE=plugin: replay plugin on. MODE=noplugin: all plugins off. Both have web-search-result-cache on.
set -u
MODE=${MODE:?plugin|noplugin}; D=runtime/logs/prompt-cache-claude-2026-10-19; N=cliproxyapi-cache-$MODE; IMG=cliproxyapi-local:v8.0.34
C=runtime/candidates/v8.0.34-upgrade
R=$(mktemp -d /tmp/cpa-cache.XXXX); mkdir -p $R/logs $R/plugins $R/static
cp -p runtime/config.yaml $R/config.yaml; cp -Rp runtime/auth $R/auth
if [ "$MODE" = plugin ]; then
  cp -p $C/plugins/cpa-apply-patch-v0.4.4.so $C/plugins/codex-token-usage.so $R/plugins/
  cp -p $C/plugins/claude-responses-replay.so.next $R/plugins/claude-responses-replay.so
else
  sed -i '' '2s/^    enabled: true$/    enabled: false/' $R/config.yaml
  sed -n 1,3p $R/config.yaml | grep -q 'enabled: false' || { echo "plugins not disabled"; exit 3; }
fi
docker rm -f $N >/dev/null 2>&1
docker run --pull=never -d --name $N --env TZ=Europe/Warsaw --publish 127.0.0.1::8317 \
  --mount type=bind,src=$R/config.yaml,dst=/CLIProxyAPI/config.yaml --mount type=bind,src=$R/auth,dst=/root/.cli-proxy-api \
  --mount type=bind,src=$R/logs,dst=/CLIProxyAPI/logs --mount type=bind,src=$R/plugins,dst=/CLIProxyAPI/plugins,readonly $IMG >/dev/null || exit 3
sleep 8
export PORT=$(docker port $N 8317/tcp | sed -n 's/.*:\([0-9]*\)$/\1/p' | head -1)
MK=$(cat runtime/management-key.txt)
export K=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/api-keys | jq -r '.["api-keys"][0] // empty')
O=$D/$MODE-${RUN:-1}.log
{ echo "=== cache probe mode=$MODE $(date -u +%FT%TZ) image=$(docker image inspect -f '{{.Id}}' $IMG | cut -c8-19)"
  echo "plugins=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/plugins | jq -c '[.plugins[]?|select(.effective_enabled==true)|.id]')"
  echo "wsrc=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/config | jq -c '.client.codex["web-search-result-cache"].enabled // "missing"')"
  LABEL=$MODE python3 $D/cache_probe.py; echo "PROBE_EXIT=$?"
  echo "--- container: replay / errors"
  docker logs $N 2>&1 | grep -E 'exact replay|\[error|status=400' | cut -c1-200 | tail -10
} > $O 2>&1
docker rm -f $N >/dev/null; find "$R" -delete
grep -E '^T[0-9]|SUMMARY|FAIL|plugins=|wsrc=|_EXIT' $O
