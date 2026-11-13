---
kind: implementation-plan
id: cliproxyapi-v7.2.157-upgrade
status: done
target_state: project-state/targets/cliproxyapi-v7.2.157-upgrade.md
created: 2026-09-11
updated: 2026-09-11
revision: 1
base_release: v7.2.156 (d1a024e9400bc65bd78ccd908945cf2eacc2835e)
target_release: v7.2.157 (09a29bd345bc44c473abe7fd07859e32df2ea543)
upstream_delta: 8 commits / 33 files / +2046 -176
local_core_delta: 33 tracked paths / 6 untracked paths
---

# Plan: upgrade the local CLIProxyAPI to v7.2.157

## Goal and boundaries

Move the detached `core/` checkout from the exact upstream `v7.2.156` tag to the
exact upstream `v7.2.157` tag and restore the complete local patch without
changing routing policy or runtime configuration. Runtime activation is a
separate step that requires its own restart-window authorization.

Excluded: a new Git worktree or branch, credential changes, public or LAN
exposure, enabling model-level cooling, live Astra inference, and any commit,
push, merge, or external publication.

## Verified intake

The upstream delta is 8 commits across 33 paths. Only two of those paths are
also carried by the local patch:

- `internal/runtime/executor/claude_executor_execute.go`
- `internal/runtime/executor/claude_executor_stream.go`

In both files the upstream change rewrites the cache-TTL condition near line
238 while the local patch moves stream normalization up from near line 250 and
injects the reasoning replay attempt. The hunks are adjacent but do not overlap,
so a three-way apply resolves them without conflict.

Upstream does not touch `config.example.yaml`, so the upgrade introduces no new
configuration keys. `sdk/api/handlers/openai/openai_responses_handlers.go`
changes by 136 lines, but the `prepareCodexMultiAgentV2Tools` signature and its
call contract are unchanged, so Codex multi-agent compatibility is unaffected.

### Baseline provenance note

The v7.2.156 evidence recorded the merged `git diff HEAD` SHA-256 as
`3e3f842c...`. Recomputing it before this upgrade produced `3bc328ce...` even
though no core file had been modified since that delivery. The difference is an
artifact of git's automatic object-hash abbreviation in diff `index` lines:
`git -c core.abbrev=7 diff HEAD` reproduces `3e3f842c...` exactly. Today's
`git fetch --tags` added objects and pushed the automatic abbreviation from 7 to
8 characters. The worktree content was byte-identical to the v7.2.156 delivery,
so the baseline was intact. Later diff SHAs in this plan are recorded with an
explicit abbreviation length so they stay comparable.

## Behavioral review of the upstream delta

### Claude subagent 1h cache TTL

`6a73f396` stops forcing 5m on subagent requests. A subagent now keeps 1h cache
TTL when the caller asks for it, either through a `cache_control` block with
`ttl: "1h"` or through `extended-cache-ttl-2025-04-11` in the incoming
`Anthropic-Beta` header. Probes and helpers still have both stripped. This is
the change that touches the two locally patched executor files.

### Model-not-found cooldown and rotation

`dde250f1` widens model-not-found classification to HTTP 404 in addition to 400
and 422, and adds the phrase `does not exist or you do not have access to it`.
It also narrows message matching: messages containing `in request`, `in body`,
or `request body` are excluded, and the normalizer no longer folds spaces into
underscores, so a plain `model not found` string no longer matches the
`model_not_found` token.

Effect assessment for the two prefixed Astra routes, required by the Target
State:

- The 12h cooldown for this class is applied inside the `modelKey != ""` branch
  of `Manager.MarkResult`, so it writes `state.NextRetryAfter` on the per-model
  state, not on the whole credential. `modelKey` is derived from `result.Model`
  with a `result.RouteModel` fallback, and inference requests always carry a
  model, so the per-model path is the one that applies.
- A genuine 404 on `codex-1/gpt-6-astra` therefore cools that model on that
  account and lets routing rotate to `codex-2/gpt-6-astra`. Other models on the
  same account stay available. This matches the commit intent and is bounded.
- `codex.model-level-cooling` is a different knob. It only scopes Codex
  `usage_limit_reached` quota cooldowns and is read solely by
  `internal/runtime/executor/codex_executor.go`. It remains unset.
- Cooling itself is enabled for these credentials: `runtime/config.yaml` sets no
  `disable-cooling` at any level, `home.enabled` is off, and the global
  `quotaCooldownDisabled` atomic defaults to false. The new 404 path is
  therefore live.
