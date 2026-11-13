---
kind: target-state
id: cliproxyapi-v7.2.149-context-windows
status: done
source: https://github.com/router-for-me/CLIProxyAPI/releases/tag/v7.2.151, https://developers.openai.com/api/docs/models/gpt-6-astra, and accepted conversation draft
created: 2026-09-04
updated: 2026-09-05
plan: ../../cliproxyapi-v7.2.149-context-windows.md
---

# Target State: CLIProxyAPI v7.2.151 and model context windows

## Results after local deployment

1. Codex exposes context-window metadata aligned with the current product catalog for both OAuth accounts and with safe provider-specific limits for every configured OpenRouter alias.
2. `GPT-6 Astra [Codex account 1]` and `GPT-6 Astra [Codex account 2]` are independently selectable and route only through their named accounts; no shared Astra route exists.
3. CLIProxyAPI runs on a `v7.2.151` base while preserving Claude replay, plugin API/ABI, compaction, Kimi tool links, Fable behavior, account prefixes, Astra, and the custom management UI.
4. A fully tested candidate image, staged compatible plugin, and verified rollback exist before activation.
5. The active container is unchanged until a separately authorized restart and retains loopback-only bindings, persistent mounts, `unless-stopped`, and the established detached recovery path.

## User and flow

The local Codex client selects named OpenAI or OpenRouter models and sends concurrent sessions through `cliproxyapi-local` without silently switching an account-specific Astra route to another subscription.

## Scope

Context metadata, two strict Astra account routes, the `v7.2.151` source upgrade, preservation of all accepted local behavior, tests, documentation, and a non-active candidate image.

## Out of scope

Container restart without separate authorization, a shared Astra alias, adding Fable 5.1 to the Codex selector, credential rotation, a new repository, branch, or worktree.

## Proof of success

Sanitized catalog comparisons, focused and full test suites, plugin race and ABI checks, required builds, candidate inspection, isolated endpoint/plugin/model smoke, and post-authorization live account-specific Astra checks provide requirement-level evidence.

## Implementation status

approved -> in_progress -> verified -> **done**

## Annexes

- 2026-09-04: The user expanded Astra from the first account to both currently eligible OAuth accounts; strict account prefixes remain required and the shared route remains forbidden.
- 2026-09-04: Source migration, tests, context metadata, staged plugin, candidate image, isolated smoke, and rollback are verified. Activation and live account-specific requests remain behind the separate restart authorization.
- 2026-09-04: The user accepted advancing the final candidate from `v7.2.149` to newly released `v7.2.151`; the no-restart boundary and all existing results remain unchanged.
- 2026-09-04: The non-active `v7.2.151` candidate, final checksum-verified backup, staged plugin, native Astra metadata, schema-v5 compatibility, Claude compaction lifecycle, Management Center, and rollback have current PASS evidence. Activation and live account requests remain open.
- 2026-09-04: The user authorized the restart. Detached recreate activated image `sha256:0bd2d24e...` and plugin `0.2.0` with SHA-256 `f770ab...`; root, Management Center, and authenticated plugin status returned HTTP 200. Mounts, loopback bindings, `unless-stopped`, `RestartCount=0`, and the rollback image were read back successfully. Live Astra requests remain open because the user explicitly reserved those checks for manual execution.
- 2026-09-05: The user reported that Astra works after manual live validation. Together with the strict two-route inventory and routing tests, every accepted result now has evidence and the Target State is done.
