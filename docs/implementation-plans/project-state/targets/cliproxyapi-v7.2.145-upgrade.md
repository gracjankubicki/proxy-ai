---
kind: target-state
id: cliproxyapi-v7.2.145-upgrade
status: done
source: https://github.com/router-for-me/CLIProxyAPI/releases/tag/v7.2.145 and accepted conversation draft
created: 2026-08-28
updated: 2026-09-09
plan: ../../cliproxyapi-v7.2.145-upgrade.md
---

# Target State — CLIProxyAPI v7.2.145 upgrade

## Results after local deployment

1. `cliproxyapi-local` runs on a `v7.2.145`-based image while retaining the accepted local replay, compaction, Kimi, model-catalog, and plugin ABI behavior.
2. A complete Claude stream persists exact signed replay after late downstream cancellation, while incomplete or genuinely missing replay remains fail-closed before Anthropic is called.
3. Two Codex accounts continue round-robin from the correct successor after cooldown, and Codex WebSocket handshake limits expose the upstream retry delay.
4. Claude `allowed_warning` does not disable the whole credential for a Fable-only limit, and Fable requests do not end with an unsupported assistant prefill.
5. The replay plugin remains registered, enabled, effective, and visible in the management panel without exposing prompts, signatures, OAuth material, or API keys.
6. A tested candidate and an explicit rollback artifact exist before runtime activation; activation and live smoke occur only during a separately authorized restart window.

## User and flow

The local Codex client uses `cliproxyapi-local` for concurrent Codex accounts, Claude OAuth, OpenRouter models, tool loops, and MCP calls.

## Scope

Upgrade `v7.2.143` to `v7.2.145`, preserve the existing local diff and plugin, resolve the translator overlap, verify local behavior, and prepare a non-active candidate image.

## Out of scope

Restarting the active container without a separate authorization, initializing another Git repository, creating a worktree, changing external accounts, and redesigning OpenRouter in-flight-budget handling.

## Proof of success

Focused regression tests, plugin race and ABI checks, full core tests, server and plugin builds, candidate-image inspection, panel readback after activation, and a separately authorized live two-turn tool-loop smoke provide requirement-level evidence.

## Implementation status

approved → in_progress → done

At the `v7.2.145` stage, the active container passed image, plugin, binding,
mount, Codex account 1, and OpenRouter Fable checks. Account 2 and Claude replay
were still blocked by provider limits. The completed `v7.2.151` target later
superseded this runtime. The user closed this historical target on 2026-09-09
without requiring a fresh Claude replay smoke.

## Annexes

None.
