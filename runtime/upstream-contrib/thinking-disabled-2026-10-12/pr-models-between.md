`claude-sonnet-5-5` rejects `thinking: {"type": "disabled"}`:

```
HTTP 400 To turn thinking off on this model, send "thinking": {"type": "between_tools"} instead of {"type": "disabled"}.
```

Anthropic documents `between_tools` as the lowest thinking setting on Claude Sonnet 5.5 ([Extended thinking](https://platform.claude.com/docs/en/build-with-claude/thinking)). Checked directly against `api.anthropic.com` on 2026-10-12: it returns 200 at effort `high` or below.

This adds `"disable_type": "between_tools"` to the `claude-sonnet-5-5` entry. The field is read by the companion CLIProxyAPI change router-for-me/CLIProxyAPI#CPAPR; older CLIProxyAPI versions ignore unknown thinking fields. `node scripts/validate-native-capabilities.mjs` passes.
