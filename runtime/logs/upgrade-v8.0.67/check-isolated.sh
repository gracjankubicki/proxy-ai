#!/usr/bin/env bash
# Bramka wynikow przebiegu izolowanego. Uzycie: check-isolated.sh <katalog-logow>
# Exit 0 tylko gdy wszystkie kontrole przeszly; wypisuje kazde naruszenie jako GATE_FAIL.
set -u
D=${1:?katalog logow}
fail=0
bad() { echo "GATE_FAIL $*"; fail=1; }

for f in compaction-e2e-candidate.log verify-candidate.log codex-shape-candidate.log search-order-candidate.log e2e-candidate.log ts3-live-candidate.log antigravity-routes.log clear-block-positive.log isolated.log models-active.txt models-candidate.txt; do
  [ -s "$D/$f" ] || bad "missing-or-empty $f"
done

# Kazdy wypisany kod wyjscia testu musi byc 0, i musi byc co najmniej jeden w kazdym logu testowym.
for f in compaction-e2e-candidate.log verify-candidate.log codex-shape-candidate.log search-order-candidate.log e2e-candidate.log; do
  [ -f "$D/$f" ] || continue
  n=$(grep -cE '_EXIT=[0-9]+' "$D/$f")
  [ "$n" -gt 0 ] || bad "$f no-exit-lines"
  grep -qE 'FAILS=0 \[\]' "$D/$f" || bad "$f no FAILS=0 summary"
  grep -E '_EXIT=[0-9]+' "$D/$f" | grep -vE '_EXIT=0$' | while read -r l; do echo "GATE_FAIL $f $l"; done
  grep -qE '_EXIT=[1-9]' "$D/$f" && fail=1
  grep -E 'FAILS=' "$D/$f" | grep -vE 'FAILS=0 \[\]' | while read -r l; do echo "GATE_FAIL $f $l"; done
  grep -E 'FAILS=' "$D/$f" | grep -qvE 'FAILS=0 \[\]' && fail=1
done

if [ -f "$D/antigravity-routes.log" ]; then
  ag=$(grep -c ' status=completed text=OK' "$D/antigravity-routes.log")
  [ "$ag" -eq 4 ] || bad "antigravity ok=$ag/4"
fi
if [ -f "$D/clear-block-positive.log" ]; then
  grep -q '^clear1 .*HTTP=200$' "$D/clear-block-positive.log" || bad "clear1 != 200"
  grep -q '^clear2 .*HTTP=503$' "$D/clear-block-positive.log" || bad "clear2 != 503"
  grep -q '^active_po=0$' "$D/clear-block-positive.log" || bad "active_po != 0"
  a=$(sed -n 's/^prod_active_przed=//p' "$D/clear-block-positive.log"); b=$(sed -n 's/^prod_active_po=//p' "$D/clear-block-positive.log")
  [ -n "$a" ] && [ "$a" = "$b" ] || bad "prod autoban changed $a -> $b"
fi
if [ -f "$D/isolated.log" ]; then
  grep -qE 'status=running restarts=0 ' "$D/isolated.log" || bad "container not running/restarted"
  grep -qE 'config_przed=([0-9a-f]+) config_po=\1$' "$D/isolated.log" || bad "config rewritten"
  grep -qE 'plugins_loaded=2 ' "$D/isolated.log" || bad "plugins_loaded != 2 (replay disabled in config)"
  grep -qE ' panic=0 replay_unavailable=0$' "$D/isolated.log" || bad "panic or replay_unavailable"
fi
if [ -f "$D/models-expected.txt" ] && [ -f "$D/models-candidate.txt" ]; then
  diff -q "$D/models-expected.txt" "$D/models-candidate.txt" >/dev/null || bad "models differ from production minus mimo"
  grep -q '^mimo-' "$D/models-candidate.txt" && bad "mimo still listed by candidate"
else
  bad "missing models-expected.txt"
fi
grep -q '^rebind_on=quota$' "$D/rebind-config.log" 2>/dev/null || bad "rebind-on != quota"
grep -q '^web_search_result_cache={"enabled":true' "$D/rebind-config.log" 2>/dev/null || bad "web-search-result-cache not enabled"
# Claude must still see earlier search results (codex_shape asks for the count; 0 means they were lost).
grep -q "PASS T3 Claude still sees search results" "$D/codex-shape-candidate.log" 2>/dev/null || bad "codex_shape T3 results lost"
grep -q "PASS B2 Claude still sees search results" "$D/codex-shape-candidate.log" 2>/dev/null || bad "codex_shape B2 results lost"

grep -q "TS3_LIVE_EXIT=0" "$D/ts3-live-candidate.log" || bad "ts3 live exit"
[ "$(grep -c "http=200" "$D/ts3-live-candidate.log")" -eq 2 ] || bad "ts3 live not 200/200"
echo "GATE_EXIT=$fail"
exit $fail
