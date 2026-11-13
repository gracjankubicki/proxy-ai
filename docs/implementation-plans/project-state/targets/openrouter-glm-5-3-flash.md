---
kind: target-state
id: openrouter-glm-5-3-flash
status: done
source: https://openrouter.ai/z-ai/glm-5.3-flash#providers
created: 2026-08-28
updated: 2026-08-28
plan: ../../openrouter-glm-5-3-flash.md
---

# Target State: GLM 5.3 Flash through OpenRouter

## Results after local deployment

1. `z-ai/glm-5.3-flash` is available through the local proxy as `or-glm-5.3-flash`.
2. `or-glm-5.3-flash` appears in the Codex model selector in the same way as the other OpenRouter models.
3. Codex can use the model with tools and the `low`, `high`, and `max` reasoning levels exposed by the existing GLM 5.3 integration pattern.
4. The existing `or-glm-5.3` entry and all other configured models keep their current behavior.

## User and flow

The user selects `or-glm-5.3-flash` in Codex and uses it through the existing local CLIProxyAPI OpenRouter connection.

## Scope

The local OpenRouter model mapping, the Codex model catalog entry, workspace documentation, and non-disruptive verification.

## Out of scope

Forcing a specific OpenRouter provider, changing credentials, rebuilding the proxy image, and restarting or recreating the container.

## Proof of success

The proxy exposes the alias, Codex resolves the catalog entry with the expected reasoning levels, a focused request succeeds through OpenRouter, and the existing models and container restart count remain unchanged.

## Implementation status

approved -> in_progress -> verified -> **done**

## Annexes
