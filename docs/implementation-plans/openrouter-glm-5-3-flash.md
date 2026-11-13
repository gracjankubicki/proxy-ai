---
kind: implementation-plan
id: openrouter-glm-5-3-flash
status: done
target_state: project-state/targets/openrouter-glm-5-3-flash.md
created: 2026-08-28
updated: 2026-08-28
---

# Plan: GLM 5.3 Flash through OpenRouter

## Goal

Expose `z-ai/glm-5.3-flash` through the existing local OpenRouter integration and make it selectable in Codex like the other OpenRouter models.

## Scope

- add the proxy alias `or-glm-5.3-flash` with the accepted reasoning levels and one-million-token context limit;
- add a matching Codex catalog entry by following the existing `or-glm-5.3` structure;
- verify proxy discovery, Codex catalog resolution, one focused upstream request, and unchanged runtime state;
- update the workspace status and requirement evidence without restarting the container.

## Recommended implementation path

1. Capture sanitized pre-change evidence and create recoverable backups of the runtime configuration and Codex model catalog.
2. Add `z-ai/glm-5.3-flash` to the existing OpenRouter compatibility block as `or-glm-5.3-flash`, with `low`, `high`, and `max` reasoning levels and a `1048576` context limit.
3. Clone the existing `or-glm-5.3` Codex catalog metadata into a new entry, changing only the model identity and Flash-specific user-visible description.
4. Let the existing configuration watcher reload the proxy mapping. Do not restart or recreate `cliproxyapi-local`.
5. Validate the modified YAML and JSON, check for duplicate aliases and catalog slugs, then verify the alias through `/v1/models` and `codex debug models`.
6. Send one small Responses API request through `or-glm-5.3-flash` to prove the OpenRouter route and tool-capable response path.
7. Confirm that the previous models, plugin state, image ID, restart policy, and restart count are unchanged. Complete self-review and record evidence.

## Task checklist

- [x] Capture sanitized pre-change state and create recoverable backups.
- [x] Add the `or-glm-5.3-flash` OpenRouter mapping.
- [x] Add the matching Codex model catalog entry.
- [x] Validate YAML and JSON structure and uniqueness.
- [x] Verify hot reload and model discovery without a container restart.
- [x] Run focused GLM 5.3 Flash requests through the proxy.
- [x] Verify existing models and runtime state remain unchanged.
- [x] Complete self-review, requirement evidence, and knowledge handoff.

## Expected files and state

- `runtime/config.yaml` for the OpenRouter model mapping;
- `~/.codex/model_catalog.json` for the Codex selector entry;
- `README.md`, this plan, and its linked Target State for local status and evidence;
- ignored backup files under `runtime/backups/`.

No core source change, plugin change, new repository, worktree, image build, container restart, or container recreate is expected.

## Tests and verification

- parse `runtime/config.yaml` and `~/.codex/model_catalog.json`;
- assert unique OpenRouter aliases and unique Codex catalog slugs;
- authenticated `GET /v1/models` contains `or-glm-5.3-flash` exactly once;
- `codex debug models` resolves the new entry with `low`, `high`, and `max` reasoning levels;
- one minimal Responses API request through the new alias returns a successful response;
- compare the pre-change and post-change model inventory, container image ID, restart count, restart policy, bindings, and plugin status.

## Risks

- OpenRouter providers differ in their maximum completion limits. The local context declaration will use the common one-million-token limit rather than the largest provider-specific value.
- The Codex App may cache its model catalog until the app is reopened. This does not require a proxy container restart.
- A live upstream smoke has a small OpenRouter usage cost and may fail because of provider capacity or account budget even when the local mapping is correct.

## Blocking questions

None. The user accepted the alias, selector behavior, reasoning levels, unchanged existing models, and the no-restart boundary.

## Decisions and deviations

- 2026-08-28: The user clarified that the model must appear in the Codex selector in the same way as the other models, then accepted the revised Target State and requested implementation.
- 2026-08-28: The user accepted this plan with `wdrazaj`.
- 2026-08-28: The existing `or-glm-5.3` catalog entry was cloned so the Flash variant inherits the same Codex behavior. Only slug, display name, description, and priority differ.
- 2026-08-28: Live OpenRouter requests verified `low`, `high`, and `max`; the `low` request also produced the required function call.

## Requirement-to-evidence matrix

| Requirement | Evidence | Status |
|---|---|---|
| Proxy exposes `or-glm-5.3-flash` | Authenticated `/v1/models` returned the alias exactly once in a 39-model catalog | done |
| Codex exposes the model like the other OpenRouter entries | `codex debug models` resolved `GLM 5.3 Flash (OpenRouter)` with priority `1805` and list visibility | done |
| Tools and accepted reasoning levels are available | Live Responses requests completed for `low`, `high`, and `max`; `low` returned the required `get_probe_value` function call | done |
| Existing models and runtime remain unchanged | Structural comparisons found only the accepted mapping and catalog entry; the base GLM remains present, all plugins remain effective, image ID is unchanged, and `RestartCount=0` | done |

## Knowledge handoff

- Flow: Codex selects `or-glm-5.3-flash`; CLIProxyAPI maps the alias to `z-ai/glm-5.3-flash`; OpenRouter selects an eligible provider.
- Key state: `runtime/config.yaml` owns the proxy mapping, while `~/.codex/model_catalog.json` controls the Codex selector entry and reasoning choices.
- Invariants: the Flash alias is separate from `or-glm-5.3`, uses a `1048576` context limit, and exposes only `low`, `high`, and `max` locally.
- Backups: `runtime/backups/20260828-openrouter-glm-5-3-flash/` contains mode-600 copies of both pre-change files.
- Diagnostics: check authenticated `/v1/models`, then `codex debug models`; if the running app still shows a cached selector, reopen Codex without restarting the proxy container.
- Safe extension: add future OpenRouter variants as separate aliases and catalog entries, then verify each supported reasoning level against the real upstream instead of inferring it from the family name.
