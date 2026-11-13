#!/usr/bin/env bash
# Testy rollout.sh na atrapach docker/curl/recreate w katalogu tymczasowym. Produkcja nietknieta.
# Uzycie (z katalogu repo): bash runtime/logs/upgrade-v8.0.28/test-rollout.sh
set -u
REPO=$PWD; V=v8.0.28; SRC=$REPO/runtime/logs/upgrade-$V/rollout.sh
pass=0; failn=0
ok() { echo "PASS $*"; pass=$((pass+1)); }
bad() { echo "FAIL $*"; failn=$((failn+1)); }

setup() {
  T=$(mktemp -d /tmp/rollout-test.XXXX); S=$T/state; mkdir -p $S $T/bin $T/codex
  R=$T/root; mkdir -p $R/runtime/logs/upgrade-$V $R/runtime/candidates/$V-upgrade/plugins $R/runtime/candidates/$V-upgrade/static \
    $R/runtime/plugins/linux/arm64 $R/runtime/backups $R/runtime/static $R/scripts
  C=$R/runtime/candidates/$V-upgrade; A=$R/runtime/plugins/linux/arm64; SN=$A/.rollback-v8.0.24-bd82f4ba
  mkdir -p $SN
  for f in claude-responses-replay.so codex-token-usage.so cpa-apply-patch-v0.4.4.so; do
    cp $REPO/runtime/plugins/linux/arm64/$f $A/$f; cp $A/$f $SN/$f; done
  cp $REPO/runtime/candidates/$V-upgrade/plugins/claude-responses-replay.so.next $C/plugins/
  echo "old-config" > $R/runtime/config.yaml; echo "candidate-config" > $C/config.yaml
  echo '{"models":["old"]}' > $T/codex/model_catalog.json; echo '{"models":["new"]}' > $C/model_catalog.json
  echo "    image: cliproxyapi-local:$V" > $R/runtime/docker-compose.yml
  echo mk > $R/runtime/management-key.txt
  printf 'a\nb\n' > $R/runtime/logs/upgrade-$V/models-candidate.txt
  echo cliproxyapi-local:v8.0.24-toolsearch-anchor > $S/image; echo sha256:old > $S/image_id; echo 2020-01-01T00:00:00.0Z > $S/started
  echo '{"plugins":[{"id":"claude-responses-replay","effective_enabled":true},{"id":"codex-token-usage","effective_enabled":true},{"id":"cpa-apply-patch","effective_enabled":true}]}' > $S/plugins.json
  echo '{"data":[{"id":"a"},{"id":"b"}]}' > $S/models.json
  echo '{"routing":{"session-affinity-rebind-on":"quota"}}' > $S/config.json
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
  *management/config*) cat $S/config.json ;;
