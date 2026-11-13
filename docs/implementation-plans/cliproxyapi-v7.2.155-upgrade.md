---
kind: implementation-plan
id: cliproxyapi-v7.2.155-upgrade
status: done
target_state: project-state/targets/cliproxyapi-v7.2.155-upgrade.md
created: 2026-09-09
updated: 2026-09-10
revision: 16
base_release: v7.2.151 (5208aec703b5ce7e3445f6e9d91cc13b3e78003a)
target_release: v7.2.155 (7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974)
upstream_delta: 61 commits / 198 files
local_core_delta: 32 tracked paths / 6 untracked paths
current_core_delta: 33 tracked paths / 6 untracked paths
---

# Plan: upgrade the local CLIProxyAPI to v7.2.155

## Goal and acceptance boundary

Move the existing detached `core/` checkout from the exact upstream
`v7.2.151` tag to the exact upstream `v7.2.155` tag, then restore and
semantically merge the complete local patch, plugin seam, custom Management
Center, runtime configuration, model catalog, candidate image, and rollout
runbook. The result must satisfy the approved Target State at
`project-state/targets/cliproxyapi-v7.2.155-upgrade.md`.

The user accepted the Target State and realization on 2026-09-09, including
following the upstream removal of `gpt-5.4` and `gpt-5.4-mini` when the active
`v7.2.155` catalog no longer advertises them. This plan is the technical
contract for implementation; it is not authorization to activate the runtime
from the current Codex session.

Runtime activation remains a separate explicit gate. The implementation must
prepare a candidate and rollback, stop for review, and only later use the
detached one-shot recreate procedure after a restart-window authorization.

## Scope and hard boundaries

In scope:

- the existing detached upstream checkout under `core/`;
- the complete tracked and untracked local core patch;
- the `plugins/claude-responses-replay` source and Linux ARM64 artifact;
- the existing custom `management-center` source archive and built static
  asset;
- `runtime/docker-compose.yml`, non-secret runtime configuration, the local
  model catalog, candidate/rollback image tags, and the scripts that encode
  the rollout contract;
- a new candidate-only helper `scripts/test-candidate-smoke.sh`, which owns
  the disposable smoke lifecycle and never mounts active runtime state;
- a candidate-only plugin bundle under
  `runtime/candidates/v7.2.155/<candidate-id>/plugins/linux/arm64/` with an
  allowlisted three-plugin ID-to-filename map and manifest, consumed by the
  activation inputs of `scripts/recreate-proxy.sh`;
- source, focused, full, plugin, panel, configuration, candidate-image, and
  isolated-smoke evidence;
- a later controlled activation and runtime readback only after the separate
  authorization described above.

Out of scope:

- creating a branch, repository, or Git worktree;
- changing OAuth records, tokens, API keys, management keys, or login state;
- exposing the proxy beyond its existing loopback bindings;
- adding providers or changing provider policy unrelated to the release;
- deleting old images, rollback tags, backups, replay state, logs, or cache
  during preparation; the explicit v7.2.151 rollback tag and plugin snapshot
  required below are retained through the observation window;
- copying or publishing the existing `runtime/backups/20260904-*` material;
  it is sensitive/unsanitized recovery material and is not an evidence bundle;
- running `docker compose up`, `restart`, `stop`, or `down` during candidate
  preparation;
- a fresh live Claude tool-loop as a closure requirement. The approved Target
  State explicitly excludes that gate; any provider-limit observation remains
  an open operational observation rather than a fabricated source PASS.

The parent directory is intentionally not a Git repository. `core/` is the
only upstream Git checkout. `management-center/`, `plugins/`, `runtime/`, and
the scripts are workspace-owned artifacts and must be inventoried and backed
up separately; they must not be treated as one commit or silently discarded.

## Evidence at intake

The following facts were read from the current workspace and upstream release
sources. They are baseline evidence, not proof of the future implementation.

| Area | Current evidence |
|---|---|
| Source base | `core/` is detached at tag `v7.2.151`, commit `5208aec703b5ce7e3445f6e9d91cc13b3e78003a`. |
| Local core patch | `git -C core status --short` reports 32 modified tracked paths and 6 untracked paths; the tracked diff is 1,265 insertions and 99 deletions. |
| Upstream release | `git ls-remote` resolves `v7.2.155` to `7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974`; the GitHub compare endpoint `v7.2.151...v7.2.155` reports exactly 61 commits and 198 files. |
| Known overlap | Comparing the eight local/upstream path sets yields exactly eight tracked overlaps, listed below; no local untracked path is in the upstream file set. |
| Active runtime | Read-only Docker inspect: `cliproxyapi-local` is `running`, `RestartCount=0`, `unless-stopped`, image `sha256:0bd2d24ee083989c214a89b1a0c0c6919f3acc657be6ce428e6dce00216e3364`, config image `cliproxyapi-local:v7.2.151-claude-replay-plugin-astra`. |
| Runtime safety | Published ports are bound to `127.0.0.1`/`::1`; config, auth, logs, plugins, and static panel mounts all point into `/Users/taqie/code/proxy-ai/runtime`. |
| Runtime plugins | `runtime/config.yaml` enables `claude-responses-replay`, `cpa-apply-patch`, and `codex-token-usage`; replay source declares plugin version `0.2.0`. Secret values were not copied into this plan. |
| Panel | `management-center/UPSTREAM.md` pins the source archive to commit `d249ff008e0bc2803deb23fb3e2c62418a1e8d17` / release `v1.22.9`; the local `Clear local block` change is part of the preserved source. |
| Model catalog | `/Users/taqie/.codex/model_catalog.json` currently contains 28 entries, including `gpt-5.4`, `gpt-5.4-mini`, both prefixed Astra entries, and the OpenRouter aliases. Preparation may only produce a staged diff; the canonical catalog decision is deferred to an authorized active `/v1/models` readback using real accounts. |
| Existing recovery | `runtime/backups/20260904-cliproxyapi-v7.2.151-final-candidate/` is sensitive/unsanitized legacy recovery material. It must not be copied, published, attached, or treated as a sanitized evidence bundle; implementation must make a fresh allowlisted pre-switch manifest that excludes OAuth/auth material. |

## Resulting flow

The implementation keeps this flow intact while changing only the source
release and the release-dependent artifacts:

```text
Codex/OpenAI request
  -> model registry, account prefix and session-affinity selection
  -> provider executor
  -> Claude Responses request translator / Kimi Responses translator
  -> replay prepare (only for the matching Claude OAuth route)
  -> upstream request
  -> raw response observation and Claude Responses response translation
  -> replay completion and downstream response
```

The plugin host remains the contract boundary. Registration advertises the
current upstream RPC schema 6, while the local reasoning-replay capability
remains available from schema 5 onward. Management JSON uses raw response
bodies only for schema 6 or newer; legacy schema versions retain HTML escaping.
The host must route replay observations and completion only to the plugin that
handled the corresponding prepare call.

The model flow remains:

```text
runtime/config.yaml + OAuth model metadata
  -> internal/registry and sdk/cliproxy model prefix policy
  -> /v1/models and Codex client model catalog
  -> account-specific routes, including exactly two Astra entries
```

During candidate preparation, the panel and model catalog stop at staged
artifacts/diffs. The active panel swap and canonical catalog decision happen
only after the separately authorized activation and authenticated real-account
readbacks.

The rollout flow remains:

```text
archive and inventory -> exact tag -> semantic merge -> focused tests
  -> full tests/builds -> staged plugin/panel -> candidate image
  -> explicit rollback tag/plugin snapshot -> isolated candidate smoke
  -> separate restart authorization -> detached recreate
  -> runtime readback -> retained rollback through observation
```

## Upstream delta to carry in full

The upgrade is a full exact-tag move, not a hand-picked cherry-pick. All 61
commits and all 198 upstream paths between the two tags must remain reachable
in the resulting detached checkout. The following groups identify the
behavioral areas that require focused review and evidence:

| Upstream area | Release changes to retain | Concrete modules and proof |
|---|---|---|
| Model/catalog policy | Remove upstream `gpt-5.4` and `gpt-5.4-mini` definitions (`31ec4362`); keep any unrelated catalog changes. | `internal/registry/models/codex_client_models.json`, `internal/registry/models/models.json`, `internal/client/codex/models`, `sdk/cliproxy/service_models.go`; compare model inventory and account routes. |
| Claude request/response path | Structured-output instructions, normalized Responses tool-call outputs, Codex `agent_message` normalization, tool-result alignment, sequential content-block handling, helper IDs/transport, default function parameters, Codex reasoning-token mapping, and measured Claude 2.1.258 behavior. | `internal/translator/claude/openai/responses/`, `internal/translator/claude/openai/chat-completions/`, `internal/translator/common/claude_messages.go`, `internal/translator/common/claude_system.go`, `internal/translator/common/responses.go`, `internal/runtime/executor/claude_*`; run upstream and local translator/executor regressions together. |
| Codex and multi-agent | Dotted collaboration tool names, tool-schema union simplification, incomplete-response detection, strict-default handling, custom tool namespace recovery, invalid-name sanitization, bootstrap retryable errors, service-tier/cache-write propagation, and WebSocket/sideband updates. | `internal/client/codex/live/`, `internal/client/codex/optimize-multi-agent-v2/`, `internal/runtime/executor/codex_*`, `internal/runtime/executor/helps/codex_*`, `internal/translator/codex/`, `internal/translator/openai/openai/responses/`; run focused tool-schema, namespace, retry, WebSocket, and request/response tests. |
| Kimi/OpenRouter | Native OpenAI Responses support for Kimi (`d4146bde`) and its transport/executor tests. | `internal/runtime/executor/kimi_executor.go`, `internal/runtime/executor/helps/kimi_responses.go`, their tests, plus the local Kimi tool-link normalizer in `openai_compat_executor.go`; prove Responses and Chat/stream link behavior separately. |
| Plugin ABI and host | Outbound HTTP wire profile, raw JSON management responses at schema 6, host callback/HTTP bridge changes, and plugin-store lifecycle/rate-limit/network-scope fixes. | `sdk/pluginabi/`, `sdk/pluginapi/`, `internal/pluginhost/`, `internal/api/handlers/management/`, `internal/pluginstore/`, `internal/homeplugins/`, `internal/redisqueue/`; preserve replay capability and test schema 5/6 compatibility. |
| Antigravity/Gemini/xAI | Antigravity compaction/capsule/transport lifecycle, Gemini content/response ordering and trailing signatures, xAI compaction fallback and WebSocket behavior. | `internal/runtime/executor/antigravity_*`, `internal/runtime/executor/helps/antigravity_compaction.go`, `internal/runtime/executor/gemini_*`, `internal/translator/antigravity/`, `internal/translator/gemini/`, `internal/translator/openai/claude/`; run the target package suites and keep local Claude/Kimi tests isolated from them. |
| Auth/session/usage/watcher | Targeted scheduler updates, quota cooldown monotonicity, bounded refresh waits, canonical UUIDv8 session hierarchy, usage parent/session propagation, concurrent snapshot handling, and health-probe logging. | `sdk/cliproxy/auth/`, `sdk/cliproxy/session/`, `sdk/cliproxy/usage/`, `internal/watcher/`, `internal/logging/`; verify round-robin, affinity, cooldown, refresh, and session metadata without changing OAuth records. |
| HTTP/WS/config surface | Ordered HTTP connection behavior, health logging, config clone/diff snapshots, WS terminal delivery, and API/management route changes. | `internal/httpwire/`, `internal/wsrelay/`, `internal/config/`, `internal/api/`, `internal/logging/`, `config.example.yaml`; run relevant package tests and compose validation. |

The complete upstream comparison must be recorded during implementation with
the exact source refs and a machine-readable file/commit count. A focused list
of release subjects is available from the pinned release source:
`https://github.com/router-for-me/CLIProxyAPI/releases/tag/v7.2.155`.

## Local patch inventory and ownership

Before changing `core/`, the implementer must preserve the following exact
path inventory. The prior backup is not a substitute for comparing the live
working tree immediately before the tag switch.

### Tracked local paths (32)

```text
internal/client/codex/models/models.go
internal/client/codex/models/models_test.go
internal/pluginhost/host.go
internal/pluginhost/rpc_client.go
internal/pluginhost/rpc_schema.go
internal/pluginhost/rpc_schema_test.go
internal/pluginhost/test_helpers_test.go
internal/registry/model_definitions.go
internal/registry/model_definitions_test.go
internal/registry/model_registry.go
internal/registry/models/models.json
internal/runtime/executor/claude_executor.go
internal/runtime/executor/claude_executor_execute.go
internal/runtime/executor/claude_executor_stream.go
internal/runtime/executor/openai_compat_executor.go
internal/thinking/validate.go
internal/translator/claude/openai/responses/claude_openai-responses_interleaved_search_test.go
internal/translator/claude/openai/responses/claude_openai-responses_reasoning_order_test.go
internal/translator/claude/openai/responses/claude_openai-responses_request.go
internal/translator/claude/openai/responses/claude_openai-responses_request_test.go
internal/translator/claude/openai/responses/claude_openai-responses_response.go
internal/translator/claude/openai/responses/claude_openai-responses_response_test.go
internal/translator/claude/openai/responses/claude_openai-responses_server_tool_test.go
sdk/cliproxy/executor/types.go
sdk/cliproxy/executor/types_test.go
sdk/cliproxy/service_codex_models_test.go
sdk/cliproxy/service_executors.go
sdk/cliproxy/service_models.go
sdk/pluginabi/types.go
sdk/pluginabi/types_test.go
sdk/pluginapi/types.go
sdk/pluginapi/types_test.go
```

### Untracked local paths (6)

```text
internal/pluginhost/adapters_reasoning_replay.go
internal/pluginhost/adapters_reasoning_replay_test.go
internal/runtime/executor/claude_reasoning_replay_plugin.go
internal/runtime/executor/claude_reasoning_replay_plugin_test.go
internal/runtime/executor/openai_compat_executor_kimi_tool_links_test.go
sdk/cliproxy/service_model_prefixes_test.go
```

Ownership for implementation is intentionally split:

