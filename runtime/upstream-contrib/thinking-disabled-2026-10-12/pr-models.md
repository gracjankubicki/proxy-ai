Anthropic rejects `thinking: {"type": "disabled"}` on `claude-opus-5-5`, `claude-fable-5` and `claude-fable-5-1`:

```
HTTP 400 "thinking.type.disabled" is not supported for this model.
Use "thinking.type.adaptive" and "output_config.effort" to control thinking behavior.
```

Checked directly against `api.anthropic.com` on 2026-10-12 with an OAuth account. `claude-opus-5`, `claude-sonnet-5`, `claude-opus-4-8`, `claude-opus-4-7`, `claude-haiku-5-5` and `claude-haiku-4-5` still accept `disabled`, so only these three entries change to `zero_allowed: false`.

Companion code change in CLIProxyAPI: router-for-me/CLIProxyAPI#CPAPR (falls back to adaptive thinking at the lowest effort level for such models instead of sending `disabled`).
