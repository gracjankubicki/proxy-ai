Follow-up to #6800 / aadb34f9, from the Codex review on #6801.

## Problem

Since aadb34f9, Claude's `model_context_window_exceeded` reaches Responses clients as `response.failed`. Over the Responses WebSocket, `forwardResponsesWebsocket` ends a turn only on `response.completed`, `response.done` and `response.incomplete`. After a `response.failed`, the clean close of the upstream stream takes the `!completed` branch: the handler reports `stream closed before response.completed` (408) and closes the client socket, so the client cannot send a follow-up request on that connection.

## Change

`response.failed` now ends the turn in the same branch as `response.incomplete`: the forwarder records the response id and output and returns without an error, keeping the socket open.

## Tests

- New `TestForwardResponsesWebsocketTreatsResponseFailedAsTerminal`: after a `response.failed` and a clean stream close, the forwarder returns no error and records the response id and output. It fails on `dev` (the forwarder never returns; the test's 10 s guard fires) and passes with the change.
- `go build`, `go vet ./...` and `go test ./...` pass on `dev` (`4846a289`), Go 1.26.9. `gofmt -l` lists only `claude_thinking_replay_test.go` and `codex_stream_bootstrap_buffering_test.go`, which are unformatted on `dev` already.
