---
kind: implementation-plan
id: management-clear-local-block
status: done
target_state: project-state/targets/management-clear-local-block.md
created: 2026-08-28
updated: 2026-09-09
---

# Plan: add Clear local block to Quota Management

## Goal

Expose the existing credential-scoped quota reset contract in Quota Management and serve a reproducible custom panel that automatic upstream panel updates cannot overwrite.

## Scope

- import the upstream Management Center source at commit `d249ff008e0bc2803deb23fb3e2c62418a1e8d17` into `management-center/` without Git metadata;
- add a typed client call for `POST /reset-quota` with a concrete `auth_index`;
- add `Clear local block` to each eligible quota card without changing the provider-side Codex reset;
- confirm the action, guard concurrent actions, report errors, and refresh the selected credential status and quota after success;
- update all four supported UI locales;
- build and preserve a single-file `management.html`, disable automatic panel replacement, and stage a read-only runtime mount;
- verify source, tests, build, and configuration without restarting `cliproxyapi-local`.

## Recommended implementation path

1. Download the exact upstream Management Center source archive for the pinned commit into `management-center/`. Record the source URL and commit, and verify that no nested `.git` metadata exists.
2. Add a small Management API method that normalizes the selected file's `authIndex` and posts only `{ auth_index }` to `/reset-quota`.
3. Extend the quota action hook with an independent in-flight state and confirmation. On success, reload the auth-file status and fetch quota again for the same credential. On cancel or failure, do not mutate another card or the provider-reset state.
4. Render `Clear local block` beside `Refresh quota` only when a concrete `auth_index` exists. Keep the existing Codex `Reset quota` action visually and behaviorally distinct.
5. Add English, Simplified Chinese, Traditional Chinese, and Russian labels, confirmation text, success text, and error text as required by the upstream UI rules.
6. Add focused tests for payload identity, eligibility and re-entry guards, action separation, and post-success refresh orchestration. Reuse the existing confirmation and notification stores rather than adding UI dependencies.
7. Add a deterministic build script pinned to Bun `1.3.14`. It runs the UI verification suite, builds the single-file asset, and atomically stages it as `runtime/static/management.html` without touching the active container.
8. Configure `disable-auto-update-panel: true`, set `MANAGEMENT_STATIC_PATH`, and add a read-only `runtime/static` bind mount in Compose. Validate the Compose model and staged asset, then stop before container recreation.
9. During a separately authorized restart window, recreate through the established detached runbook, verify the exact mounted asset and management endpoint, then run browser checks for cancel, success, failure, selected-account isolation, refreshed readback, and provider-reset separation.

## Task checklist

### Source and UI behavior

- [x] Import the pinned Management Center archive without `.git` metadata.
- [x] Record the upstream commit and reproducible dependency/build contract.
- [x] Add the typed `resetQuota(authIndex)` Management API call.
- [x] Reject a missing or blank `auth_index` before sending a request.
- [x] Add an independent clear-local-block action and in-flight guard.
- [x] Show the confirmation warning before the request.
- [x] Refresh auth-file status and selected quota after success.
- [x] Keep cancel and failure paths free of false success state.
- [x] Keep provider-side Codex `Reset quota` separate and unchanged.
- [x] Add translations for all supported locales.

### Persistence and verification

- [x] Add the deterministic Management Center verification/build script.
- [x] Produce `runtime/static/management.html` atomically.
- [x] Disable automatic panel updates in runtime configuration.
- [x] Add the read-only static asset mount and explicit static path to Compose.
- [x] Run focused frontend tests, lint, type-check, and production build.
- [x] Run existing backend reset-quota tests.
- [x] Validate Compose and prove that the active container was not restarted.

### Separately authorized activation

- [x] Obtain restart authorization through the later `v7.2.151` rollout.
- [x] Recreate the container through the detached runbook during that rollout.
- [x] Verify image ID, restart count, readiness, plugin status, and the mounted custom asset on the active runtime.
- [x] Close the remaining browser scenario matrix through the user's acceptance on 2026-09-09; return to it only if a regression appears.
- [x] Keep provider-side Codex `Reset quota` separate in code and tests; the user accepted the current behavior on 2026-09-09.

## Expected files and modules

- `management-center/src/services/api/authFiles.ts` or a focused quota API module;
- `management-center/src/features/quota/hooks/useQuotaActions.ts`;
- `management-center/src/features/quota/components/QuotaCard.tsx`;
- `management-center/src/features/quota/QuotaPage.tsx` and focused pure action helpers;
- `management-center/src/i18n/locales/{en,zh-CN,zh-TW,ru}.json`;
- `management-center/tests/` for focused action and contract coverage;
- `scripts/build-management-center.sh` and the pinned-source note;
- `runtime/static/management.html`, `runtime/config.yaml`, and `runtime/docker-compose.yml`;
- this plan and its linked Target State.

## Tests and verification

- Frontend: focused Bun tests, then `bun run verify` with Bun `1.3.14`.
- Backend: `go test ./internal/api/handlers/management -run ResetQuota` and the focused auth-manager reset tests.
- Artifact: verify single-file output, checksum it, and confirm the runtime copy matches the build output.
- Configuration: `docker compose -f runtime/docker-compose.yml config --quiet` plus read-only inspection of mounts and the running container's `RestartCount`.
- Activation: authenticated endpoint check and browser verification only after separate restart authorization.

