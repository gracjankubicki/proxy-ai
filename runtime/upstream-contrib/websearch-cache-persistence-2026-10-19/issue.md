## Summary

Thanks for shipping `client.codex.web-search-result-cache` in v8.0.34 (9d453bc0). We run it in production and it works: through `/v1/responses` in Codex's history shape, Claude keeps seeing its earlier search results.

Two follow-ups for single-instance deployments that do not run Home:

1. **The store does not survive a restart.** It lives in process memory, so every proxy restart or upgrade empties it. Conversations that are still open then go back to `content: []` for every earlier search, and Claude again believes those searches found nothing. Nothing fails, which makes it easy to miss. With a TTL measured in days, a restart is far more likely to end the entries than the TTL is.
2. **A miss is invisible.** `RestoreClaudeWebSearchResults` logs only at debug level when it restores, and nothing when a `web_search_call` arrives without results and the store has no entry. An operator cannot tell whether Claude got the real results or an empty block.

## Proposal

1. An optional file backend for this store when Home is not configured, for example `client.codex.web-search-result-cache.state-file: "<auth-dir>/.cliproxy-state/claude-web-search-results.json"`. Load on start, drop expired entries, write after changes (debounced or on shutdown), file mode `0600`. Empty or unset keeps today's in-memory behavior. With Home, the existing Home KV path could be used instead, like the other replay caches.
2. One log line per request at info level when at least one replayed search is left empty because there was no stored entry, with the count and the session key hash, and a counter of restored blocks at the same level. No result content in logs.

## Why this matters to us

We used to cover this case with a local plugin that kept the original Claude turns in a state file. After v8.0.34 we compared it with the built-in path on the same conversations (Codex-shaped history, web search plus a function tool, five requests, `claude-opus-5-5`):

| | prompt cache read after the first request | results still visible to Claude |
| --- | --- | --- |
| local plugin | 90.9% | yes |
| v8.0.34 built-in, plugin disabled | 90.9% | yes |

So the built-in path is equivalent, and we have disabled the plugin. The only thing we lose is persistence across restarts, which is what this issue asks for.

I can send a PR for both parts if the direction is acceptable, in particular the config key name and whether the file backend should apply to the other in-memory replay caches as well or to this store only.
