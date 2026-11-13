TITLE: Claude thread alias store is lost for API key credentials (sync.Mutex copied by ForAPIKey)

**Is it a request payload issue?**
[  ] Yes, this is a request payload issue.
[x] No, it's another issue.

**Describe the bug**

The thread continuation alias store added for #6346 (`678a9257`, released in v8.0.14) does not survive between requests for API key credentials.

`ClaudeExecutor` now holds `oauthToolAliasStoreMu sync.Mutex` and a lazily allocated `oauthToolAliases *claudeOAuthToolAliasStore`. For API key credentials, `executorForAuth` (`sdk/cliproxy/auth/conductor_execution.go`) calls `ForAPIKey()`, which has a value receiver and returns a fresh copy of the executor for every request (`oauth_scope_executor.go`, and `KimiExecutor.ForAPIKey` in `kimi_executor.go`). The registered executor never allocates the store, so each copy allocates its own store on first use and drops it when the request ends.

Result: a `thread: {"type":"continue"}` request without tool declarations, served through an API key credential, cannot find the aliases saved by the previous request. It fails with the request-scoped 404 `No thread state was found for the requested previous_message_id`. OAuth credentials are not affected, because `executorForAuth` returns the registered executor unchanged.

`go vet` reports the copy on v8.0.15 and on current `dev` (`e1e3a811`):

```
internal/runtime/executor/kimi_executor.go:1389:9: ForAPIKey passes lock by value: ...KimiExecutor contains ...ClaudeExecutor contains sync.Mutex
internal/runtime/executor/kimi_executor.go:1391:21: assignment copies lock value to e.ClaudeExecutor: ...ClaudeExecutor contains sync.Mutex
internal/runtime/executor/oauth_scope_executor.go:12:9: ForAPIKey passes lock by value: ...ClaudeExecutor contains sync.Mutex
```

The existing tests in `claude_executor_request_remap_test.go` pass because they call the methods on one `&ClaudeExecutor{}` and never go through `ForAPIKey`.

**Reproduction**

Unit level, on `dev` `e1e3a811`: save aliases on one `ForAPIKey()` copy, then prepare a continuation on a second copy.

```go
registered := NewClaudeExecutor(&config.Config{})
first := registered.ForAPIKey().(*ClaudeExecutor)
second := registered.ForAPIKey().(*ClaudeExecutor)
first.rememberClaudeOAuthToolAliases([]byte(`{"thread":{"type":"create"}}`), map[string]string{"alias": "Read"}, "msg-shared")
_, _, err := second.prepareClaudeOAuthToolNamesForRequest([]byte(`{"thread":{"type":"continue","previous_message_id":"msg-shared"}}`), claudeMCPAliasOptions{secret: "s"})
// err: No thread state was found for the requested previous_message_id ...
```

The same happens for `NewKimiExecutor`.

**CLI Type**
claude code (API key credential, cloaked with the Claude Code CLI profile); also Kimi.

**Model Name**
Any Claude model; reproduced at unit level.

**LLM Client**
Claude Code with Message Threads (`thread.type = continue` without `tools`).

**Expected behavior**
All per-request copies of an executor share one alias store, so a continuation finds the aliases saved by the previous request regardless of credential kind. `go vet ./...` reports no copylocks.

**Proposed fix**
Allocate the store in `NewClaudeExecutor` and `NewKimiExecutor` so `ForAPIKey` copies share the pointer, and remove the mutex from `ClaudeExecutor`. Lazy allocation for executors built without a constructor stays, guarded by a package-level mutex. The store already has its own mutex for its contents. PR with a regression test: #<PR>.

**OS Type**
 - OS: Linux (Docker, arm64), go1.26.8

**Additional context**
Related: #6346 (original report), #6347.
