---
kind: implementation-plan
id: kimi-openrouter-tool-links-v7.2.143
status: done
target_state: project-state/targets/kimi-openrouter-tool-links-v7.2.143.md
created: 2026-08-27
updated: 2026-08-27
---

# Plan: Kimi OpenRouter tool links and CLIProxyAPI v7.2.143

## Goal

Keep long Kimi K3 sessions working through OpenRouter tool loops and move the local CLIProxyAPI build from v7.2.141 to official v7.2.143 without losing the Claude replay plugin changes.

## Scope

- preserve and integrate the current dirty core diff and untracked pluginhost files;
- apply the official v7.2.141 to v7.2.143 upstream delta without creating a worktree or resetting local changes;
- add Kimi/OpenRouter-specific tool-result name resolution for both execution paths;
- update local image metadata, runtime scripts, and operational documentation to v7.2.143;
- run focused, compatibility, build, plugin ABI, Compose, isolated image, and later active-runtime checks.

## Recommended implementation path

1. Record the current base, dirty diff, untracked files, active image, plugin hash, and rollback image before changing the checkout.
2. Fetch the official v7.2.143 tag, apply its delta onto the dirty v7.2.141 checkout, and manually integrate only overlapping pluginhost, plugin API, ABI, and Claude translator changes. Do not stash, reset, or replace the local diff wholesale.
3. Add an OpenRouter Kimi predicate at the OpenAI-compatible executor boundary. After Responses translation, resolve each `role=tool` message name from the nearest pending assistant tool call using order plus `tool_call_id`. Do not globally rewrite IDs.
4. Cover the measured repeated `exec_command:0` and `exec_command:1` history, missing and ambiguous links, other OpenRouter models, and both `Execute` and `ExecuteStream` with deterministic fake-upstream tests.
5. Reconcile the Claude replay plugin contract with v7.2.143, then run focused executor, translator, pluginhost, plugin API/ABI, Claude replay, race, formatting, diff, and server-build checks.
6. Update the Compose image tag and guarded recreate script to `v7.2.143`, build the candidate image and staged plugin, and run an isolated root, management, plugin, and sanitized Kimi tool-loop smoke without touching `cliproxyapi-local`.
7. After the candidate is proven and the runtime switch is explicitly opened, activate it through the guarded detached recreate path, verify rollback readiness, and run active Kimi and Claude replay readbacks.

## Task checklist

- [x] Capture pre-change source, diff, runtime, plugin, and rollback evidence.
- [x] Integrate official v7.2.143 while preserving every accepted local change.
- [x] Add provider-scoped Kimi/OpenRouter tool-result name resolution.
- [x] Add deterministic regression and negative-scope tests for stream and non-stream execution.
- [x] Reconcile and test the Claude replay plugin against the upgraded plugin contract.
- [x] Update versioned Compose and recreate references; finalize README after the active readback.
- [x] Run focused tests, plugin race tests, `gofmt`, `git diff --check`, and the required server/plugin builds.
- [x] Build and inspect the candidate image and run isolated smoke checks.
- [x] Perform final self-review and prepare the requirement-to-evidence matrix and knowledge handoff.
- [x] Activate runtime only through the guarded switch, then verify image, HTTP, plugin, restart count, Kimi, and Claude replay.

## Expected files and modules

- `core/internal/runtime/executor/openai_compat_executor.go` and focused executor tests;
- v7.2.143 upstream files plus manually merged local pluginhost, plugin API/ABI, Claude executor, translator, and thinking changes;
- `runtime/docker-compose.yml` and `scripts/recreate-proxy.sh`;
- workspace `README.md`, this plan, and its linked Target State.

## Tests and verification

- RED to GREEN regression based on the sanitized 20-call failed Kimi history;
- fake OpenRouter upstream assertions for tool names in stream and non-stream requests;
- negative tests for non-Kimi OpenRouter and non-OpenRouter Kimi-like aliases;
- focused executor, translator, pluginhost, plugin API/ABI, and Claude replay tests;
- plugin `go test ./...` and `go test -race ./...`;
- `gofmt`, `git diff --check`, required server build, Compose validation, and Linux ARM64 plugin ABI validation;
- isolated candidate image smoke before runtime activation;
- active runtime image/plugin/readiness and sanitized Kimi tool-loop smoke after activation.

## Risks

