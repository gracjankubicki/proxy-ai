#!/usr/bin/env bash
# Izolowany kandydat TS3 (IMG nadpisywalny). Tylko konta Claude, z kopii usuniete
# refresh_token (brak rotacji tokenow produkcyjnych). Produkcja na 8317 nietknieta.
set -u
D=runtime/logs/ts3-image-limits-2026-10-20; N=cliproxyapi-iso-ts3; IMG=${IMG:-cliproxyapi-local:v8.0.34-state-ts1-ts3}
R=$(mktemp -d /tmp/cpa-iso-ts3.XXXX); echo $R > $D/isolated-root.txt
mkdir -p $R/static $R/logs $R/auth
cp -p runtime/config.yaml $R/config.yaml; cp -Rp runtime/plugins $R/plugins; cp -p runtime/static/management.html $R/static/
for f in runtime/auth/claude-*.json; do
  python3 - "$f" "$R/auth/$(basename "$f")" <<'PY'
import json, sys
a = json.load(open(sys.argv[1])); a.pop("refresh_token", None)
json.dump(a, open(sys.argv[2], "w")); 
PY
done
chmod 600 $R/auth/*.json
ls $R/auth > $D/isolated-auth-files.txt
docker run --pull=never -d --name $N --env TZ=Europe/Warsaw --env MANAGEMENT_STATIC_PATH=/CLIProxyAPI/static/management.html --publish 127.0.0.1::8317 \
  --mount type=bind,src=$R/config.yaml,dst=/CLIProxyAPI/config.yaml --mount type=bind,src=$R/auth,dst=/root/.cli-proxy-api \
  --mount type=bind,src=$R/logs,dst=/CLIProxyAPI/logs --mount type=bind,src=$R/plugins,dst=/CLIProxyAPI/plugins \
  --mount type=bind,src=$R/static,dst=/CLIProxyAPI/static,readonly $IMG >/dev/null || exit 3
sleep 8
PORT=$(docker port $N 8317/tcp | sed -n 's/.*:\([0-9]*\)$/\1/p' | head -1)
export MK=$(cat runtime/management-key.txt)
export K=$(curl -s -H "Authorization: Bearer $MK" http://127.0.0.1:8317/v0/management/api-keys | jq -r '.["api-keys"][0] // empty')
export PORT
{ echo "PORT=$PORT container=$N image=$IMG image_id=$(docker inspect -f '{{.Image}}' $N | cut -c8-19)"; python3 $D/live_ts3.py; echo "LIVE_EXIT=$?"; } > $D/live${RUN_SUFFIX:-}.log 2>&1
docker logs $N > $D/container-full${RUN_SUFFIX:-}.log 2>&1
{ echo "panic=$(grep -ci panic $D/container-full${RUN_SUFFIX:-}.log) error_lines=$(grep -c '\[error' $D/container-full${RUN_SUFFIX:-}.log)"
  grep -E "refresh" $D/container-full${RUN_SUFFIX:-}.log | cut -c1-200 | head -5; } > $D/container-summary${RUN_SUFFIX:-}.log
docker rm -f $N >/dev/null; find "$R" -delete
echo "LIVE_RUN_DONE"
