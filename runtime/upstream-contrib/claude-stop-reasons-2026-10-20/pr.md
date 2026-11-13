Fixes #ISSUE. This touches `internal/translator/**`, so `translator-path-guard` fails by design; the issue carries the same analysis for the maintainers.

## Problem

Anthropic documents several stop reasons beyond `end_turn`, `max_tokens` and `tool_use` ([handling stop reasons](https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons)). The OpenAI translators report most of them as a normal finished answer, and the request translator drops `parallel_tool_calls`.

## Change

| Claude | Responses | Chat Completions |
|---|---|---|
| `refusal` | `incomplete`, `incomplete_details.reason: content_filter` | unchanged (`content_filter` already) |
| `model_context_window_exceeded` | stream `response.failed`, non-stream `status: failed`, `error.code: context_length_exceeded` | non-stream HTTP 400 `context_length_exceeded` (not retried on another credential); stream one `error` event, no success chunk, no second synthetic error |
| `pause_turn` | `completed` with `end_turn: false` | unchanged |
| request `parallel_tool_calls: false` | `tool_choice.disable_parallel_tool_use: true` | unchanged |

### `pause_turn`

#6124 made a paused turn `incomplete` with null details. A Responses client reads that as a stopped turn and does not continue it. Anthropic expects the client to send the paused assistant content back as-is, so the turn is now `completed` with `end_turn: false`, which tells the client to continue.

For the continuation to be valid:

- A `server_tool_use` that never received its result stays `in_progress` in the output and is sent back without a result.
- Finished searches are sent back with their `web_search_tool_result`. Codex does not keep search results in its history, so the results come from `client.codex.web-search-result-cache` when it is enabled (the existing behavior for every other turn).
- When the continuation delivers the result of a search started in the previous response, it is emitted under the same `web_search_call` id.
- `dropUnsupportedClaudeAssistantPrefill` now removes only a trailing text-only assistant message. A trailing assistant message with protocol blocks (the paused `server_tool_use`) is conversation state, not prefill.

## Tests

- New: `claude_openai-responses_stop_reasons_test.go`, `chat-completions/claude_openai_stop_reasons_test.go`, `claude_executor_stop_reasons_test.go` (pause and continuation end to end through the executor with the result cache, Chat HTTP 400), handler test `TestChatCompletionsStreamTerminalErrorChunkIsTheOnlyError`.
- Updated: `claude_openai-responses_pause_test.go` and one server tool test for the new `pause_turn` contract.
- The new tests fail without the change. With it, `go build`, `go vet ./...` and `go test ./...` pass on `dev` (`9cd0de36`), Go 1.26.9. `gofmt -l` lists only `claude_thinking_replay_test.go` and `codex_stream_bootstrap_buffering_test.go`, which are unformatted on `dev` already.

Live against `api.anthropic.com` (`claude-opus-5-5`, Responses): `parallel_tool_calls: false` gave 1 function call, `true` gave 3 for the same prompt. `pause_turn` did not occur in a 30-search live run, so that path is covered by tests only.
