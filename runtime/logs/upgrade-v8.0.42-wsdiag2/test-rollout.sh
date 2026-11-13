#!/usr/bin/env bash
# Testy rollout.sh v8.0.34 na atrapach docker/curl/recreate w /tmp. Produkcja nietknieta.
set -u
REPO=$PWD; V=v8.0.42-wsdiag2; SRC=$REPO/runtime/logs/upgrade-$V/rollout.sh
pass=0; failn=0
ok() { echo "PASS $*"; pass=$((pass+1)); }
bad() { echo "FAIL $*"; failn=$((failn+1)); }
setup() {
  T=$(mktemp -d /tmp/rollout-v8038-test.XXXX); S=$T/state; mkdir -p $S $T/bin $T/codex
  R=$T/root; D=$R/runtime/logs/upgrade-$V; C=$R/runtime/candidates/$V-upgrade
  A=$R/runtime/plugins/linux/arm64; SN=$A/.rollback-v8.0.42-6aa5be82
  mkdir -p $D $C/plugins $SN $R/runtime/backups
  for f in claude-responses-replay.so codex-token-usage.so cpa-apply-patch-v0.4.4.so; do
    cp $REPO/runtime/plugins/linux/arm64/$f $A/$f; cp $A/$f $SN/$f; done
  cp $REPO/runtime/candidates/$V-upgrade/plugins/claude-responses-replay.so.next $C/plugins/
  echo cfg > $R/runtime/config.yaml; printf 'cfg\nclient: wsrc\n' > $C/config.yaml
  shasum -a 256 $R/runtime/config.yaml | cut -c1-64 > $D/config-base.sha256
  echo '{"models":[]}' > $T/codex/model_catalog.json
  echo "    image: cliproxyapi-local:$V" > $R/runtime/docker-compose.yml
  mkdir -p $R/runtime/backups; echo "    image: cliproxyapi-local:v8.0.42" > $R/runtime/backups/compose-rollback.yml
  echo runtime/backups/compose-rollback.yml > $D/compose-backup-path.txt
  echo mk > $R/runtime/management-key.txt
  printf 'a\nb\n' > $D/models-candidate.txt
  echo cliproxyapi-local:v8.0.42 > $S/image; echo sha256:old > $S/image_id; echo 2020-01-01T00:00:00.0Z > $S/started
  echo '{"routing":{"session-affinity-state-file":".cliproxy-state/session-affinity.state"},"client":{"codex":{"web-search-result-cache":{"enabled":true,"state-file":".cliproxy-state/claude-web-search-results.state"}}}}' > $S/config.json
  echo '{"plugins":[{"id":"claude-responses-replay","effective_enabled":false},{"id":"codex-token-usage","effective_enabled":true},{"id":"cpa-apply-patch","effective_enabled":true}]}' > $S/plugins.json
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
  *management/config*) cat $S/config.json ;;
  *v1/models*) cat $S/models.json ;;
