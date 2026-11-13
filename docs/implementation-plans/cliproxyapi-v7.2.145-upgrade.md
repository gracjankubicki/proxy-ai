---
kind: implementation-plan
id: cliproxyapi-v7.2.145-upgrade
status: done
target_state: project-state/targets/cliproxyapi-v7.2.145-upgrade.md
created: 2026-08-28
updated: 2026-09-09
---

# Plan: upgrade the local proxy to CLIProxyAPI v7.2.145

## Goal

Move the local CLIProxyAPI source and staged runtime candidate from upstream `v7.2.143` to `v7.2.145` without losing the existing local behavior or touching the active container before a separate restart authorization.

## Scope

- preserve the full tracked and untracked local diff outside the checkout before changing the base;
- apply upstream commits from `v7.2.144` and `v7.2.145` and restore the local changes;
- manually combine the Fable assistant-prefill patch with local exact-replay and compaction changes in the two overlapping translator files;
- validate upstream Claude, Fable, Codex routing, WebSocket, management OAuth, Gemini schema, and HTTPS proxy fixes alongside the local replay, Kimi, registry, pluginhost, and plugin behavior;
- build a candidate image and rollback artifact without recreating or stopping `cliproxyapi-local`;
- leave activation and live smoke behind a separate restart gate.

## Recommended implementation path

1. Record the current HEAD, dirty-file inventory, container image/config/mounts, plugin checksums, and existing image IDs without reading secret contents.
2. Create a dated external safety archive containing a binary tracked diff, untracked files, current metadata, and checksums. Verify the archive can enumerate every dirty path before touching the checkout.
3. Preserve the working tree in Git as a secondary recoverable snapshot, fetch the exact signed upstream tag, and move the detached checkout to `v7.2.145` without creating a branch, repository, or worktree.
4. Reapply the local snapshot without dropping it. Resolve only the two expected translator overlaps, retaining both upstream Fable prefill removal and local replay, compaction, and no-summary-synthesis behavior.
5. Review the complete resulting diff against both the archived local patch and upstream `v7.2.145`. Stop if local files disappear, unexpected overlaps appear, or plugin ABI changes cannot be reconciled safely.
6. Run focused tests first, then plugin race and ABI checks, the full core suite, formatting checks, and required builds. Treat any failure as open until explained and covered.
7. Build and inspect a versioned `v7.2.145` candidate image. Prepare an explicit rollback tag from an available verified image because the active container's exact image object is currently absent from the local image store.
8. Stop before runtime activation. After separate authorization, use the detached restart procedure, verify readiness and panel plugin status, then run the agreed live smoke and retain rollback until the observation window passes.

## Task checklist

### Safety and source migration

- [x] Capture current source, dirty paths, runtime metadata, images, and plugin checksums in a sanitized manifest.
- [x] Create and verify an external archive for all tracked and untracked local changes.
- [x] Create a secondary recoverable Git snapshot without dropping or overwriting the external archive.
- [x] Fetch and verify upstream tag `v7.2.145` and its expected commit.
- [x] Move the detached source base to `v7.2.145` without creating a branch, repository, or worktree.
- [x] Reapply every local tracked and untracked change and prove the path inventory is complete.

### Merge and behavior

- [x] Preserve upstream Fable trailing-assistant-prefill removal and fallback user-message behavior.
- [x] Preserve exact Claude signed replay, compaction handling, no synthesis from Responses summaries, and controlled fail-closed misses.
- [x] Preserve late-cancel terminal-event handling and incomplete-stream no-commit behavior.
- [x] Preserve local Kimi tool-result link normalization, model aliases/catalog entries, pluginhost ABI, and management visibility.
- [x] Retain upstream `allowed_warning`, round-robin successor, Codex WebSocket status, OAuth persistence, Gemini schema, HTTPS proxy, and client-version fixes.
- [x] Review the retry-handshake Codex limitation and custom-store OAuth fallback as known upstream boundaries, without expanding this upgrade unless a regression test shows they block the accepted flow.

### Verification and candidate

- [x] Run focused Claude translator and Fable prefill tests.
- [x] Run late-cancel, controlled-miss, isolation, lifecycle, pluginhost, API, and ABI tests.
- [x] Run Kimi OpenRouter normalization and local model-catalog tests.
- [x] Run round-robin cooldown and Codex WebSocket handshake tests.
- [x] Run management OAuth, Gemini schema, HTTPS proxy, and cross-platform regression tests available on the local platform.
- [x] Run plugin `go test -race ./...`, focused core race tests, `gofmt` verification, and `git diff --check`.
- [x] Run full core `go test ./...`, server build, Linux ARM64 plugin build, and ABI validation.
- [x] Build and inspect a versioned candidate image without activating it.
- [x] Create and verify an explicit rollback image tag that exists in the local image store.
- [x] Confirm the active container was not restarted and retained `RestartCount=0` during preparation.

### Separately authorized activation

