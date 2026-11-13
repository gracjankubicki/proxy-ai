#!/usr/bin/env bash
# Kandydat v8.0.34 z configiem kandydata (web-search-result-cache wlaczony), ale z WYLACZONYMI pluginami.
# Sprawdza, czy bez pluginu replay Claude dalej widzi wyniki wyszukiwania i czy tool loop dziala.
# Kopia config/auth w /tmp; produkcja nietknieta. Uruchamiac z katalogu repo.
set -u
V=v8.0.34; D=runtime/logs/upgrade-$V; C=runtime/candidates/$V-upgrade; N=cliproxyapi-probe-norep; IMG=cliproxyapi-local:$V
P=runtime/logs/upstream-replay-probe-2026-10-18
R=$(mktemp -d /tmp/cpa-norep.XXXX); mkdir -p $R/logs $R/plugins
sed '2s/^    enabled: true$/    enabled: false/' $C/config.yaml > $R/config.yaml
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
O=$D/no-replay-probe.log
{ echo "=== no-replay probe $(date -u +%FT%TZ) image=$IMG id=$(docker image inspect -f '{{.Id}}' $IMG | cut -c8-19) port=$PORT"
  echo "plugins=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/plugins | jq -c '[.plugins[]?|{id,effective_enabled}]')"
  echo "web_search_result_cache=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:$PORT/v0/management/config | jq -c '.client.codex["web-search-result-cache"] // "missing"')"
  echo "--- codex_shape"; python3 runtime/logs/replay-websearch-2026-09-29/codex_shape.py; echo "CODEX_SHAPE_EXIT=$?"
  echo "--- basic_loop"; python3 $P/basic_loop.py; echo "BASIC_EXIT=$?"
  echo "--- long_loop"; python3 $P/long_loop.py; echo "LONG_EXIT=$?"
  echo "--- deferred_search"; ATTEMPTS=1 python3 runtime/logs/upgrade-v8.0.16/replay-deferred/deferred_search_e2e.py; echo "DEFERRED_EXIT=$?"
  echo "--- container log: errors / 400"
  docker logs $N 2>&1 | grep -E '\[error|status=400|cannot be modified|without a corresponding' | cut -c1-240 | tail -20
} > $O 2>&1
docker rm -f $N >/dev/null; find "$R" -delete
grep -E '^(PASS|FAIL|SKIP|INFO|plugins|web_search)|_EXIT=|FAILS=' $O
