---
kind: target-state
id: codex-multi-account-routing
status: done
source: user-approved local Codex multi-account routing request from 2026-08-27
created: 2026-08-27
updated: 2026-09-09
plan: ../../codex-multi-account-routing.md
---

# Target State: Codex multi-account routing

## Results after local deployment

1. New chats using the standard Sol, Terra, and Luna entries are distributed across both active Codex subscriptions, while every continuing chat remains on its assigned account.
2. The Codex model selector also exposes account-specific Sol, Terra, and Luna entries whose local display names identify the subscription by its OAuth email address.
3. Standard model entries fail over to the other subscription when their bound account becomes unavailable; account-specific entries stay strict and report the account failure instead of switching silently.
4. Existing OpenRouter, Claude, plugin, and loopback-only proxy behavior remains unchanged.

## User and flow

The user either chooses a standard Codex model for automatic balancing or an email-labelled model for explicit account selection, then continues the chat without account drift.

## Scope

The two active Codex OAuth accounts, Sol/Terra/Luna selector entries, automatic routing, strict account-specific routing, and local verification.

## Out of scope

Additional OAuth logins, public or LAN exposure, changes to OpenRouter or Claude routing, and container recreation.

## Proof of success

Two independent standard-model chats bind to different sanitized account IDs and retain those bindings on continuation; each email-labelled entry selects only its matching account; failover and strict-routing behavior are verified without a container restart.

## Implementation status

approved -> in_progress -> verified -> **done**

## Annexes

- 2026-08-27: Runtime routing, strict account selection, automatic distribution, continuation affinity, catalog resolution, and unchanged container/plugin state are verified. The running Codex App selector still needs a user-controlled full restart and visual confirmation because Computer Use cannot inspect the Codex app itself.
- 2026-09-09: The user confirmed the desktop behavior is correct and closed the remaining visual-selector check.
