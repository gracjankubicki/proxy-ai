---
kind: implementation-plan
id: cliproxyapi-v7.2.156-upgrade
status: done
target_state: project-state/targets/cliproxyapi-v7.2.156-upgrade.md
created: 2026-09-10
updated: 2026-09-10
revision: 3
base_release: v7.2.155 (7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974)
target_release: v7.2.156 (d1a024e9400bc65bd78ccd908945cf2eacc2835e)
upstream_delta: 10 commits / 103 files / +6593 -232
local_core_delta: 33 tracked paths / 6 untracked paths
---

# Plan: upgrade the local CLIProxyAPI to v7.2.156

## Goal and boundaries

Move the existing detached `core/` checkout from the exact upstream `v7.2.155`
tag to the exact upstream `v7.2.156` tag and restore the complete local patch
semantically. Preserve the replay plugin, custom Management Center, routing,
model catalog, runtime state, and rollback contract described by the accepted
[Target State](project-state/targets/cliproxyapi-v7.2.156-upgrade.md).

Preparation may update source, tests, non-secret runtime metadata, scripts,
documentation, candidate artifacts, and local candidate images. It must not
restart, recreate, stop, or replace the active `cliproxyapi-local` container.
Activation remains a separate explicit restart-window decision.

Out of scope: a branch or worktree, credential or OAuth changes, public/LAN
exposure, enabling `codex.model-level-cooling`, live Astra inference, deletion
of rollback material, commit, push, merge, or publication.

## Verified intake

- `core/` is detached at `v7.2.155`, commit
  `7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974`.
- The local core patch contains 33 tracked paths and 6 untracked paths;
  `git diff HEAD` SHA-256 is
  `d5813df6314dc1d81a232e916e0865f78aa69b3f1015de88b4c628e29353c6b9`.
- The target tag resolves remotely to
  `d1a024e9400bc65bd78ccd908945cf2eacc2835e` and is the current GitHub latest
  release published on 2026-09-10.
- The upstream delta is 10 commits and 103 paths, with 13 tracked overlaps:
  `internal/client/codex/models/models.go`,
  `internal/registry/model_definitions.go`,
  `internal/registry/model_definitions_test.go`,
  `internal/registry/model_registry.go`,
  `internal/runtime/executor/claude_executor_execute.go`,
  `internal/runtime/executor/claude_executor_stream.go`,
  `internal/runtime/executor/openai_compat_executor.go`,
  `sdk/cliproxy/service_codex_models_test.go`,
  `sdk/cliproxy/service_models.go`, `sdk/pluginabi/types.go`,
  `sdk/pluginabi/types_test.go`, `sdk/pluginapi/types.go`, and
  `sdk/pluginapi/types_test.go`.
- The active runtime is `v7.2.155`, running with restart count 0,
  `unless-stopped`, loopback-only ports, and HTTP 200 for root and Management
  Center.
- Native Go is unavailable; Go validation uses disposable
  `golang:1.26-bookworm` containers.

## Resulting flow and merge contract

```text
Codex request
  -> canonical session identity and account-prefixed model selection
  -> round-robin/session-affinity routing and quota/auth classification
  -> provider executor
  -> local Claude replay or OpenRouter/Kimi normalization where applicable
  -> upstream response, usage aggregation, replay observation/completion
  -> downstream translation
```

The merge must retain all upstream commits and all local behaviors; passing a
textual apply without the following semantic checks is insufficient.

### Plugin ABI and session affinity

- Keep upstream `host.affinity.lookup`, its request/response types, host
  callback implementation, and session-affinity lookup tests.
- Keep local schema version 6 and the reasoning-replay lifecycle introduced at
  schema version 5. The new affinity callback is additive and must not replace
  replay registration or ownership routing.
- Rebuild the replay plugin against the merged SDK and run ABI plus race tests.

### Claude execution

- Apply upstream `EnsureSessionContext` before request processing in both
  execution modes.
- Keep upstream `StreamUsageBuffer` aggregation and failure publication.
- Preserve local replay preparation after the final effective stream mode is
  known, observe the restored raw provider response, and complete exactly once
  across success, error, and cancellation paths.
- Preserve fail-closed exact signed-thinking replay, compaction ordering, and
  late-cancel behavior.

### OpenAI-compatible/Kimi execution

- Keep upstream canonical session propagation for custom header expansion.
- Preserve the local OpenRouter/Kimi tool-result name reconstruction in both
  stream and non-stream execution paths.