| Owner | Files/artifacts | Required invariant |
|---|---|---|
| Core source | `core/` and its complete local diff | Exact upstream tag plus every local behavior; no local path silently lost. |
| Replay seam | Local pluginhost/executor/SDK additions and `plugins/claude-responses-replay/` | Exact signed replay, provider/session/auth/model isolation, fail-closed miss, late-cancel outcome, and no secret-bearing diagnostics. |
| Model/routing | Registry, Codex model client/service, runtime non-secret config, staged and canonical `/Users/taqie/.codex/model_catalog.json` | Round-robin and affinity remain; exactly `codex-1/gpt-6-astra` and `codex-2/gpt-6-astra`, no shared Astra route; retired GPT-5.4 entries are removed only after authorized active real-account `/v1/models` readback. |
| Panel | `management-center/`, `management-center/UPSTREAM.md`, candidate static staging/manifests, `runtime/static/management.html`, explicit panel backup | Preserve pinned v1.22.9 source and `Clear local block`; verify/build only into candidate staging before activation; the activation wrapper backs up, atomically swaps, reads back, and restores active `management.html` on every post-swap failure. |
| Runtime/rollout | `runtime/docker-compose.yml`, candidate plugin/rollback directories and manifests, `scripts/build-plugin.sh`, `scripts/build-management-center.sh`, `scripts/test-candidate-smoke.sh`, `scripts/recreate-proxy.sh`, `scripts/test-recreate-proxy.sh` | Candidate and rollback are explicit; exact three-plugin ID-to-filename manifests, `.so.next` replay input, `CLIPROXY_ROLLBACK_IMAGE`/snapshot/manifest, and panel paths are wired through smoke, restore, and harness; activation is detached and separately authorized; loopback and mounts remain unchanged. |

## The eight known overlaps

These are the only paths present in both the current local tracked diff and
the upstream `v7.2.151...v7.2.155` file set. They require semantic merging,
not blind patch application:

| Path | Local behavior to retain | Upstream behavior to add | Merge and proof |
|---|---|---|---|
| `internal/registry/model_definitions_test.go` | Astra fallback, native metadata, six reasoning levels, and exclusion from Codex Free tests. | Release catalog/model-definition expectations, including removed GPT-5.4 family. | Keep both assertions; update only expected upstream inventory and prove `LookupStaticModelInfo("gpt-6-astra")`, prefix requirement, and absence of retired models. |
| `internal/registry/models/models.json` | Local Astra metadata adjustment (`zero_allowed`/adaptive policy). | Upstream model catalog removals/updates. | Reconcile JSON by model identity; do not overwrite Astra metadata with an older snapshot; validate JSON and registry output. |
| `internal/runtime/executor/openai_compat_executor.go` | Strictly scoped OpenRouter Kimi tool-message name/link normalization in both `Execute` and `ExecuteStream`, with no guessing of unknown IDs. | Kimi Responses route and any upstream OpenAI-compat transport changes. | Retain the scoped helper after the upstream path; test Kimi Chat/stream, Responses, negative provider/model scope, repeated IDs, and unknown IDs. |
| `internal/translator/claude/openai/responses/claude_openai-responses_request.go` | Exact replay-compatible reasoning handling, no synthesis from summaries, compaction preservation, Fable text-only prefill removal, and local tool/reasoning ordering. | Large request-conversion refactor, `NormalizeResponsesToolCallOutputs`, structured-output system instructions, namespace/call-ID handling, and `normalizeCodexAgentMessages` for Codex multi-agent v2. | Start from the upstream target file and reintroduce local semantics at the new seams. Never choose one file wholesale. Test agent messages, structured output, tool outputs, compaction, signed/redacted thinking, Fable prefill, and replay round trips. |
| `internal/translator/claude/openai/responses/claude_openai-responses_request_test.go` | Local regression tests that summaries do not rebuild signed thinking, compaction survives, and replay/ordering behavior remains safe. | Upstream tests for structured output, normalized tool results, namespace tools, and agent messages. | Keep and extend both suites; retain explicit RED-before/GREEN-after evidence for any changed invariant. |
| `sdk/pluginabi/types.go` | RPC schema 5, `SchemaVersionReasoningReplay=5`, and the three `reasoning_replay.*` method names. | Current `SchemaVersion=6` and `SchemaVersionRawManagementResponse=6`. | Set current schema to 6, keep the replay threshold at 5, keep all replay methods, and update compatibility comments/tests. |
| `sdk/pluginabi/types_test.go` | Stable replay method and schema-5 threshold assertions. | Schema-6/raw-management contract. | Assert `SchemaVersion==6`, `SchemaVersionReasoningReplay==5`, `SchemaVersionRawManagementResponse==6`, and all method strings. |
| `sdk/pluginapi/types.go` | Replay capability/host interfaces and request/observation/completion payloads. | `HTTPWireProfile`, `HTTPRequest.WireProfile`, raw management response contract comments, and session hierarchy fields. | Preserve replay types while adding all upstream fields; use compile-time and JSON/RPC round-trip tests. |

`internal/translator/claude/openai/responses/claude_openai-responses_response.go`
is not in the eight textual upstream overlaps, but it owns local compaction
stream/non-stream behavior. It must still be reviewed against the target
request/response state machine, especially block ordering, `message_stop`,
incomplete status, and replay carrier handling.

## Detailed implementation sequence

### 0. Freeze and recoverability gate

1. Record sanitized source metadata: current detached HEAD/tag, `git status`,
   tracked diff checksum/size, untracked code-path list/archive, and an
   allowlisted inventory of workspace artifacts outside `core/`. Never print
   auth files, management keys, API keys, OAuth JSON, replay signatures, or
   their hashes; OAuth/auth paths must not enter the new manifest at all.
2. Create a dated external safety archive from an explicit allowlist. It must
   include the content, file mode, size, and SHA-256 of all six current
   untracked core files; the tracked HEAD/unstaged/staged patches; the
   non-secret rollout scripts (`build-plugin.sh`,
   `build-management-center.sh`, `test-candidate-smoke.sh`,
   `test-recreate-proxy.sh`, and `recreate-proxy.sh`); the replay plugin
   source; the Management Center source metadata/source/static candidate
   asset; `runtime/docker-compose.yml`; the candidate and rollback plugin
   artifacts plus their manifests; candidate panel/backup assets and panel
   manifests; and the external model-catalog file. Store one machine-readable manifest entry per
   allowlisted path with `path`, `kind`, `mode`, `size`, `sha256`, and archive
   member. Read back the manifest and every content/mode/checksum to prove
   coverage. Explicitly exclude `runtime/auth/**`, OAuth/token files,
   `runtime/config.yaml` and `runtime/management-key.txt`, replay state,
   `runtime/logs/**`, `.env*`, Docker state, build caches, `node_modules`,
   `dist` except the explicitly staged static asset, and all
   `runtime/backups/20260904-*` sensitive/unsanitized material. Do not copy,
   publish, or attach any excluded item; the old backup may remain in place
   solely as local recovery material.
3. Capture read-only runtime evidence: current image ID and tag, container
   state/restart count/policy, loopback bindings, mount destinations, active
   plugin artifact checksums, static panel checksum, and rollback tag. Redact
   all secret-bearing values. Do not stop, restart, recreate, or reload the
   active container.
4. Write a sanitized structural pre-manifest for the protected runtime roots
   and files: `runtime/auth/**`, `runtime/.cli-proxy-api/**` when present,
   replay-state paths, `runtime/logs/**`, the three plugin paths/snapshot
   paths, and the active/candidate panel paths. Each record contains only the
   relative path, present/absent state, entry kind, and permission mode; it
   contains no file contents, OAuth values, replay payloads, log lines, or
   hashes of secrets. After authorized activation, write the matching
   post-manifest and compare paths/modes/presence. A natural OAuth refresh may
   add/rotate files under `runtime/auth/**`; this is the sole explicit content
   change exception and is recorded structurally without copying or exposing
   the refreshed material. Any unexpected path/mode change outside that
   exception is a stop condition.
5. Stop if the live inventory differs from the evidence above in a way that
   changes ownership or the accepted Target State. Resolve the inventory
   difference before touching `core/`.

### 1. Resolve and verify the exact source base

1. Fetch only the required upstream refs in the existing `core/` checkout;
   do not create a worktree, branch, or repository. Verify
   `v7.2.155^{commit}` equals
   `7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974` and record both human-readable
   and machine-readable compare evidence: `rev-list --count`, sorted upstream
   path list, path count, sorted local tracked path list, and sorted overlap
   list. The machine-readable record must assert `61` commits, `198` files,
   exactly the eight known overlaps, and no local untracked overlap.
2. Keep the detached-HEAD convention. Do not use a destructive reset or
   checkout before the archive and path-manifest gates pass.
3. Move the checkout to exact `v7.2.155`, restore all 32 tracked local edits
   and 6 untracked files from the verified snapshot, and compare before/after
   path sets. Any missing, extra, or unexpectedly overlapping local path is a
   stop condition.

### 2. Merge contracts before provider behavior

1. Merge the upstream SDK/plugin API additions (`HTTPWireProfile`, session and
   parent-session fields, and schema-6 management-body contract) into the
   local replay additions.
2. Make schema 6 the current RPC contract while retaining
   `SchemaVersionReasoningReplay=5` and all local replay methods/types.
   Registration must reject a plugin that declares replay on schema `<5`,
   accept schema 5 without replay capability, and enable replay on current
   schema 6. Management response encoding must escape legacy schema bodies and
   preserve raw JSON for schema 6.
3. Reconcile `internal/pluginhost/host.go`, `rpc_client.go`, `rpc_schema.go`,
   `management.go`, `http_bridge.go`, and callback adapters so upstream host
   callback/wire-profile behavior and local replay ownership/fusing coexist.
   No credential secret may enter a replay request, callback payload, or log.
4. Update the plugin compile-time contract only through the shared `core` API;
   the replay plugin must register as schema 6 while still validating the
   reasoning-replay minimum of 5. Keep native C ABI version 1 unchanged unless
   a compile-time contract test demonstrates otherwise.

### 3. Merge Claude Responses and executor semantics

1. Start the request translator from the target v7.2.155 implementation so
   the new `normalizeCodexAgentMessages`, structured-output instruction,
   normalized tool-output ordering, namespace/call-ID logic, and upstream
   conversion refactor are retained.
2. Reapply local semantics at the target seams:
   - never construct signed Claude thinking from `summary` or other
     presentation text;
   - preserve exact compatible signed/redacted carriers and local compaction
     blocks;
   - remove only text-only assistant prefill for the affected model families;
   - keep tool/reasoning ordering and no-summary-synthesis behavior;
   - preserve local interleaved/server-tool/ordering test coverage.
3. Reconcile the local executor hooks in `claude_executor.go`,
   `claude_executor_execute.go`, `claude_executor_stream.go`, and
   `claude_reasoning_replay_plugin.go` with target helper transport,
   request-ID, tool-result, and stream semantics. Replay prepare must see the
   effective upstream stream mode after payload rules; raw response observation
   must precede downstream translation; completion must use the detached
   lifecycle context and the terminal upstream outcome.
4. Keep the response translator's local compaction state machine in both
   stream and non-stream paths. `message_stop`, incomplete output, missing
   block-stop, signed reasoning carriers, and compaction content/encrypted
   fields must remain deterministic and ordered.
5. Treat any change in replay cache commit policy, session/auth/model isolation,
   controlled miss text, or late-cancel outcome as a blocking finding. A fresh
   live Claude loop is not required for closure, but the deterministic unit,
   plugin, and isolated candidate checks are required.
6. Add a concrete injected clock seam in the existing plugin/cache code before
   writing the migration fixture: define a `replayClock` function/interface
   with a production adapter calling `time.Now`, inject it through
   `newReplayRuntime` into `newReplayCache`, and use it in `cache.go` load,
   `replay.go` prepare/complete, and generation fallback instead of direct
   lifecycle `time.Now()` calls. Expose a test constructor or option that
   accepts a fixed timestamp. Then add a deterministic replay-cache
   reload/migration fixture test in the existing plugin/cache test area. Seed
   both the legacy and current fixture shapes in a temporary directory, use
   the fixed clock rather than wall-clock sleeps, reload/migrate twice, and
   compare canonical normalized JSON plus checksums. Assert TTL/identity
   migration, no secret-bearing log output, and no signed reasoning content in
   the evidence. This fixture must run without the active runtime or
   persistent replay state.

### 4. Merge model, routing, Kimi, and all remaining upstream behavior

1. Carry the upstream registry/catalog changes and remove only the models
   explicitly retired by v7.2.155. Preserve local Astra fallback metadata,
   `RequireModelPrefix`, native account-specific templates, and `ultra`.
2. Retain `applyModelPrefixes`, Codex client template fallback, and executor
   prefix stripping so exactly two account-specific Astra routes remain and
   ordinary models retain their existing shared/account behavior.
3. Carry the Kimi Responses executor/helper and target OpenAI-compat changes;
   retain the local OpenRouter Kimi link normalization in both stream modes and
   its negative-scope guarantees.
4. Carry the target Codex, Antigravity, Gemini, xAI, auth, session, usage,
   watcher, HTTP-wire, WebSocket, API, logging, redis queue, and plugin-store
   changes in full. Do not selectively omit a release path because it does not
   overlap a local file; the 61-commit/198-file source gate remains mandatory.
5. During preparation, copy the current
   `/Users/taqie/.codex/model_catalog.json` only into the allowlisted
   candidate archive and produce a staged, reviewable diff against the
   candidate's synthetic `/v1/models` result. Do not write the canonical
   catalog and do not remove `gpt-5.4` or `gpt-5.4-mini` based on the isolated
   smoke or fixture accounts. After separately authorized activation, query
   the active `/v1/models` with the real accounts and an authenticated
   readback; only then may the catalog be updated atomically. Remove either
   selector entry only when the active real-account response no longer
   advertises it, preserve OpenRouter aliases, both Astra entries, reasoning
   levels, and context limits, and read back the final JSON/diff. If active
   `/v1/models` is unavailable or still advertises either model, leave the
   catalog unchanged and record the result as OPEN rather than inferring from
   the candidate smoke. Read the canonical catalog mode and checksum before
   and after preparation and assert they are identical; only the separately
   authorized post-activation step may change them.

### 5. Prepare plugin, panel, runtime, and candidate artifacts

