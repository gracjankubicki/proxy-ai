---
kind: implementation-plan
id: codex-1-gpt-6-astra
status: done
target_state: project-state/targets/codex-1-gpt-6-astra.md
created: 2026-09-04
updated: 2026-09-09
---

# Plan: GPT-6 Astra for the first Codex account

> Scope annex, 2026-09-04: the user expanded Astra to both eligible OAuth
> accounts. The current implementation and evidence are maintained in
> [cliproxyapi-v7.2.149-context-windows.md](cliproxyapi-v7.2.149-context-windows.md).
> The historical first-account steps below remain as evidence of the initial
> phase and no longer define the final account scope.

## Goal

Expose GPT-6 Astra as one durable, account-specific Codex route backed only by the subscription that currently advertises access, and make it selectable with the accepted reasoning levels.

## Scope

- add Astra as a local Codex built-in that survives remote model-catalog refreshes;
- support a model-level prefix requirement so Astra is never registered under an unprefixed shared ID;
- exclude Astra from the second OAuth account while preserving every existing credential field;
- add one email-labelled `codex-1/gpt-6-astra` entry to the local Codex catalog;
- run focused and regression tests, build a candidate image, and stop before container activation;
- after separate restart authorization, verify discovery, strict routing, reasoning levels, tool use, and unchanged surrounding behavior.

## Recommended implementation path

1. Capture the current core diff, sanitized runtime/account structure, catalog state, container identity, and recoverable backups. Preserve all existing tracked and untracked work.
2. Add a generic internal model flag for entries that must only be exposed through an OAuth account prefix. Update prefix expansion so ordinary models retain their current shared-plus-prefixed behavior while flagged models produce only the prefixed ID.
3. Add a hard-coded Codex Astra definition through the existing built-in overlay, with context `1050000`, input `922000`, output `128000`, and reasoning levels `low`, `medium`, `high`, `xhigh`, `max`, and `ultra`. Do not depend on `--local-model` or edit the remote updater policy.
4. Add focused registry and prefix-expansion tests proving that remote catalog replacement cannot remove Astra and that no unprefixed Astra route is generated.
5. Add `gpt-6-astra` to the second account's existing per-account exclusions, leaving the first account eligible. Verify the OAuth JSON diff structurally without printing secret values.
6. Clone the closest current account-specific Codex catalog entry into `codex-1/gpt-6-astra`, changing only Astra-specific identity, limits, display text, priority, and accepted reasoning metadata.
7. Run JSON validation, targeted Go tests, the required server build, `git diff --check`, and checks that the pre-existing dirty diff was preserved. Build and inspect a versioned candidate image without touching the active container.
8. Stop at the restart gate. After separate authorization, activate with the detached restart procedure, verify exactly one Astra ID, run each reasoning level plus one tool-call smoke, and confirm the selected sanitized auth route is `codex-1`.

## Task checklist

- [x] Capture sanitized pre-change evidence and recoverable backups.
- [x] Implement durable Astra metadata and model-level strict-prefix behavior.
- [x] Add focused registry and prefix-routing regression tests.
- [x] Exclude Astra from the second OAuth account without changing credentials.
- [x] Add the single Astra Codex catalog entry.
- [x] Validate files, run focused tests, required build, and self-review.
- [x] Build and inspect a candidate image without restarting the container.
- [x] Obtain separate authorization for runtime activation through the superseding `v7.2.151` plan.
- [x] Verify live discovery, strict account routing, all reasoning levels, and tool use through the superseding two-account Astra rollout and the user's live validation.
- [x] Verify existing models, plugins, bindings, restart policy, and rollback state through the superseding plan.
- [x] Complete the requirement evidence matrix and knowledge handoff in the superseding plan.

## Expected files and state

- `core/internal/registry/model_registry.go` and `core/internal/registry/model_definitions.go` for durable model metadata and the internal strict-prefix marker;
- focused tests under `core/internal/registry` and `core/sdk/cliproxy`;
- the second ignored OAuth record under `runtime/auth/` for one added exclusion only;
- `~/.codex/model_catalog.json` for one selector entry;
- `runtime/docker-compose.yml` only for the candidate version after successful verification;
- `scripts/recreate-proxy.sh` for the candidate image default used after authorization;
- `README.md` for the staged-versus-active runtime status;
- this plan and its linked Target State for decisions and evidence.

No repository, branch, worktree, credential rotation, shared Astra alias, second-account Astra alias, or active-container restart is allowed in the implementation phase.

## Tests and verification

- focused unit tests for `WithCodexBuiltins` and prefix-only model expansion;
- existing Codex model registration, prefix routing, model updater, and catalog tests;
- JSON parsing and uniqueness checks for the OAuth record and Codex model catalog;
- required `go build -o <temporary-output> ./cmd/server`, `git diff --check`, and formatting verification limited to changed Go files;
- candidate image inspection and isolated readiness check without binding the active ports;
- after restart authorization: authenticated `/v1/models`, `codex debug models`, six live reasoning-level requests, one required function call, and sanitized selected-account evidence;
- compare active plugins, non-Astra model inventory, loopback bindings, restart policy/count, and rollback image before and after activation.

## Risks