- Retain `codex.optimize-multi-agent-v2: true` and its existing normalization.

### Models, routing, and quota policy

- Add all upstream GPT Image 2.5 built-ins and Codex visibility behavior.
- Preserve the local `gpt-6-astra` fallback, `RequireModelPrefix`, account-only
  Astra exposure, and six reasoning levels.
- Merge upstream registry capability mutation and Antigravity asynchronous
  probing with local prefix policy; neither may overwrite the other.
- Include upstream model-level quota-cooling support but leave
  `codex.model-level-cooling` absent/false in active configuration.
- Preserve two prefixed Astra routes and no shared Astra route. Do not update
  the canonical user model catalog until a later authorized active readback
  proves a catalog change is required.

### Management and auth

- Retain the upstream auth-file refresh endpoint and terminal auth error
  classification.
- Preserve the custom Management Center source and `Clear local block`; no new
  UI for the refresh endpoint is required by this Target State.
- Do not read, copy, rewrite, or disclose credential values.

## Implementation sequence

1. Record HEAD, staged/unstaged/untracked inventory, checksums, active image,
   mounts, ports, restart policy, and HTTP baseline in a new allowlisted
   evidence directory outside runtime secrets.
2. Create a named Git stash including untracked core files and retain it as the
   rollback source. Verify the core checkout becomes clean.
3. Fetch only the exact `v7.2.156` tag, verify its object ID and the 10/103
   delta, then checkout the tag detached. Stop if provenance differs.
4. Apply the retained stash with index state, resolve all overlaps using the
   merge contract above, and verify that every original changed/untracked path
   is present or intentionally represented by the merged upstream equivalent.
5. Run formatting checks and focused tests for plugin API/ABI/host, registry,
   Codex models, Claude executor/replay, OpenAI-compatible/Kimi, session/auth,
   translator, thinking, and model-prefix behavior.
6. Run full `go test ./... -count=1` and compile the server in disposable Go
   containers. Run replay plugin tests and `go test -race ./...`.
7. Update release metadata in `core/Dockerfile`,
   `runtime/docker-compose.yml`, `scripts/recreate-proxy.sh`, and versioned
   test fixtures in `scripts/test-recreate-proxy.sh`. Preserve all rollout
   safety guards and validate shell syntax plus the recreate harness.
8. Create a unique `runtime/candidates/v7.2.156/<candidate-id>/` root. Build
   and validate the three-plugin bundle and custom panel there; never write
   active plugin/panel paths during preparation.
9. Build `cliproxyapi-local:v7.2.156-claude-replay-plugin-astra` with exact OCI
   and binary metadata. Verify Compose configuration and image provenance.
10. Run the isolated candidate smoke using disposable auth/config/log roots.
    Verify root, management, model endpoints, all three plugins, loopback
    behavior, image identity, and cleanup. Confirm the active runtime is still
    the original v7.2.155 image with unchanged restart count and mounts.
11. Update README, this plan, and Target State with preparation evidence.
    Stop at `READY_FOR_ACTIVATION_GATE` and wait for a separate authorization.

## Verification matrix

| Requirement | Verification |
|---|---|
| Exact upstream source | tag SHA, detached HEAD, 10-commit/103-path compare |
| Complete local patch | pre/post path inventory and diff checksums, retained stash |
| Plugin ABI and replay | pluginapi/pluginabi/pluginhost tests; plugin unit and race tests |
| Claude behavior | focused executor, translator, replay, compaction, cancel tests |
| Kimi and multi-agent | OpenAI-compatible Kimi tests and existing normalization tests |
| Models and routing | registry, service model, prefix, session-affinity, quota tests |
| Management/auth | management handler and terminal-auth tests; panel verify |
| Full source integrity | `go test ./... -count=1`, server compile and binary metadata |
| Candidate safety | Compose validation, script harness, isolated candidate smoke |
| Runtime untouched | before/after image ID, mounts, bindings, restart count, HTTP readback |

## Stop rules and failure handling

- Stop before checkout if the named stash, inventory, or target tag cannot be
  independently read back.
- Stop and restore from the retained stash if any local changed/untracked path
  disappears without an explicit semantic replacement.
- Do not weaken or delete upstream tests to make the merge pass. Separate a
  confirmed unrelated upstream failure from regressions with concrete proof.
- Do not modify credentials, OAuth state, replay cache, active plugin files,
  active panel, or model catalog during preparation.
- Do not run `docker compose up`, `restart`, `stop`, or `down`.
- A passing candidate is not an active deployment; runtime activation remains
  OPEN until the user separately authorizes the restart window.