esac
EOF
  chmod +x $T/bin/*
}
mock_recreate() {
  cat > $T/recreate <<EOF
#!/usr/bin/env bash
[ "\$CLIPROXY_FORCE_RECREATE" = 1 ] || exit 9
[ "\$CLIPROXY_DISABLED_PLUGINS" = claude-responses-replay ] || exit 8
case "$1" in *cfgchange*) echo changed >> $R/runtime/config.yaml ;; *catchange*) echo ' ' >> $T/codex/model_catalog.json ;; esac
case "$1" in
  ok*) echo cliproxyapi-local:$V > $S/image; echo sha256:new > $S/image_id; date -u +%Y-%m-%dT%H:%M:%S.000Z > $S/started
       cp $C/plugins/claude-responses-replay.so.next $A/claude-responses-replay.so ;;
  skip) exit 0 ;;
  fail) exit 1 ;;
  oldimage) date -u +%Y-%m-%dT%H:%M:%S.000Z > $S/started; cp $C/plugins/claude-responses-replay.so.next $A/claude-responses-replay.so ;;
esac
EOF
  chmod +x $T/recreate
}
run() { (cd $R && PATH=$T/bin:$PATH ROOT=$R CODEX_DIR=$T/codex RECREATE=$T/recreate EXPECTED_IMAGE_ID=sha256:new READBACK_DELAY=0 ROLLOUT_LOG=$T/rollout.log bash $SRC > $T/out 2>&1); echo $?; }
check() { # rc name want_rc want_ok
  if [ "$1" = "$3" ] && { { [ "$4" = 1 ] && grep -q ROLLOUT_OK $T/out; } || { [ "$4" = 0 ] && ! grep -q ROLLOUT_OK $T/out; }; }; then ok "$2 rc=$1"; else bad "$2 rc=$1"; sed 's/^/    /' $T/out; fi
  find $T -delete
}
# config_is NAME EXPECTED_FILE: after a run, production config must equal the given file content.
config_is() { if cmp -s $R/runtime/config.yaml "$2"; then ok "$1"; else bad "$1 (config: $(tr '\n' '|' < $R/runtime/config.yaml))"; fi; }
setup; mock_recreate ok; rc=$(run); config_is happy-config-is-candidate $C/config.yaml; check $rc happy 0 1
setup; mock_recreate fail; echo cfg > $T/base; rc=$(run); config_is recreate-failed-config-restored $T/base; check $rc recreate-failed-restores-config 1 0
setup; mock_recreate ok; echo cfg > $T/base; echo '{"client":{"codex":{}}}' > $S/config.json; rc=$(run); config_is wsrc-missing-config-restored $T/base; check $rc wsrc-not-enabled 1 0
setup; mock_recreate ok; find $D/config-base.sha256 -delete; echo cfg > $T/base; rc=$(run); config_is no-base-config-untouched $T/base; check $rc no-config-base 1 0
setup; mock_recreate ok; mkdir $R/runtime/.recreate-proxy.lock; echo $$ > $R/runtime/.recreate-proxy.lock/pid; rc=$(run); check $rc lock-busy 1 0
setup; mock_recreate skip; rc=$(run); check $rc recreate-skipped 1 0
setup; mock_recreate fail; rc=$(run); check $rc recreate-failed 1 0
setup; mock_recreate oldimage; rc=$(run); check $rc image-not-switched 1 0
setup; mock_recreate ok; echo cliproxyapi-local:other > $S/image; rc=$(run); check $rc wrong-start-image 1 0
setup; mock_recreate ok; echo '{"data":[{"id":"a"}]}' > $S/models.json; rc=$(run); check $rc models-mismatch 1 0
setup; mock_recreate ok; echo '{"plugins":[{"id":"claude-responses-replay","effective_enabled":false},{"id":"codex-token-usage","effective_enabled":true,"load_error":"x"},{"id":"cpa-apply-patch","effective_enabled":true}]}' > $S/plugins.json; rc=$(run); check $rc plugin-load-error 1 0
setup; mock_recreate ok-cfgchange; rc=$(run); check $rc config-changed 1 0
setup; mock_recreate ok-catchange; rc=$(run); check $rc catalog-changed 1 0
setup; mock_recreate ok; echo drift > $R/runtime/config.yaml; rc=$(run); check $rc config-drift-before 1 0
setup; mock_recreate ok; echo cfg > $T/base; echo '{"client":{"codex":{"web-search-result-cache":{"enabled":true}}}}' > $S/config.json; rc=$(run); config_is statefile-missing-config-restored $T/base; check $rc statefile-missing 1 0
setup; mock_recreate ok; echo '{"plugins":[{"id":"claude-responses-replay","effective_enabled":true},{"id":"codex-token-usage","effective_enabled":true},{"id":"cpa-apply-patch","effective_enabled":true}]}' > $S/plugins.json; rc=$(run); check $rc replay-unexpectedly-enabled 1 0
setup; mock_recreate ok; echo "    image: cliproxyapi-local:v8.0.38" > $R/runtime/backups/compose-rollback.yml; echo cfg > $T/base; rc=$(run); config_is rollback-compose-wrong-config-untouched $T/base; check $rc rollback-compose-wrong-image 1 0
setup; mock_recreate ok; find $D/compose-backup-path.txt -delete; rc=$(run); check $rc rollback-compose-missing 1 0
echo "passed=$pass failed=$failn"
[ $failn -eq 0 ]
