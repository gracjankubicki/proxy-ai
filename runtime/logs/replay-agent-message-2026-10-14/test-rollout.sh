#!/usr/bin/env bash
# Testy rollout.sh (tylko plugin) na atrapach docker/curl/recreate w /tmp. Produkcja nietknieta.
set -u
REPO=$PWD; SRC=$REPO/runtime/logs/replay-agent-message-2026-10-14/rollout.sh
pass=0; failn=0
ok() { echo "PASS $*"; pass=$((pass+1)); }
bad() { echo "FAIL $*"; failn=$((failn+1)); }
setup() {
  T=$(mktemp -d /tmp/rollout-am-test.XXXX); S=$T/state; mkdir -p $S $T/bin
  R=$T/root; D=$R/runtime/logs/replay-agent-message-2026-10-14; C=$R/runtime/candidates/replay-agent-message
  A=$R/runtime/plugins/linux/arm64; SN=$A/.rollback-v8.0.28-8e28af9c
  mkdir -p $D $C/plugins $SN $R/runtime/backups $T/codex
  echo cfg > $R/runtime/config.yaml; echo '{"models":[]}' > $T/codex/model_catalog.json
  for f in claude-responses-replay.so codex-token-usage.so cpa-apply-patch-v0.4.4.so; do
    cp $REPO/runtime/plugins/linux/arm64/$f $A/$f; cp $A/$f $SN/$f; done
  cp $REPO/runtime/candidates/replay-agent-message/plugins/claude-responses-replay.so.next $C/plugins/
  echo mk > $R/runtime/management-key.txt
  echo cliproxyapi-local:v8.0.28 > $S/image; echo sha256:img > $S/image_id; echo 2020-01-01T00:00:00.0Z > $S/started
  echo '{"plugins":[{"id":"claude-responses-replay","effective_enabled":true},{"id":"codex-token-usage","effective_enabled":true},{"id":"cpa-apply-patch","effective_enabled":true}]}' > $S/plugins.json
  echo '{"data":[{"id":"a"},{"id":"b"}]}' > $S/models.json
  cat > $T/bin/docker <<EOF
#!/usr/bin/env bash
case "\$*" in
  *Config.Image*) cat $S/image ;;
  *State.StartedAt*) cat $S/started ;;
  *.Image*) cat $S/image_id ;;
esac
EOF
  cat > $T/bin/curl <<EOF
#!/usr/bin/env bash
case "\$*" in
  *api-keys*) echo '{"api-keys":["k"]}' ;;
  *management/plugins*) cat $S/plugins.json ;;
  *v1/models*) cat $S/models.json ;;
esac
EOF
  chmod +x $T/bin/*
}
mock_recreate() {
  cat > $T/recreate <<EOF
#!/usr/bin/env bash
[ "\$CLIPROXY_FORCE_RECREATE" = 1 ] || exit 9
case "$1" in *cfgchange*) echo changed >> $R/runtime/config.yaml ;; *catchange*) echo ' ' >> $T/codex/model_catalog.json ;; esac
case "$1" in
  ok*) date -u +%Y-%m-%dT%H:%M:%S.000Z > $S/started; cp $C/plugins/claude-responses-replay.so.next $A/claude-responses-replay.so ;;
  skip) exit 0 ;;
  fail) exit 1 ;;
  wrongplugin) date -u +%Y-%m-%dT%H:%M:%S.000Z > $S/started ;;
esac
EOF
  chmod +x $T/recreate
}
run() { (cd $R && PATH=$T/bin:$PATH ROOT=$R CODEX_DIR=$T/codex RECREATE=$T/recreate EXPECTED_IMAGE_ID=sha256:img READBACK_DELAY=0 ROLLOUT_LOG=$T/rollout.log bash $SRC > $T/out 2>&1); echo $?; }
check() { # rc name want_rc want_ok
  if [ "$1" = "$3" ] && { { [ "$4" = 1 ] && grep -q ROLLOUT_OK $T/out; } || { [ "$4" = 0 ] && ! grep -q ROLLOUT_OK $T/out; }; }; then ok "$2 rc=$1"; else bad "$2 rc=$1"; sed 's/^/    /' $T/out; fi
  find $T -delete
}
setup; mock_recreate ok; rc=$(run); check $rc happy 0 1
setup; mock_recreate ok; mkdir $R/runtime/.recreate-proxy.lock; echo $$ > $R/runtime/.recreate-proxy.lock/pid; rc=$(run); check $rc lock-busy 1 0
setup; mock_recreate skip; rc=$(run); check $rc recreate-skipped 1 0
setup; mock_recreate fail; rc=$(run); check $rc recreate-failed 1 0
setup; mock_recreate wrongplugin; rc=$(run); check $rc plugin-not-swapped 1 0
setup; mock_recreate ok; echo cliproxyapi-local:other > $S/image; rc=$(run); check $rc wrong-start-image 1 0
setup; mock_recreate ok; echo '{"plugins":[{"id":"claude-responses-replay","effective_enabled":true,"load_error":"x"},{"id":"codex-token-usage","effective_enabled":true},{"id":"cpa-apply-patch","effective_enabled":true}]}' > $S/plugins.json; rc=$(run); check $rc plugin-load-error 1 0
setup; mock_recreate ok-cfgchange; rc=$(run); check $rc config-changed 1 0
setup; mock_recreate ok-catchange; rc=$(run); check $rc catalog-changed 1 0
echo "passed=$pass failed=$failn"
[ $failn -eq 0 ]
