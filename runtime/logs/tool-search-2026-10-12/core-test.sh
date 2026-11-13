set -x
git config --global --add safe.directory /workspace/core
apt-get -qq update && apt-get -qq install -y sqlite3 >/dev/null
cd /workspace/core
F=$( (git diff --name-only HEAD | grep '\.go$'; git ls-files --others --exclude-standard | grep '\.go$') )
echo GOFMT_FILES=$(gofmt -l $F | wc -l)
go build ./...; echo BUILD_EXIT=$?
go vet ./...; echo VET_EXIT=$?
go test -count=1 ./... > /tmp/all.txt 2>&1; echo ALL_EXIT=$?
echo OK_COUNT=$(grep -c '^ok' /tmp/all.txt)
grep -E '^(FAIL|--- FAIL|panic)' /tmp/all.txt
go test -count=1 -v ./internal/runtime/executor ./internal/api/handlers/management ./internal/pluginhost ./internal/registry ./internal/translator/claude/openai/responses ./sdk/cliproxy ./internal/client/codex/models -run 'Kimi|ToolLinks|ReasoningReplay|Compaction|WebSearch|ServerToolStopReason|Astra|ModelPrefix|CodexAutoban|OAuthToolAlias|ServiceCatalog|ReasoningItemToThinking|SummaryWins|ReasoningContentTextRebuilds|ToolCallID|Issue6478|ToolSearch|DeferredAnchor' > /tmp/t.txt 2>&1; echo TARGETED_EXIT=$?
echo TPASS=$(grep -c '^\s*--- PASS' /tmp/t.txt) TFAIL=$(grep -c '^\s*--- FAIL' /tmp/t.txt) TSKIP=$(grep -c '^\s*--- SKIP' /tmp/t.txt)
grep -E '^\s*--- (FAIL|SKIP)' /tmp/t.txt
cat /tmp/all.txt /tmp/t.txt