## Risks

- `disable-auto-update-panel` stops upstream UI fixes from arriving automatically. Controlled upgrades must rebase the pinned Management Center source and rebuild the asset.
- The current UI source changes frequently. Pinning the exact commit prevents an unreproducible build but makes UI upgrades an explicit maintenance step.
- `authIndex` is optional in the UI type. The action must remain hidden or disabled when the backend does not provide a concrete value.
- Clearing local state cannot bypass a provider limit. A new upstream rejection may immediately block the same credential again.
- The active Codex task uses this proxy. Container recreation from the current session can kill the agent, so activation remains behind the detached restart gate.

## Blocking questions

None for source, UI, tests, build, and staged runtime configuration. Activation requires a separate restart authorization.

## Decisions

- 2026-08-28: The user accepted the Target State and authorized planning with `oki, wdrazaj`.
- 2026-08-28: Use the existing `POST /v0/management/reset-quota` contract. Do not change backend reset semantics.
- 2026-08-28: Keep the custom Management Center as a source archive without `.git`; do not initialize another repository or create a worktree.
- 2026-08-28: Pin upstream Management Center commit `d249ff008e0bc2803deb23fb3e2c62418a1e8d17`, corresponding to the source behind release `v1.22.9` at intake time.
- 2026-08-28: Stage all runtime files without restarting the active container.
- 2026-08-28: Upstream tag `v1.22.9` resolves to the pinned commit. The local build uses the declared Bun `1.3.14` through `oven/bun:1.3.14`.
- 2026-08-28: A successful reset and a failed readback are reported separately. The UI does not claim that the reset failed after the backend has already cleared local state.

## Verification

- Pinned source archive: 464 source files excluding dependencies and build output, no nested `.git` or `.gitmodules`: PASS.
- Focused frontend contract: 30 tests covering exact payload, missing index, eligibility, reset-before-readback ordering, reset failure, readback failure, action busy guard, and four locales: PASS.
- Full frontend verification with Bun `1.3.14`: 437 tests, 0 failures, ESLint PASS, TypeScript and Vite single-file build PASS.
- Staged asset: `runtime/static/management.html`, 2,838,698 bytes, SHA-256 `cdda98eae24525e0058b379e6ca626096af72de800849bfa27f755bde4176804`; byte-identical to `management-center/dist/index.html`: PASS.
- Backend `ResetQuota` handler and auth-manager focused packages under Go `1.26-bookworm`: PASS.
- Compose validation, explicit static path, read-only mount, `unless-stopped`, and config flag: PASS.
- Active runtime: the later `v7.2.151` rollout mounted `/CLIProxyAPI/static`, and the current root and Management Center return HTTP 200 with `RestartCount=0`: PASS.

## Requirement-to-evidence matrix

| Requirement | Expected evidence | Status |
|---|---|---|
| Selected credential gets a local-block action | Exact-payload and eligibility tests PASS; active custom panel is mounted; user accepted current behavior on 2026-09-09 | PASS |
| Confirmation explains provider-limit boundary | Four-locale and English-boundary assertions PASS; user removed further browser proof from the closure gate | REMOVED BY USER |
| Success refreshes status and quota | Reset-before-readback and failure-separation tests PASS; user removed further browser proof from the closure gate | REMOVED BY USER |
| Provider-side Codex reset remains separate | Separate API, state, labels, callbacks, and unchanged Codex provider module; user accepted current behavior | PASS |
| Custom panel survives restart and controlled upgrades | Pinned source, reproducible build, active read-only mount, Management Center HTTP 200, and successful later rollout | PASS |
| No unauthorized restart occurs during preparation | Image unchanged, root HTTP 200, `RestartCount=0`, no active static mount | PASS |

## Knowledge handoff

- Flow: the quota card resolves its normalized `authIndex`, opens the existing confirmation modal, posts only `{ auth_index }`, then refreshes the credential list and selected quota in parallel.
- Result handling: reset failure stops before readback and reports an error. A successful reset with a failed status or quota refresh reports a warning because the local state was already cleared.
- Separation: provider-side Codex `Reset quota` still consumes a manual provider reset. `Clear local block` uses the local management endpoint and its own in-flight state.
- Persistence: `management-center/UPSTREAM.md` pins the exact source. `scripts/build-management-center.sh` runs all checks on Bun `1.3.14` and atomically replaces the staged single-file asset.
- Runtime: Compose will mount `runtime/static` read-only and `MANAGEMENT_STATIC_PATH` selects that file. `disable-auto-update-panel` prevents the background updater from replacing it.
- Diagnosis: first check the button's credential has `auth_index`, then inspect `/reset-quota`, the warning/error notification, the refreshed auth-file status, and the quota adapter response. A repeated upstream `429` can legitimately restore the block.
- Safe updates: update from an exact Management Center commit, compare against the pinned snapshot, reapply this narrow feature, run the build script, and recreate only through the detached restart runbook.

## Closure

Closed on 2026-09-09. Source, tests, build, active mount, runtime readiness, and action separation have evidence. The user confirmed the feature is acceptable and removed the remaining browser scenario matrix from the closure gate. A future regression can reopen the plan.