- v7.2.143 changes pluginhost and plugin API/ABI files already modified locally. A wholesale checkout or stash cycle could lose or mis-merge the replay seam.
- Adding names globally could alter providers that already accept the standard OpenAI shape. The fix stays scoped to OpenRouter Kimi models.
- Rewriting repeated IDs would be a broader protocol change than the measured error requires. The first implementation keeps IDs and adds the missing disambiguating name.
- The active Codex session uses this proxy. Runtime activation must remain one guarded operation with a verified rollback path.

## Blocking questions

None. The guarded runtime activation and post-switch readbacks are complete.

## Decisions and deviations

- 2026-08-27: The user accepted the previously described Kimi/OpenRouter target and requested the official latest-version upgrade with `Oki wdroz poprawki oraz podnies wersje do najnowszej`.
- 2026-08-27: Official latest release is v7.2.143. Its changelog and file diff contain no Kimi/OpenRouter tool-link fix, so the local provider-scoped repair remains required.
- 2026-08-27: The user accepted this implementation plan with `Wdrazaj`.
- 2026-08-27: The dirty v7.2.141 checkout was backed up, moved to official commit `4b5f1eab25fca4b3815369a826e958e7c070a69e` (`v7.2.143`), and the overlapping pluginhost, plugin API/ABI, and Claude translator changes were integrated manually. Plugin schema remains 4 because both replay and websocket observation are optional capabilities of the same contract.
- 2026-08-27: The Kimi repair adds only missing tool-message names. Repeated `tool_call_id` values are preserved and resolved in history order; an unknown explicit ID is not guessed, an existing name is not overwritten, and negative-scope tests cover OpenRouter GLM and non-OpenRouter Kimi.
- 2026-08-27: Final candidate image `sha256:3db3ed1f2dc495bdfef04b0315691ffc18b13fc5629b55c6c3c65893b6107891` passed isolated root, management, plugin, model-catalog, and real sanitized 20-result Kimi smoke (`HTTP 200`, Responses `completed`).
- 2026-08-27: Final review found three P2 issues and the re-review confirmed all three closed: named no-ID results consume ordered pending calls, replay plugins receive only allowlisted session-identity headers, and the reasoning replay RPC capability is gated by schema version 4.
- 2026-08-27: Guarded detached recreate completed without rollback. The active container uses the final image and plugin `e5f8dd…`, remains `running` with `RestartCount=0` and `unless-stopped`, and passed root/management/models, active Kimi, and Claude tool-loop smoke checks.

## Requirement-to-evidence matrix

| Requirement | Evidence | Status |
|---|---|---|
| Repeated Kimi tool loops continue through OpenRouter | RED on clean v7.2.143 returned the measured missing-name 400; focused stream/non-stream regression is GREEN; isolated and active 20-result real OpenRouter smoke returned HTTP 200 / `completed` | done |
| Tool names are resolved without rewriting repeated IDs | Executor assertions preserve twenty alternating `exec_command:0` / `exec_command:1`; edge test covers ordered no-ID, explicit ID, unknown ID, and existing names | done |
| Other providers and models are unchanged | Negative-scope tests for OpenRouter GLM and Kimi through another compatibility provider; final review found no scope leakage | done |
| Core is official v7.2.143 with Claude replay preserved | HEAD `4b5f1eab…`, targeted translator/pluginhost/API/ABI tests PASS, plugin tests and race PASS, server/plugin/image builds PASS | done |
| Active runtime is healthy after controlled switch | Image `sha256:3db3ed1f…`, root/management/models 200, replay plugin effective, restart 0, policy `unless-stopped`, active Kimi and two-turn Claude tool-loop PASS | done |

## Knowledge handoff

- Flow: Responses history is translated first; only the OpenRouter + Kimi K3 path then fills a missing `role=tool.name` from the oldest matching pending assistant call, preferring an explicit `tool_call_id` and preserving every ID.
- Key logic: `core/internal/runtime/executor/openai_compat_executor.go`; deployment pin and rollback are in `runtime/docker-compose.yml` and `scripts/recreate-proxy.sh`.
- Invariants: never apply this normalization globally, never guess an unknown explicit ID, never overwrite an existing name, and keep replay secrets out of plugin headers.
- Diagnostics: reproduce with the focused `OpenRouterKimi` tests, then check the upstream translated `messages` shape; for runtime check image ID, root/management status, plugin effective state, restart count, and the recreate log.
- Safe extension: add model aliases through the compatibility mapping and extend negative-scope tests before widening the predicate; rebuild both core image and staged plugin after SDK changes.
- Remember: repeated IDs are legal history-local identifiers here; names disambiguate them for Makora; plugin schema remains 4; full core tests retain exactly three unrelated fingerprint expectation failures; the parent workspace is still not a Git repository.