esac
EOF
  chmod +x $T/bin/*
}
# Atrapa cp: dla celu pasujacego do $1 zapisuje polowe zrodla i zwraca blad (czesciowy zapis).
partial_cp() {
  cat > $T/bin/cp <<EOF
#!/usr/bin/env bash
dst="\${@: -1}"; src="\${@: -2:1}"
case "\$dst" in
  *$1*) n=\$(( \$(wc -c < "\$src") / 2 )); head -c "\$n" "\$src" > "\$dst"; exit 1 ;;
esac
exec /bin/cp "\$@"
EOF
  chmod +x $T/bin/cp
}
mock_recreate() { # $1 = ok | skip | fail
  cat > $T/recreate <<EOF
#!/usr/bin/env bash
[ "\$CLIPROXY_FORCE_RECREATE" = 1 ] || echo "WARN no force"
case "$1" in
  ok) echo cliproxyapi-local:$V > $S/image; echo sha256:new > $S/image_id; date -u +%Y-%m-%dT%H:%M:%S.000Z > $S/started
      cp $C/plugins/claude-responses-replay.so.next $A/claude-responses-replay.so ;;
  skip) echo "recreate rate limited"; exit 0 ;;
  fail) exit 1 ;;
esac
EOF
  chmod +x $T/recreate
}
run() { (cd $R && PATH=$T/bin:$PATH ROOT=$R CODEX_DIR=$T/codex RECREATE=$T/recreate EXPECTED_IMAGE_ID=sha256:new READBACK_DELAY=0 ROLLOUT_LOG=$T/rollout.log bash $SRC > $T/out 2>&1); echo $?; }
check() { # name expected_rc expected_config expected_catalog_word expect_ok
  rc=$1; name=$2
  cfg=$(cat $R/runtime/config.yaml); cat_=$(cat $T/codex/model_catalog.json)
  [ "$rc" = "$3" ] && [ "$cfg" = "$4" ] && [[ "$cat_" == *"$5"* ]] && { [ "$6" = 1 ] && grep -q ROLLOUT_OK $T/out || { [ "$6" = 0 ] && ! grep -q ROLLOUT_OK $T/out; }; } \
    && ok "$name rc=$rc config=$cfg catalog=$cat_" || { bad "$name rc=$rc config=$cfg catalog=$cat_"; sed 's/^/    /' $T/out; }
  find $T -delete
}

# 1. Sukces.
setup; mock_recreate ok; rc=$(run); check $rc happy 0 candidate-config new 1
# 2. Zajeta blokada zywego procesu: przerwanie przed jakakolwiek zmiana.
setup; mock_recreate ok; mkdir $R/runtime/.recreate-proxy.lock; echo $$ > $R/runtime/.recreate-proxy.lock/pid; rc=$(run); check $rc lock-busy 1 old-config old 0
# 3. Recreate zwraca 0 bez przelaczenia (blokada/limit wewnatrz skryptu): readback lapie, config przywrocony.
setup; mock_recreate skip; rc=$(run); check $rc recreate-skipped 1 old-config old 0
# 4. Recreate exit 1: config przywrocony.
setup; mock_recreate fail; rc=$(run); check $rc recreate-failed 1 old-config old 0
# 5. Niezgodna lista modeli po przelaczeniu.
setup; mock_recreate ok; echo '{"data":[{"id":"a"},{"id":"mimo-v2.6-pro"}]}' > $S/models.json; rc=$(run); check $rc models-mismatch 1 old-config old 0
# 6. rebind-on nie wczytany.
setup; mock_recreate ok; echo '{"routing":{}}' > $S/config.json; rc=$(run); check $rc rebind-missing 1 old-config old 0
# 7. Plugin z bledem ladowania.
setup; mock_recreate ok; echo '{"plugins":[{"id":"claude-responses-replay","effective_enabled":true,"load_error":"x"},{"id":"codex-token-usage","effective_enabled":true},{"id":"cpa-apply-patch","effective_enabled":true}]}' > $S/plugins.json; rc=$(run); check $rc plugin-load-error 1 old-config old 0
# 8. Produkcja na innym obrazie niz oczekiwany: przerwanie przed zmiana.
setup; mock_recreate ok; echo cliproxyapi-local:other > $S/image; rc=$(run); check $rc wrong-start-image 1 old-config old 0
# 9. Czesciowy zapis configu: plik produkcyjny nietkniety (atomowa podmiana) i brak tmp.
setup; mock_recreate ok; partial_cp 'config.yaml.rollout-tmp'; rc=$(run)
leftover=$(find $R/runtime -name '*.rollout-tmp.*' | wc -l | tr -d ' '); [ "$leftover" = 0 ] && ok "partial-config tmp-cleaned" || bad "partial-config tmp left=$leftover"
check $rc partial-config-write 1 old-config old 0
# 10. Czesciowy zapis katalogu po udanym przelaczeniu: katalog nietkniety, config zatwierdzony (nie cofany), brak ROLLOUT_OK.
setup; mock_recreate ok; partial_cp 'model_catalog.json.rollout-tmp'; rc=$(run)
leftover=$(find $T/codex -name '*.rollout-tmp.*' | wc -l | tr -d ' '); [ "$leftover" = 0 ] && ok "partial-catalog tmp-cleaned" || bad "partial-catalog tmp left=$leftover"
grep -q 'PROXY_ACTIVE' $T/out && ok "partial-catalog proxy-active-reported" || bad "partial-catalog no PROXY_ACTIVE"
check $rc partial-catalog-write 1 candidate-config old 0

echo "passed=$pass failed=$failn"
[ $failn -eq 0 ]