1. Rebuild the replay plugin through `scripts/build-plugin.sh`, which is the
   project wrapper for normal plugin tests and Linux ARM64/CGO `c-shared`
   output, but pass an explicit candidate output directory. Preparation must
   never write `runtime/plugins/linux/arm64/`: the replay build is written as
   `runtime/candidates/v7.2.155/<candidate-id>/plugins/linux/arm64/claude-responses-replay.so.next`
   and is the only replay input accepted by activation. Complete the
   candidate directory from the verified current artifacts so its exact
   member set is three plugin files plus one named manifest, with this fixed
   mapping and no symlinks or temporary files:

   | Plugin ID | Candidate filename |
   |---|---|
   | `claude-responses-replay` | `claude-responses-replay.so.next` |
   | `cpa-apply-patch` | `cpa-apply-patch-v0.4.4.so` |
   | `codex-token-usage` | `codex-token-usage.so` |

   The candidate manifest records one entry per ID with `filename`, exact
   `mode`, `size`, `sha256`, and non-secret expected `version`, and records
   the allowed member set. Reject missing, duplicate, symlinked, mismatched,
   or unexpected members before smoke or activation. Validate ELF
   architecture, `cliproxy_plugin_init`, build metadata, plugin
   version/schema registration, and the replay `.so.next` checksum. The smoke
   helper may materialize that replay `.so.next` as the loadable
   `claude-responses-replay.so` only inside its disposable plugin root; the
   active `.so` remains untouched until the separate activation gate.
2. Run `scripts/build-management-center.sh` against the pinned Bun `1.3.14`
   source archive, but make the wrapper accept a candidate-specific staging
   directory such as
   `runtime/candidates/v7.2.155/<candidate-id>/static/management.html`.
   Run the full panel verify suite and atomically stage the candidate asset
   there; emit a sibling `management.manifest.json` with the candidate
   asset's exact mode, size, and SHA-256. Do not write
   `runtime/static/management.html` during preparation. Read back the
   candidate checksum/mode and keep the current active static asset unchanged.
   Do not upgrade the panel source as part of this CLIProxyAPI release unless
   a separately approved scope change is required.
3. Update only release-dependent image/version metadata in
   `runtime/docker-compose.yml` and `scripts/recreate-proxy.sh` after the
   source and artifacts are validated. Keep loopback-only ports, all five
   persistent mounts, `unless-stopped`, management static path, and the three
   configured plugin IDs. Capture the current management readback as the
   expected non-secret version contract for `claude-responses-replay`,
   `cpa-apply-patch`, and `codex-token-usage`; the candidate and activation
   readiness checks must compare all three IDs and versions. Preserve
   no-secret config semantics.
4. Extend `scripts/recreate-proxy.sh` as the explicit activation wrapper
   rather than adding a second rollout entry point. Its activation contract
   must require and validate `CLIPROXY_CANDIDATE_PLUGIN_DIR`,
   `CLIPROXY_CANDIDATE_PLUGIN_MANIFEST`, `CLIPROXY_CANDIDATE_PANEL_PATH`,
   `CLIPROXY_CANDIDATE_PANEL_MANIFEST`, `CLIPROXY_ACTIVE_PANEL_PATH`,
   `CLIPROXY_PANEL_BACKUP_PATH`, and
   `CLIPROXY_ROLLBACK_PLUGIN_MANIFEST`, in addition to the rollback image and
   snapshot directory below. Before any container or active-panel change it
   must reject paths outside the expected workspace, validate the exact
   three-plugin candidate/manifest mapping, validate the candidate panel
   checksum/mode, and validate the stable rollback manifest. It must copy the
   active `management.html` to the explicit backup path and read back its
   checksum/mode before atomically swapping the candidate panel into the
   active path. Every post-swap failure (image recreate, readiness, image or
   plugin readback, model inventory, panel HTTP/checksum, or rollback failure)
   must enter one rollback path that atomically restores the backup panel and
   reads back its original checksum/mode; no post-swap error may bypass panel
   restoration. The backup and manifests remain inspectable through the
   observation window.
5. Run the shell rollout harness `scripts/test-recreate-proxy.sh` after any
   runbook edit. It must continue to prove convergence no-op, single-instance
   locking, stale/live lock handling, rate limiting, genuine image/plugin
   rollout, force override, bounded rollback, stable rollback-tag retention,
   plugin-snapshot retention, all-three-plugin readiness, and cleanup/readback
   without touching the live container. The harness must pass
   `CLIPROXY_ROLLBACK_IMAGE`, `CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR`,
   `CLIPROXY_ROLLBACK_PLUGIN_MANIFEST`, the candidate plugin directory and
   manifest, and all candidate/active/backup panel paths into the real script.
   It must exercise healthy-candidate and rollback paths, including an
   injected post-swap readiness failure: the healthy case proves atomic panel
   swap and candidate manifest consumption; the failure case proves the old
   panel bytes/mode/checksum are restored, all three plugin files are restored
   from the stable snapshot manifest, and the stable tag/snapshot remain
   inspectable. It must prove that `remove_rollback_snapshot_tag` is not
   called on the normal success path.
6. Build a uniquely tagged `v7.2.155` candidate image with the required
   version/commit metadata. Before any activation, create or resolve the
   stable explicit rollback tag
   `cliproxyapi-local:rollback-v7.2.151-5208aec` and verify that it points to
   the current verified image ID. Also create the stable plugin snapshot
   directory
   `runtime/plugins/linux/arm64/.rollback-v7.2.151-5208aec/` containing
   exactly the three active plugin artifacts with the final mapped filenames
   above and a `rollback-plugin-manifest.json`; the manifest uses the same
   ID-to-filename, mode, size, SHA-256, and version schema as the candidate
   manifest and rejects every unexpected member. If the tag, snapshot, or
   either manifest already exists with a different ID/checksum/mode/version,
   stop. Wire
   `CLIPROXY_ROLLBACK_IMAGE` to that stable tag and
   `CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR` to that directory in the rollout
   environment, and `CLIPROXY_ROLLBACK_PLUGIN_MANIFEST` to the manifest.
   `scripts/recreate-proxy.sh` must resolve and verify all three rollback
   inputs before any candidate change, use the image tag as its rollback image
   even when the canonical image is locally present, and restore the canonical
   tag plus all three plugin files atomically from the snapshot manifest on
   failure. Read back the tag and every snapshot checksum/mode/version before
   activation. Keep the tag, snapshot, and manifests through the observation
   window. The existing
   `remove_rollback_snapshot_tag` cleanup must be removed from the normal
   success path or deferred to a separate, explicitly authorized
   post-observation operation; the upgrade must not delete its stable rollback
   tag automatically.
7. Inspect candidate build metadata before activation: the image/binary must
   expose `VERSION=v7.2.155`, `COMMIT=7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974`
   (or the exact documented short form), and a non-empty UTC `BUILD_DATE`.
   Capture OCI labels/config plus the CLI build-info line and fail if any
   value is missing or inconsistent. The candidate image must carry matching
   `org.opencontainers.image.version`,
   `org.opencontainers.image.revision`, and
   `org.opencontainers.image.created` labels; the binary line is an
   independent assertion, not a substitute for labels. Add those labels to
   the final image stage in `core/Dockerfile` from the existing `VERSION`,
   `COMMIT`, and `BUILD_DATE` args, then assert the exact label values with
   `docker image inspect` and the first build-info line from the binary.

### 6. Verification and separate activation gate

1. Execute focused tests first, then full tests and builds. A candidate cannot
   advance on an unexplained failure. Use the project wrappers/Docker toolchain
   where native Go or Bun is unavailable; do not substitute a different Go or
   Bun version silently.
2. Implement and run the actual `scripts/test-candidate-smoke.sh` helper,
   with `#!/usr/bin/env bash`, `set -euo pipefail`, a bounded timeout/poll
   loop, and `trap` cleanup that always removes the unique container and
   temporary root and then asserts both are absent. The helper accepts only
   `--candidate-plugin-dir` and `--panel-dir`; it must reject an active plugin
   path, a generic `--plugin-dir`, or a separate plugin manifest input. The
   candidate plugin directory must contain the fixed three-file mapping and
   its `candidate-plugin-manifest.json`; the helper validates that manifest,
   rejects missing/duplicate/symlinked/unexpected members, and materializes
   only the replay `.so.next` as `claude-responses-replay.so` inside the
   disposable plugin root. It must create a `mktemp -d` smoke root, generate
   a schema-valid temporary config with synthetic management/API keys and two
   non-secret Codex fixtures named `codex-fixture-1` and `codex-fixture-2`,
   copy the validated candidate artifacts and candidate-staged
   `management.html`, and run one uniquely named disposable container on a
   dynamic loopback port. It must bind no active `runtime/config.yaml`,
   `runtime/auth`, replay state, logs, plugin, or static mount. The helper
   must poll root, Management Center, `/v1/models`, and the authenticated
   Management API until success or a bounded deadline, never sleep
   indefinitely. Its `curl`/`jq` assertions must validate `/v1/models`
   JSON/data shape, unique IDs, both fixture account routes, and the staged
   candidate expectations; the plugin response must assert for each of
   `claude-responses-replay`, `cpa-apply-patch`, and `codex-token-usage` that
   `registered`, `enabled`, and `effective_enabled` are true,
   `metadata.version` equals the manifest version, and every load/error field
   is empty/absent. Capture `docker inspect` and the non-secret response
   summaries before cleanup. The helper must exit nonzero on any missing
   model/plugin assertion or cleanup readback failure; the active
   `cliproxyapi-local` container remains unchanged.

   Cleanup must preserve the primary exit code while accumulating cleanup
   failures. A nonzero `docker rm -f` is never ignored, even if a later
   readback finds the container absent. `docker inspect` success means the
   container still exists and is a cleanup failure; only a nonzero inspect
   result whose output contains the exact container name in Docker's
   `No such container:` or `No such object:` response counts as confirmed
   absence. Any daemon, permission, malformed-output, or other ambiguous
   inspect result is a cleanup failure. Temporary-root removal and absence
   readback follow the same nonzero rule. If the smoke assertion already
   failed, its primary status is returned; if it passed, any cleanup failure
   makes the helper nonzero.
3. Stop and present the candidate evidence for independent review. Runtime
   activation requires a separate user-authorized restart window. Do not run
   `docker compose up` from the Codex session that depends on this proxy.
   Candidate panel output remains in its candidate staging directory; the
   active `runtime/static/management.html` must still have its pre-activation
   checksum.
4. After that authorization only, run the one-shot recreate script from an
   external terminal/process, never through `launchctl submit` or another
   KeepAlive supervisor. Wire the candidate plugin directory and manifest,
   candidate panel path and manifest, active panel path, panel backup path,
   `CLIPROXY_ROLLBACK_IMAGE=cliproxyapi-local:rollback-v7.2.151-5208aec`
   (or an equivalent stable tag recorded in the manifest),
   `CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR`, and
   `CLIPROXY_ROLLBACK_PLUGIN_MANIFEST`. Before the first container or
   active-panel change, read back the tag/image ID, both plugin manifests and
   every plugin checksum/mode/version, and the candidate panel checksum/mode.
   Only this activation wrapper may back up and atomically swap the candidate
   panel into `runtime/static/management.html`; it must verify the new
   checksum and restore the prior asset on every post-swap failure. Verify
   readiness, exact image ID, restart count, policy, bindings, mounts, stable
   rollback tag, model inventory, and panel availability. Read the Management
   API and assert all three plugin IDs have `registered`, `enabled`, and
   `effective_enabled` true, the expected version, and no load error; any
   missing/mismatched plugin blocks activation acceptance.
5. Retain the stable rollback tag, complete plugin snapshot, both manifests,
   and panel backup through the observation window.
   `remove_rollback_snapshot_tag` must not run before that window ends; normal
   success leaves all objects inspectable. If readiness, schema, plugin
   loading, model inventory, bindings, panel swap, or rollback readback fail,
   execute at most the runbook's controlled rollback using
   `CLIPROXY_ROLLBACK_IMAGE`, `CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR`, and
   `CLIPROXY_ROLLBACK_PLUGIN_MANIFEST`: restore all three plugin files
   atomically from the verified snapshot manifest, restore the previous panel
   asset atomically from its backup, recreate the old image, verify the old
   state and all three plugins, and leave the candidate/evidence for
   diagnosis. Do not perform automatic cleanup.
6. After the active real-account `/v1/models` readback succeeds, apply the
   staged model-catalog decision atomically, only if the response no longer
   advertises `gpt-5.4` or `gpt-5.4-mini`; otherwise retain the entries.
   Read back the final catalog and preserve a rollback copy. This step is
   part of the authorized activation/observation flow, not candidate smoke.

## Contracts and invariants

- The source base is the exact commit of the released `v7.2.155` tag;
  all 61 upstream commits and 198 upstream paths are present.
- The local 32+6 core path inventory is preserved. Local behavior is preserved
  semantically, not merely through a textual patch application.
- RPC `SchemaVersion` is 6; `SchemaVersionReasoningReplay` remains 5;
  `SchemaVersionRawManagementResponse` is 6; native C ABI remains 1.
- A schema-5 plugin without replay remains compatible. A replay-capable plugin
  below schema 5 is rejected. Schema-6 management JSON is not HTML-escaped;
  legacy schema behavior remains unchanged.
- Replay uses opaque exact signed/redacted content only. Summaries are never
  combined with a signature to synthesize thinking. Cache state is isolated by
  auth identity, model family, and stable session; misses fail closed before
  upstream; only a structurally complete successful terminal result mutates
  replay state.
- Late cancellation cannot turn an incomplete or canceled attempt into a
  successful replay cache commit. An observed terminal upstream event remains
  authoritative.
- Codex model routing preserves round-robin, one-hour session affinity,
  account-specific prefixes, and strict Astra routes. No shared Astra route
  may appear. OpenRouter aliases and Kimi normalization remain scoped.
- All three configured plugins remain registered, enabled, and effective; the
  custom panel remains served from the static mount and keeps `Clear local
  block` behavior. Each plugin has the expected exact version and no load
  error in candidate and active readbacks.
- The candidate plugin directory contains exactly the three mapped artifact
  files plus `candidate-plugin-manifest.json`; the replay source is always the
  candidate `.so.next`. The stable rollback directory contains the same three
  final filenames plus `rollback-plugin-manifest.json`. Both manifests agree
  on ID, filename, mode, size, checksum, and version, reject unexpected
  members, and drive candidate smoke and atomic restore respectively.
- The stable rollback tag
  `cliproxyapi-local:rollback-v7.2.151-5208aec` resolves to the verified
  pre-upgrade image, and
  `runtime/plugins/linux/arm64/.rollback-v7.2.151-5208aec/` contains the
  checksum-verified three-plugin snapshot. Both remain available through the
  observation window; normal rollout does not invoke
  `remove_rollback_snapshot_tag`.
- OAuth/auth, replay state, logs, and cache remain on their existing persistent
  mounts and are not copied into Git or diagnostic output. New safety archives,
  manifests, and evidence explicitly exclude OAuth/auth material and the
  sensitive/unsanitized `runtime/backups/20260904-*` material; neither is
  published or copied.
- Runtime remains loopback-only with `unless-stopped`; the candidate is
  recoverable, the old image/plugin remain available, and activation cannot be
  performed by an interactive command that cuts off the active Codex session.
