## Problem

When a caller turns thinking off, the Claude path always sends `thinking: {"type": "disabled"}`. Anthropic rejects that on some current models:

```
HTTP 400 "thinking.type.disabled" is not supported for this model.
Use "thinking.type.adaptive" and "output_config.effort" to control thinking behavior.
```

Checked directly against `api.anthropic.com` (OAuth account, 2026-10-12, `max_tokens: 64`):

| Model | `disabled` | `adaptive` |
|---|---|---|
| claude-opus-5-5 | 400 (above) | 200 (also 200 with `output_config.effort: low`) |
| claude-fable-5, claude-fable-5-1 | 400 (above) | 429 "Usage credits are required" without explicit effort; `adaptive` + `low` not verified |
| claude-opus-5, claude-sonnet-5, claude-opus-4-8, claude-opus-4-7, claude-haiku-5-5, claude-haiku-4-5 | 200 | - |

`claude-sonnet-5-5` also rejects `disabled`, but requests `between_tools`. That requires separate handling and is outside this PR.

Related: #5768 normalizes `none` for level-only models on the non-Claude path of the same function; this change only touches the Claude branch.

## Change

- `internal/registry/models/models.json`: `zero_allowed: false` for `claude-opus-5-5`, `claude-fable-5`, `claude-fable-5-1` (the same change is proposed for the remote catalog in router-for-me/models#MODELSPR).
- `internal/thinking/validate.go`: for Claude, `ModeNone` on a model that does not allow zero thinking but has effort levels now falls back to the lowest level, which the Claude applier sends as adaptive thinking with `output_config.effort`. This matches what the same function already does for other providers ("ModeNone for a model that cannot be disabled falls back to the lowest supported level"). Models that allow zero thinking keep the explicit `disabled` block.
- `internal/thinking/apply.go`: the caller asked for no thinking, so on that fallback the Claude path also sets `thinking.display: "omitted"` (a disabled summary intent). Without it, cloaking added `display: "updates"` for Opus 5.5 and Fable 5.1 and the caller received progress updates. Checked directly: `claude-opus-5-5` with `adaptive` + `effort: low` + `display: omitted` returns 200 with a text block only.
- `internal/registry/model_definitions.go`: `LookupStaticModelInfo` resolves dated and bracketed Claude variants (`claude-opus-5-5[1m]`, or a hypothetical dated snapshot such as `claude-opus-5-5-20261001`) to their catalog entry after an exact match fails, within the Claude section only. Before, such IDs lost the entry's thinking support and still sent `disabled`. This applies to every Claude catalog family: such variants now inherit the whole catalog entry (thinking support, context length, max output tokens) and go through catalog capability validation instead of passthrough. Exact IDs such as `claude-haiku-4-5-20251001` keep winning, and the model name sent upstream does not change. The same commit is in #6571, so either PR can merge first.

## Tests

- `TestApplyThinking_ClaudeDisabledFallsBackOnAdaptiveOnlyModels`: the three models above and the `claude-opus-5-5[1m]` / dated variants get `adaptive` + `effort: low` + `display: omitted`; `claude-opus-5`, `claude-opus-4-8` and `claude-haiku-4-5` keep `disabled` without `budget_tokens`. On `dev` without the change the fallback cases fail.
- `TestApplyThinking_ClaudeDisabledFallbackInputs`: the `(none)` and `(0)` suffixes, a zero budget, and a `disabled` block with a stale `budget_tokens` all reach the same fallback, without `budget_tokens` and with `display: omitted`.
- `TestClaudeExecutor_AdaptiveOnlyThinkingOffKeepsThinkingHidden`: `claude-opus-5-5`, `claude-opus-5-5[1m]` and `claude-fable-5-1` from Claude, OpenAI chat and Responses sources with cloaking on: the upstream body has `adaptive`, `effort: low` and `display: omitted`.
- `TestLookupStaticModelInfoClaudeVariantsUseCatalogEntry`: variant resolution, exact IDs first, non-Claude and malformed IDs untouched.

`gofmt`, `go build ./cmd/server`, `go vet ./...` and `go test ./...` pass on Go 1.26.
