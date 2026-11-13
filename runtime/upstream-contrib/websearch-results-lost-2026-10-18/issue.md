## Summary

When the Codex CLI talks to a Claude model through `/v1/responses`, Claude loses the results of its own native web searches in every later request. The tool loop keeps working (no 400), but from the next request on the model sees each earlier search as having returned nothing.

## Why

1. The Claude -> Responses translator puts the search results on the `web_search_call` item as a `results` array (`buildResponsesWebSearchCallItem` in `internal/translator/claude/openai/responses/claude_openai-responses_web_search.go`).
2. Codex does not keep that field. In its stored history a `web_search_call` has only `id`, `status` and `action`, and the assistant `output_text` has no `annotations`. That is what Codex sends back on the next request.
3. On the way back, `convertResponsesWebSearchCallToClaudeBlocks` rebuilds `server_tool_use` plus `web_search_tool_result` with `content: []`, because `results` is missing.
4. Anthropic accepts the empty result (200), so nothing fails. Claude simply no longer has the pages it read.

The results cannot be rebuilt from what the client sends: Anthropic requires the original `encrypted_content` on every replayed `web_search_result` and rejects forged values (the comment on `claudeWebSearchResultsToResponses` says the same). The only source for them is the original Claude response.

## Reproduction (clean v8.0.33, no plugins, Claude OAuth, `claude-opus-5-5`)

1. Turn 1: tools `web_search` plus one function tool. Ask Claude to search for something and then call the function. The proxy output has a `web_search_call` with 10 `results`.
2. Turn 2: resend the history the way Codex stores it: `web_search_call` reduced to `id`/`status`/`action`, reasoning items with `encrypted_content`, `function_call`, `function_call_output`. Result: 200, the tool loop continues.
3. Turn 3: a new user message: "How many results did your earlier search return? Answer RESULTS=<n>." Claude answers `RESULTS=0`. In a second variant without the function tool it also says its earlier answer "was wrong" because "the search returned no results".

With the original `results` restored into the request, the same turn answers with the real count.

## Possible fix

Keep a bounded server-side store of the original `web_search_tool_result` blocks, keyed by the `server_tool_use` id (already recoverable from the `web_search_call` id via `claudeWebSearchToolUseID`). On the Responses -> Claude path, when a `web_search_call` arrives without `results`, restore the stored block verbatim. Missing entries (TTL expired, other instance) fall back to today's `content: []`, so nothing gets worse.

Open questions for the maintainers: TTL and size limits, and whether the store should be scoped per credential. Search results do not seem to be bound to the credential the way #6447 describes for failover, but I have not tested that.

We run this today as a local plugin that caches the original Claude blocks and swaps them back in, and it fixes the case above. I can turn it into a PR if you agree with the direction.

Related, but different direction: #5546 and #6312 are about a Claude client talking to a Codex/Responses provider. #5237 added the `web_search_call` mapping that this builds on.
