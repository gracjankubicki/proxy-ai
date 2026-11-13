## Problem

`TestResponsesLateInterruptDoesNotPoisonNextCreate` fails intermittently on `dev` (16 of 1000 runs at 355fd10e, always at the same assertion):

```
openai_responses_late_interrupt_test.go:147: expected error for , got {"type":"response.incomplete","response":{"status":"incomplete","incomplete_details":{"reason":"interrupted"},"id":"unknown","output":[]}}
```

The test exposes a real race, not a test-timing issue. `forwardResponsesWebsocket` opens the local interrupt window (`responsesLocalInterrupt.begin`) when it starts and closes it only when it returns, that is when the upstream data channel closes. That can happen after `response.completed` has already been written to the client. If a `response.interrupt` arrives in that window and the executor reports `ErrNoActiveUpstreamWebsocket` (the upstream turn is over), the input reader delivers it locally, and the forward loop answers with a synthetic `response.incomplete` carrying the client's `response_id`, instead of rejecting it.

## Change

`sdk/api/handlers/openai/openai_responses_websocket_forward.go`: end the local interrupt window when a terminal event (`response.completed`, `response.done`, `response.incomplete`) is recorded, before it is written downstream, and begin it again when a new `response.created` starts on the same stream. Interrupts for a running turn, including the HTTP fallback path, are handled as before.

An interrupt that was delivered in the same instant as the terminal event is drained by `end()` without a reply, the same outcome as an upstream interrupt that loses the race with completion.

A second commit fixes a related flaky test in the same flow. `TestResponsesInterruptStopsHTTPUpstream` read the executor's canceled flag right after `response.incomplete`. The handler writes that acknowledgement and then cancels the execution, and the test executor records the cancellation on its own goroutine, so the check failed in 49 of 1000 runs on `dev`. The test now waits up to one second for the cancellation; production code is unchanged by that commit.

## Tests

- `TestForwardResponsesWebsocketClosesLocalInterruptWindowAtTerminalEvent` (completed and incomplete): after the client has read the terminal event while the data channel is still open, a local interrupt is no longer accepted. Fails on `dev` deterministically.
- `TestForwardResponsesWebsocketLocalInterruptStillCompletesRunningTurn`: a local interrupt for a running turn still produces `response.incomplete`, both for the first response and for a second response on the same stream.
- `go test -count=1000` on `dev` (355fd10e) vs this branch, Go 1.26.8 linux/arm64: `TestResponsesLateInterruptDoesNotPoisonNextCreate` 16 → 0 failures, `TestResponsesInterruptStopsHTTPUpstream` 49 → 0 failures.
- The two new tests pass 20 runs each with `-race`.

`gofmt`, `go build ./cmd/server`, `go vet ./...` and `go test ./...` pass on Go 1.26.
