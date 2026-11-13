#!/usr/bin/env bash
# Clean upstream v8.0.33 (no local patches, plugins disabled) on a COPY of config/auth.
# Runs the Codex-shaped Claude scenarios used for the replay plugin. Production untouched.
set -u
D=runtime/logs/upstream-replay-probe-2026-10-18; N=cliproxyapi-probe-clean; IMG=${IMG:-cliproxyapi-clean:v8.0.33}
TAG=${TAG:-clean}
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
O=$D/$TAG.log
{ echo "=== probe $TAG $(date -u +%FT%TZ) image=$IMG id=$(docker image inspect -f '{{.Id}}' $IMG | cut -c8-19) port=$PORT"
  echo "plugins=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/plugins | jq -c '[.plugins[]?|{id,effective_enabled}]')"
  echo "--- basic_loop"; python3 $D/basic_loop.py; echo "BASIC_EXIT=$?"
  if [ "${LIGHT:-0}" = 1 ]; then
    echo "--- long_loop"; python3 $D/long_loop.py; echo "LONG_EXIT=$?"
    echo "--- search_order"; ATTEMPTS=1 python3 runtime/logs/replay-search-order-2026-10-05/search_order.py; echo "SEARCH_ORDER_EXIT=$?"
    echo "--- deferred_search"; ATTEMPTS=1 python3 runtime/logs/upgrade-v8.0.16/replay-deferred/deferred_search_e2e.py; echo "DEFERRED_EXIT=$?"
  else
    echo "--- codex_shape"; python3 runtime/logs/replay-websearch-2026-09-29/codex_shape.py; echo "CODEX_SHAPE_EXIT=$?"
    echo "--- search_order"; ATTEMPTS=2 python3 runtime/logs/replay-search-order-2026-10-05/search_order.py; echo "SEARCH_ORDER_EXIT=$?"
    echo "--- deferred_search"; ATTEMPTS=2 python3 runtime/logs/upgrade-v8.0.16/replay-deferred/deferred_search_e2e.py; echo "DEFERRED_EXIT=$?"
    for mode in endpoint trigger; do echo "--- compaction $mode"; MODE=$mode EFFORT=high NEED_REASONING=1 python3 runtime/logs/upgrade-v8.0.33/compaction_e2e.py; echo "COMPACTION_${mode}_EXIT=$?"; done
  fi
  echo "--- container log: errors / 400 from Anthropic"
  docker logs $N 2>&1 | grep -E '\[error|\[warn|status=400|cannot be modified|without a corresponding' | cut -c1-260 | tail -40
} > $O 2>&1
docker rm -f $N >/dev/null; find "$R" -delete
grep -E '^(PASS|FAIL|SKIP|INFO)|_EXIT=|FAILS=' $O