## Pre-implementation review checkpoint

- reviewed: Target State, current source and local diff inventory, official
  release and compare data, all 13 overlaps, runtime safety scripts and the
  previous v7.2.155 delivery pattern.
- pending: implementation, focused/full verification, candidate artifacts,
  isolated smoke, preparation evidence, and the separate activation gate.
- findings: no implementation blocker; semantic merge is required in Claude,
  registry/model, OpenAI-compatible, and plugin API/ABI paths.
- source versions: Target State SHA-256
  `cfde236c961f46a69be105643f760003ed1608c5086b8a3b48c88252ce16b391`;
  core HEAD and local diff are recorded above.

The user explicitly prohibited subagents after the plan-author delegation was
interrupted before it wrote any file. Revision 1 was therefore authored and
self-reviewed by the primary agent. Independent plan and implementation review
are waived by that instruction and must not be represented as performed.

## Completion checklist

| Criterion | Status | Evidence |
|---|---|---|
| Target State approved | done | accepted conversation and linked file |
| Plan admitted | done | revision 1 self-review; independent review waived by user |
| Source merge | done | exact `v7.2.156` HEAD; all 39 local paths preserved; retained recovery stash |
| Focused and full tests | done | focused packages, full suite, compile, binary smoke, plugin race |
| Plugin and panel candidate | done | versioned candidate manifests and verified builds |
| Candidate image and isolated smoke | done | `sha256:4b0a67b5...`; isolated smoke PASS |
| Active runtime v7.2.156 | done | authorized rollout and complete post-activation readback PASS |

## Preparation result

Preparation completed on 2026-09-10 and is recorded in
[`docs/outputs/cliproxyapi-v7.2.156-preparation.md`](../outputs/cliproxyapi-v7.2.156-preparation.md).
The exact target source, complete local patch, focused and full tests, plugin
race/ABI checks, Management Center verification, rollout harnesses, candidate
image, rollback image/plugin snapshot, isolated smoke, controlled activation,
and post-activation readback are PASS. The active runtime uses the exact
`v7.2.156` candidate image and remains healthy.

Final review checkpoint after activation:

- reviewed: all plan steps, actual merged diff, candidate and rollback
  manifests, image metadata, controlled activation, and authenticated
  post-activation model/plugin/runtime readback;
- pending: none in the accepted scope;
- findings: no blocking self-review finding; independent review was not run
  because the user prohibited subagents. The rollout script leaves auxiliary
  `retry-*` image tags after success; they do not affect the active container or
  rollback and remain as explicit out-of-scope cleanup;
- source versions: core HEAD `d1a024e9400bc65bd78ccd908945cf2eacc2835e`,
  merged core diff SHA-256
  `3e3f842cd08de1caa62cb3f1d127bf6ab9a0d8c86819bbbf38b0a3fe56a7128a`,
  candidate image
  `sha256:4b0a67b518075e88d4a4dee6871602e34d6dfb92d7a5138b5015f0b5dbae6d13`.

## Activation result

The user separately authorized the restart window with `oki restart` on
2026-09-10. The one-shot rollout completed successfully at 07:50:39Z.

- Active image: `cliproxyapi-local:v7.2.156-claude-replay-plugin-astra` /
  `sha256:4b0a67b518075e88d4a4dee6871602e34d6dfb92d7a5138b5015f0b5dbae6d13`.
- OCI version and revision: `v7.2.156` /
  `d1a024e9400bc65bd78ccd908945cf2eacc2835e`, Linux ARM64.
- Runtime: `running`, `RestartCount=0`, `unless-stopped`, five expected bind
  mounts, loopback-only ports, root and Management Center HTTP 200.
- Plugins: `claude-responses-replay` 0.2.0, `cpa-apply-patch` 0.4.4, and
  `codex-token-usage` 0.1.43 are registered, enabled, effective, and error-free.
- Models: 46 unique entries, exactly `codex-1/gpt-6-astra` and
  `codex-2/gpt-6-astra`, no shared `gpt-6-astra`, and GPT Image 2.5 variants.
- Routing: `round-robin`, session affinity enabled,
  `optimize-multi-agent-v2` enabled, and `model-level-cooling` absent/false.
- Rollback image, plugin snapshot, and the pre-activation Management Center
  backup remain available. No live Astra inference request was sent.

All accepted requirements now have PASS evidence. This plan remains in its
existing directory because this workspace has no `implementation-plans/done/`
convention or directory.
