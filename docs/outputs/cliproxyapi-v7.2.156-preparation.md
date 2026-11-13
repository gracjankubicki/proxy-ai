# CLIProxyAPI v7.2.156 delivery evidence

Date: 2026-09-10

## Source and preservation

- Upstream base: `v7.2.155` / `7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974`.
- Target and current detached HEAD: `v7.2.156` / `d1a024e9400bc65bd78ccd908945cf2eacc2835e`.
- Verified upstream delta: 10 commits, 103 paths.
- Original and merged local inventory: 33 tracked plus 6 untracked paths; no missing or additional core paths.
- Retained recovery stash: `0da8124683d10b26499025be50b4550b7258935d` (`cliproxyapi-v7.2.155-local-before-v7.2.156-upgrade-20260910`).
- Merged `git diff HEAD` SHA-256: `3e3f842cd08de1caa62cb3f1d127bf6ab9a0d8c86819bbbf38b0a3fe56a7128a`.
- `git diff HEAD --check`: PASS; unresolved conflicts: 0.

## Verification

- Focused Go packages covering plugin API/ABI/host, registry, Codex models, Claude/OpenAI-compatible executors, management handlers, SDK handlers, service/auth/session: PASS.
- Full current-source `go test ./... -count=1`: PASS.
- Server compile, `--help` binary smoke, and repository-wide gofmt check: PASS.
- Replay plugin `go test ./... -count=1`: PASS.
- Replay plugin `go test -race ./... -count=1`: PASS.
- Recreate/rollback harness: 439 passed, 0 failed.
- Candidate cleanup harness: 8 passed, 0 failed.
- Management Center: 437 passed, 0 failed; lint, typecheck, and production build PASS.
- Docker Compose configuration and shell syntax checks: PASS.

## Candidate and rollback

- Candidate root: `runtime/candidates/v7.2.156/4a1-v7.2.156-20260910T065356Z/`.
- Candidate image: `cliproxyapi-local:v7.2.156-claude-replay-plugin-astra` / `sha256:4b0a67b518075e88d4a4dee6871602e34d6dfb92d7a5138b5015f0b5dbae6d13`.
- OCI metadata: version `v7.2.156`, revision `d1a024e9400bc65bd78ccd908945cf2eacc2835e`, created `2026-09-10T06:48:50Z`, Linux ARM64.
- Candidate plugin manifest SHA-256: `98a6d0a6c3ea5acf53de3391bc4baeffadf2bff4d23755f240c956d5048900ef`.
- Candidate panel manifest SHA-256: `a82eb99fbc7225e887b0e47272354a6a957440415d63557d2ed4d1f84896634c`.
- Isolated candidate smoke: PASS; root, Management Center, models, all three effective plugins, exactly two prefixed Astra routes, no shared Astra route, restart count 0, and cleanup confirmed.
- Rollback image: `cliproxyapi-local:rollback-v7.2.155-before-v7.2.156-20260910` / `sha256:4bddd1470937fea5793286de24c37ac0daf3185d9c2ab1040db97a8c75675ecf`.
- Rollback plugin snapshot: `runtime/plugins/linux/arm64/.rollback-v7.2.155-7fac6b1/`.
- Rollback plugin manifest SHA-256: `3de41663617df352627a3e277258a328da9b295214ffa7dc945ecdfc8e66d12f` with all three file modes, sizes, and checksums read back successfully.

## Active runtime after authorized activation

- The user separately authorized the restart window with `oki restart`.
- The one-shot rollout completed at `2026-09-10T07:50:39Z`.
- Active image: `cliproxyapi-local:v7.2.156-claude-replay-plugin-astra` / `sha256:4b0a67b518075e88d4a4dee6871602e34d6dfb92d7a5138b5015f0b5dbae6d13`.
- OCI metadata: version `v7.2.156`, revision `d1a024e9400bc65bd78ccd908945cf2eacc2835e`, created `2026-09-10T06:48:50Z`, Linux ARM64.
- Status: running; restart count: 0; restart policy: `unless-stopped`.
- Root and Management Center: HTTP 200.
- Mount contract remains five persistent mounts with the static panel read-only.
- Published ports remain loopback-only.
- Routing remains `round-robin` with session affinity; `optimize-multi-agent-v2` remains enabled; `model-level-cooling` remains absent/false.
- Authenticated plugin readback: `claude-responses-replay` 0.2.0, `cpa-apply-patch` 0.4.4, and `codex-token-usage` 0.1.43 are registered, enabled, effective, and error-free.
- Authenticated model readback: 46 entries; exactly `codex-1/gpt-6-astra` and `codex-2/gpt-6-astra`; no shared Astra route; GPT Image 2.5 variants are present.
- Active plugin and panel checksums match the candidate manifests.
- Rollback image, rollback plugin snapshot, and pre-activation panel backup remain available.
- The container remained stable on a second readback with the same start time and `RestartCount=0`.
- No live Astra inference request was sent.
- Two auxiliary `cliproxyapi-local:retry-*` tags remain. They do not affect the active image or rollback and are not removed because image cleanup was outside the accepted scope.

Independent subagent review was not performed because the user explicitly prohibited subagents. The primary agent performed the plan and implementation self-review and does not present it as independent review.
