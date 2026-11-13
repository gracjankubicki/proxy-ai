---
kind: implementation-plan
id: cliproxyapi-v7.2.149-context-windows
status: done
target_state: project-state/targets/cliproxyapi-v7.2.149-context-windows.md
created: 2026-09-04
updated: 2026-09-05
---

# Plan: upgrade CLIProxyAPI to v7.2.151 and align model context windows

## Goal

Prepare a non-active `v7.2.151` candidate whose model metadata matches current provider catalogs, exposes Astra through both named subscriptions, and retains every accepted local proxy and plugin behavior.

## Scope

- migrate the existing detached, dirty `core/` checkout from `v7.2.145`, through the verified `v7.2.149` checkpoint, to the exact upstream `v7.2.151` tag without creating a repository, branch, or worktree;
- preserve and semantically merge the full local Claude replay, plugin, Kimi, registry, account-prefix, Astra, and management behavior;
- align Codex catalog context metadata with the current backend response for both OAuth accounts and keep conservative provider-specific OpenRouter caps;
- expose exactly two prefixed Astra routes and remove only Astra's second-account exclusion;
- build and verify the core, plugin, management asset, candidate image, and rollback without touching the active container;
- leave activation and live model smoke behind a separate restart authorization.

## Recommended implementation path

1. Record sanitized source, dirty-path, runtime, catalog, plugin, image, and container evidence. Create and verify an external binary patch plus untracked-file archive before moving the checkout; retain the existing recoverable Git snapshot.
2. Fetch and verify exact upstream tags through `v7.2.151`, move the detached base from `v7.2.145` through the verified `v7.2.149` checkpoint, and reapply every local tracked and untracked change without dropping the safety artifacts.
3. Resolve the five known overlaps manually: registry lifecycle, model definitions, Claude Responses request translation and tests, and executor lifecycle types. Preserve both upstream fixes and the local schema-v5 reasoning replay contract.
4. Reconcile upstream Fable prefill/thinking cleanup, Kimi schema normalization, auth lifecycle and cooldown projection, Codex session affinity, fork/subagent routing, capability metadata, and WebSocket ping behavior with existing local tests.
5. Update the Codex model catalog from live product metadata: change the stale GPT-5.6 and auto-review maximum from `921000` to `872000`, keep the normal `272000` context, preserve correct values for GPT-5.4/5.5/mini/Spark, and retain provider-safe OpenRouter limits.
6. Make the Fable OpenRouter context cap explicit at `1000000`. Keep GLM at the selected provider's `1048576`, Grok at `500000`, and Kimi at `1048576` rather than advertising a larger aggregate limit that every provider cannot serve.
7. Remove `gpt-6-astra` only from the second account's exclusion list, add `codex-2/gpt-6-astra` beside the first selector entry, and change focused routing tests to require exactly two prefixed routes and zero shared routes.
8. Update Compose and the detached recreate script to a versioned `v7.2.151` candidate only after tests pass. Preserve `unless-stopped`, loopback bindings, persistent mounts, staged-plugin validation, and rollback behavior.
9. Run focused regressions, plugin normal/race/ABI checks, management validation, full core tests, the required server and plugin builds, formatting and diff checks, then perform isolated candidate readiness, plugin, and model-inventory smoke.
10. Stop before activation. After a separate restart authorization, use the detached recreate procedure and verify both Astra routes, selected account identity, reasoning/tool use, surrounding models, plugin status, image, mounts, bindings, restart count, and rollback.

## Task checklist

### Safety and source migration

- [x] Capture sanitized pre-change evidence and verify a complete external safety archive.
- [x] Fetch and verify upstream `v7.2.149` and `v7.2.151` without creating a branch, repository, or worktree.
- [x] Rebase the detached source and restore every tracked and untracked local path.
- [x] Prove the final local-change inventory contains the complete pre-upgrade inventory.

### Merge and configuration

