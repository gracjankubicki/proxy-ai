#!/usr/bin/env bash
# Live check on an isolated container from cliproxyapi-clean:dev-websearch (image-build.log has its source SHA256).
# Copy of config (plugins disabled) and auth; production untouched. Run from the proxy-ai repo root.
set -u
D=runtime/upstream-contrib/websearch-results-lost-2026-10-18; N=cliproxyapi-probe-ws; IMG=cliproxyapi-clean:dev-websearch
R=$(mktemp -d /tmp/cpa-probe.XXXX); mkdir -p $R/logs $R/plugins
sed '2s/^    enabled: true$/    enabled: false/' runtime/config.yaml > $R/config.yaml
sed -n 1,3p $R/config.yaml | grep -q 'enabled: false' || { echo "plugins not disabled"; exit 3; }
cp -Rp runtime/auth $R/auth
docker rm -f $N >/dev/null 2>&1
docker run --pull=never -d --name $N --env TZ=Europe/Warsaw --publish 127.0.0.1::8317 \
  --mount type=bind,src=$R/config.yaml,dst=/CLIProxyAPI/config.yaml --mount type=bind,src=$R/auth,dst=/root/.cli-proxy-api \
  --mount type=bind,src=$R/logs,dst=/CLIProxyAPI/logs --mount type=bind,src=$R/plugins,dst=/CLIProxyAPI/plugins,readonly $IMG >/dev/null || exit 3
sleep 8
export PORT=$(docker port $N 8317/tcp | sed -n 's/.*:\([0-9]*\)$/\1/p' | head -1)
MK=$(cat runtime/management-key.txt)
export K=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/api-keys | jq -r '.["api-keys"][0] // empty')
{ echo "=== live $(date -u +%FT%TZ) image=$IMG id=$(docker image inspect -f '{{.Id}}' $IMG) plugins=disabled"
  echo "plugins=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/plugins | jq -c '[.plugins[]?|{id,effective_enabled}]')"
  echo "CMD: python3 runtime/logs/replay-websearch-2026-09-29/codex_shape.py"
  python3 runtime/logs/replay-websearch-2026-09-29/codex_shape.py; echo "CODEX_SHAPE_EXIT=$?"
  echo "--- container log: errors / 400"; docker logs $N 2>&1 | grep -E '\[error|status=400' | cut -c1-200 | tail -5
} > $D/live.log 2>&1
docker rm -f $N >/dev/null; find "$R" -delete
grep -E '^(PASS|FAIL|INFO)|_EXIT|FAILS|^=== live' $D/live.log
