---
kind: target-state
id: codex-1-gpt-6-astra
status: done
source: https://developers.openai.com/api/docs/models/gpt-6-astra
created: 2026-09-04
updated: 2026-09-09
plan: ../../codex-1-gpt-6-astra.md
---

# Target State: GPT-6 Astra for the first Codex account

## Results after local deployment

1. `GPT-6 Astra [Codex account 1]` appears in the Codex model selector like the existing account-specific models.
2. Requests for the model use only `codex-1/gpt-6-astra` and can never select the second Codex subscription.
3. The selector exposes `low`, `medium`, `high`, `xhigh`, `max`, and `ultra` reasoning levels for Astra.
4. A live Astra request can complete a tool call through the local proxy.
5. Existing Codex, OpenRouter, Claude, and plugin behavior remains unchanged.

## Scope

The durable local Astra model definition, strict first-account route, Codex selector entry, tests, and staged runtime candidate.

## Out of scope

A shared `gpt-6-astra` route, `codex-2/gpt-6-astra`, credential changes, and container activation without a separate restart authorization.

## Proof of success

Only the accepted prefixed Astra route is discoverable; Codex resolves its full reasoning menu; focused tests and builds pass; after an authorized restart, a tool-capable live request selects the first account and completes successfully.

## Implementation status

approved -> in_progress -> verified -> **done**

## Annexes

- 2026-09-04: Source, catalog, account isolation, full tests, build, and isolated candidate verification are complete. Active runtime and live tool use remain behind the separate restart gate.
- 2026-09-04: Both OAuth backends now advertise Astra; result 2 expands to strict `codex-1/gpt-6-astra` and `codex-2/gpt-6-astra` routes while the shared route remains forbidden.
- 2026-09-04: The second selector entry and removal of its account exclusion are accepted; implementation continues in the `cliproxyapi-v7.2.149-context-windows` target and plan.
- 2026-09-09: Closed as superseded by the completed two-account Astra target. The final `v7.2.151` evidence and the user's live validation cover the expanded scope.
