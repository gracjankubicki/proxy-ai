---
kind: implementation-plan
id: claude-replay-late-cancel
status: done
target_state: project-state/targets/claude-replay-late-cancel.md
created: 2026-08-25
updated: 2026-09-09
---

# Plan: persist complete Claude replay after late cancellation

## Goal

Prevent a downstream cancellation that arrives after a complete Claude response from discarding the signed tool turn required by the next Responses request, while preserving fail-closed behavior for genuinely incomplete responses.

## Scope

- correct the replay completion outcome at the core lifecycle boundary;
- add sanitized deterministic regression tests for late cancellation and genuine incomplete cancellation;
- re-run plugin cache, isolation, persistence, race, ABI, executor, and build checks;
- build a staged plugin/image only if the changed files require it, without activating runtime.

## Recommended implementation path

1. Add a RED core test showing that `complete(ctx, nil)` remains successful when cancellation happens only after a complete response, while an explicit `context.Canceled` terminal error remains canceled.
2. Make the terminal read result authoritative: a nil terminal error means the upstream lifecycle completed, and context cancellation determines the outcome only when it is the actual terminal error.
3. Keep plugin commit rules unchanged: only `succeeded` plus a structurally complete Claude response may append or clear cache; canceled, failed, malformed, or incomplete streams remain no-ops.
4. Add or tighten a plugin regression proving that canceled/incomplete observations cannot mutate replay state and that the controlled miss remains local.
5. Run focused tests, plugin race tests, formatting, diff checks, core build, plugin build, and self-review. Prepare runtime artifacts without restarting `cliproxyapi-local`.

## Task checklist

### Reopened regression from 2026-08-28

- [x] Reproduce the real wrapper race: observed `message_stop`, delivered tool-call output, late context cancellation, and an upstream channel that has not closed yet.
- [x] Treat an observed terminal Claude event as authoritative when cancellation wins only at the downstream forwarding boundary.
- [x] Preserve canceled/no-commit behavior when the upstream stream has no terminal event.
- [x] Keep controlled replay miss, session/auth/model isolation, and secret-safe diagnostics unchanged.
- [x] Improve the local termination error so callers can surface the plugin's controlled message instead of only `request terminated by plugin`.
- [x] Run focused executor and SDK tests, plugin tests including `-race`, formatting, diff checks, and core/plugin builds.
- [x] Build staged runtime artifacts without restarting `cliproxyapi-local`.
- [x] Activate the candidate during a separately authorized restart. A fresh live two-turn smoke on the current image was removed from the closure gate by the user on 2026-09-09.

- [x] Reproduce the late-cancel lifecycle as a deterministic failing test without real prompts or signatures.
- [x] Preserve `succeeded` after a complete response when the context is canceled late.
- [x] Preserve `canceled` for cancellation delivered as the terminal stream error.
- [x] Prove incomplete/canceled content does not enter the replay cache.
- [x] Prove controlled replay miss and auth/model/session isolation remain unchanged.
- [x] Run focused core/plugin tests and plugin `-race` tests.
- [x] Run `gofmt`, `git diff --check`, required core build, and plugin build validation.
- [x] Perform self-review and build the requirement-to-evidence matrix and knowledge handoff.
- [x] Leave runtime untouched and report the separate restart/smoke gate.

## Expected files and modules

- `core/internal/runtime/executor/claude_reasoning_replay_plugin.go`;
- `core/internal/runtime/executor/claude_reasoning_replay_plugin_test.go`;
- `plugins/claude-responses-replay/replay_test.go` only if existing coverage does not prove the incomplete-cancel invariant;
- this plan and its linked Target State.

## Tests and verification

- focused executor lifecycle tests for success, late cancel, real cancel, and upstream error;
- plugin lifecycle/cache tests including controlled miss and auth isolation;
- `go test -race ./...` in the plugin;
- targeted core package tests and required `go build` of the server;
- plugin Linux ARM64/CGO/ABI build validation;
- full core suite reported honestly with the three pre-existing fingerprint failures kept separate if unchanged;
- runtime E2E only after a separately authorized detached recreate.

## Risks

- Treating every canceled request as successful could cache an incomplete response. The reopened fix requires an observed upstream `message_stop`, while the plugin independently requires structurally complete content before commit.
- Weakening cache CAS could mix concurrent branches; CAS semantics remain unchanged in this fix.
- The active Codex session uses this proxy, so runtime activation cannot be executed from this session and is outside the current implementation step.

## Blocking questions

None. Runtime activation remains a separate explicit gate.

## Decisions and deviations

- 2026-08-28: the plan was reopened after a real Claude Opus 5 tool loop failed locally 18 seconds after a complete upstream turn. The replay cache had no entry and Anthropic did not receive the follow-up request.
- 2026-08-28: the earlier regression test called `attempt.complete(ctx, nil)` directly and did not cover the wrapper branch where `ctx.Done()` wins before the already-complete upstream channel closes.
- 2026-08-28: the new wrapper-level test was RED with `completion outcome = "canceled", want succeeded`, then GREEN after the attempt began recording the upstream `message_stop` terminal event with an atomic flag.
- 2026-08-28: cancellation remains authoritative when no terminal upstream event was observed. A previously recorded stream error also remains failed or canceled rather than being overwritten as success.
- 2026-08-28: `RequestTerminatedError` now surfaces a bounded single-line `text/plain` or structured JSON plugin message. Unstructured, multiline, empty, or oversized bodies keep the generic fallback.

