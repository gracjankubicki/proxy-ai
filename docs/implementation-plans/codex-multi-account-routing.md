---
kind: implementation-plan
id: codex-multi-account-routing
status: done
target_state: project-state/targets/codex-multi-account-routing.md
created: 2026-08-27
updated: 2026-09-09
---

# Plan: Codex multi-account routing

## Goal

Use both existing Codex subscriptions concurrently across separate chats, retain chat-to-account affinity, and provide explicit account selection through email-labelled Sol, Terra, and Luna entries.

## Scope

- change the Codex credential selector from fill-first to round-robin while keeping one-hour session affinity;
- assign stable neutral prefixes to the two existing OAuth records without exposing their tokens or changing login state;
- keep unprefixed models as the automatic pool and expose strict prefixed models for each account;
- add six local Codex catalog entries with email-based display names for Sol, Terra, and Luna;
- verify routing, continuation affinity, strict account selection, failover boundaries, hot reload, and unchanged non-Codex providers.

## Recommended implementation path

1. Capture sanitized pre-change evidence: two active Codex OAuth records, current routing, model list, catalog entries, container image, restart count, and recoverable backups.
2. Assign neutral prefixes `codex-1` and `codex-2` to the two OAuth records. Use the existing distinct OAuth emails only for local catalog display names and never write tokens or emails into tracked documentation or logs.
3. Change routing to `round-robin` with the existing `session-affinity: true` and `session-affinity-ttl: 1h`. Keep `force-model-prefix: false` so standard models use the shared pool while prefixed models remain available for explicit routing.
4. Let the auth/config watchers reload the changes. Do not recreate or restart `cliproxyapi-local`.
5. Clone the existing Sol, Terra, and Luna catalog metadata into six account-specific slugs and label each entry with the matching local OAuth email. Keep the standard entries unchanged.
6. Verify JSON/YAML validity, exact model inventory, no duplicate slugs, Codex catalog resolution, provider isolation, and sanitized selected-auth evidence for automatic and explicit sessions.
7. Perform self-review, update the requirement-to-evidence matrix, and leave the plan open if the running Codex App still requires a user-controlled restart to refresh its selector.

## Task checklist

- [x] Capture sanitized pre-change runtime, auth, routing, and catalog evidence.
- [x] Create recoverable backups of the two OAuth records, runtime config, and Codex model catalog.
- [x] Add stable neutral prefixes to both Codex OAuth records without changing credentials.
- [x] Switch routing to round-robin and preserve one-hour session affinity.
- [x] Confirm hot reload with no container restart and no restart-count increase.
- [x] Add six email-labelled Sol/Terra/Luna entries to the Codex catalog.
- [x] Verify automatic distribution and continuation affinity using independent session identities.
- [x] Verify each strict model entry selects only its matching account and does not silently fail over.
- [x] Verify OpenRouter, Claude, plugins, loopback binding, and existing base model entries are unchanged.
- [x] Complete self-review, evidence matrix, and knowledge handoff.
- [x] Confirm the account-specific entries in the Codex App. The user confirmed the desktop behavior is correct on 2026-09-09.

## Expected files and state

- `runtime/config.yaml` for the routing strategy only;
- two existing ignored OAuth JSON records under `runtime/auth/` for neutral prefixes only;
- `~/.codex/model_catalog.json` for six local selector entries;
- this plan and its linked Target State.

No core source change, plugin change, new repository, worktree, image build, or container recreate is expected.

## Tests and verification

- parse the modified YAML and all modified JSON records;
- authenticated `GET /v1/models` contains standard and all six prefixed models;
- `codex debug models` resolves the six catalog entries with the inherited capabilities and reasoning levels;
- two distinct standard-model sessions select different sanitized auth indexes, and their second turns retain the same indexes;
- each prefixed session selects its matching sanitized auth index;
- focused unavailable-account selector tests prove standard-pool failover, while prefixed registry isolation plus active strict-route smokes prove that account-specific entries cannot select the other account;
- container image, health, restart count, restart policy, plugin status, and loopback-only bindings remain unchanged.

