---
kind: target-state
id: cliproxyapi-v7.2.156-upgrade
status: done
source: https://github.com/router-for-me/CLIProxyAPI/releases/tag/v7.2.156 and accepted conversation draft
created: 2026-09-10
updated: 2026-09-10
plan: ../../cliproxyapi-v7.2.156-upgrade.md
---

# Target State: CLIProxyAPI v7.2.156 upgrade

## Results after local deployment

1. The active local proxy runs on an image based on the exact upstream `v7.2.156` release.
2. The upgrade preserves Claude replay and compaction, late-cancel handling, Kimi/OpenRouter tool links, Codex multi-agent compatibility, round-robin routing with session affinity, both account-prefixed Astra routes, all three configured plugins, and the custom Management Center.
3. The local proxy includes the complete accepted upstream `v7.2.156` changes, including host session-affinity lookup, Claude stream-usage aggregation, model-level quota-cooling support, tool-schema Unicode-pattern sanitization, auth refresh and terminal-auth handling, canonical session propagation, and GPT Image 2.5 support.
4. `codex.model-level-cooling` remains disabled during this version upgrade so the existing routing policy does not change implicitly.
5. OAuth records, replay state, logs, persistent mounts, loopback-only bindings, `unless-stopped`, and a verified rollback remain intact.
6. Full source tests, plugin race and ABI checks, Management Center verification, required builds, and an isolated candidate smoke pass before a separately authorized runtime activation.

## User and flow

The local Codex client continues to use `cliproxyapi-local` for shared, account-specific, and OpenRouter models without losing existing sessions, routing behavior, tools, plugin behavior, or management access.

## Requirements and invariants

The source base is the exact upstream release tag. Local behavior is preserved semantically across all overlapping upstream paths. Secrets remain outside tracked files and diagnostic output. Runtime activation remains recoverable and required a separate restart-window authorization.

## Scope and exclusions

Scope includes the existing `core/` checkout and local patch, replay plugin, custom Management Center, non-secret runtime metadata, candidate and rollback artifacts, documentation, verification, and a later controlled activation. It excludes a new Git worktree or branch, credential changes, public or LAN exposure, automatic rollback cleanup, enabling model-level cooling, live Astra inference, and runtime activation without a separate restart-window authorization.

## Proof of success

The exact tag and complete local-change inventory are recorded; focused and full core tests, plugin race and ABI checks, Management Center verification, configuration validation, candidate build metadata, and isolated candidate smoke pass. After separate authorization, runtime readback confirms the expected image, models, routing, plugins, panel, mounts, bindings, restart policy, restart count, and rollback.

## Acceptance

On 2026-09-10 the user wrote `akceptuję Target State i realizację w tym zakresie`, accepting the result and implementation scope described in the conversation draft. The same day the user separately authorized the restart window with `oki restart`.

## Implementation status

approved -> in_progress -> verified -> **done**

## Completion evidence

Source merge, focused and full tests, plugin race/ABI checks, Management Center
verification, candidate and rollback artifacts, isolated candidate smoke,
controlled activation, and authenticated post-activation readback are PASS.
Evidence is recorded in
[`docs/outputs/cliproxyapi-v7.2.156-preparation.md`](../../../outputs/cliproxyapi-v7.2.156-preparation.md).
The active runtime uses the exact `v7.2.156` image. It is running with
`RestartCount=0`, `unless-stopped`, five expected mounts, loopback-only ports,
three effective plugins, two prefixed Astra routes, no shared Astra route, and
HTTP 200 for the root and Management Center. No Astra inference request was sent.
