Fixes #6753

## Summary

Codex keeps a `web_search_call` in its history without the `results` the proxy added, so on the next request the Claude translator rebuilds the `web_search_tool_result` with `content: []`. Claude accepts that, but from then on it believes its own earlier searches returned nothing.

This change keeps the original result content from the Claude response and puts it back when a Responses request sends the same search without results.

## How it works

- `internal/cache/claude_web_search_result_cache.go`: an in-memory store keyed by a SHA-256 of session and `server_tool_use` id, so keys have a fixed length whatever the client sends. Entries live 24 hours, refreshed on every read. Every entry is charged its key, its content and a fixed overhead against a 64 MiB budget, the store holds at most 16384 entries, least recently used entries go first, and content above 4 MiB is not stored.
- `helps.RecordClaudeWebSearchResults`: stores the `content` of every `web_search_tool_result` in a Claude response, from a complete Messages body or from the `content_block_start` stream event (the result block arrives whole there). Empty results are not stored.
- `helps.RestoreClaudeWebSearchResults`: for assistant `web_search_tool_result` blocks whose `content` is missing, `null` or `[]`, sets the stored content verbatim. Blocks that already carry content and blocks without a stored entry are not touched.
- `ClaudeExecutor.Execute` and `ExecuteStream` restore right after request translation and thinking, before the rest of the request preparation and before the user payload rules, so payload rules stay the final barrier. They record from the upstream response where `cacheClaudeThinkingReplayResponse` reads it (non-stream) and per line on the translated stream path.

Scope: only when the source format is OpenAI Responses and the request has a session identity. The key is built from the same `codexReasoningReplaySessionKey` plus `xaiReasoningReplayIsolateSessionKey` pair the Claude thinking replay uses, so results never cross callers or sessions. Without a session identity, and for Claude-native or other clients, nothing changes. A missing entry (TTL, restart, another instance) falls back to today's `content: []`.

## Tests

- `internal/cache`: session and id scoping, copy on read, TTL with sliding refresh (controllable clock, no sleeps), per-entry limit, byte budget, entry limit with many small entries under long session keys, overwrite.
- `helps`: record from a stream event and from a Messages response, restore, unchanged body for other session / no session / content already present / unknown id / user role, empty results not stored.
- `TestClaudeExecutor_RestoresWebSearchResultsDroppedByResponsesClient` (non-stream and stream): a first request returns a native search; the second sends the Codex-shaped history without results and the upstream body carries the original results; another session and a request without session identity still send `[]`. It fails with the executor wiring removed (`content = []`).
- `TestClaudeExecutor_WebSearchResultRestoreRunsBeforePayloadRules` (non-stream and stream): a payload `filter` rule removes the result content and it stays removed. It fails if the restore is moved after the payload rules.

## Validation (Go 1.26.9, linux/arm64, base `dev` 904ec710)

- `go build ./cmd/server`, `go vet ./...`, `go test ./...` pass (102 packages).
- New tests with `-race -count=50`: all pass, no data race.
- `gofmt -l` lists `claude_thinking_replay_test.go` and `codex_stream_bootstrap_buffering_test.go`, both already unformatted on `dev` and not touched here.
- `TestResponsesLateInterruptDoesNotPoisonNextCreate` is flaky independently of this change: 3 of 300 runs fail both on this branch and on `dev`.
- Live, Claude OAuth, `claude-opus-5-5`, plugins disabled, through `/v1/responses` with the history in Codex's shape: on v8.0.33 Claude answered `RESULTS=0` when asked how many results its earlier search returned; on an image built from this branch it answers `RESULTS=10` in both scenarios (search plus function tool, and search with a plain answer), and the tool loop continues with HTTP 200.