- [x] Obtain a restart window authorization.
- [x] Recreate the container with the verified candidate using the detached procedure.
- [x] Verify image ID, root readiness, restart policy/count, ports, mounts, and authenticated model catalog.
- [x] Verify the replay plugin is registered, enabled, effective, and visible in the panel.
- [x] Close the old live-smoke matrix as superseded by the verified `v7.2.151` upgrade; the user removed the remaining fresh Claude replay smoke from the closure gate on 2026-09-09.
- [x] Retain the rollback tag through the later `v7.2.151` rollout and accept the post-restart state through the user's closure decision on 2026-09-09.

## Expected files and modules

- `core/internal/translator/claude/openai/responses/claude_openai-responses_request.go` and its tests for the only expected manual overlap;
- existing local files under `core/internal/runtime/executor`, `core/internal/pluginhost`, `core/internal/thinking`, `core/internal/registry`, and `core/sdk`;
- `plugins/claude-responses-replay` for plugin tests and Linux ARM64 build;
- `runtime/docker-compose.yml`, runtime plugin artifacts, and image tags only during candidate preparation and separately authorized activation;
- this plan and its linked Target State for evidence and status updates.

## Tests and verification

- Upstream-focused packages: `./sdk/cliproxy/auth`, `./internal/runtime/executor`, `./internal/api/handlers/management`, `./internal/util`, `./internal/client/codex/models`, and `./sdk/proxyutil`.
- Local behavior: Claude Responses translator, late-cancel executor wrapper, replay plugin lifecycle/cache/isolation, Kimi OpenRouter links, model registry, pluginhost, and SDK plugin API/ABI.
- Whole source: `go test ./...`, required server build, `git diff --check`, and formatting verification.
- Plugin: normal and race suites plus Linux ARM64 CGO/ABI build.
- Runtime: candidate image inspection before activation; readiness, management panel, model catalog, account routing, and two-turn tool loop only after separate restart authorization.

## Risks

- The exact active image object `sha256:3db3ed1f...` is absent from the local image store, so rollback must use a separately verified image tag rather than the current container image ID.
- A broad dirty diff can be lost by a careless tag switch. The external archive, verified path manifest, and retained secondary snapshot are mandatory gates.
- The Fable patch and local replay changes share two files. A clean textual apply does not prove the combined behavior, so both test families and a manual semantic review are required.
- The upstream Codex WebSocket fix does not normalize every reconnect-handshake rejection, and management OAuth synthesis can fall back for a non-local custom store. These remain documented upstream boundaries unless they affect the accepted local setup.
- The active Codex task uses this proxy. Stopping the container from the current session can terminate the agent, so activation must use the established detached restart mechanism.

## Blocking questions

None for candidate preparation. Runtime activation remains a separate explicit decision after the candidate evidence is presented.

## Decisions and deviations

- 2026-08-28: Target State accepted by the user with `oki akceptuje`.
- 2026-08-28: Direct upgrade `v7.2.143` to `v7.2.145` selected; intermediate deployment of `v7.2.144` is unnecessary.
- 2026-08-28: No worktree and no new repository will be created. The checkout remains the existing upstream Git repository in detached-HEAD mode.
- 2026-08-28: OpenRouter `in_flight_budget_exhausted` redesign stays outside this upgrade because `v7.2.145` does not address it.
- 2026-08-28: Auto-merge was textually clean, but a new Fable-plus-compaction test exposed that upstream prefill removal also dropped local trailing compaction. The helper now removes only text-only assistant prefill; the test was RED before and GREEN after.
- 2026-08-28: Independent review found that reasoning replay reused RPC schema v4. The contract now uses schema v5, the host rejects replay capability declared on legacy schema, and plugin `0.2.0` rejects hosts below v5. Focused tests were RED before and GREEN after; review recheck passed.
- 2026-08-28: The original active image object is absent from the image store. Rollback uses the verified `v7.2.143` candidate tagged as `rollback-v7.2.143-before-v7.2.145-20260828`.
- 2026-08-28: The user opened the restart window with `oki, rob restart`. Preflight found the recreate script still pinned to the old image and a single plugin version. The runbook now defaults to `v7.2.145`, verifies rollout plugin `0.2.0`, discovers the active rollback plugin version, and uses the correct version in each readiness phase.
- 2026-08-28: A first detached launcher attempt exited before mutation because launchd lacked the Docker CLI path. The failed job was removed, the active container remained on the old image with `RestartCount=0`, and the one-shot retry used an explicit PATH plus the verified rollback tag.
- 2026-08-28: Detached activation completed without rollback. Live Codex account 1 and OpenRouter Fable checks passed. Account 2 remains OPEN because its CPA scheduler reports a prior auto-ban until `2026-08-29T00:21:56+02:00`; Claude replay hit/miss remains OPEN because Anthropic rejected the credential at its five-hour limit before the replay flow could run.

## Verification