- [x] Merge all five upstream/local overlaps without losing either behavior.
- [x] Preserve Claude replay, compaction, late-cancel, fail-closed, plugin API/ABI, Kimi links, model prefixes, and management UI behavior.
- [x] Retain the relevant upstream Claude, Kimi, auth, session-affinity, capability, quota, and WebSocket fixes.
- [x] Correct every stale Codex context-window entry and explicitly configure each OpenRouter alias cap.
- [x] Expose exactly `codex-1/gpt-6-astra` and `codex-2/gpt-6-astra`, with no shared Astra route.
- [x] Preserve all OAuth fields and change only the second account's Astra exclusion.

### Verification and candidate

- [x] Run focused upstream and local regression suites for every merged behavior.
- [x] Run plugin normal and race suites, schema-v5 compatibility checks, Linux ARM64 CGO build, and ABI validation.
- [x] Run full core tests, required server build, management build/validation, `gofmt` verification, and `git diff --check`.
- [x] Validate JSON/YAML, unique selector slugs, reasoning menus, and context metadata against sanitized live-source snapshots.
- [x] Build and inspect the `v7.2.151` candidate without restarting the active container.
- [x] Verify isolated root, management UI, plugin state, and authenticated model inventory.
- [x] Verify an explicit rollback image and confirm the active container retained `RestartCount=0` during preparation.

### Separately authorized activation

- [x] Obtain explicit restart authorization.
- [x] Activate with the detached recreate procedure and verify readiness and rollback protection.
- [x] Verify both Astra routes select only their named accounts and complete reasoning/tool requests.
- [x] Verify plugin status, context catalog, existing models, mounts, loopback bindings, `unless-stopped`, and restart count.
- [x] Complete the requirement-to-evidence matrix and knowledge handoff, including the user-reported live Astra validation.

## Expected files and modules

- existing local changes in `core/internal/registry`, `core/internal/runtime/executor`, `core/internal/translator/claude/openai/responses`, `core/internal/thinking`, `core/internal/pluginhost`, and `core/sdk`;
- `runtime/config.yaml` and the second ignored OAuth record for narrow metadata/exclusion changes;
- `~/.codex/model_catalog.json` for corrected context values and the second Astra selector entry;
- `runtime/docker-compose.yml`, `scripts/recreate-proxy.sh`, plugin artifacts, and local image tags for the staged candidate;
- `README.md`, this plan, its Target State, and the prior Astra Target State annex for decisions and evidence.

## Tests and verification

- Focused core: registry/model-prefix/updater, auth cooldown/projection, session affinity/forks/subagents, Claude Responses translator, executor lifecycle, Kimi normalization, Codex WebSocket, and pluginhost API/ABI.
- Plugin: normal and race suites, lifecycle/replay isolation, incomplete-stream fail-closed behavior, Linux ARM64 `c-shared` metadata, and `cliproxy_plugin_init`.
- Whole workspace: full `go test ./...`, required server build, management checks, Compose/YAML/JSON validation, formatting, `git diff --check`, and local-change inventory comparison.
- Candidate: isolated readiness, management asset, configured/registered/enabled/effective plugin, exact model inventory, context catalog, and unchanged active-container readback.
- Post-authorization runtime: account-specific Astra routing with tool use, representative Codex/OpenRouter checks, plugin state, image, mounts, bindings, restart policy/count, and rollback retention.

## Risks

- The checkout has a broad dirty diff. A tag move without the verified external archive can lose irreplaceable local work.
- Five files overlap upstream, including critical registry and Claude translation logic. Textual success is not semantic proof; combined regressions are mandatory.
- The public API context window and Codex product metadata are different contracts. Using the theoretical API limit in the Codex selector can over-advertise what the current account accepts.
- OAuth records contain secrets. Only structural checks and sanitized account identifiers may be printed.
- The current Codex task uses this proxy. Activation from this session can interrupt itself, so it remains a separate gate and must use the established detached mechanism.

## Blocking questions

None. Runtime activation and the user-owned live Astra checks are verified.

## Decisions and deviations

