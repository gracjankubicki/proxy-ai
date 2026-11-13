---
kind: target-state
id: management-clear-local-block
status: done
source: accepted conversation draft and existing POST /v0/management/reset-quota contract
created: 2026-08-28
updated: 2026-09-09
plan: ../../management-clear-local-block.md
---

# Target State: clear a local credential block from Quota Management

## Results after local deployment

1. Quota Management shows a `Clear local block` action beside `Refresh quota` for credentials with a concrete `auth_index`.
2. The action clears cooldown and auto-ban state only for the selected credential.
3. A confirmation explains that the action does not reset provider limits and that another upstream `429` or equivalent rejection can immediately restore the local block.
4. After success, the panel refreshes the selected credential status and quota readback.
5. The action remains separate from the provider-side Codex `Reset quota` operation.
6. The custom panel source, reproducible build, and served asset survive container restarts and controlled CLIProxyAPI upgrades.

## User and flow

The local operator uses Quota Management to recover one blocked Claude, Codex, Kimi, or other supported credential without affecting other accounts.

## Scope

Add the credential-scoped UI action, confirmation, notifications, focused verification, persistent source snapshot, reproducible build, and runtime wiring for the custom panel.

## Out of scope

Resetting Anthropic, OpenAI, OpenRouter, or other provider limits; changing cooldown policy; restarting the active container without a separate authorization; initializing another Git repository or creating a worktree.

## Proof of success

Frontend tests, the existing backend reset tests, a verified single-file production build, runtime configuration checks, and browser verification for confirm, cancel, success, error, selected-credential isolation, and refreshed status/quota provide requirement-level evidence.

## Implementation status

approved -> in_progress -> done

The pinned source, UI action, focused tests, full frontend verification,
reproducible build, active static mount, and runtime configuration have proof.
The later `v7.2.151` rollout activated the custom panel. On 2026-09-09 the user
accepted the current behavior and removed the remaining browser scenario matrix
from the closure gate. Return to it only if a regression appears.

## Annexes

None.
