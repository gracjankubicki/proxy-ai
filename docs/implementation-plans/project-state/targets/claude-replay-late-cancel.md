---
kind: target-state
id: claude-replay-late-cancel
status: done
source: local Cairn MCP incident from 2026-08-25 and accepted conversation draft
created: 2026-08-25
updated: 2026-09-09
plan: ../../claude-replay-late-cancel.md
---

# Target State — Claude replay after MCP

## Results after local deployment

1. A complete Claude response containing reasoning and tool calls is persisted in the replay cache even when the downstream context is canceled after the response has been delivered.
2. The next Responses turn after Cairn MCP or an ordinary tool loop does not fail with a false local HTTP 400 replay miss.
3. A real missing signed-reasoning replay still terminates locally with the controlled HTTP 400 response before Anthropic is called.
4. Replay state remains isolated between sessions, credentials, and models, including concurrent requests.
5. Logs and diagnostics do not expose signed reasoning, prompts, OAuth material, or API keys.

## User and flow

The local Codex client uses `cliproxyapi-local` with Claude OAuth, receives a complete tool-call response, executes MCP tools, and sends the next Responses turn in the same session.

## Scope

Replay lifecycle completion, its persistent-cache behavior, and deterministic regression coverage for the measured late-cancel incident.

## Out of scope

Account routing changes, synthesis of missing Claude signatures, unrelated provider behavior, and restarting the active container.

## Proof of success

Focused core and plugin regression tests cover complete-response late cancellation, incomplete cancellation, controlled replay miss, isolation, and race behavior; core and plugin builds pass. Runtime smoke remains a separate restart-window gate.

## Implementation status

approved → in_progress → done

## Annexes

- 2026-08-25: The user explicitly authorized the previously gated runtime restart with `rob restart`; this added detached recreate and live smoke without changing the functional outcomes.
- 2026-08-28: Reopened after a Claude Opus 5 tool loop reproduced a false local replay miss. The upstream stream had already emitted its terminal event, but downstream context cancellation won before the wrapper observed channel closure.
- 2026-09-09: The user closed the target without a fresh live two-turn confirmation. Deterministic regressions, earlier live evidence, and the active `v7.2.151` plugin rollout remain the recorded proof; the missing fresh smoke is not presented as PASS.