- 2026-08-25: Target State accepted by the user with `akceptuję target state -> wdrazaj`.
- 2026-08-25: implementation plan accepted by the user with `wdrażaj`.
- 2026-08-25: measured root cause is the lifecycle code overriding a nil terminal error with a late `ctx.Err()`, while the Cairn rollout contains the complete response items and the cache mtime stops before that response.
- 2026-08-25: a deterministic core test was RED with `completion outcome = "canceled", want succeeded` before the fix and GREEN after the terminal error became authoritative.
- 2026-08-25: CAS and plugin commit policy remain unchanged. A nil terminal error is `succeeded`; an explicit cancellation or a failed/incomplete stream remains non-committing.
- 2026-08-25: candidate image `sha256:37153e22cfe0875b246a12df921176a68508d30dc98b6223d9570a361873266b` passed isolated root/plugin smoke. The active runtime remains on `sha256:6ab9cf99988fdc3f2bc8eebb77e876313a0418d068002b29be8e62f2cdd80205` pending a separate restart window.
- 2026-08-25: the user opened the runtime gate with `rob restart`. The first external job stopped before mutation because the old running image was absent from the image store and `docker commit` could not reconstruct a missing content digest; the repeating job was removed and the container remained healthy on `sha256:6ab9…`.
- 2026-08-25: the controlled retry used the verified `cliproxyapi-local:rollback-a5a3` image explicitly. Recreate, readiness, plugin activation, image verification, and retry-tag cleanup passed on `sha256:37153e…`.
- 2026-08-25: post-restart Cairn MCP completed and the following Responses turn continued without a false 400. A separate synthetic signed-reasoning tool loop produced `reasoning/message/function_call`, persisted one replay turn, and replayed it into a terminal second-turn `message`.

## Verification

### Reopened regression verification from 2026-08-28

- Wrapper race RED before the fix and GREEN after the fix: PASS.
- Focused executor and SDK termination-message tests: PASS.
- Executor wrapper `-race`, plugin suite, plugin `-race`, pluginhost/API/ABI tests: PASS.
- Core server build and Linux ARM64/CGO/ABI plugin build: PASS.
- Full core `go test ./...`: only the same three pre-existing `X-Stainless-Os` fingerprint failures (`MacOS` versus `Linux`); no new failing package or test.
- Compose validation, candidate image build, and isolated candidate root smoke: PASS.
- Active container remained running with `RestartCount=0` and `unless-stopped`: PASS.
- Candidate activation: PASS through the later `v7.2.151` rollout. A fresh live two-turn Claude tool-loop smoke was removed from the closure gate by the user on 2026-09-09.

- Late-cancel regression: RED before the change, GREEN after the change.
- Focused core lifecycle success/late-cancel/real-cancel/error tests: PASS.
- Full plugin tests and `go test -race ./...`: PASS.
- Plugin controlled miss, auth isolation, stream lifecycle, and canceled-incomplete cache invariant: PASS.
- Pluginhost, plugin API/ABI, and server build: PASS.
- `gofmt`, `git diff --check`, Compose config, Linux ARM64/CGO/ABI plugin build: PASS.
- Full core `go test ./...`: OPEN only for the same three pre-existing `X-Stainless-Os` fingerprint expectations (`MacOS` versus `Linux`); every other package passed.
- Candidate isolated smoke: root HTTP 200 and plugin `0.1.0` registered/enabled/effective on image `sha256:37153e…`.
- Active runtime recreate/readiness: PASS — root HTTP 200, plugin `0.1.0` registered/enabled/effective, `RestartCount=0`, image `sha256:37153e…`.
- Active runtime E2E: PASS — Cairn MCP was followed by another Responses turn without false 400; a signed-reasoning synthetic tool loop persisted and replayed successfully, with cache mode `0600` and mtime advanced to `2026-08-25T18:08:52+0200`.

## Requirement-to-evidence matrix

| Requirement | Evidence | Status |
|---|---|---|
| Complete Claude response survives late downstream cancellation | wrapper-level RED→GREEN `TestWrapClaudeReasoningReplayCompletionPreservesCompletedUpstreamAfterLateCancellation` with terminal event observed before cancellation and channel closure | PASS |
| Real cancellation remains canceled and incomplete content is not cached | existing lifecycle cancel case plus `TestReplayRuntimeCanceledIncompleteStreamDoesNotMutateCache` | PASS |
| Controlled replay miss remains local | `TestReplayRuntimeMissAndAuthIsolation` and executor rejection coverage | PASS |
| Session/auth/model isolation and race safety remain intact | complete plugin suite and `go test -race ./...` | PASS |
| No signed content or secrets are added to diagnostics | sanitized synthetic fixtures and no new logging path in the diff | PASS |
| Candidate runs with the effective replay plugin | The later `v7.2.151` rollout verifies the active image and replay plugin `0.2.0` | PASS |
| Active Cairn MCP flow no longer produces a false 400 | Deterministic regressions and earlier live replay evidence remain; the user removed a fresh live confirmation from the closure gate on 2026-09-09 | REMOVED BY USER |

## Knowledge handoff

- The executor attempt records the upstream `message_stop` terminal event. If downstream cancellation wins only while forwarding a later translated chunk, the wrapper completes replay as successful.
- Cancellation before `message_stop`, deadline, upstream error, and structurally incomplete streams still do not commit replay state.
- The plugin remains the second safety gate: it persists only structurally complete Claude content, keeps exact matching and CAS isolation, and still fails locally when a required signed block is genuinely absent.
- Diagnose future regressions by running the two synthetic lifecycle tests first; inspect request/cache structure only if those stay green. Never print the opaque signature or raw prompt.
- When extending the lifecycle, keep completion based on terminal upstream evidence rather than ambient context state observed later.

## Closure

Closed on 2026-09-09. The wrapper regression, cache safeguards, race checks, builds, and active plugin rollout have evidence. The user explicitly accepted closure without a fresh live two-turn smoke because that check is not currently available. No new runtime claim was added. The unrelated fingerprint failures remain outside this plan's acceptance criteria.
