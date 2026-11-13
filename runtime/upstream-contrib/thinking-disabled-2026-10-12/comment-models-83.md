Data point in case it helps: `claude-haiku-5-5` is still served by Anthropic. On 2026-10-12 at 19:43 UTC a direct `api.anthropic.com/v1/messages` call with a Claude OAuth account returned 200 for it with both `thinking: {"type": "disabled"}` and `{"type": "adaptive"}`.

Could you share why the entry was removed? If there is a known problem with the model, it would help to know so clients can drop it too.

Related: router-for-me/CLIProxyAPI#6564 adds Haiku 5.5 to the embedded catalog.