- The core checkout already contains a broad local diff, including `models.json`. Astra changes must avoid rewriting that file and must preserve the complete pre-existing path inventory.
- The second-account exclusion lives in an OAuth record containing secrets. Backups and verification must compare structure and hashes without emitting credentials.
- The running Codex App may cache the selector until the app is reopened; this is separate from restarting the proxy.
- A live request can still fail because of upstream capacity or account quota even when local registration and strict routing are correct.
- Stopping this proxy can terminate the active Codex task, so activation must remain behind a separate restart gate and use the established detached procedure.

## Blocking questions

None for implementation and candidate preparation. Runtime activation requires a separate explicit restart authorization.

## Decisions and deviations

- 2026-09-04: The user accepted one selector entry named `GPT-6 Astra [Codex account 1]`, strict `codex-1` routing, no shared or `codex-2` Astra route, and reasoning levels through `ultra`.
- 2026-09-04: A local built-in overlay is recommended over `--local-model`; it keeps remote updates enabled while preventing a refresh from deleting Astra.
- 2026-09-04: `oauth-model-alias` is not used to invent Astra because it only transforms models already present in an account's registered model list.
- 2026-09-04: The selector entry is based on the live Astra definition returned by the first account's Codex backend. Local overrides are limited to the account-specific slug, accepted display label, route description, priority, 128000 output limit, and existing app/plugin instruction integration.
- 2026-09-04: Self-review found that prefix stripping makes execution-time capability lookup use `gpt-6-astra`. `LookupStaticModelInfo` now includes Codex built-ins, with a RED-to-GREEN regression test, so reasoning validation sees Astra after routing.
- 2026-09-04: The detached recreate script's default image was advanced to the Astra candidate; otherwise a later authorized restart would have selected the previous image despite the Compose pin.
- 2026-09-04: The active watcher normalized the per-account exclusion key from legacy `excluded-models` to canonical `excluded_models` while retaining `gpt-6-astra`. The final isolated candidate check used and accepted the canonical record.
- 2026-09-04: The user accepted the second strict Astra route after both OAuth backends advertised access. The `cliproxyapi-v7.2.149-context-windows` plan supersedes this plan's single-account constraint.

## Requirement-to-evidence matrix

| Requirement | Evidence | Status |
|---|---|---|
| One visible Astra selector entry | Unique local catalog entry; `codex debug models` resolves the accepted slug, label, visibility, and tool mode | PASS |
| Only `codex-1/gpt-6-astra` is routable | Focused account-registration test and isolated candidate `/v1/models`: account 1 = 1, shared = 0, account 2 = 0 | PASS |
| Six accepted reasoning levels | The completed `v7.2.151` plan verifies both Astra entries with `low`, `medium`, `high`, `xhigh`, `max`, and `ultra` | PASS |
| Tool-capable live request completes | User-reported live validation recorded in the completed two-account Astra rollout | PASS |
| Existing proxy behavior remains unchanged | Full tests, active runtime readback, plugin checks, loopback bindings, and rollback evidence in the completed `v7.2.151` plan | PASS |

## Verification

- RED-to-GREEN tests cover prefix-only expansion with and without a credential prefix, durable Astra built-in replacement, static capability lookup, and two-account OAuth registration with a second-account exclusion.
- Final `go test ./... -count=1`: PASS for every core package.
- Required server build, `gofmt`, `git diff --check`, JSON uniqueness checks, Compose validation, and recreate script syntax: PASS.
- Candidate image: `cliproxyapi-local:v7.2.145-claude-replay-plugin-astra`, ID `sha256:bffc5418e9dc0a210373b6dc91c167c67a5d646ab58e8c1a3ff0bec8d36a5d8e`.
- Isolated candidate readiness and authenticated model inventory: PASS with exactly `codex-1/gpt-6-astra` and no shared or second-account Astra route.
- Active container remained running on `sha256:200718b2...`, `RestartCount=0`, `unless-stopped`; no activation occurred.

## Knowledge handoff

- Flow: the remote catalog remains enabled, then `WithCodexBuiltins` upserts Astra; account exclusions remove it from `codex-2`; prefix expansion exposes it only as `codex-1/gpt-6-astra`; the executor strips the prefix before calling OpenAI.
- Key logic: Astra metadata and its prefix requirement live in the registry; `applyModelPrefixes` owns the invariant that a prefix-required model is hidden without a credential prefix and never receives a shared alias.
- Decisions and invariants: only the first subscription advertises Astra locally; ordinary Codex models retain shared and account-specific routes; OAuth tokens and login state are unchanged.
- Diagnostics: check `codex debug models`, then authenticated `/v1/models`; seeing a shared or `codex-2` Astra ID is a registration regression, while an upstream error with only the correct ID points to account access, quota, or capacity.
- Safe extension: when the second account gains verified access, remove its per-account exclusion only after deciding whether a second selector route belongs in Target State; do not relax the model-level prefix requirement.
- Current state: the superseding `v7.2.151` candidate is active and both strict Astra routes are verified. This historical single-account plan no longer defines the final account scope.

## Closure

Closed on 2026-09-09. The accepted scope annex moved Astra to both accounts, and `cliproxyapi-v7.2.149-context-windows.md` contains the final implementation and evidence. This plan remains as history of the first-account phase.
