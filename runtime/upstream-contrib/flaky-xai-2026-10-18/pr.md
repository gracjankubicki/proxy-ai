## Summary

The five `*Websockets_KeepalivePingDuringUpload_*` tests (xAI and Codex) are flaky. The fake server answers with the terminal event and closes the connection right after the pong, without waiting for the client's request. Once the write hook returns, the client writes its payload, and that write can hit the already closed connection. Observed on `dev` 904ec710 with `-count=500 -v`:

- `TestXAIWebsockets_KeepalivePingDuringUpload_Sessionless` fails with `ExecuteStream() failed: write tcp ...: use of closed network connection` (2 failures in one run, 5 of 500 in another).
- In the `WithSession` variants the executor reconnects after that failed write and calls the write hook a second time, so `close(inWriteHook)` panics with `close of closed channel`. This happened in both `TestXAIWebsockets_KeepalivePingDuringUpload_WithSession` and `TestCodexWebsockets_KeepalivePingDuringUpload_WithSession`; the Codex log shows `write payload failed ... use of closed network connection` right before the panic. The panic aborts the whole test binary.

## Change

Test-only. A small helper, `startKeepaliveTestReader`, replaces the five copies of the server read loop. It still reads every frame, so pings and pongs are processed as before, and it closes `requestReceived` when the client's first data message arrives. Each server waits for `requestReceived` before it writes the terminal event. What the tests check is unchanged: the pong must still arrive while the client holds the write lock inside the hook.

No production code changes. No new sleeps; the added wait uses the same bounded `select` with `time.After` that these tests already use.

## Validation (Go 1.26.9, linux/arm64)

| Run | Before (`dev` 904ec710) | After |
| --- | --- | --- |
| `-run '^Test(XAI|Codex)Websockets_KeepalivePingDuringUpload' -count=500` / `-count=2000` | xAI Sessionless 5 FAIL / 500; Codex WithSession panic | 2000 / 2000 PASS for each of the 5 tests |
| same, `-race -count=300` | not run | 300 / 300 PASS for each, no data race |
| `go build ./cmd/server`, `go vet ./...`, `go test ./...` | | all pass, 102 packages ok |

`gofmt -l` reports `claude_thinking_replay_test.go` and `codex_stream_bootstrap_buffering_test.go`; both are already unformatted on `dev` and are not touched here.
