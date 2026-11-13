#!/usr/bin/env bash
# Evidence for the web search results PR. Every log starts with HEAD, status and SHA256 of changed files.
set -u
REPO=/tmp/cpa-pr-websearch
D=/Users/taqie/code/proxy-ai/runtime/upstream-contrib/websearch-results-lost-2026-10-18
FILES="internal/cache/claude_web_search_result_cache.go internal/cache/claude_web_search_result_cache_test.go internal/runtime/executor/helps/claude_web_search_results.go internal/runtime/executor/helps/claude_web_search_results_test.go internal/runtime/executor/claude_executor_web_search_results_test.go internal/runtime/executor/claude_executor_execute.go internal/runtime/executor/claude_executor_stream.go"
GO="docker run --rm -v proxy-ai-go-mod-cache:/go/pkg/mod -v proxy-ai-go-build-cache:/root/.cache/go-build -w /src"; IMG=golang:1.26-bookworm
header() { git -C "$1" log -1 --format='HEAD=%H'; echo "STATUS:"; git -C "$1" status --short; echo "SHA256:"; (cd "$1" && shasum -a 256 $FILES); }

# 1-2. Mutations of the executor wiring (store, helpers and tests unchanged).
mut() { # $1=name $2=perl expression applied to execute.go and stream.go
  local R=/tmp/cpa-ws-$1; [ -d $R ] && find $R -delete; cp -R $REPO $R
  (cd $R && perl -0pi -e "$2" internal/runtime/executor/claude_executor_execute.go internal/runtime/executor/claude_executor_stream.go)
  { echo "=== $1"; header $R; echo "DIFF vs candidate:"
    for f in claude_executor_execute.go claude_executor_stream.go; do diff -u $REPO/internal/runtime/executor/$f $R/internal/runtime/executor/$f; done
    echo "CMD: go test ./internal/runtime/executor -run 'TestClaudeExecutor_(RestoresWebSearchResultsDroppedByResponsesClient|WebSearchResultRestoreRunsBeforePayloadRules)' -count=1 -v"
    $GO -v $R:/src $IMG bash -c 'go test ./internal/runtime/executor -run "TestClaudeExecutor_(RestoresWebSearchResultsDroppedByResponsesClient|WebSearchResultRestoreRunsBeforePayloadRules)" -count=1 -v 2>&1 | grep -vE "level=(info|debug|warning)"; echo "GOTEST_EXIT=${PIPESTATUS[0]}"'
  } > $D/$1.log 2>&1
  find $R -delete
}
mut red 's/\tbody = helps.RestoreClaudeWebSearchResults\(body, webSearchSessionKey\)\n/\t_ = webSearchSessionKey\n/g; s/\t+helps.RecordClaudeWebSearchResults\(webSearchSessionKey, (data|line)\)\n//g'
mut mutation-after-payload-rules 's/\tbody = helps.RestoreClaudeWebSearchResults\(body, webSearchSessionKey\)\n//g; s/(\textraBetas, bodyForUpstream = extractAndRemoveBetas\(bodyForUpstream\))/\tbodyForUpstream = helps.RestoreClaudeWebSearchResults(bodyForUpstream, webSearchSessionKey)\n$1/g'

# 3. Race on the new tests.
{ echo "=== race"; header $REPO; echo "CMD: go test ./internal/cache ./internal/runtime/executor/helps -run ClaudeWebSearch -race -count=50 -v ; go test ./internal/runtime/executor -run WebSearchResult -race -count=50 -v"
  $GO -v $REPO:/src $IMG bash -c 'go test ./internal/cache ./internal/runtime/executor/helps -run ClaudeWebSearch -race -count=50 -v > /tmp/a.txt 2>&1; e1=$?; go test ./internal/runtime/executor -run WebSearchResult -race -count=50 -v > /tmp/b.txt 2>&1; e2=$?; cat /tmp/a.txt /tmp/b.txt | grep -vE "level=(info|debug|warning)"; echo "PASS_LINES=$(cat /tmp/a.txt /tmp/b.txt | grep -cE "^\s*--- PASS") FAIL_LINES=$(cat /tmp/a.txt /tmp/b.txt | grep -cE "^\s*--- FAIL") RACES=$(cat /tmp/a.txt /tmp/b.txt | grep -c "WARNING: DATA RACE")"; echo "EXIT_CACHE_HELPS=$e1 EXIT_EXECUTOR=$e2"'
} > $D/race.log 2>&1

# 4. Flaky openai test: full counts on this branch and on dev without the change.
{ echo "=== openai flaky"; header $REPO; T='^TestResponsesLateInterruptDoesNotPoisonNextCreate$'
  echo "CMD (candidate): go test ./sdk/api/handlers/openai/ -run '$T' -count=300 -v"
  $GO -v $REPO:/src $IMG bash -c "go test ./sdk/api/handlers/openai/ -run '$T' -count=300 -v 2>&1 | grep -E '^\s*--- (PASS|FAIL)' | sed 's/ (.*//' | sort | uniq -c; echo GOTEST_EXIT=\${PIPESTATUS[0]}"
  R=/tmp/cpa-ws-dev; [ -d $R ] && find $R -delete; git clone -q --shared $REPO $R; git -C $R checkout -q 904ec710
  echo "CMD (dev 904ec710, no change): same"; git -C $R log -1 --format='HEAD=%H'; git -C $R status --short
  $GO -v $R:/src $IMG bash -c "go test ./sdk/api/handlers/openai/ -run '$T' -count=300 -v 2>&1 | grep -E '^\s*--- (PASS|FAIL)' | sed 's/ (.*//' | sort | uniq -c; echo GOTEST_EXIT=\${PIPESTATUS[0]}"
  find $R -delete
} > $D/openai-flaky.log 2>&1

# 5. Full check.
bash /Users/taqie/code/proxy-ai/runtime/upstream-contrib/thinking-disabled-2026-10-12/full-check.sh $REPO $D/full-check.log $FILES > $D/full-check.summary 2>&1

# 6. Image from the exact tree, with a source manifest.
{ echo "=== image"; header $REPO; docker build -q --build-arg VERSION=dev-websearch --build-arg COMMIT=904ec710 --build-arg BUILD_DATE=$(date -u +%FT%TZ) -t cliproxyapi-clean:dev-websearch $REPO; echo "BUILD_EXIT=$?"; docker image inspect -f 'image_id={{.Id}}' cliproxyapi-clean:dev-websearch; } > $D/image-build.log 2>&1
echo EVIDENCE_DONE
