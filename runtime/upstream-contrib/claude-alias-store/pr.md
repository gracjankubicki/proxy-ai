TITLE: fix(claude): share thread alias store across ForAPIKey copies

Fixes #<ISSUE>.

## Problem

`ClaudeExecutor` stores a `sync.Mutex` and a lazily allocated thread alias store (added in `678a9257` for #6346). For API key credentials, `executorForAuth` calls `ForAPIKey()`, which copies the executor by value for each request. Each copy allocated its own store, so a Message Threads continuation without tool declarations could not find the aliases saved by the previous request and failed with the request-scoped 404 `No thread state was found for the requested previous_message_id`. `go vet` reported three copylocks warnings. OAuth credentials were not affected.

## Change

- `NewClaudeExecutor` and `NewKimiExecutor` allocate the alias store, so every `ForAPIKey` copy shares one pointer.
- The mutex field is removed from `ClaudeExecutor`. Lazy allocation for executors built without a constructor (as in the existing unit tests) is guarded by a package-level mutex. The store keeps its own mutex for its contents.
- New regression test `TestClaudeOAuthToolAliasStoreIsSharedAcrossForAPIKeyCopies` saves aliases on one `ForAPIKey` copy and continues on another, for Claude and Kimi.

## Verification

On `dev` `e1e3a811`, Go 1.26.8, linux/arm64:

- Before the change: the new test fails for both `claude` and `kimi` with the 404 above; `go vet ./internal/runtime/executor/` exits 1 with three copylocks warnings.
- After the change: `gofmt` clean, `go build -o test-output ./cmd/server` passes, `go vet ./...` exits 0, all four `TestClaudeOAuthToolAlias*` tests pass.
- `go test ./...`: two failures unrelated to this change. `TestServiceCatalogStartupAndConfigReload` ("service did not publish configured Devin catalog") also fails on unmodified `dev`, 3 of 3 runs. `TestWebsocketRetryBindFailureClearsActiveSessionState/Codex_nonstream` failed once in the full run and passes in isolation with and without this change.

No changes under `internal/translator/` or to `AGENTS.md`.
