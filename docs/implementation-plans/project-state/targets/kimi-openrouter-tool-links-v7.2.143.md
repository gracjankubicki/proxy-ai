---
kind: target-state
id: kimi-openrouter-tool-links-v7.2.143
status: done
source: local OpenRouter Kimi K3 incident from 2026-08-27 and the user's accepted deployment request
created: 2026-08-27
updated: 2026-08-27
plan: ../../kimi-openrouter-tool-links-v7.2.143.md
---

# Target State: Kimi OpenRouter tool links on CLIProxyAPI v7.2.143

## Results after local deployment

1. A Codex Responses session using Kimi K3 through OpenRouter can continue through repeated tool loops even when Kimi reuses local tool call IDs between turns.
2. Tool results sent to OpenRouter carry an unambiguous tool name resolved from the matching pending assistant call, so Makora no longer rejects the measured history with HTTP 400.
3. The normalization applies only to Kimi models routed through OpenRouter and does not change native Kimi, Claude replay, or other OpenAI-compatible providers.
4. The local CLIProxyAPI core is based on official v7.2.143 while preserving the accepted Claude replay plugin and all existing local runtime data.
5. The active container passes readiness, plugin-status, image, restart-count, and a sanitized Kimi tool-loop smoke after a controlled runtime switch.

## User and flow

The local Codex client calls `or-kimi-k3` through `cliproxyapi-local`, performs several tool calls, returns their outputs, and continues in the same session.

## Scope

Provider-scoped Kimi/OpenRouter tool-link normalization, the v7.2.143 core upgrade, local plugin compatibility, candidate image validation, and controlled runtime activation.

## Out of scope

OpenRouter credential changes, global rewriting of tool call IDs, parent workspace Git initialization, and unrelated provider behavior changes.

## Proof of success

A deterministic regression built from the sanitized failed history passes for stream and non-stream execution; focused and compatibility tests pass; the candidate image passes isolated smoke; after the runtime gate, the active container and a Kimi tool loop pass live readback.

## Implementation status

approved -> in_progress -> verified -> **done**

## Annexes

- 2026-08-27: official core base `v7.2.143` / `4b5f1eab…`; final local image `sha256:3db3ed1f…`; active and staged replay plugin SHA-256 `e5f8dd…`.
- 2026-08-27: deterministic stream/non-stream and scope tests PASS; full core suite remains OPEN only for the same three unrelated `X-Stainless-Os` expectations, with every other package PASS; plugin normal and race suites PASS.
- 2026-08-27: guarded runtime switch PASS — root, management and models 200, plugin `0.1.0` effective, `RestartCount=0`, `unless-stopped`, active 20-result Kimi smoke 200/completed, and two-turn Claude tool-loop 200/terminal message.
