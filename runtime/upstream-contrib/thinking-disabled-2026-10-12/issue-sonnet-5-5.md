`claude-sonnet-5-5` rejects `thinking: {"type": "disabled"}` with a different instruction than the other adaptive-only models:

```
HTTP 400 To turn thinking off on this model, send "thinking": {"type": "between_tools"} instead of {"type": "disabled"}.
The model does not think before responding. The short updates it writes between tool calls come back as thinking blocks.
```

Checked directly against `api.anthropic.com` on 2026-10-12 (OAuth account): `{"type": "between_tools"}` returns 200 with only a text block; the same type on `claude-opus-5-5` returns 400 ("thinking.type.between_tools is not supported for this model").

Today CLIProxyAPI sends `disabled` for this model whenever the caller turns thinking off (`internal/thinking/validate.go`, Claude `ModeNone` branch), so such requests fail. Supporting it needs a per-model way to say "off means between_tools" (catalog flag or applier rule), and the replay side has to accept the thinking blocks this mode returns between tool calls. Opening as an issue because the shape of that flag is a maintainer decision; #CPAPR covers only the models that should fall back to adaptive thinking.
