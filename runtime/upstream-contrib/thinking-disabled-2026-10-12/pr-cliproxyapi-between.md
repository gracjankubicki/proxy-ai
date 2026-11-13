## Problem

When a caller turns thinking off, the Claude path sends `thinking: {"type": "disabled"}`. `claude-sonnet-5-5` rejects it:

```
HTTP 400 To turn thinking off on this model, send "thinking": {"type": "between_tools"} instead of {"type": "disabled"}.
The model does not think before responding. The short updates it writes between tool calls come back as thinking blocks.
```

Anthropic documents `between_tools` as the lowest thinking setting on Claude Sonnet 5.5 ([Extended thinking](https://platform.claude.com/docs/en/build-with-claude/thinking)). It is accepted only at effort `high` or below, and it takes no other field (`display`, `budget_tokens` or `block_binding` return 400).

Checked directly against `api.anthropic.com` on 2026-10-12 with an OAuth account:

| Request on `claude-sonnet-5-5` | Result |
|---|---|
| `between_tools` without effort, or with effort `low` / `medium` / `high` | 200, text only |
| `between_tools` with effort `xhigh` or `max` | 400 "output_config.effort 'xhigh' is not supported when thinking is disabled on this model" |
| `between_tools` + `display: "omitted"` | 400 "thinking.between_tools.display: Extra inputs are not permitted" |
| `between_tools` with `thinking-display-updates-2026-08-18`, `effort-2025-11-24` or `interleaved-thinking-2025-05-14` betas | 200 |
| Three-turn tool loop with `between_tools`, blocks passed back unchanged | 200 on every turn |
| `between_tools` on `claude-opus-5-5` | 400 "thinking.type.between_tools is not supported for this model" |

## Change

- `ThinkingSupport.DisableType` (`disable_type` in the catalog): the Claude `thinking.type` sent when thinking is turned off. Empty keeps `disabled`.
- `internal/registry/models/models.json`: `"disable_type": "between_tools"` for `claude-sonnet-5-5`. The same entry is proposed for the remote catalog in router-for-me/models#MODELSPR, since the updater replaces the embedded catalog.
- Claude applier: turning thinking off (`ModeNone` or a zero budget) goes through one helper. With `between_tools` it replaces the whole `thinking` object with `{"type": "between_tools"}`; in both cases `output_config.effort` is removed so the model default applies.
- `internal/modelconfig.ResolveModelInfo`: a configured model entry with its own `thinking` (for example under `claude-api-key.models`) replaces the catalog thinking support. When it leaves `disable-type` empty, the catalog value is kept, so configured levels do not bring back `disabled` for `claude-sonnet-5-5`. An explicit `disable-type` in the config still wins.
- Side effect: the zero-budget path now also drops `thinking.display`, which the `ModeNone` path already did. Anthropic documents `display` as invalid with `disabled`.
- `internal/thinking/apply.go`: usage extraction reports `between_tools` as the `none` reasoning level, as it already does for `disabled`. Request handling is unchanged.
- `sdk/pluginapi.ThinkingSupport` gains `DisableType`, copied in both conversion directions in `internal/pluginhost` and in `sdk/pluginhost`, so a plugin `ModelProvider` that supplies `claude-sonnet-5-5` keeps `between_tools` (its registered model wins over the static catalog). The field crosses the plugin RPC boundary as JSON; plugins built against an older SDK omit it and keep the previous behaviour.
- `internal/registry/model_definitions.go`: dated and bracketed Claude variants (`claude-sonnet-5-5[1m]`, or a hypothetical dated snapshot such as `claude-sonnet-5-5-20261001`, which returns 404 from Anthropic today) resolve to their catalog entry, so they also get `between_tools`. This applies to every Claude catalog family: such variants now inherit the whole catalog entry (thinking support, context length, max output tokens) and go through catalog capability validation instead of passthrough. Exact IDs keep winning, and the model name sent upstream does not change. The same commit is in #6570, so either PR can merge first.

The executor needed no change: it adds `thinking.display` and `clear_thinking` context management only for `enabled` and `adaptive`, and the beta headers it may keep are accepted with `between_tools` (table above).

## Tests

- `TestApplyThinking_ClaudeSonnet55DisabledUsesBetweenTools`: `disabled`, `disabled` with stale `budget_tokens`/`display`/effort `xhigh`, the `(none)` suffix, a zero budget and the `[1m]` and dated variants all produce exactly `{"type":"between_tools"}` without effort, and usage reports `none`.
- `TestApplyThinking_ClaudeBetweenToolsLimitedToSonnet55Off`: `claude-sonnet-5-5` at `high` stays adaptive; `claude-sonnet-5` and `claude-opus-5` keep `disabled`.
- `TestClaudeExecutor_Sonnet55ThinkingOffSendsBetweenTools`: `claude-sonnet-5-5` and `claude-sonnet-5-5[1m]` from Claude, OpenAI chat (`reasoning_effort: none`) and Responses (`reasoning.effort: none`) sources, streaming and not, with cloaking on: the upstream body has exactly `{"type":"between_tools"}`, no effort and no `context_management`.
- `TestResolveModelInfoConfiguredThinkingKeepsCatalogDisableType`: `claude-sonnet-5-5` (and its `[1m]` variant) configured with levels `[low, medium, high, none]` keeps `between_tools` and its configured levels, and `disabled` becomes `between_tools` through `ApplyThinkingWithModelInfo`; an explicit config value wins; `claude-opus-5` stays empty.
- `TestLookupStaticModelInfoClaudeVariantsUseCatalogEntry`: variant resolution, exact IDs first, non-Claude and malformed IDs untouched.
- `TestPluginThinkingSupportCarriesDisableTypeBothWays`, `TestPluginThinkingSupportDisableTypeJSONCompatibility`, `TestPluginRegisteredSonnet55TurnsThinkingOffWithBetweenTools` and `TestRegistryModelToPluginModelKeepsDisableType`: plugin metadata keeps the field in every conversion and over JSON, an older payload without it decodes as before, and a plugin-registered Sonnet 5.5 sends `between_tools`.

On `dev` without the change, the first applier test, all twelve executor cases (six per model ID), the configured-model test and the variant lookup test fail; the test that other models keep their behaviour passes. `gofmt`, `go build ./cmd/server`, `go vet ./...` and `go test ./...` pass on Go 1.26.

Not covered: a live response where `between_tools` returns progress-update thinking blocks between tool calls. In the tool loop above the model answered with text and `tool_use` only. Those blocks use the existing `thinking` block format, so the response path is unchanged.