- v7.2.157 additionally makes this branch respect `disableCooling`, which
  v7.2.156 ignored. For any credential that disables cooling the new release is
  strictly safer than the old one.
- Prefix resolution for the two Astra routes is untouched by upstream and stays
  covered by the local `sdk/cliproxy/service_model_prefixes_test.go`.

### Remaining upstream commits

`3ae9093d` treats Codex model-capacity errors as bootstrap overload failures and
broadens capacity-phrase matching. `25913086` preserves nested error details and
`sequence_number` in the Responses stream. `bd03aabc` preserves prewarm input and
allows named tool outputs in the Responses websocket. `4dce5f3a` ignores null and
empty finish reasons in the OpenAI-to-Gemini response translator. `638ed7e1`
handles a CRLF split across chunk boundaries during SSE validation. `09a29bd3`
removes a sponsor block from the README files only.

## Implementation sequence

1. Record the source, patch, and runtime baseline.
2. Save a named recovery stash covering tracked and untracked paths.
3. Check out the exact `v7.2.157` tag and reapply the stash.
4. Verify that both upstream and local behavior survive in the two overlapping
   files, and that the 33 + 6 path inventory is intact.
5. Run focused and full Go tests, gofmt, the server build, and the plugin unit
   and race suites.
6. Assess the model-not-found classification change explicitly.
7. Update image metadata and rollout fixtures to `v7.2.157`.
8. Build the candidate plugin bundle and the custom panel into an isolated
   candidate root.
9. Build the candidate image, verify OCI metadata, and run the isolated smoke.
10. Run the Management Center verification and a final self-review.
11. Activate only after a separate restart-window authorization, then perform the
    full post-activation readback.

## Verification matrix

| Outcome | Verification | Result |
|---|---|---|
| 3 | `git rev-parse HEAD`, inventory, `git diff HEAD --check`, overlap inspection | PASS |
| 6 | focused Go tests, `go test ./... -count=1`, gofmt, server build and `--help` | PASS |
| 6 | plugin `go test ./...` and `go test -race ./...` | PASS |
| 6 | rollout harness, cleanup harness, Management Center suite, lint, typecheck, build | PASS |
| 4 | cooldown source analysis plus `runtime/config.yaml` readback | PASS |
| 4 | `docker compose config --quiet`, `bash -n` on both rollout scripts | PASS |
| 2 | candidate plugin and panel manifests | PASS |
| 2 | candidate image OCI metadata, isolated smoke, cleanup | PASS |
| 5 | pre-activation runtime readback and rollback tag | PASS |
| 5 | rollback plugin snapshot matching the active plugin set | PASS |
| 1 | activation and post-activation readback | PASS |

## Activation inputs

- Candidate image: `cliproxyapi-local:v7.2.157-claude-replay-plugin-astra`.
- Candidate root: `runtime/candidates/v7.2.157/5a1-v7.2.157-20260911T085733Z/`.
- Rollback image: `cliproxyapi-local:rollback-v7.2.156-before-v7.2.157-20260911`.
- Rollback plugin snapshot: `runtime/plugins/linux/arm64/.rollback-v7.2.156-d1a024e/`.

Neither older snapshot may be used. `.rollback-v7.2.155-7fac6b1/` holds replay
`ac7ba9d4...` and `.rollback-v7.2.151-5208aec/` holds `f770ab5e...`, while the
active plugin is `8c325deb...`. With either one, `recreate-proxy.sh` aborts on
the active-plugin comparison before making any change.

## Stop rules

Stop and report if the stash apply conflicts in a way that cannot preserve both
upstream and local behavior, if the path inventory drifts from 33 + 6, if any
test or build fails, if the candidate smoke reports fewer than three effective
plugins or anything other than exactly two prefixed Astra routes, or if the
active runtime changes state at any point before an authorized activation.

## Result

All steps are complete and recorded in
[`docs/outputs/cliproxyapi-v7.2.157-preparation.md`](../outputs/cliproxyapi-v7.2.157-preparation.md).
The user authorized the restart window on 2026-09-12, the one-shot rollout
exited 0, and the post-activation readback confirmed the exact `v7.2.157` image,
three effective plugins, 46 models with exactly two prefixed Astra routes,
unchanged routing, five mounts, loopback-only ports, `unless-stopped`, and
`RestartCount=0`. The rollback image, plugin snapshot, and panel backup remain
available.