- Candidate panel output and catalog changes remain staged and do not mutate
  active `runtime/static/management.html` or the canonical model catalog.
  The explicit activation wrapper backs up the active panel, atomically swaps
  the candidate, and restores the backup on every post-swap failure. Panel
  swap/rollback and the GPT-5.4/GPT-5.4 Mini decision happen only after
  separate activation authorization and authenticated active `/v1/models`
  readback with real accounts.
- Replay cache reload/migration is proven by a deterministic fixture using a
  concrete injected `replayClock` seam: production uses a real clock adapter,
  tests use a fixed clock passed through `newReplayRuntime`/
  `newReplayCache` and replay prepare/complete. Legacy and current fixture
  states reload to the same normalized result on repeated runs, with no secret
  or signed reasoning content emitted in evidence.

## Verification matrix

| Target result | Primary modules/artifacts | Required scenario and evidence |
|---|---|---|
| Exact v7.2.155 source | `core/`, tag/ref metadata | `git rev-parse v7.2.155^{commit}` equals `7fac6b15bcfe…`; compare manifest shows 61 commits/198 files; detached HEAD and source provenance recorded. |
| Local replay/compaction/late-cancel behavior | `core/internal/runtime/executor/claude_*`, local replay adapter/pluginhost files, `core/internal/translator/claude/openai/responses/`, plugin source | Focused stream/non-stream translator and executor tests; replay prepare/observe/complete ownership; signed carrier/no-summary; compaction block ordering; controlled miss; auth/model/session isolation; canceled/incomplete/late-cancel cache rules. |
| Kimi/OpenRouter tool links and upstream Kimi Responses | `core/internal/runtime/executor/openai_compat_executor.go`, Kimi executor/helpers/tests | Kimi Responses plus Chat and stream tests; repeated/unknown IDs; negative provider/model scope; no change to unrelated OpenAI-compatible providers. |
| Account routing and Astra | registry, `sdk/cliproxy`, Codex client model builder, runtime config/catalog | Focused registry/prefix/template tests; authenticated candidate `/v1/models` contains exactly `codex-1/gpt-6-astra` and `codex-2/gpt-6-astra`, zero shared Astra; round-robin/affinity/strict route checks. |
| GPT-5.4 removal condition | upstream model files, staged catalog diff, active `/v1/models`, `/Users/taqie/.codex/model_catalog.json` | Preparation produces only a staged diff. After separate activation authorization, authenticated active `/v1/models` with real accounts decides whether entries are absent; only then may the canonical catalog be atomically updated and read back. Synthetic smoke data never decides removal. |
| Upstream provider changes | target executor/translator/auth/session/watcher/http/WS/API modules | Targeted package suites for Codex tool schema/namespace/retry/WebSocket, Claude, Kimi, Antigravity/Gemini/xAI, auth cooldown/refresh, session hierarchy, watcher/config, HTTP/WS, API/plugin store; unexplained failures block candidate. |
| Plugin ABI/host and management raw JSON | `sdk/pluginabi`, `sdk/pluginapi`, `internal/pluginhost`, replay plugin | ABI/API compile checks; schema 5/6 registration tests; raw-vs-escaped response test; replay RPC round-trip; plugin `0.2.0` registration reports schema 6 and replay capability. |
| Plugin artifact | `scripts/build-plugin.sh`, candidate plugin directory, `runtime/plugins/linux/arm64`, candidate/rollback manifests | Normal and `-race` plugin suites, Linux ARM64/CGO `c-shared` metadata, ELF and `cliproxy_plugin_init` checks, exact three-file ID-to-filename map, manifest checksum/mode/version readback, replay `.so.next` source, rejection of unexpected members; active `.so` unchanged before activation. |
| Management Center | `management-center/`, `management-center/UPSTREAM.md`, candidate staging, `scripts/build-management-center.sh`, `scripts/recreate-proxy.sh`, static asset | `bun run verify` in pinned Bun image; source remains without Git metadata; candidate-specific atomic `management.html` build leaves active static checksum unchanged; activation wrapper receives candidate/active/backup paths and manifest, atomically swaps, and restores exact prior bytes/mode/checksum on injected post-swap failure; quota clear-local-block checks. |
| Candidate metadata | `core/Dockerfile`, `runtime/docker-compose.yml`, candidate image/binary | OCI labels and the CLI build-info line independently agree on `VERSION=v7.2.155`, exact/declared `COMMIT`, and non-empty UTC `BUILD_DATE`; inconsistent labels/binary blocks the candidate. |
| Candidate/rollback and runtime safety | Compose, `scripts/test-candidate-smoke.sh`, recreate scripts, candidate image, stable rollback tag/plugin snapshot and manifests | `docker compose ... config --quiet`; helper accepts only the candidate plugin directory, validates exact mapping/manifest and replay `.so.next`, uses `set -euo pipefail`, bounded polling, auth `curl`/`jq` model/plugin assertions, and cleanup that distinguishes exact not-found from daemon errors while preserving primary status; shell harness wired to rollback image/snapshot/manifest and injected panel failure; stable tag/snapshot remain inspectable; no active restart or static swap during preparation. |
| Authorized activation | `scripts/recreate-proxy.sh`, active Docker container, staged panel/catalog, panel backup/manifest | Only after separate authorization: candidate/rollback manifest preflight, explicit panel backup and atomic swap, rollback of panel on every post-swap failure, detached recreate/readback of image, status, restart count, policy, bindings, mounts, stable rollback tag/snapshot, all three plugin IDs/versions/states/no-load-error, and authenticated real-account model inventory using a mode-0600 temporary curl config with trap cleanup and no key in argv/evidence. Fresh live Claude tool-loop is explicitly not required for closure. |
| Replay cache migration | `plugins/claude-responses-replay/cache.go`, `replay.go`, cache/state tests | Injected `replayClock` seam replaces lifecycle `time.Now()` calls; deterministic legacy/current fixture reload and migration under a fixed clock; repeated runs have identical normalized JSON/checksum and emit no secret-bearing evidence. |
| Evidence hygiene | external safety archive, structural pre/post manifests, evidence manifest | Allowlisted content/mode/checksum manifest covers all six untracked files plus non-secret scripts/plugin/panel/static/catalog artifacts while excluding OAuth/auth, tokens, replay state, logs, and sensitive/unsanitized legacy backups. Structural pre/post manifest records only path/kind/mode/presence; no secret content or secret hashes; natural OAuth refresh is the sole explicit runtime exception. |

## Commands and expected evidence

The following commands are the implementation verification set. None were run
while preparing this draft.

### Source and inventory

```bash
git -C core status --short --branch
git -C core rev-parse HEAD
git -C core diff --name-status HEAD > <external-safety-archive>/core-working-tree-name-status.tsv
git -C core diff --name-status > <external-safety-archive>/core-unstaged-name-status.tsv
git -C core diff --cached --name-status > <external-safety-archive>/core-staged-name-status.tsv
git -C core diff HEAD --binary > <external-safety-archive>/core-working-tree.patch
git -C core diff --binary > <external-safety-archive>/core-unstaged.patch
git -C core diff --cached --binary > <external-safety-archive>/core-staged.patch
git -C core ls-files --others --exclude-standard > <external-safety-archive>/core-untracked-files.txt
git -C core tag --list 'v7.2.155'
git -C core rev-parse v7.2.155^{commit}
git -C core rev-list --count v7.2.151..v7.2.155 > <evidence-dir>/upstream-commit-count.txt
git -C core diff --name-only v7.2.151..v7.2.155 | sort > <evidence-dir>/upstream-files.txt
wc -l < <evidence-dir>/upstream-files.txt > <evidence-dir>/upstream-path-count.txt
git -C core diff --name-only HEAD | sort > <evidence-dir>/local-tracked-files.txt
comm -12 <evidence-dir>/local-tracked-files.txt <evidence-dir>/upstream-files.txt > <evidence-dir>/overlap-files.txt
git -C core ls-files --others --exclude-standard | sort > <evidence-dir>/local-untracked-files.txt
comm -12 <evidence-dir>/local-untracked-files.txt <evidence-dir>/upstream-files.txt > <evidence-dir>/untracked-overlap-files.txt
jq -n \
  --arg base v7.2.151 \
  --arg target v7.2.155 \
  --arg commit "$(cat <evidence-dir>/upstream-commit-count.txt)" \
  --arg paths "$(cat <evidence-dir>/upstream-path-count.txt)" \
  --arg overlaps "$(wc -l < <evidence-dir>/overlap-files.txt)" \
  --arg untracked_overlaps "$(wc -l < <evidence-dir>/untracked-overlap-files.txt)" \
  '{base:$base,target:$target,commit_count:($commit|tonumber),path_count:($paths|tonumber),overlap_count:($overlaps|tonumber),untracked_overlap_count:($untracked_overlaps|tonumber)}' \
  > <evidence-dir>/upstream-delta.json
jq -e '
  .base == "v7.2.151" and .target == "v7.2.155" and
  .commit_count == 61 and .path_count == 198 and
  .overlap_count == 8 and .untracked_overlap_count == 0
' <evidence-dir>/upstream-delta.json
test "$(wc -l < <evidence-dir>/local-tracked-files.txt)" -eq 32
test "$(wc -l < <evidence-dir>/local-untracked-files.txt)" -eq 6
git -C core diff --stat v7.2.151..v7.2.155
git -C core diff HEAD --check
git -C core diff --check
git -C core diff --cached --check
```

The archive/evidence paths are explicitly chosen dated locations outside the
live checkout. Read back the staged and unstaged name-status files and verify
that their union matches `core-working-tree-name-status.tsv`; read back the
binary patch checksums and the 32+6 path counts. Run all three `diff --check`
variants above, including `git diff HEAD --check`; any whitespace error blocks
the candidate. The evidence directory must
not contain OAuth/auth files, tokens, runtime state, replay content, logs, or
the sensitive/unsanitized `runtime/backups/20260904-*` material.

The allowlisted archive readback must cover, at minimum, these content-bearing
groups: all six untracked core files listed in this plan; the five non-secret
rollout scripts; `plugins/claude-responses-replay/` source and module files;
`management-center/` source metadata and source files without `.git`,
`node_modules`, or build caches; the candidate static asset and current static
asset as separate named members; candidate panel manifest and retained panel
backup; `runtime/docker-compose.yml`; the candidate plugin files and
`candidate-plugin-manifest.json`; the stable rollback plugin files and
`rollback-plugin-manifest.json`; and `/Users/taqie/.codex/model_catalog.json`.
For every member,
the manifest records relative/approved source path, archive member, `kind`,
permission mode, byte size, and SHA-256 of the content. A readback extractor
must verify content, mode, and checksum for every member and fail on any
unlisted member. The exclusions are hard: `runtime/auth/**`, OAuth/token
files, `runtime/config.yaml`, `runtime/management-key.txt`, replay state,
`runtime/logs/**`, `.env*`, Docker state, `node_modules`, build caches,
`dist` other than the explicitly staged static asset, and every
`runtime/backups/20260904-*` path are absent from both archive and manifest.

The structural runtime pre/post manifests are separate from this content
archive. They may list only approved relative paths, entry kind, permission
mode, and present/absent state for auth, replay-state, logs, plugin, panel,
and rollback roots. They must not contain content, OAuth values, log lines,
replay payloads, or hashes of any secret-bearing file. The pre-manifest is
captured before candidate/activation work; the post-manifest is captured after
authorized activation/readback. Changes under `runtime/auth/**` caused by a
natural OAuth refresh are recorded as the explicit exception; no other
content or path change is silently accepted.

### Core focused and full verification

```bash
cd core
go test ./sdk/pluginabi ./sdk/pluginapi ./internal/pluginhost
go test ./internal/translator/claude/openai/responses ./internal/runtime/executor ./sdk/cliproxy/executor
go test ./internal/client/codex/models ./sdk/cliproxy ./internal/registry
go test ./internal/runtime/executor/helps/... ./internal/client/codex/optimize-multi-agent-v2/...
go test ./sdk/cliproxy/auth/... ./sdk/cliproxy/session/... ./sdk/cliproxy/usage/... ./internal/watcher/...
go test ./...
go build -o test-output ./cmd/server && rm test-output
gofmt -l <changed-go-files>
git diff --check
```

If native Go 1.26 is unavailable, run the same commands in the project’s
disposable `golang:1.26-bookworm` container, mounted read/write only for the
source/test workspace. Do not use the live runtime container as a build
workspace.

### Plugin, panel, and rollout checks

```bash
cd /Users/taqie/code/proxy-ai
candidate_id=<candidate-id>
candidate_plugin_dir="runtime/candidates/v7.2.155/$candidate_id/plugins/linux/arm64"
candidate_panel_dir="runtime/candidates/v7.2.155/$candidate_id/static"
mkdir -p "$candidate_plugin_dir"
CLIPROXY_PLUGIN_OUTPUT_DIR="$candidate_plugin_dir" ./scripts/build-plugin.sh
cp -p runtime/plugins/linux/arm64/cpa-apply-patch-v0.4.4.so "$candidate_plugin_dir/"
cp -p runtime/plugins/linux/arm64/codex-token-usage.so "$candidate_plugin_dir/"
# The build workflow writes candidate-plugin-manifest.json and rejects any
# member other than that manifest and the three fixed ID-to-filename artifacts.
docker run --rm -v "$PWD:/workspace" -w /workspace/plugins/claude-responses-replay \
  golang:1.26-bookworm sh -c 'go test ./... && go test -race ./...'
active_panel_sha256=$(shasum -a 256 runtime/static/management.html | awk '{print $1}')
PROXY_PANEL_STAGING_DIR="$candidate_panel_dir" \
  ./scripts/build-management-center.sh
test "$(shasum -a 256 runtime/static/management.html | awk '{print $1}')" = "$active_panel_sha256"
test -s "$candidate_panel_dir/management.html"
CLIPROXY_CANDIDATE_PLUGIN_DIR="$candidate_plugin_dir" \
  CLIPROXY_CANDIDATE_PLUGIN_MANIFEST="$candidate_plugin_dir/candidate-plugin-manifest.json" \
  CLIPROXY_CANDIDATE_PANEL_PATH="$candidate_panel_dir/management.html" \
  CLIPROXY_CANDIDATE_PANEL_MANIFEST="$candidate_panel_dir/management.manifest.json" \
  CLIPROXY_ACTIVE_PANEL_PATH=runtime/static/management.html \
  CLIPROXY_PANEL_BACKUP_PATH="runtime/backups/cliproxyapi-v7.2.155-$candidate_id/management.html" \
  CLIPROXY_ROLLBACK_IMAGE=cliproxyapi-local:rollback-v7.2.151-5208aec \
  CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR=runtime/plugins/linux/arm64/.rollback-v7.2.151-5208aec \
  CLIPROXY_ROLLBACK_PLUGIN_MANIFEST="runtime/plugins/linux/arm64/.rollback-v7.2.151-5208aec/rollback-plugin-manifest.json" \
  ./scripts/test-recreate-proxy.sh
docker compose -f runtime/docker-compose.yml config --quiet
```