- Safety archive: `MANIFEST.md`, original binary patch, five-file untracked archive, checksums, and independent structural verification: PASS.
- Final inventory: original and final core dirty path sets match exactly at 24 tracked and 5 untracked paths; final patch and workspace archive recorded in `FINAL-INVENTORY.md`: PASS.
- Source base: detached HEAD `d9cea8904b14fbbebb77ef26e98ef08f6b48a724`, exact tag `v7.2.145`; original stash `bbe8f967...` retained: PASS.
- Upstream focused tests for round-robin, Codex WebSocket 429, Claude `allowed_warning`, OAuth persistence, Gemini schemas, HTTPS proxy, and client-version reasoning levels: PASS.
- Local focused tests for translator replay/compaction, late cancellation, controlled miss, isolation, Kimi links, registry, pluginhost, API, ABI, and focused core race: PASS.
- Plugin normal and race suites, Linux ARM64 CGO `c-shared` build, metadata checks, and `cliproxy_plugin_init`: PASS.
- Full core `go test ./...` after schema v5: PASS in 101.52 seconds; no known or new failures.
- Required server build and `git diff --check`: PASS.
- Candidate image `sha256:200718b28a4e4e7a795c2edeb9ee8f6c9993acc7e130a87de97f0a7fac3dd25e`: build and inspection PASS.
- Isolated candidate root HTTP 200 and plugin `0.2.0` configured/registered/enabled/effective: PASS.
- Rollback tag points to existing image `sha256:32b0117097d...`: PASS.
- Active container remained running on its prior image with `RestartCount=0` and `unless-stopped`: PASS.
- Detached activation: PASS; active image is `sha256:200718b28a4e4e7a795c2edeb9ee8f6c9993acc7e130a87de97f0a7fac3dd25e`, root is HTTP 200, policy is `unless-stopped`, `RestartCount=0`, all published ports remain loopback-only, and every bind mount points into `/Users/taqie/code/proxy-ai/runtime`.
- Authenticated model catalog: PASS with 38 models, including both explicit Codex account aliases and `or-fable-5`.
- Active management readback: plugin `claude-responses-replay` `0.2.0` is configured, registered, enabled, effective, and has no load error.
- Live Codex account 1: PASS (`codex-1/gpt-5.6-luna`, HTTP 200, completed, exact `OK`). Live OpenRouter Fable: PASS (`or-fable-5`, HTTP 200, completed, exact `OK`).
- Live Codex account 2: OPEN. The account is registered as active/not unavailable, but the CPA scheduler omitted it due a retained auto-ban and reported the earliest reset at `2026-08-29T00:21:56+02:00`.
- Live Claude two-turn replay and controlled miss: OPEN. Anthropic returned HTTP 429 on the first turn; management observations show five-hour utilization `1.0`, status `rejected`, and a provider `Retry-After` of about 6562 seconds. With the only Claude credential unavailable, routing rejects even the synthetic miss before the plugin hook.

## Requirement-to-evidence matrix

| Requirement | Evidence | Status |
|---|---|---|
| `v7.2.145` base retains all accepted local behavior | Exact tag readback, identical 24+5 core path inventory, focused local tests, full suite, and final safety artifacts | PASS |
| Complete late-cancel replay succeeds while incomplete/missing replay fails closed | Executor lifecycle and focused race tests plus plugin incomplete-cancel and controlled-miss tests | PASS |
| Codex account successor and WebSocket retry delay work | Upstream scheduler and WebSocket handshake tests | PASS |
| Claude `allowed_warning` and Fable prefill work without losing compaction | Upstream rate-limit tests and Fable-plus-compaction RED→GREEN regression | PASS |
| Plugin is compatible, effective, and visible | RPC schema v5 RED→GREEN tests, plugin `0.2.0` race/build/ABI checks, active management readback after detached recreate | PASS |
| Tested candidate and usable rollback exist before activation | Candidate and rollback image inspection plus isolated smoke | PASS |
| Active runtime works after upgrade | The completed `v7.2.151` plan supersedes this runtime and records source, image, plugin, routing, Astra, and live validation; the user removed a new Claude replay smoke from the closure gate | SUPERSEDED |

## Knowledge handoff

- Requests enter the normal Claude executor, while the replay host prepares exact signed content, observes raw upstream completion, and commits only after a structurally complete successful lifecycle.
- `message_stop` is the terminal proof for late cancellation; cancellation before that event remains non-committing.
- Fable removes only trailing text prefill. Compaction, thinking, and tool protocol blocks remain conversation state.
- Reasoning replay is an RPC schema v5 capability. A v4 host or plugin must fail registration instead of silently running without fail-closed replay.
- Diagnose future failures in this order: schema/plugin status in management, focused lifecycle tests, controlled miss, cache structure without content, then provider-specific routing tests.
- Extend replay by keeping exact signatures opaque, preserving session/auth/model isolation, and adding a combined regression whenever an upstream translator rule touches assistant history.

## Closure

Closed on 2026-09-09 as superseded by `cliproxyapi-v7.2.149-context-windows.md`, which completed the later `v7.2.151` rollout. The old account-ban and provider-limit observations no longer define the active release. The user removed a fresh Claude replay smoke from the closure gate and accepted the current runtime state.
