# CLIProxyAPI v7.2.157 delivery evidence

Date: 2026-09-11

## Source and preservation

- Upstream base: `v7.2.156` / `d1a024e9400bc65bd78ccd908945cf2eacc2835e`.
- Target and current detached HEAD: `v7.2.157` / `09a29bd345bc44c473abe7fd07859e32df2ea543`.
- Verified upstream delta: 8 commits, 33 paths, +2046 -176.
- Overlap between upstream-changed and locally patched paths: exactly 2 files,
  `internal/runtime/executor/claude_executor_execute.go` and
  `internal/runtime/executor/claude_executor_stream.go`.
- Original and merged local inventory: 33 tracked plus 6 untracked paths; no missing or additional core paths.
- Retained recovery stash: `51d53cf1b7cb74eca48ed0ec6e61e3dfcc8f46d6` (`cliproxyapi-v7.2.156-local-before-v7.2.157-upgrade-20260911`), 39 paths.
- Stash reapply produced zero conflicts; no conflict markers remain in any Go file.
- Merged `git -c core.abbrev=8 diff HEAD` SHA-256: `77d25fc8eae4a28af95213b2388b181f63381147cfc9809c134552e2c51735b9`.
- `git diff HEAD --check`: PASS; unresolved conflicts: 0.

### Baseline SHA provenance

The v7.2.156 evidence recorded `3e3f842c...` for the merged diff. The
pre-upgrade recomputation returned `3bc328ce...` with no core file modified
since that delivery. `git -c core.abbrev=7 diff HEAD` reproduced `3e3f842c...`
exactly, confirming the worktree was byte-identical and that the difference came
only from git widening automatic hash abbreviation from 7 to 8 characters after
this session's `git fetch --tags`. Diff SHAs are now recorded with an explicit
abbreviation length.

## Merge correctness in the two overlapping files

- Upstream behavior present: `subagent1h := isSubagent && helps.ClaudeSubagentRequests1h(...)` with the rewritten cache-TTL branches in both files.
- Local behavior present: `prepareReasoningReplayPlugin`, the relocated `SetBoolIfDifferent` stream normalization, and `replayAttempt.observe` / `complete` in both files.

## Verification

- Focused Go packages covering the Claude and Codex executors, executor helpers, auth cooldown, client errors, and the OpenAI-to-Gemini translator: PASS.
- Full current-source `go test ./... -count=1`: PASS, exit 0, 92 packages `ok`.
- Repository-wide `gofmt -l`: clean.
- Server compile and `--help` binary smoke: PASS.
- Replay plugin `go test ./... -count=1`: PASS.
- Replay plugin `go test -race ./... -count=1`: PASS.
- Recreate/rollback harness: 439 passed, 0 failed.
- Candidate cleanup harness: 8 passed, 0 failed.
- Management Center: 437 passed, 0 failed; lint, typecheck, and production build PASS.
- Docker Compose configuration and `bash -n` checks on both rollout scripts: PASS.

## Routing and cooling assessment

- `runtime/config.yaml` keeps `routing.strategy: round-robin`, `session-affinity: true`, `session-affinity-ttl: 1h`, and `codex.optimize-multi-agent-v2: true`.
- No `disable-cooling` key exists at any level and `home.enabled` is off, so cooling is active for these credentials.
- `codex.model-level-cooling` remains absent, therefore false.
- The widened model-not-found classification writes its 12h cooldown to the per-model state inside the `modelKey != ""` branch of `Manager.MarkResult`, so a 404 on one prefixed Astra route cools that model on that account and rotates to the other account rather than disabling the credential.
- v7.2.157 makes that branch respect `disableCooling`, which v7.2.156 ignored.

## Candidate and rollback

- Candidate root: `runtime/candidates/v7.2.157/5a1-v7.2.157-20260911T085733Z/`.
- Candidate image: `cliproxyapi-local:v7.2.157-claude-replay-plugin-astra` / `sha256:9f9e27247161b766c807d7de75cbe7492671288d1310ab6615de79ae2b747075`.
- OCI metadata: version `v7.2.157`, revision `09a29bd345bc44c473abe7fd07859e32df2ea543`, created `2026-09-11T08:55:19Z`, Linux ARM64.
- Candidate plugin manifest SHA-256: `98a6d0a6c3ea5acf53de3391bc4baeffadf2bff4d23755f240c956d5048900ef`.
- Candidate panel manifest SHA-256: `a82eb99fbc7225e887b0e47272354a6a957440415d63557d2ed4d1f84896634c`.
- Both manifest checksums are identical to the v7.2.156 candidate because the plugin and panel sources did not change, which also confirms the builds are reproducible.
- Isolated candidate smoke: PASS; running, restart count 0, three registered/enabled/effective plugins with no load errors, exactly two prefixed Astra routes, no shared Astra route, and the smoke container removed afterwards.
- Rollback image: `cliproxyapi-local:rollback-v7.2.156-before-v7.2.157-20260911` / `sha256:4b0a67b518075e88d4a4dee6871602e34d6dfb92d7a5138b5015f0b5dbae6d13`.
- Rollback plugin snapshot: `runtime/plugins/linux/arm64/.rollback-v7.2.156-d1a024e/`.
- Rollback plugin manifest SHA-256 entries match the currently active plugin set:
  `claude-responses-replay` `8c325deb1648bea38b9548c24dbbe66805159b71dd8e600956b67da25342ba31` mode `0644`,
  `cpa-apply-patch` `4278df81a36cfff988c4a91fcbc1c925a8cb918a529084d6b2ad959871e50dec` mode `0755`,
  `codex-token-usage` `6b56cd0acbcd93fa1254b9cdb7f2d7c2b5431c791d3493a3b24e8a5392a5bf2c` mode `0755`.