The wrapper outputs and checksums must prove plugin architecture/ABI, panel
atomic staging, exact candidate plugin mapping, and runbook safety without
changing the active container. The harness must include a healthy-candidate
case and a rollback case that both read back the stable rollback tag,
`rollback-plugin-manifest.json`, and all three plugin snapshot
checksums/modes/versions. It must also pass candidate and active/backup panel
paths and manifests to the real activation wrapper, prove the candidate panel
swap in the healthy case, and inject a post-swap failure that proves exact
panel restoration. It must reject an unexpected candidate plugin member or a
replay artifact that is not `.so.next`, and must fail if
`remove_rollback_snapshot_tag` removes the tag before the observation window.

### Candidate and activation evidence

```bash
docker compose -f runtime/docker-compose.yml build
docker image inspect cliproxyapi-local:v7.2.155-claude-replay-plugin-astra
docker image inspect --format '{{json .Config.Labels}} {{json .Config.Env}}' \
  cliproxyapi-local:v7.2.155-claude-replay-plugin-astra
docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.version"}}|{{index .Config.Labels "org.opencontainers.image.revision"}}|{{index .Config.Labels "org.opencontainers.image.created"}}' \
  cliproxyapi-local:v7.2.155-claude-replay-plugin-astra
docker image inspect --format '{{json .Config.Labels}}' \
  cliproxyapi-local:v7.2.155-claude-replay-plugin-astra \
  | jq -e '."org.opencontainers.image.version" == "v7.2.155" and
          (."org.opencontainers.image.revision" == "7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974" or
           ."org.opencontainers.image.revision" == "7fac6b15") and
          (."org.opencontainers.image.created" | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T"))'
docker run --rm --entrypoint /CLIProxyAPI \
  cliproxyapi-local:v7.2.155-claude-replay-plugin-astra --help
```

The executable smoke helper is invoked only against the candidate staging
inputs:

```bash
CANDIDATE_IMAGE=cliproxyapi-local:v7.2.155-claude-replay-plugin-astra
CANDIDATE_PLUGIN_DIR=runtime/candidates/v7.2.155/<candidate-id>/plugins/linux/arm64
./scripts/test-candidate-smoke.sh \
  --image "$CANDIDATE_IMAGE" \
  --panel-dir runtime/candidates/v7.2.155/<candidate-id>/static \
  --candidate-plugin-dir "$CANDIDATE_PLUGIN_DIR" \
  --timeout-seconds 60 \
  --poll-interval-seconds 1
```

The helper implementation must begin with `#!/usr/bin/env bash` and
`set -euo pipefail`, require `docker`, `curl`, `jq`, `mktemp`, `cp`, `date`,
and `sed`, and use this lifecycle contract:

```bash
#!/usr/bin/env bash
set -euo pipefail
smoke_root=''; smoke_name=''; smoke_container_started=0
cleanup() {
  primary_rc=$?
  cleanup_rc=0
  if [[ "$smoke_container_started" == 1 ]]; then
    rm_output=''; rm_status=0
    rm_output=$(docker rm -f "$smoke_name" 2>&1) || rm_status=$?
    if (( rm_status != 0 )); then
      cleanup_rc=1
      printf 'cleanup docker rm failed name=%s status=%s output=%s\n' \
        "$smoke_name" "$rm_status" "$rm_output" >&2
    fi
  fi
  if [[ -n "$smoke_name" ]]; then
    inspect_output=''; inspect_status=0
    inspect_output=$(docker inspect "$smoke_name" 2>&1) || inspect_status=$?
    if (( inspect_status == 0 )); then
      cleanup_rc=1
      printf 'cleanup inspect found container name=%s\n' "$smoke_name" >&2
    elif ! grep -Fq "No such container: $smoke_name" <<<"$inspect_output" \
         && ! grep -Fq "No such object: $smoke_name" <<<"$inspect_output"; then
      cleanup_rc=1
      printf 'cleanup inspect ambiguous name=%s status=%s output=%s\n' \
        "$smoke_name" "$inspect_status" "$inspect_output" >&2
    fi
  fi
  if [[ -n "$smoke_root" ]]; then
    if ! rm -rf -- "$smoke_root"; then
      cleanup_rc=1
      printf 'cleanup temporary root removal failed root=%s\n' "$smoke_root" >&2
    elif [[ -e "$smoke_root" ]]; then
      cleanup_rc=1
      printf 'cleanup temporary root still exists root=%s\n' "$smoke_root" >&2
    fi
  fi
  if (( primary_rc != 0 )); then
    if (( cleanup_rc != 0 )); then
      printf 'cleanup also failed after primary status=%s\n' "$primary_rc" >&2
    fi
    exit "$primary_rc"
  fi
  if (( cleanup_rc != 0 )); then exit "$cleanup_rc"; fi
  exit 0
}
trap cleanup EXIT INT TERM
smoke_root=$(mktemp -d "${TMPDIR:-/tmp}/cliproxyapi-v7.2.155-smoke.XXXXXX")
smoke_name="cliproxyapi-v7.2.155-smoke-$(date -u +%Y%m%dT%H%M%SZ)-$$"
# validate candidate-plugin-manifest.json and the exact three-file map, create
# schema-valid fixture files/config, and copy only candidate-staged artifacts;
# materialize claude-responses-replay.so.next as claude-responses-replay.so
# only under $smoke_root/plugins
docker run -d --name "$smoke_name" --publish 127.0.0.1::8317 \
  --mount "type=bind,src=$smoke_root/config.yaml,dst=/CLIProxyAPI/config.yaml,readonly" \
  --mount "type=bind,src=$smoke_root/auth,dst=/root/.cli-proxy-api" \
  --mount "type=bind,src=$smoke_root/logs,dst=/CLIProxyAPI/logs" \
  --mount "type=bind,src=$smoke_root/plugins,dst=/CLIProxyAPI/plugins,readonly" \
  --mount "type=bind,src=$smoke_root/static,dst=/CLIProxyAPI/static,readonly" \
  "$image"
smoke_container_started=1
base_url="http://127.0.0.1:$(docker port "$smoke_name" 8317/tcp | sed -n 's/.*:\([0-9][0-9]*\)$/\1/p')"
deadline=$((SECONDS + timeout_seconds))
while (( SECONDS < deadline )); do
  root_code=$(curl -sS -o /dev/null -w '%{http_code}' "$base_url/") || root_code=000
  panel_code=$(curl -sS -o /dev/null -w '%{http_code}' "$base_url/management.html") || panel_code=000
  mgmt_code=$(curl -sS -o "$smoke_root/plugins.json" -w '%{http_code}' \
    -H 'X-Management-Key: smoke-management-key' "$base_url/v0/management/plugins") || mgmt_code=000
  model_code=$(curl -sS -o "$smoke_root/models.json" -w '%{http_code}' \
    -H 'Authorization: Bearer smoke-api-key' "$base_url/v1/models") || model_code=000
  if [[ "$root_code" == 200 && "$panel_code" == 200 && "$mgmt_code" == 200 && "$model_code" == 200 ]] \
     && jq -e --slurpfile expected "$smoke_root/expected-models.json" '
       .data as $data | ($data | type == "array" and length > 0) and
       (($data | map(.id) | length) == ($data | map(.id) | unique | length)) and
       (all($expected[0][]; . as $id | any($data[]; .id == $id)))
     ' "$smoke_root/models.json" >/dev/null \
     && jq -e '
       (["claude-responses-replay","cpa-apply-patch","codex-token-usage"] as $ids |
        (.plugins // []) as $plugins |
        ($plugins | map(select(.id as $id | $ids | index($id)))) as $selected |
        ($selected | length == 3) and
        ($selected | all(.[]; .registered == true and .enabled == true and
          .effective_enabled == true and (.metadata.version | type == "string" and length > 0) and
          ((.load_error? // .error? // "") == "")))
       )
     ' "$smoke_root/plugins.json" >/dev/null; then
    docker inspect "$smoke_name" >"$smoke_root/inspect.json"
    exit 0
  fi
  sleep "$poll_interval_seconds"
done
echo 'candidate smoke timed out' >&2
exit 1
```

The real helper must accept only the candidate plugin directory and panel
directory, validate `candidate-plugin-manifest.json` and the exact three-file
ID-to-filename map, and reject an active plugin directory, `--plugin-dir`,
symlinks, missing members, unexpected members, or a replay artifact that is
not `.so.next`. It must generate the two schema-valid, non-secret Codex
fixtures (`codex-fixture-1`, `codex-fixture-2`) using the application's auth
loader schema and marker values only; copy the validated candidate libraries
and candidate `management.html` into the temporary root, materializing only
the replay `.so.next` under its loadable `.so` name there. The `jq` model
assertion must additionally verify the expected two fixture-account routes
from a generated `expected-models.json`; the plugin assertion must cover all
three IDs, exact manifest versions, all three readiness flags, and
empty/absent load-error fields. The bounded loop must poll root, panel,
authenticated `/v1/models`, and authenticated plugin JSON. Cleanup must
record any `docker rm` failure, treat only an exact `No such container/object`
readback for the named container as absence, treat every other inspect result
as ambiguous failure, and preserve the primary assertion status when adding a
cleanup failure. No active auth, replay-state, config, logs, plugin, or static
path may be mounted.

The candidate metadata readback must assert `VERSION=v7.2.155`, the exact or
documented short `COMMIT` for `7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974`, and
a non-empty UTC `BUILD_DATE` in both the image/build configuration and the
CLI build-info line. The explicit `docker run` smoke described in step 6.2
must use only temporary directories, synthetic keys, the two non-secret
Codex fixtures, staged plugins, and the staged panel; it must never mount
active auth/state. Its unique container and temporary root must be removed
and read back as absent. Only after a separately authorized restart window
may the external detached command invoke `scripts/recreate-proxy.sh`; its log
and Docker readback must be retained with the stable rollback tag and
three-plugin snapshot evidence through observation.

The post-activation catalog readback is a separate authorized operation:

```bash
# Run only from the detached external activation process. The key must never
# appear in argv, shell history, or the evidence directory.
active_models_evidence=<evidence-dir>/active-real-models.json
active_curl_config=$(mktemp "${TMPDIR:-/tmp}/cliproxyapi-active-curl.XXXXXX")
chmod 0600 "$active_curl_config"
cleanup_active_curl() {
  primary_rc=$?
  cleanup_rc=0
  if ! rm -f -- "$active_curl_config"; then
    cleanup_rc=1
    printf 'active curl config cleanup failed path=%s\n' "$active_curl_config" >&2
  fi
  if [ "$primary_rc" -ne 0 ]; then
    if [ "$cleanup_rc" -ne 0 ]; then
      printf 'active curl cleanup also failed after primary status=%s\n' "$primary_rc" >&2
    fi
    exit "$primary_rc"
  fi
  if [ "$cleanup_rc" -ne 0 ]; then exit "$cleanup_rc"; fi
  exit 0
}
trap cleanup_active_curl EXIT INT TERM
: "${ACTIVE_PROXY_KEY:?set only in the detached activation shell}"
escaped_active_proxy_key=$(printf '%s' "$ACTIVE_PROXY_KEY" | sed 's/[\\"]/\\&/g')
printf 'header = "Authorization: Bearer %s"\n' "$escaped_active_proxy_key" >"$active_curl_config"
unset ACTIVE_PROXY_KEY escaped_active_proxy_key
curl --fail --silent --show-error --config "$active_curl_config" \
  --output "$active_models_evidence" http://127.0.0.1:8317/v1/models
jq -e '.data | type == "array" and length > 0 and (map(.id) | length == (map(.id) | unique | length))' \
  "$active_models_evidence"
# Only after this readback, atomically update /Users/taqie/.codex/model_catalog.json
# if and only if both retired IDs are absent; otherwise leave it unchanged.
```

The active response must be tied to the real account readback (not the
synthetic smoke fixtures), and the resulting catalog diff/readback must prove
that no unrelated alias, Astra route, reasoning level, or context limit was
removed. If the authorized readback cannot be performed, the canonical catalog
remains unchanged and the removal requirement stays OPEN.

The activation invocation is likewise external and separately authorized:

```bash
CLIPROXY_IMAGE=cliproxyapi-local:v7.2.155-claude-replay-plugin-astra \
CLIPROXY_CANDIDATE_PLUGIN_DIR=runtime/candidates/v7.2.155/<candidate-id>/plugins/linux/arm64 \
CLIPROXY_CANDIDATE_PLUGIN_MANIFEST=runtime/candidates/v7.2.155/<candidate-id>/plugins/linux/arm64/candidate-plugin-manifest.json \
CLIPROXY_CANDIDATE_PANEL_PATH=runtime/candidates/v7.2.155/<candidate-id>/static/management.html \
CLIPROXY_CANDIDATE_PANEL_MANIFEST=runtime/candidates/v7.2.155/<candidate-id>/static/management.manifest.json \
CLIPROXY_ACTIVE_PANEL_PATH=runtime/static/management.html \
CLIPROXY_PANEL_BACKUP_PATH=runtime/backups/cliproxyapi-v7.2.155-<candidate-id>/management.html \
CLIPROXY_ROLLBACK_IMAGE=cliproxyapi-local:rollback-v7.2.151-5208aec \
CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR=runtime/plugins/linux/arm64/.rollback-v7.2.151-5208aec \
CLIPROXY_ROLLBACK_PLUGIN_MANIFEST=runtime/plugins/linux/arm64/.rollback-v7.2.151-5208aec/rollback-plugin-manifest.json \
  scripts/recreate-proxy.sh
```

The activation process must verify every candidate, active, backup, rollback,
and manifest path resolves to the expected workspace object, and that the
rollback image/snapshot resolve to the pre-upgrade image and exact three-file
snapshot, before allowing the first container or active-panel change.

## Failure modes and stop rules

