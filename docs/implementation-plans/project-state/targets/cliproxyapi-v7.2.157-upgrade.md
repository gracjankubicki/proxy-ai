---
kind: target-state
id: cliproxyapi-v7.2.157-upgrade
status: done
source: https://github.com/router-for-me/CLIProxyAPI/releases/tag/v7.2.157 and accepted conversation draft
created: 2026-09-11
updated: 2026-09-11
plan: ../../cliproxyapi-v7.2.157-upgrade.md
---

# Target State: CLIProxyAPI v7.2.157 upgrade

## Results after local deployment

1. The active local proxy runs, after a separately authorized activation, on an image based on the exact upstream `v7.2.157` release.
2. The upgrade preserves Claude replay and compaction, late-cancel handling, Kimi/OpenRouter tool links, Codex multi-agent compatibility, round-robin routing with session affinity, both account-prefixed Astra routes, all three configured plugins, and the custom Management Center.
3. The sources contain the complete upstream `v7.2.157` changes, including subagent 1h cache TTL that honors an explicit client request, model-not-found cooldown and rotation, Codex model-capacity treated as a bootstrap overload failure, preserved sequence numbers and nested error details in the Responses stream, preserved prewarm input and named tool outputs in the Responses websocket, and split-CRLF handling in SSE validation.
4. `codex.model-level-cooling` remains disabled, and round-robin routing with session affinity and `optimize-multi-agent-v2` remain unchanged.
5. OAuth records, replay state, logs, persistent mounts, loopback-only bindings, `unless-stopped`, and a verified rollback to `v7.2.156` remain intact.
6. Full source tests including the new upstream regressions, plugin race and ABI checks, Management Center verification, required builds, and an isolated candidate smoke pass before a separately authorized runtime activation.

## User and flow

The local Codex client continues to use `cliproxyapi-local` for shared, account-specific, and OpenRouter models without losing existing sessions, routing behavior, tools, plugin behavior, or management access.

## Requirements and invariants

The source base is the exact upstream tag `v7.2.157` (`09a29bd345bc44c473abe7fd07859e32df2ea543`). The upstream delta is 8 commits across 33 paths, and it intersects the local patch only in `internal/runtime/executor/claude_executor_execute.go` and `internal/runtime/executor/claude_executor_stream.go`, where the upstream cache-TTL condition and the local stream-normalization plus replay injection occupy adjacent, non-overlapping hunks. Both upstream intent and local behavior are preserved semantically in those files.

Upstream does not change `config.example.yaml`, so the upgrade introduces no new configuration keys and the runtime configuration stays as-is. Because upstream commit `dde250f1` widens model-not-found classification to HTTP 404 and the phrase `does not exist or you do not have access to it`, the effect of that classification on the two prefixed Astra routes is assessed explicitly rather than accepted implicitly.

Secrets remain outside tracked files and diagnostic output. Runtime activation remains recoverable and requires a separate restart-window authorization.

## Scope and exclusions

Scope includes the existing `core/` checkout and local patch, the replay plugin, the custom Management Center, non-secret runtime metadata, candidate and rollback artifacts, documentation, verification, and a later controlled activation.

It excludes a new Git worktree or branch, credential changes, public or LAN exposure, enabling model-level cooling, live Astra inference, runtime activation without a separate restart-window authorization, and any commit, push, merge, or external publication.

## Proof of success

The exact tag and the complete local-change inventory are recorded. Focused and full core tests, the new upstream subagent-TTL and cooldown regressions, plugin race and ABI checks, Management Center verification, configuration validation, candidate build metadata, and an isolated candidate smoke pass. After separate authorization, runtime readback confirms the expected image, models, routing, plugins, panel, mounts, bindings, restart policy, restart count, and rollback.

## Acceptance

On 2026-09-11 the user wrote `oki, akcpeutje mozesz wdrazac`, accepting the result and the implementation scope described in the conversation draft. This acceptance does not cover runtime activation, which requires a separate restart-window authorization.

## Implementation status

approved -> in_progress -> verified -> **done**

## Completion evidence

Source merge, focused and full tests, plugin race checks, Management Center
verification, candidate and rollback artifacts, isolated candidate smoke,
independent review, controlled activation, and the authenticated
post-activation readback are PASS. Evidence is recorded in
[`docs/outputs/cliproxyapi-v7.2.157-preparation.md`](../../../outputs/cliproxyapi-v7.2.157-preparation.md).
The active runtime uses the exact `v7.2.157` image. It is running with
`RestartCount=0`, `unless-stopped`, five expected mounts, loopback-only ports,
three effective plugins, 46 models, two prefixed Astra routes, no shared Astra
route, and HTTP 200 for the root and Management Center. No Astra inference
request was sent.