- The snapshot was validated against the exact rules `recreate-proxy.sh` applies: exact directory membership, the rollback manifest `jq` schema, and per-plugin filename, version, mode, size, and checksum equality with the active plugin directory.

### Rollback snapshot correction

Independent review found that no rollback snapshot matched the active plugin
set. Both pre-existing snapshots hold an older replay plugin than the active
`8c325deb...`:

- `.rollback-v7.2.151-5208aec/` holds `f770ab5e...`.
- `.rollback-v7.2.155-7fac6b1/` holds `ac7ba9d4...`.

`recreate-proxy.sh` compares the active plugin set against the supplied rollback
snapshot before it changes anything, so passing either stale snapshot would have
aborted the rollout with `active plugin differs from stable snapshot`. The guard
runs before any mutation, so this was a rollout-blocking gap rather than a risk
to the running container. The matching `.rollback-v7.2.156-d1a024e/` snapshot
above was created to close it and is the only snapshot valid for this
activation.

## Active runtime before activation

- Active image was `cliproxyapi-local:v7.2.156-claude-replay-plugin-astra` / `sha256:4b0a67b5...` throughout preparation.
- Status running, restart count 0, restart policy `unless-stopped`, start time unchanged at `2026-09-10T07:50:38Z` across the whole preparation session.
- Five persistent mounts with the static panel read-only; published ports remained loopback-only.
- Root and Management Center: HTTP 200 before and after every candidate operation.

## Active runtime after authorized activation

- The user separately authorized the restart window on 2026-09-12 with `oki zrob restart`.
- The one-shot rollout ran `scripts/recreate-proxy.sh` with explicit candidate and rollback inputs and exited 0. It was not run under `launchctl`.
- Rollout log (`runtime/logs/recreate-proxy.log`): recreate requested `20:34:47Z`, panel backup retained `20:34:48Z`, `readiness passed phase=rollout all_plugins=true` `20:34:52Z`, and `recreate completed image_id=sha256:9f9e2724... stable_rollback_retained=true panel_backup_retained=true`.
- Active image: `cliproxyapi-local:v7.2.157-claude-replay-plugin-astra` / `sha256:9f9e27247161b766c807d7de75cbe7492671288d1310ab6615de79ae2b747075`.
- OCI metadata: version `v7.2.157`, revision `09a29bd345bc44c473abe7fd07859e32df2ea543`, created `2026-09-11T08:55:19Z`.
- Status running; restart count 0; restart policy `unless-stopped`; started `2026-09-12T20:34:50Z`.
- The container remained stable on a second readback with the same start time and `RestartCount=0`.
- Mount contract remains five persistent mounts with the static panel read-only; published ports remain loopback-only.
- Root and Management Center: HTTP 200.
- Authenticated plugin readback: `claude-responses-replay`, `codex-token-usage`, and `cpa-apply-patch` are registered, enabled, effective, and error-free.
- Authenticated model readback: 46 entries; exactly `codex-1/gpt-6-astra` and `codex-2/gpt-6-astra`; no shared Astra route; GPT Image 2.5 variants are present.
- Routing remains `round-robin` with session affinity; `optimize-multi-agent-v2` remains enabled; `model-level-cooling` remains absent/false.
- Active plugin checksums match the candidate manifest, and the active panel matches the candidate panel.
- Panel backup before activation: `runtime/backups/v7.2.157/management-v7.2.156-before-v7.2.157-20260912T203446Z.html`.
- Rollback image `cliproxyapi-local:rollback-v7.2.156-before-v7.2.157-20260911` and the plugin snapshot `.rollback-v7.2.156-d1a024e/` remain available.
- No live Astra inference request was sent.

## Independent review

A fresh `task_reviewer` subagent performed the final review after implementation,
tests, and documentation, at the user's explicit instruction. Round one returned
`REQUIRES_CHANGES` with two blocking findings: no rollback plugin snapshot
matched the active plugin set, and one README sentence still claimed the runtime
had been activated. Both were independently confirmed and fixed. Round two
returned no blocking findings and one non-blocking documentation note about the
second stale snapshot, which was also corrected.