| Failure | Required response |
|---|---|
| Any local tracked/untracked path is missing, silently rewritten, or newly overlaps upstream | Stop source migration; restore/read back the external archive and update the overlap review before continuing. |
| Tag hash, compare count, or source provenance differs from `v7.2.155` / 61 / 198 | Stop; do not substitute a moving branch, another release, or an unverified commit. |
| ABI/API schema 5/6 contract cannot preserve replay and raw management semantics | Stop before plugin build or candidate image; resolve the contract and obtain targeted plan review. |
| Claude request/response or executor tests show summary-synthesized thinking, broken compaction/order, missing replay isolation, or wrong cancel outcome | Stop candidate preparation; do not mask the regression with a runtime smoke or provider retry. |
| Plugin build is not Linux ARM64/CGO `c-shared`, lacks `cliproxy_plugin_init`, or registers an unexpected schema/version | Stop; leave active `.so` and runtime untouched. |
| Candidate plugin directory is not the exact three-file ID-to-filename map, its manifest has a checksum/mode/size/version mismatch, contains a symlink/temp/unexpected member, or replay is not sourced from `.so.next` | Stop before smoke or activation; leave active plugin files untouched and regenerate/read back the candidate manifest. |
| Panel verify fails, candidate staging is not atomic, or preparation writes `runtime/static/management.html` | Stop; retain/read back the previous active asset and do not update the candidate. Active panel swap is activation-only. |
| Activation wrapper lacks a required candidate/active/backup panel path or manifest, cannot prove the active panel backup, performs a non-atomic swap, or any post-swap failure does not restore the exact prior panel bytes/mode/checksum | Stop activation; keep the candidate and backup for diagnosis and do not recreate the active container. |
| Candidate config/image/smoke/readback fails | Do not activate. Preserve logs and the old runtime/rollback tag for diagnosis. |
| `scripts/test-candidate-smoke.sh` accepts an active/generic plugin directory, lacks `set -euo pipefail`, bounded polling, schema-valid fixtures, authenticated `curl`/`jq` assertions, or trap cleanup/readback | Stop; the candidate has no isolated smoke evidence. |
| Smoke cleanup ignores `docker rm` failure, treats a daemon/ambiguous inspect error as exact not-found, cannot prove temporary-root absence, or overwrites the primary assertion status | Stop and retain the primary/cleanup diagnostics; no candidate PASS is valid until cleanup is deterministic. |
| Canonical model catalog is changed before authorized active `/v1/models` readback, or synthetic fixtures are used to decide GPT-5.4 removal | Stop/revert the staged action; keep only the candidate diff and leave the canonical catalog unchanged. |
| Candidate or activation readiness omits any of the three plugin IDs, reports a missing/mismatched version, or reports a load error | Stop; readiness is a failure even if root and Management Center return HTTP 200. Do not activate or accept the candidate. |
| `CLIPROXY_ROLLBACK_IMAGE`/snapshot/manifest env is absent, points to the wrong image, restore path omits a plugin, has a checksum/mode/version mismatch, or stable objects are removed before observation ends | Stop before activation; restore/read back the pre-upgrade image and exact three-plugin snapshot manifest, and change/defer `remove_rollback_snapshot_tag`. |
| Candidate activation fails readiness, plugin status, model inventory, bindings, restart policy, panel checksum/HTTP, or post-swap rollback readback | Use only the established controlled rollback via the stable tag, plugin snapshot manifest, and panel backup; verify old state, exact panel bytes/mode/checksum, and all three plugins, retain candidate artifacts, and stop further rollout. |
| Active real-account model curl puts the key in argv/evidence, uses no mode-0600 temporary curl config, or fails to remove that config/read back its absence | Stop the catalog decision and activation evidence; do not expose or persist the key, and leave the canonical catalog unchanged. |
| A credential/provider limit blocks an optional live check | Record the exact boundary as OPEN; do not call it a source regression and do not alter credentials. The fresh Claude loop is not a closure gate. |
| Any secret, OAuth material, signed reasoning, or sensitive hash appears in a diff/log/manifest, an allowlist member has wrong content/mode/checksum, or the sensitive/unsanitized legacy backup is copied | Stop and remove the artifact from the evidence path before review; do not publish or copy it. |
| Structural pre/post manifest contains content/secret hashes or shows an unexpected path/mode change outside natural OAuth refresh | Stop activation and investigate; do not expose or overwrite the affected protected material. |
| OCI labels, binary metadata, `git diff HEAD --check`, or the injected replay-clock fixture fails | Stop the candidate; do not substitute a prose assertion or wall-clock test. |
| A required change would add a provider, expose the service, alter auth, or update the panel source | Stop and request a Target State/scope decision; do not infer authorization from this upgrade approval. |

## Open decisions and implementation-time checks

No user decision is currently missing for the accepted Target State. The
following are explicit gates, not assumptions:

- The exact release ref and its 61/198 comparison must be re-read at
  implementation time; a newer upstream release is a new Target State, not an
  implicit substitution.
- GPT-5.4/GPT-5.4 Mini selector removal is conditional on an authenticated
  active `/v1/models` readback with the real accounts after separately
  authorized activation. Candidate smoke/fixtures produce only a staged diff
  and cannot decide removal.
- The custom panel remains pinned at v1.22.9 unless a separate scope decision
  authorizes a panel upgrade; candidate staging must not write the active
  static asset before activation.
- Runtime activation, restart window, and any later live provider smoke remain
  separately authorized operations.
- The stable rollback tag and three-plugin snapshot are mandatory before
  activation and remain through the observation window. Existing rollback
  tags/backups, including the sensitive/unsanitized `20260904-*` material,
  remain until an explicit later cleanup decision; this plan does not
  authorize deletion, copying, or publication.
- The smoke helper, allowlisted archive, and structural pre/post manifest are
  implementation artifacts/gates within this approved scope; they do not add a
  new runtime feature or change Target State.

## Review status

Revision 4 — admitted for implementation by the main agent on 2026-09-09
after two independent `REQUIRES_CHANGES` rounds and a source-level resolution
check. No code or runtime mutation occurred during plan review. The findings
map is:

| Review finding | Correction in revision 4 |
|---|---|
| P1: isolated candidate smoke was still prose/pseudo-command. | Scope/ownership, step 6.2, and the command section now require the real `scripts/test-candidate-smoke.sh` helper with `bash`, `set -euo pipefail`, schema-valid synthetic fixtures, staged artifact copy, dynamic loopback port, bounded polling, authenticated `curl`/`jq` assertions for models and all three plugins, and `trap` cleanup plus container/root absence readback. |
| P1: panel build could overwrite active static before activation. | Step 5.2 requires `PROXY_PANEL_STAGING_DIR` and a candidate-only static path; commands read back the active checksum unchanged. The explicit activation contract in steps 5.4 and 6.4 now passes candidate/active/backup panel paths and a manifest into `scripts/recreate-proxy.sh`, requires a pre-swap backup and atomic swap, and restores exact prior bytes/mode/checksum on every post-swap failure. |
| P1: model catalog removal could be decided from synthetic candidate data. | Step 4.5, matrix, open decisions, and post-activation commands restrict preparation to a staged diff. Canonical GPT-5.4/GPT-5.4 Mini removal occurs only after authenticated active `/v1/models` with real accounts; unavailable/advertised models leave the catalog unchanged/OPEN. |
| P1: safety archive did not define complete allowlisted content/mode/checksum coverage. | Freeze gate and archive evidence define content/mode/size/SHA-256 manifest coverage for all six untracked files plus non-secret scripts, replay source, panel source/static, staged plugins, Compose, and model catalog, with explicit OAuth/auth/runtime-state/log/cache/backup exclusions and readback. |
| P1: rollback variables and restore path were not operationally wired. | Steps 5.4–5.6, 6.4–6.5, the harness requirements, contracts, and stop rules wire `CLIPROXY_ROLLBACK_IMAGE`, `CLIPROXY_ROLLBACK_PLUGIN_SNAPSHOT_DIR`, and `CLIPROXY_ROLLBACK_PLUGIN_MANIFEST`, require a stable exact three-file snapshot manifest, restore all three plugins and the panel backup on failure, and retain/read back all objects through observation. |
| P1: OAuth/replay/log protection lacked a structural pre/post manifest and exception. | Freeze gate, archive section, matrix, and failure rules define sanitized path/kind/mode/presence pre/post manifests without content or secret hashes; natural OAuth refresh under `runtime/auth/**` is the sole explicit runtime exception. |
| P1: candidate plugin input was still the active plugin directory and could not prove complete restore mapping. | Step 5.1 defines a separate candidate directory with exactly the three fixed ID-to-filename artifacts plus manifest; replay must be `.so.next`, smoke accepts only that directory, and the stable rollback directory has an analogous manifest. Steps 5.5–5.6 and the matrix require rejection of missing/unexpected members and manifest-driven restore. |
| P1: smoke cleanup could hide `docker rm`/inspect failures or overwrite the primary failure. | Step 6.2 and the lifecycle contract now record every `docker rm` failure, distinguish exact named-container not-found from daemon/ambiguous inspect errors, require root absence readback, preserve the primary status, and append cleanup failure diagnostics. |
| P1: active real-account authentication could leak through argv or evidence. | The post-activation command now creates a mode-0600 temporary curl config, writes the header without placing the key in an external command argv, traps and removes the config, and stores only the non-secret `/v1/models` response. |
| Non-blocking: binary metadata lacked a real OCI assertion. | Step 5.7 and candidate commands require Dockerfile OCI labels plus independent `docker image inspect` label assertions and the binary build-info line for `VERSION`, `COMMIT`, and `BUILD_DATE`. |
| Non-blocking: `git diff HEAD --check` was not explicit. | Source commands and stop rules now run/read back HEAD, unstaged, and staged `diff --check`, including the explicit HEAD variant. |
| Non-blocking: controllable clock seam was unspecified. | Step 3.6 and the matrix name the injected `replayClock` seam through `newReplayRuntime`/`newReplayCache`, replace lifecycle `time.Now()` calls, and require fixed-clock migration fixtures. |

The author performed plan corrections only; no fetch, reset, stash, build,
test, runtime activation, or implementation was performed in revision 4.
The main agent verified the cited `recreate-proxy.sh`, panel build path, plugin
directory contents, candidate/rollback contracts, cleanup semantics, and
secret-free readback path. All blocking plan findings are resolved in revision
4, which is admitted for implementation. Runtime activation remains a separate
explicit user gate.

## Requirement-to-evidence handoff

The implementation should update this section as evidence arrives; it is not a
closure claim in the draft:

| Requirement | Evidence to attach | Status after current evidence |
|---|---|---|
| Exact v7.2.155 source and complete upstream delta | Verified tag hash, machine-readable `upstream-delta.json`, `rev-list`/path/overlap files, detached HEAD, source inventory | PASS — Step 0-1 source gate |
| Complete local patch preserved | Before/after 32+6 path manifest, HEAD/unstaged/staged binary patches and checksums, semantic local tests | PASS — Step 0-1/2B/2C evidence |
| Replay/compaction/late-cancel retained | Focused core/plugin tests and candidate plugin readback | PASS — Step 2B focused/full tests; candidate artifact PASS |
| Kimi/OpenRouter and account routing retained | Focused Kimi/prefix/registry tests and candidate model inventory | PASS — source/focused tests, candidate smoke, and active real-account readback |
| ABI schema 6 with replay threshold 5 and raw management | SDK/pluginhost compatibility tests and plugin registration readback | PASS — 2A source/tests plus candidate and active registration readback |
| Three plugins and Management Center retained | Candidate-only exact three-file ID-to-filename bundle and manifest, helper readback for all three IDs, registered/enabled/effective flags, exact versions, no load errors; candidate-only panel staging checksum, activation wrapper backup/swap/readback/rollback, and isolated HTTP 200 | PASS — candidate and active bundle/panel/readiness evidence |
| Runtime safety and rollback | Compose validation, `CLIPROXY_ROLLBACK_IMAGE`/snapshot/manifest wiring, stable rollback tag, three-plugin snapshot manifest/checksums/modes/versions/restore path, panel backup/manifest and atomic restore, harness retention/readback, structural pre/post manifests, candidate smoke cleanup, detached readback after separate authorization | PASS — active image/state/bindings/mounts and retained rollback read back after detached activation |
| Conditional GPT-5.4 removal | Staged candidate diff plus authenticated active `/v1/models` response from real accounts and atomic catalog diff/readback after authorization; synthetic smoke is non-decisive | PASS — real-account response lacks both models; canonical catalog removed exactly those two entries and retained mode 0600 |
| Full verification | Focused/full Go tests, plugin race/build, OCI/binary metadata assertions, panel verify/staging, rollout harness including stable-tag/manifest restore, all-plugin cases and injected post-swap panel failure, deterministic injected-clock cache fixture, helper smoke with bounded auth `curl`/`jq` polling, exact candidate directory validation, deterministic cleanup/readback, and mode-0600 real-account curl-config cleanup | PASS — preparation suite plus detached activation and final live readbacks |
| Archive and protected-state evidence | Allowlisted content/mode/size/checksum manifest for six untracked files and non-secret artifacts; sanitized structural pre/post path/kind/mode/presence manifests with natural OAuth refresh exception and no secret content/hashes | PASS — allowlisted archives and structural post-manifest; error-log path change explained by configured pre-activation retention |

## Step 0-1 evidence update (2026-09-09)

The freeze/source gate is now evidenced at
`/Users/taqie/code/proxy-ai-evidence/cliproxyapi-v7.2.155-20260909T154457Z`.
The allowlist manifest contains 496 entries with kind, mode, size, SHA-256,
and archive member; archive readback reports 496 manifest entries and 496
regular-file members, with an empty member diff. The six current untracked
core files match their archived checksums. The archive excludes auth, config,
management key, logs, replay state, Docker state, `.env*`, `node_modules`,
`dist`, and legacy backups; the structural pre-manifest contains only
path/kind/mode/presence. The only missing-at-freeze item is the planned,
not-yet-created `scripts/test-candidate-smoke.sh`.

The exact source readback is PASS: remote and local
`v7.2.155^{commit}` resolve to
`7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974`, detached `HEAD` resolves to the
same commit, and the delta is 61 commits / 198 paths. The restored local
inventory is 32 tracked / 6 untracked, with 8 tracked overlaps and 0
untracked overlaps. The active runtime readback remains the pre-upgrade
`cliproxyapi-local:v7.2.151-claude-replay-plugin-astra`, running with restart
count 0, `unless-stopped`, loopback-only bindings, and five bind mounts.

No tests, builds, candidate artifacts, panel/plugin swap, activation, commit,
push, branch, or worktree operation was performed in this phase. Semantic
merge remains outside this handoff and is the next gated phase.

## Step 2A evidence update (2026-09-09)