- 2026-09-04: The user accepted the Target State and expanded Astra to both currently eligible OAuth accounts.
- 2026-09-04: The current Codex backend catalog is the source of truth for product-level context metadata; public API limits remain reference data, not selector overrides.
- 2026-09-04: Fable 5.1 selector onboarding stays outside this upgrade even though upstream knows the model.
- 2026-09-04: Candidate preparation must not restart or recreate `cliproxyapi-local`.
- 2026-09-04: The detached checkout is exactly `v7.2.149`; applying the retained stash produced two textual conflicts, both resolved by keeping upstream model behavior and the local exact-replay contract.
- 2026-09-04: The post-upgrade inventory contains all 29 tracked and six untracked pre-upgrade paths. One additional tracked upstream test now covers the compatibility reasoning-order path.
- 2026-09-04: The index was restored to its original clean state after `stash apply --index`; all local work remains unstaged and both safety stashes remain retained.
- 2026-09-04: Upstream latest advanced to `v7.2.151` after the `v7.2.149` candidate build. The new releases overlap eleven local files and include relevant Claude, auth, plugin schema-v5, Astra, and Codex reasoning fixes.
- 2026-09-04: The user accepted advancing the final candidate to `v7.2.151`; `v7.2.149` remains a verified checkpoint and rollback source for the merge.
- 2026-09-04: Self-review found that the core late-cancel test did not itself prove the plugin accumulator and durable cache write. A focused plugin regression now feeds a complete structural SSE, checks `streamAccumulator.content()`, completes successfully, reloads the state file, and verifies the exact replay; the existing incomplete-stream test remains fail-closed.
- 2026-09-04: The `v7.2.151` merge exposed two final compatibility gaps. Native Astra metadata is now retained and only gains the account-prefix policy plus `ultra`; prefixed routes use the native Codex template at `272000/872000`. Claude compaction finalization is deferred until the next block or `message_stop`, so `max_tokens` and a missing `content_block_stop` are represented correctly.
- 2026-09-04: The user authorized activation but explicitly prohibited Astra inference requests because those checks will be run manually. Runtime activation evidence can advance independently; account-specific live inference remains OPEN.
- 2026-09-04: `launchctl submit` treated the one-shot recreate script as a keep-alive service and caused repeated recreates before both submitted jobs were removed. The script now has a single-instance lock, convergence guard, and rate limit; fake-harness tests and a live no-op loop verify that repeated invocations no longer recreate a converged runtime.
- 2026-09-05: The user reported that Astra works after manually validating the live selectors. This closes the final user-owned inference check without storing request contents, account tokens, or signed reasoning.

## Requirement-to-evidence matrix

| Requirement | Evidence | Status |
|---|---|---|
| Current context metadata | `codex debug models` reports `272000/872000` for GPT-5.6, auto-review, and both Astra entries; runtime config reports explicit provider-safe caps for all five OpenRouter aliases | PASS |
| Two strict Astra account routes | Focused registry tests plus isolated authenticated inventory: `codex-1/gpt-6-astra` = 1, `codex-2/gpt-6-astra` = 1, shared route = 0 | PASS |
| `v7.2.151` plus all local behavior | Exact tag/commit proof; focused regressions, full core suite, required server build, management verify, and local-change inventory comparison | PASS |
| Tested candidate, compatible plugin, and rollback | Candidate `sha256:0bd2d24e...`; plugin normal/race/ABI checks; isolated root/management/models/Codex catalog HTTP 200; rollback tag retains previous image `sha256:200718b2...` | PASS |
| Safe runtime activation | Active image `sha256:0bd2d24e...`; root and Management Center HTTP 200; plugin endpoint HTTP 200 with `0.2.0` registered/enabled/effective; persistent mounts, loopback bindings, `unless-stopped`, `RestartCount=0`, and rollback image read back | PASS |
| Live account-specific Astra inference | User-reported manual validation on 2026-09-05, combined with strict prefix tests and the active two-route inventory; no secret-bearing request transcript retained | PASS |

## Verification record

