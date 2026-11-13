## Summary

The Claude -> OpenAI translators handle only part of Anthropic's documented stop reasons, and `parallel_tool_calls` is dropped on the way to Claude. A fix is ready in a PR that follows; it touches `internal/translator/**`, so `translator-path-guard` will block it. Opening this issue as the guard asks.

Reference: [Handling stop reasons](https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons), [Parallel tool use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/implement-tool-use#parallel-tool-use).

## What happens today

| Claude result | Responses today | Chat Completions today |
|---|---|---|
| `stop_reason: refusal` | `completed`, looks like a normal answer | `finish_reason: content_filter` (already correct) |
| `stop_reason: model_context_window_exceeded` | `completed` | `finish_reason: stop`, HTTP 200 |
| `stop_reason: pause_turn` (server web search) | `incomplete` with `incomplete_details: null` (#6250); clients stop instead of continuing, and the continuation request drops the paused search | n/a |
| request `parallel_tool_calls: false` | ignored, Claude may still return several tool calls | n/a |

## Expected

- `refusal`: Responses `incomplete` with `incomplete_details.reason: content_filter`, matching what Chat Completions already reports.
- `model_context_window_exceeded`: Responses `response.failed` / `status: failed` with `error.code: context_length_exceeded`; Chat Completions HTTP 400 `context_length_exceeded` (non-stream) or one `error` event with no success chunk (stream).
- `pause_turn`: Responses `completed` with `end_turn: false`, so the client sends the turn back. The next Claude request must carry the paused assistant content unchanged: finished searches with their results (restored from `client.codex.web-search-result-cache` when enabled, since Codex does not keep them), and the unanswered `server_tool_use` without a result, as Anthropic asks.
- `parallel_tool_calls: false`: `tool_choice.disable_parallel_tool_use: true`.

## Observed live

Against `api.anthropic.com` (`claude-opus-5-5`, Responses): `parallel_tool_calls: false` returned 1 function call, `true` returned 3 for the same prompt. `pause_turn` did not occur in a 30-search live run, so that path is covered by tests built from the documented event shape.