The ABI/pluginhost seam is now source- and test-verified without changing the
translator, executor, model, plugin source, scripts, runtime, or active
container. `sdk/pluginabi` exposes `SchemaVersion=6`, keeps
`SchemaVersionReasoningReplay=5` and `SchemaVersionRawManagementResponse=6`,
and carries the three stable `reasoning_replay.*` method names. The shared
`sdk/pluginapi` contract includes the replay capability, request/observation/
completion types, and the existing HTTP wire-profile and session hierarchy
fields. `internal/pluginhost` advertises and routes the replay capability,
rejects replay on schema versions below 5, keeps schema-5 plugins without
replay compatible, and preserves schema-6 raw versus legacy HTML-escaped
Management responses. Replay prepare metadata is sanitized before RPC JSON
marshalling so unsupported values cannot break the plugin call.

Focused verification ran in `golang:1.26-bookworm` because the host has no
native Go toolchain:

```text
docker run --rm -v "$PWD:/workspace" -w /workspace golang:1.26-bookworm \
  go test ./sdk/pluginabi ./sdk/pluginapi ./internal/pluginhost
ok  github.com/router-for-me/CLIProxyAPI/v7/sdk/pluginabi
ok  github.com/router-for-me/CLIProxyAPI/v7/sdk/pluginapi
ok  github.com/router-for-me/CLIProxyAPI/v7/internal/pluginhost
```

The same scoped files pass the container `gofmt -l` check and
`git diff --check` (HEAD, unstaged, and staged checks). Existing focused tests
also cover HTTPWireProfile decoding/transport behavior, session/parent-session
usage recovery, schema-5/6 registration, replay RPC round-trip and ownership,
and raw/escaped Management JSON. Real candidate plugin registration and the
remaining full/candidate/runtime gates remain OPEN by design.

## Step 2B evidence update (2026-09-09)

The Claude Responses, Claude executor, Kimi/OpenRouter compatibility, and local
replay-cache changes are now source-reviewed and test-verified. The target
translator behavior keeps upstream structured-output/tool-output/agent-message
normalization while preserving local invariants: signed thinking is never
constructed from Responses summaries, compatible signed/redacted carriers stay
opaque, compaction blocks survive both directions, text-only assistant prefill
is removed only for the affected model families, and response blocks keep
terminal/incomplete ordering. The executor sends replay the effective upstream
stream mode after payload rules, observes raw upstream response data before
downstream translation, routes each lifecycle to its prepare owner, and uses a
detached completion context so late client cancellation cannot hide the terminal
upstream outcome. OpenRouter Kimi tool-message name repair remains scoped to the
OpenRouter/Kimi route and is covered for Chat and stream paths.

The replay plugin now has a concrete `replayClock` seam: production resolves to
`time.Now`, while `newReplayRuntime` injects a fixed clock into cache load,
prepare/complete, TTL handling, generation fallback, and legacy migration. The
deterministic migration fixture seeds legacy/current states, expires entries at a
fixed instant, reloads/migrates twice, and compares normalized JSON and SHA-256
checksums without emitting replay content or signed reasoning evidence.

Verification ran in `golang:1.26-bookworm`:

```text
go test ./internal/translator/claude/openai/responses ./internal/runtime/executor
ok   .../internal/translator/claude/openai/responses
ok   .../internal/runtime/executor

go test -race ./internal/translator/claude/openai/responses ./internal/runtime/executor
ok   .../internal/translator/claude/openai/responses
ok   .../internal/runtime/executor

go test ./...                         # core
PASS — all listed packages passed
go build -o test-output ./cmd/server && rm test-output
PASS
```

The plugin module passed both `go test ./...` and `go test -race ./...`; the
injected-clock migration test also passed with `-count=10`.
Container `gofmt -l` checks for all changed Go files are empty, and
`git diff --check` passes for the combined, unstaged, and staged core diffs.
No wall-clock sleeps were added. The active runtime remains on the pre-upgrade
image and no restart, recreate, plugin swap, panel swap, catalog mutation,
commit, push, branch, or worktree operation was performed. Candidate artifact,
plugin registration, panel, rollout, runtime readback, and conditional catalog
gates remain OPEN for the later phases.

## Step 2C evidence update (2026-09-09)

The model/routing and OpenAI-compatible executor scope is source-reviewed and
focused-test verified. The upstream `v7.2.155` registry catalog remains the
base, including the removal of `gpt-5.4` and `gpt-5.4-mini`; local Astra
fallback metadata, native account templates, prefix requirements, `ultra`
reasoning, and the two-account-only Astra route policy remain intact. The
Codex client fallback and SDK prefix filtering still hide unprefixed models
where required and preserve ordinary shared/account routes. OpenRouter/Kimi
tool-link normalization remains scoped to the Chat and stream paths for the
OpenRouter/Kimi route, with unknown IDs left unchanged.

Verification ran in `golang:1.26-bookworm`:

```text
go test ./internal/client/codex/models ./internal/registry ./sdk/cliproxy ./internal/runtime/executor
ok  github.com/router-for-me/CLIProxyAPI/v7/internal/client/codex/models
ok  github.com/router-for-me/CLIProxyAPI/v7/internal/registry
ok  github.com/router-for-me/CLIProxyAPI/v7/sdk/cliproxy
ok  github.com/router-for-me/CLIProxyAPI/v7/internal/runtime/executor
```

The container `gofmt -l` check for all changed Go files is empty, and
`git diff --check` passes for the combined (`HEAD`), unstaged, and staged core
diffs. The canonical `/Users/taqie/.codex/model_catalog.json` was not
modified; its SHA-256 remains
`e9c8765150a14cc84864e7334fe5f9f6965dd4c51d57e6cb0233844a2fe469a3`.
Candidate artifacts, active runtime, panel, plugin swap, authenticated model
readback, and catalog decision remain OPEN and were not touched in this step.

## Step 3A1 evidence update (2026-09-09)

The candidate build wrappers now require explicit candidate-only output paths.
`scripts/build-plugin.sh` builds the replay artifact as
`claude-responses-replay.so.next`, copies the two existing non-replay artifacts
without changing their modes, rejects symlinks and unexpected members, and
writes a schema-1 `candidate-plugin-manifest.json` containing the fixed
ID-to-filename map, mode, size, SHA-256, and versions. The tested candidate
manifest contains replay `0.2.0`, `cpa-apply-patch` `0.4.4`, and
`codex-token-usage` `0.1.43`.

`scripts/build-management-center.sh` now requires
`PROXY_PANEL_STAGING_DIR` (or its explicit `--output-dir` equivalent), limits
the destination to `runtime/candidates/`, runs the pinned Bun `1.3.14` verify
workflow, and atomically stages `management.html` plus a sibling
`management.manifest.json`. It refuses `runtime/static` and does not modify
the active panel during preparation.

Verification:

```text
bash -n scripts/build-plugin.sh
bash -n scripts/build-management-center.sh
sh -n scripts/build-plugin.sh
sh -n scripts/build-management-center.sh
PASS

CLIPROXY_PLUGIN_OUTPUT_DIR=runtime/candidates/3a1-local-validation/plugins/linux/arm64 \
  ./scripts/build-plugin.sh
PASS — plugin tests, Linux ARM64/CGO c-shared build, ELF/ABI/build metadata,
       exact three-member manifest

PROXY_PANEL_STAGING_DIR=runtime/candidates/3a1-local-validation/static \
  ./scripts/build-management-center.sh
PASS — Bun 1.3.14 verify: 437 tests, 0 failures, 1418 expect() calls,
       ESLint, TypeScript, Vite build, atomic panel staging and manifest
```

The wrapper rejection checks for missing output, active output, and an
unexpected candidate member also pass. Active plugin files and
`runtime/static/management.html` retain their pre-step mode/size/SHA-256;
`/Users/taqie/.codex/model_catalog.json` remains unchanged. No candidate image,
compose lifecycle operation, runtime restart, plugin swap, panel swap, commit,
or push was performed. Recreate/smoke/rollback contracts remain the next
separately delegated phase.

## Step 3B1 evidence update (2026-09-09)

The release-dependent candidate image and rollback inputs are now prepared in
the dedicated candidate directory
`runtime/candidates/v7.2.155/3b1-v7.2.155-20260909T174335Z/`; the existing
`runtime/candidates/3a1-local-validation/` candidate was not overwritten.
`core/Dockerfile` redeclares `VERSION`, `COMMIT`, and `BUILD_DATE` in the
final image stage and emits matching OCI labels. `runtime/docker-compose.yml`
now points at `cliproxyapi-local:v7.2.155-claude-replay-plugin-astra`, passes
`VERSION=v7.2.155`, the full target commit, and
`BUILD_DATE=2026-09-09T17:43:35Z`; loopback ports, five persistent mounts,
`MANAGEMENT_STATIC_PATH`, and `unless-stopped` are unchanged.

The candidate plugin wrapper passed its module test, Linux ARM64/CGO
`c-shared` build, ELF/ABI symbol check, build metadata check, and exact
manifest validation. The candidate plugin directory contains only the three
mapped artifacts and `candidate-plugin-manifest.json`:

```text
claude-responses-replay.so.next  0644  6729464  ac7ba9d4da8f66d8ee873eb3142048bdc64d67f26b964f719a3bdbfeb481c849  0.2.0
cpa-apply-patch-v0.4.4.so        0755  6643656  4278df81a36cfff988c4a91fcbc1c925a8cb918a529084d6b2ad959871e50dec  0.4.4
codex-token-usage.so             0755  8883352  6b56cd0acbcd93fa1254b9cdb7f2d7c2b5431c791d3493a3b24e8a5392a5bf2c  0.1.43
```

The replay candidate is an ELF 64-bit ARM aarch64 shared object and exports
`cliproxy_plugin_init`. The pinned Bun `1.3.14` panel wrapper passed 437 tests,
0 failures, 1418 `expect()` calls, ESLint, TypeScript, and Vite build. The
candidate `management.html` is mode `0644`, size `2838698`, SHA-256
`cdda98eae24525e0058b379e6ca626096af72de800849bfa27f755bde4176804`, and
the active panel still has the same mode, size, and checksum.

The stable rollback tag `cliproxyapi-local:rollback-v7.2.151-5208aec` now
resolves to the verified pre-upgrade image
`sha256:0bd2d24ee083989c214a89b1a0c0c6919f3acc657be6ce428e6dce00216e3364`.
The rollback snapshot
`runtime/plugins/linux/arm64/.rollback-v7.2.151-5208aec/` contains exactly
the three final plugin filenames plus `rollback-plugin-manifest.json`; its
replay artifact is the current active file (`0644`, `6729352`, SHA-256
`f770ab5ed10a6ea5668f5efea9159a5e081ac59b1babb79ba8cb8dca028b83d4`) and
the other two artifacts match the active checksums and modes. Both manifests
were parsed and their exact member sets/readbacks passed.

The candidate image built successfully without any Compose lifecycle action.
Its image ID is
`sha256:be23b53522c7d520b03f52a249706a3b8f917f861c83ed651a3cfa358379732d`.
`docker image inspect` reports architecture `arm64` and these labels:

```text
org.opencontainers.image.version  = v7.2.155
org.opencontainers.image.revision = 7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974
org.opencontainers.image.created  = 2026-09-09T17:43:35Z
```

The first line from the candidate binary is
`CLIProxyAPI Version: v7.2.155, Commit: 7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974, BuiltAt: 2026-09-09T17:43:35Z`.
The plan's illustrative `/CLIProxyAPI` entrypoint did not match the image's
actual executable path; the verified readback used the Dockerfile path
`/CLIProxyAPI/CLIProxyAPI`. `docker compose -f runtime/docker-compose.yml
config --quiet` passed.

Post-build active-runtime readback remains unchanged: the running container
is still `cliproxyapi-local:v7.2.151-claude-replay-plugin-astra` with image ID
`sha256:0bd2d24ee083989c214a89b1a0c0c6919f3acc657be6ce428e6dce00216e3364`,
restart count `0`, policy `unless-stopped`, the same loopback bindings and
five mounts, and the pre-upgrade plugin/panel checksums. The canonical
`/Users/taqie/.codex/model_catalog.json` remains mode `0600`, size `1318650`,
and SHA-256
`e9c8765150a14cc84864e7334fe5f9f6965dd4c51d57e6cb0233844a2fe469a3`.

No `docker compose up`, restart, recreate, candidate smoke, active plugin or
panel swap, catalog mutation, commit, push, branch, or worktree operation was
performed. Candidate smoke, rollout-harness rerun after any later runbook
change, plugin registration readback, authenticated model decision, and
separately authorized activation remain OPEN.

## Step 3B2 evidence update (2026-09-09)

The isolated candidate smoke was executed with the candidate image
`cliproxyapi-local:v7.2.155-claude-replay-plugin-astra`, plugin directory
`runtime/candidates/v7.2.155/3b1-v7.2.155-20260909T174335Z/plugins/linux/arm64`,
and staged panel directory
`runtime/candidates/v7.2.155/3b1-v7.2.155-20260909T174335Z/static`. The first
run passed the application assertions but exposed a Docker CLI-specific
cleanup shape (`[]` followed by `error: no such object: <name>`); the helper
returned nonzero because that exact not-found response was not recognized.
Only `scripts/test-candidate-smoke.sh` was changed: the cleanup matcher now
accepts that exact named response, the synthetic fixtures use the built-in
Codex model catalog, and the model assertion requires exactly the two Astra
routes with no shared Astra route. The helper also prints sanitized inspect,
model, and plugin summaries before cleanup.

The repeated smoke exited `0` and reported:

```text
candidate smoke inspect=/cliproxyapi-candidate-smoke-20260909T175431Z-55969-30298|cliproxyapi-local:v7.2.155-claude-replay-plugin-astra|sha256:be23b53522c7d520b03f52a249706a3b8f917f861c83ed651a3cfa358379732d|running|0|no|/CLIProxyAPI/config.yaml:false|/root/.cli-proxy-api:true|/CLIProxyAPI/logs:true|/CLIProxyAPI/plugins:false|/CLIProxyAPI/static:false|
candidate smoke models={"astra_routes":["codex-fixture-2/gpt-6-astra","codex-fixture-1/gpt-6-astra"],"shared_astra":[]}
candidate smoke plugins={"plugins":[{"id":"claude-responses-replay","registered":true,"enabled":true,"effective_enabled":true,"version":"0.2.0","load_error":""},{"id":"codex-token-usage","registered":true,"enabled":true,"effective_enabled":true,"version":"0.1.43","load_error":""},{"id":"cpa-apply-patch","registered":true,"enabled":true,"effective_enabled":true,"version":"0.4.4","load_error":""}]}
candidate smoke passed image=cliproxyapi-local:v7.2.155-claude-replay-plugin-astra container=cliproxyapi-candidate-smoke-20260909T175431Z-55969-30298 host_port=58742 plugins=3 models=2
```