- Core source: exact tag `v7.2.151`, commit `5208aec703b5ce7e3445f6e9d91cc13b3e78003a`; full `go test ./... -count=1` and required server build PASS.
- Local regressions: registry, auth, session affinity, translators, executors, plugin API/ABI, schema-v5 optional capability, replay lifecycle, Kimi links, late cancel, compaction `max_tokens`, missing block stop, and fail-closed behavior PASS.
- Plugin: focused complete-stream persistence and incomplete-stream fail-closed tests, `go test ./...`, `go test -race ./...`, Linux ARM64 CGO `c-shared` build, and `cliproxy_plugin_init` symbol PASS. Active and staged `v7.2.151` artifacts both have SHA-256 `f770ab5ed10a6ea5668f5efea9159a5e081ac59b1babb79ba8cb8dca028b83d4`.
- Management Center: 437 tests, lint, typecheck, and production build PASS; `runtime/static/management.html` rebuilt.
- Candidate image: `cliproxyapi-local:v7.2.151-claude-replay-plugin-astra`, ID `sha256:0bd2d24ee083989c214a89b1a0c0c6919f3acc657be6ce428e6dce00216e3364`, ARM64 Linux, embedded version `v7.2.151-claude-replay-plugin-astra`.
- Isolated smoke: root, Management Center, plugin endpoint, authenticated models, and Codex client catalog returned HTTP 200; replay plugin `0.2.0` was registered, enabled, and effective; model inventory contained 43 entries with exactly two prefixed Astra routes and no shared route; both catalog entries reported `272000/872000`, `max_tokens=128000`, and `ultra`.
- Safety: the final `v7.2.151` backup contains 32 tracked and six untracked paths plus plugin/config/UI/catalog artifacts and passes its checksum manifest; all three pre-upgrade stashes remain; the explicit rollback tag `cliproxyapi-local:rollback-v7.2.145-before-v7.2.149-20260904` retains the previous image `sha256:200718b...`.
- Active readback after the authorized rollout: running on `sha256:0bd2d24ee083989c214a89b1a0c0c6919f3acc657be6ce428e6dce00216e3364`, `RestartCount=0`, `unless-stopped`; root and Management Center return HTTP 200, and the plugin endpoint reports `0.2.0` as registered, enabled, and effective. All mounts point into `/Users/taqie/code/proxy-ai/runtime`, and published ports remain loopback-only.
- Rollout incident: `launchctl submit` restarted the one-shot script and recreated the container repeatedly. Both jobs were removed. No matching launchd job or recreate process remains; the current container has been stable since `2026-09-04T21:24:30Z`. Lock, convergence, and rate-limit regressions now pass.
- Astra live check: both strict routes and their catalog metadata are verified; the user reported successful manual validation on 2026-09-05. Codex did not send the inference requests and no secret-bearing transcript was retained.

## Knowledge handoff

- Flow: Codex resolves a local selector entry, the proxy maps its account prefix to one OAuth credential, strips the prefix before the upstream call, and keeps Astra unavailable through any shared route.
- Context contracts: the Codex selector follows current product metadata at `272000/872000`; each OpenRouter alias advertises the safe cap accepted by its selected provider. Public model limits do not override either contract automatically.
- Replay invariant: Claude tool continuations reuse exact signed thinking from the plugin. The translator never constructs signed thinking from a text summary. Structurally incomplete streams still fail closed.
- Merge invariant: `core/` stays detached at the exact upstream tag. Local changes remain unstaged, the workspace root remains non-Git, and both safety stashes and the external archive stay available.
- Diagnostics: start with `codex debug models`, then authenticated `/v1/models`, then the plugin endpoint. A shared Astra ID means prefix registration regressed; a correctly prefixed route with an upstream error points to the selected account, quota, or capacity.
- Safe extension: add future account-specific models through the existing prefix-required registry path and pair each route with a labelled catalog entry. Keep theoretical provider limits separate from Codex product metadata.
- Remember: `v7.2.151` is active. The detached recreate script owns plugin installation, image rollback, readiness, and candidate preservation, but it must be run as a one-shot process rather than through `launchctl submit`.