## Risks

- The Codex App may cache the model catalog until a user-controlled full restart; the proxy and container must not be restarted to refresh the selector.
- Editing OAuth JSON must preserve every unknown field and secret byte except the added prefix. Structural rewrites require exact backups and sanitized before/after comparison.
- A missing or unstable Codex session identity would reduce affinity to a fallback hash. Verification must use the real Codex session metadata path.
- Strict prefixed entries intentionally do not borrow the other subscription when their selected account is unavailable.

## Blocking questions

None. The user accepted hybrid routing, strict account-specific entries, Sol/Terra/Luna coverage, and email-based local display names.

## Decisions and deviations

- 2026-08-27: The user accepted all recommended routing decisions with `wszystko jak rekomendujesz` and requested clearer account names. OAuth emails will be used only in local model display names; technical route prefixes remain neutral.
- 2026-08-27: The user authorized implementation with `wdrazaj`; runtime and OAuth mutation remained gated until the formal plan was accepted.
- 2026-08-27: The user accepted this plan with `akceptuje plan, wdrazaj`.
- 2026-08-27: A live account-disable failover probe was replaced with focused selector tests plus active strict-route and automatic-route smokes. Temporarily disabling an OAuth record could interrupt unrelated working chats; the replacement proves the same routing boundaries without changing account availability.
- 2026-08-27: `codex-1` and `codex-2` are assigned deterministically by sorting the two distinct OAuth emails. Emails appear only in local catalog display names and are omitted from tracked evidence.
- 2026-08-27: Computer Use refused access to `com.openai.codex` by policy. `codex debug models` resolved all six entries, but visual confirmation was still open at that stage. The user closed it on 2026-09-09.

## Requirement-to-evidence matrix

| Requirement | Evidence | Status |
|---|---|---|
| Standard Sol/Terra/Luna chats use both accounts and remain sticky | Two independent Luna sessions selected `codex-1` and `codex-2`; each repeated request produced an affinity hit on the same account | done |
| Email-labelled variants select the intended account | `/v1/models` exposes six prefixed IDs; `codex debug models` resolves the entries; active strict routes selected the matching accounts; the user confirmed the desktop behavior on 2026-09-09 | done |
| Automatic failover remains available and strict variants do not switch | Focused round-robin, affinity failover, distribution, and prefixed-route tests passed; active strict requests selected only their matching model shard | done |
| OpenRouter, Claude, plugins, and container state remain unchanged | Structural diff shows only routing strategy, OAuth prefixes, and six catalog entries changed; three plugins remain enabled/effective/registered; root, management, and models return 200; loopback bindings, image, policy, and restart count are unchanged | done |

## Knowledge handoff

- Flow: standard Sol/Terra/Luna IDs use the shared two-account pool; `codex-1/...` and `codex-2/...` IDs select the single OAuth record carrying that prefix; the proxy strips the prefix before the upstream request.
- Key state: `runtime/config.yaml` controls round-robin plus one-hour affinity, ignored OAuth JSON records hold the neutral prefixes, and `~/.codex/model_catalog.json` controls the six local display names.
- Invariants: affinity is scoped by provider, session identity, and model. A model switch inside one chat can create a new account binding; continuation on the same model stays pinned unless that account becomes unavailable.
- Backups: `runtime/backups/20260827-codex-multi-account/` contains mode-600 copies of the original config, both OAuth records, and the original model catalog.
- Diagnostics: check `/v1/models` for all nine standard/prefixed Sol/Terra/Luna IDs, inspect sanitized `session-affinity` routing logs, then check container restart count and plugin effective state.
- Safe extension: add another account by assigning a unique neutral prefix and cloning only the desired catalog entries. Never duplicate or expose OAuth token fields, and keep `force-model-prefix: false` while the automatic shared pool is required.

## Closure

Closed on 2026-09-09. Routing, affinity, strict account selection, failover boundaries, catalog entries, and surrounding runtime behavior have technical evidence. The user supplied the remaining desktop confirmation.