The disposable container readback returned the exact Docker CLI not-found
shape and no such container remained in `docker ps -a`; no
`/tmp/cliproxyapi-candidate-smoke.*` root remained. The active runtime
readback is unchanged after smoke: `cliproxyapi-local` is still the
v7.2.151 image ID `sha256:0bd2d24ee083989c214a89b1a0c0c6919f3acc657be6ce428e6dce00216e3364`,
`running`, restart count `0`, `unless-stopped`, with the same loopback ports,
five persistent mounts, active plugin checksums/modes, panel checksum/mode,
and canonical model catalog mode/size/checksum. No active mount was passed to
the smoke container; the only mounts were its temporary config, auth, logs,
plugin, and static roots.

No recreate, Compose lifecycle operation, restart, stop/down, active plugin or
panel swap, catalog mutation, commit, push, branch, or worktree operation was
performed. Candidate smoke is PASS; rollout harness, authorized activation,
active plugin readback, and authenticated real-account catalog decision remain
OPEN.

## Step 4A evidence update (2026-09-09)

The final preparation self-review is PASS for the non-activation gates. All
workspace shell scripts pass `bash -n scripts/*.sh`; the project Compose file
passes `docker compose -f runtime/docker-compose.yml config --quiet`; and
`git -C core diff HEAD --check`, `git -C core diff --check`, and
`git -C core diff --cached --check` all exit `0`. Running `gofmt -l` through
`golang:1.26-bookworm` over all 37 changed or untracked Go files prints no
paths. No source, runtime, catalog, or activation file was changed by these
checks.

The candidate and rollback bundles were read back against their manifests.
Each has exactly three plugin artifacts plus its named manifest, no symlinks or
unexpected members, and every mapped mode, size, and SHA-256 matches. The
candidate uses `claude-responses-replay.so.next`; the rollback snapshot uses
the final active `.so` name. The candidate image is present as
`sha256:be23b53522c7d520b03f52a249706a3b8f917f861c83ed651a3cfa358379732d`
with `arm64` architecture and matching OCI labels
`v7.2.155` / `7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974` /
`2026-09-09T17:43:35Z`. The stable rollback tag remains present and resolves
to `sha256:0bd2d24ee083989c214a89b1a0c0c6919f3acc657be6ce428e6dce00216e3364`.

The allowlisted freeze archive still reads back with 496 manifest entries,
496 regular-file archive members, and an empty archive-member diff; the six
untracked core files match their archived checksums. Its
`missing-at-freeze.txt` contains only `scripts/test-candidate-smoke.sh`, which
did not exist when the pre-implementation freeze archive was created and is
covered by the later candidate artifact/smoke evidence. The archive and
current evidence contain no OAuth/auth material, API keys, replay payloads,
signed reasoning, or secret-bearing diagnostic output.

The main-agent rerun of `bash scripts/test-recreate-proxy.sh` against the
current rollout script returned:

```text
PASS — 116/116
```

The current script boundary is mode `0755`, size `25086`, SHA-256
`5d13bbad9295e86629b6fe622d382a44d6e4dfc0c495b9486eadab0827e93f7e`, and no
subsequent edit was made in this self-review. The harness exercised its
candidate/rollback and injected failure cases without changing the active
container.

Final active-runtime readback remains unchanged: `cliproxyapi-local` is
running from `cliproxyapi-local:v7.2.151-claude-replay-plugin-astra`, image
`sha256:0bd2d24ee083989c214a89b1a0c0c6919f3acc657be6ce428e6dce00216e3364`,
restart count `0`, policy `unless-stopped`, loopback-only ports, and five
persistent mounts. The active plugin checksums/modes, panel checksum/mode,
and canonical model catalog mode `0600`, size `1318650`, and SHA-256
`e9c8765150a14cc84864e7334fe5f9f6965dd4c51d57e6cb0233844a2fe469a3` are
unchanged. No candidate smoke container or temporary smoke root remains.

The plan and Target State remain `in_progress`: separate runtime activation,
active real-account plugin/model readback, conditional GPT-5.4/GPT-5.4 Mini
catalog decision, post-activation protected-state comparison, and the
observation-window rollback-retention decision are intentionally still open.
No recreate, Compose lifecycle operation, restart, stop/down, active plugin or
panel swap, catalog mutation, commit, push, branch, or worktree operation was
performed in this phase.

## Step 4B evidence update (2026-09-09)

The freeze baseline remains 32 tracked core paths and 6 untracked core paths.
The current implementation inventory is 33 tracked paths and 6 untracked paths:
the additional tracked path is `core/Dockerfile`, which carries the candidate
OCI version metadata. No baseline path was removed or overwritten.

The candidate smoke cleanup is now sourceable from
`scripts/candidate-smoke-cleanup.sh`; `scripts/test-candidate-smoke.sh` keeps
only a wrapper that preserves the primary status and delegates all cleanup to
that helper. The focused `scripts/test-candidate-smoke-cleanup.sh` harness
uses a local fake Docker function and covers a failed `docker rm -f` followed
by exact named not-found, successful removal followed by an ambiguous daemon
inspect error, successful exact not-found, primary-status preservation, and
temporary-root removal. It reports `passed=8 failed=0`.

The required shell syntax check passed for the smoke, cleanup, and rollout
scripts. The existing rollout harness was rerun after the helper refactor and
reports `passed=439 failed=0`. A second real isolated candidate smoke used the
existing `v7.2.155` image and the `3b1-v7.2.155-20260909T174335Z` candidate
plugin/panel directories. It exited `0`, registered and enabled all three
plugins at the manifest versions, returned exactly the two fixture Astra
routes with no shared Astra route, and left zero candidate containers and
zero `/tmp/cliproxyapi-candidate-smoke.*` roots.

The script size and checksum recorded in the preceding Step 4A checkpoint are
historical; the supplemental manifest is authoritative for the current
post-refactor script boundaries.

The supplemental allowlisted archive is
`/Users/taqie/code/proxy-ai-evidence/cliproxyapi-v7.2.155-supplement-20260909T203847Z/`.
Its manifest and tar each contain 6 regular-file members: `core/Dockerfile`,
the sourceable cleanup helper, the cleanup harness, the candidate smoke
script, and the two rollout scripts. Every member read back with matching
path, kind, mode, size, and SHA-256; the archive-member diff is empty, it has
no symlinks or forbidden members, and the evidence records
`readback_status=PASS`.

The post-smoke active-runtime comparison against the pre-activation evidence
is PASS for image/tag, restart state and policy, loopback ports, all five
mounts, active plugin/panel artifacts, and the canonical model-catalog
metadata (`runtime_diff_status=0`, `ports_diff_status=0`,
`mounts_diff_status=0`, `artifacts_diff_status=0`). No active restart,
recreate, Compose lifecycle operation, plugin/panel swap, catalog mutation,
commit, push, branch, or worktree operation was performed. The plan and
Target State remain `in_progress`; separately authorized activation,
active real-account plugin/model readback, the conditional catalog decision,
post-activation protected-state comparison, and rollback-retention decision
remain `OPEN`.

## Step 4C evidence update (2026-09-09)

The final candidate rebuild was read back independently. The candidate image
`cliproxyapi-local:v7.2.155-claude-replay-plugin-astra` resolves to
`sha256:4bddd1470937fea5793286de24c37ac0daf3185d9c2ab1040db97a8c75675ecf`,
was created at `2026-09-09T20:51:03.714298386Z`, and is `arm64`. Its OCI
labels are `v7.2.155`,
`7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974`, and
`2026-09-09T20:50:29Z`; the binary build-info line reports the same version,
full commit, and UTC build date. The candidate smoke was rerun against this
image and exited `0`, registering all three plugins at manifest versions and
returning exactly the two fixture Astra routes with no shared Astra route.

The latest cleanup readback remains PASS:
`candidate-smoke-rebuild-cleanup-readback.txt` reports zero remaining
candidate containers and zero temporary roots. A direct read-only Docker and
filesystem check at `2026-09-09T21:05:19Z` found the same result. The focused
cleanup harness remains `passed=8 failed=0`.

The raw `active-invariant-post-rebuild-summary.txt` contains
`mounts_status=1`. Its corresponding diff contains only one extra leading
empty separator line; the five mount records are unchanged. A fresh
comparison that removes empty separator lines only returns
`normalized_runtime_status=0`, `normalized_ports_status=0`,
`normalized_mounts_status=0`, and `normalized_artifacts_status=0`.
This correction is recorded in
`active-invariant-post-rebuild-normalized-summary.txt`; the raw diagnostic is
retained for provenance and is not treated as a runtime difference.

The supplemental allowlisted archive has been read back with 16 manifest
entries and 16 archive members, matching modes, sizes, and SHA-256 values;
the archive-member diff is empty and no forbidden member is present. The
active runtime remains the pre-upgrade `v7.2.151` image with no lifecycle
change. Activation, authenticated real-account readback, the conditional
catalog decision, post-activation protected-state comparison, and the
observation-window rollback-retention decision remain OPEN.

## Step 4D final preparation review (2026-09-09)

The main agent reran `go test ./...` against the final source in a disposable
`golang:1.26-bookworm` container; all packages passed. A separate final
`go build -o /tmp/cli-proxy-api-test ./cmd/server` plus binary `--help` smoke
also exited `0`. The source was mounted read-only and the active runtime was
not used as a build workspace.

The independent targeted re-review checked the current diff, revision 13
evidence, and rebuilt candidate. All seven prior blocking findings are
resolved: deterministic smoke cleanup, complete readiness assertions,
transactional three-plugin installation, bounded Claude replay errors,
post-swap rollback coverage, canonical path and symlink rejection, and final
provenance/inventory. Its verdict is `READY_FOR_ACTIVATION_GATE`.

This verdict admits the prepared candidate to the separate activation gate;
it does not authorize or prove activation. The active runtime, authenticated
real-account readback, conditional model-catalog decision, post-activation
protected-state comparison, and rollback observation decision remain OPEN.

## Knowledge handoff

- The parent directory is a plain workspace; only `core/` has upstream Git
  metadata. Never use a new worktree or initialize another repository.
- The active Codex client uses this proxy. Runtime changes must happen from an
  external detached process after authorization; `launchctl submit` is unsafe
  because it can keep a one-shot recreate alive and loop.
- `scripts/recreate-proxy.sh` is the sole activation wrapper. It must receive
  explicit candidate plugin/panel paths and manifests plus active panel and
  backup paths, preflight them before the first change, and use one rollback
  path that restores both the exact three-plugin snapshot and the panel backup
  after every post-swap failure.
- Candidate plugin identity is fixed: replay uses
  `claude-responses-replay.so.next`, `cpa-apply-patch` uses
  `cpa-apply-patch-v0.4.4.so`, and `codex-token-usage` uses
  `codex-token-usage.so`. Smoke and rollback consume only their respective
  manifest-validated directories; unexpected members are a hard failure.
- The authorized real-account model readback must put the bearer header in a
  mode-0600 temporary curl config removed by a trap. The key must not appear in
  argv or evidence; only the non-secret model response is retained.
- The replay seam belongs to the local plugin contract. Keep exact signed
  carriers opaque, never rebuild them from Responses summaries, and diagnose
  failures in the order: plugin schema/status, focused lifecycle tests,
  controlled miss, cache shape without content, then provider routing.
- Upstream `v7.2.155` changes both Claude Responses conversion and plugin
  contracts. A clean textual apply is not evidence of semantic compatibility;
  the eight overlap checks and the Claude combined regressions are mandatory.
- Schema 6 is current for raw management JSON, while schema 5 remains the
  reasoning-replay capability threshold. These are distinct compatibility
  constants and must not be collapsed.

## Step 5 final activation and closure review (2026-09-10)

The separately authorized detached activation completed successfully at
2026-09-10T05:04:56Z. The active runtime uses exact image
`sha256:4bddd1470937fea5793286de24c37ac0daf3185d9c2ab1040db97a8c75675ecf`
with v7.2.155 labels and target revision
`7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974`. Final readback reports
`running`, restart count 0, `unless-stopped`, loopback-only bindings, all five
persistent mounts, and HTTP 200 for root and Management Center.

All three configured plugins are registered, enabled, effective, and free of
load errors at versions replay 0.2.0, apply-patch 0.4.4, and token-usage
0.1.43. The authenticated real-account `/v1/models` response contains 37
unique model routes, exactly the two account-specific Astra routes, no shared
Astra route, and neither retired GPT-5.4 model. The canonical catalog was
atomically changed from 28 to 26 entries by removing only `gpt-5.4` and
`gpt-5.4-mini`; mode 0600 and the five OpenRouter aliases remain.

The structural pre/post difference in error log filenames is explained by
the effective retention limit of 10. The ten newer logs were created at
2026-09-09T20:17:29Z through 20:17:39Z, before activation started, so the
replacement occurred under the old runtime and is not activation data loss.
Planned candidate, rollback, panel-backup, and catalog-backup paths account
for the remaining additions; no auth path or mode changed.

The activation launcher was invoked a second time at 05:51:29Z. It exited 1
at preflight because the intentionally retained panel-backup path already
existed. It did not recreate or mutate the runtime; the successful first
activation and subsequent live readbacks remain authoritative.

Independent final runtime/evidence review returned `PASS` with no blocking
findings. It explicitly classified the second launcher rejection as
non-blocking. The temporary Ghostty launch roots and launcher were moved to
Trash with absence readback; no matching Ghostty process remained. The
stable v7.2.151 rollback image, three-plugin snapshot, manifests, panel
backup, and catalog backup remain intact through the observation window.
No commit, push, branch, worktree, provider inference smoke, or rollback
cleanup was performed.

Final evidence:

- `/Users/taqie/code/proxy-ai-evidence/cliproxyapi-v7.2.155-supplement-20260909T203847Z/evidence/final-post-activation-readback.txt`
- `/Users/taqie/code/proxy-ai-evidence/cliproxyapi-v7.2.155-supplement-20260909T203847Z/evidence/log-retention-diagnosis.txt`
- `/Users/taqie/code/proxy-ai-evidence/cliproxyapi-v7.2.155-supplement-20260909T203847Z/evidence/ghostty-cleanup-readback.txt`

All accepted requirements in the requirement-to-evidence handoff are PASS.
This plan is complete and closed in place, consistent with the repository's
existing plan layout; there is no `implementation-plans/done/` directory.
