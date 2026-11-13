---
kind: target-state
id: cliproxyapi-v7.2.155-upgrade
status: done
source: https://github.com/router-for-me/CLIProxyAPI/releases/tag/v7.2.155 and accepted conversation draft
created: 2026-09-09
updated: 2026-09-10
plan: ../../cliproxyapi-v7.2.155-upgrade.md
---

# Target State: CLIProxyAPI v7.2.155 upgrade

## Results after local deployment

1. The active local proxy runs on an image based on the exact upstream `v7.2.155` release.
2. The upgrade preserves Claude replay and compaction, late-cancel handling, Kimi/OpenRouter tool links, account routing, Astra, the local model catalog, and the custom Management Center.
3. The local proxy includes the accepted upstream changes from `v7.2.152` through `v7.2.155`, including Kimi Responses support, Codex tool-schema and multi-agent fixes, sequential Claude streaming blocks, and auth, session, and plugin fixes.
4. Both Codex accounts retain round-robin routing, session affinity, strict account routes, OpenRouter models, and both Astra entries without regression.
5. All three configured plugins remain registered and enabled, and the custom Management Center remains available.
6. OAuth records, replay state, logs, loopback-only bindings, persistent mounts, `unless-stopped`, and a verified rollback remain intact.
7. Full tests, builds, and an isolated candidate smoke pass before a separately authorized runtime activation. A fresh live Claude tool-loop is not a closure requirement.
8. Local GPT-5.4 and GPT-5.4 Mini selector entries follow the upstream removal when `v7.2.155` no longer advertises them from the active accounts.

## User and flow

The local Codex client continues to select shared, account-specific, and OpenRouter models through `cliproxyapi-local` without losing existing sessions, routing rules, tools, or management access.

## Requirements and invariants

The source base is the exact upstream tag. Local behavior is preserved semantically, not only by reapplying a textual patch. Secrets stay out of tracked files and diagnostic output. Runtime activation remains recoverable and cannot occur from an interactive command that would cut off the active Codex session.

## Scope and exclusions

Scope includes the core source, local patch, replay plugin, custom panel, model catalog, candidate image, documentation, verification, and a later controlled activation. It excludes a new worktree, new providers, credential changes, public or LAN exposure, automatic rollback cleanup, and runtime activation without a separate authorization.

## Proof of success

The exact source tag and local-change inventory are recorded; focused and full core tests, plugin race and ABI checks, management verification, required builds, configuration validation, and isolated candidate smoke pass. After separate authorization, runtime readback confirms the expected image, model inventory, account routing, plugins, panel, mounts, bindings, restart policy, restart count, and rollback.

## Acceptance

On 2026-09-09 the user wrote `akceptuję Target State i realizację`, accepting the result, the implementation scope, and the recommended upstream removal of GPT-5.4 and GPT-5.4 Mini when they are no longer advertised.

## Implementation status

approved -> in_progress -> verified -> **done**

## Annexes

Preparation evidence (2026-09-09) is recorded in the supplemental allowlisted
archive at
`/Users/taqie/code/proxy-ai-evidence/cliproxyapi-v7.2.155-supplement-20260909T203847Z/`.
The freeze inventory remains 32 tracked plus 6 untracked core paths; the
current implementation inventory is 33 tracked plus 6 untracked because
`core/Dockerfile` is the tracked candidate metadata path. Cleanup and rollout
harnesses pass, and the isolated candidate smoke passes with the active
runtime unchanged. Runtime activation, real-account readback, the conditional
catalog decision, and post-activation comparison remain open by design.

The final candidate rebuild readback is
`cliproxyapi-local:v7.2.155-claude-replay-plugin-astra`, image
`sha256:4bddd1470937fea5793286de24c37ac0daf3185d9c2ab1040db97a8c75675ecf`,
with OCI/binary build date `2026-09-09T20:50:29Z` and the exact target commit
`7fac6b15bcfe5ea55c18c9eaec8e5b7e6457d974`. The final supplemental archive
readback contains 16 manifest entries and 16 matching archive members. The
post-rebuild mount status had a formatting-only raw discrepancy; the
normalized readback is PASS and is recorded in
`active-invariant-post-rebuild-normalized-summary.txt`. Candidate cleanup
readback remains PASS with zero temporary containers and roots. These are
pre-activation facts; the active runtime is still on the rollback image.

The final current-source `go test ./...` and server build/binary smoke pass.
Independent targeted re-review resolved all seven preparation findings and
returned `READY_FOR_ACTIVATION_GATE`. This is readiness for the user's
separate activation decision, not evidence that the runtime has already been
switched.

The separately authorized activation completed at 2026-09-10T05:04:56Z.
The active container now runs the exact v7.2.155 candidate image
`sha256:4bddd1470937fea5793286de24c37ac0daf3185d9c2ab1040db97a8c75675ecf`,
is healthy with restart count 0 and `unless-stopped`, retains the five
persistent mounts and loopback-only ports, and serves both root and the custom
Management Center with HTTP 200. All three configured plugins are registered,
enabled, effective, version-matched, and free of load errors.

The authenticated real-account model readback contains 37 unique routes,
including exactly `codex-1/gpt-6-astra` and `codex-2/gpt-6-astra`, no shared
Astra route, and neither retired GPT-5.4 selector. The canonical model catalog
was therefore atomically reduced from 28 to 26 entries by removing only
`gpt-5.4` and `gpt-5.4-mini`; its mode remains `0600`. The rollback image,
three-plugin snapshot, manifests, panel backup, and catalog backup remain
available.

The structural log-path difference is expected retention rather than
activation data loss: the effective `error-logs-max-files` value is 10, and
the ten replacement error logs were created at 2026-09-09T20:17:29Z through
20:17:39Z, before activation began. Final evidence is recorded in
`final-post-activation-readback.txt` and `log-retention-diagnosis.txt` under
the supplemental evidence directory. Final independent runtime/evidence
review remains the last closure gate.

The independent final runtime/evidence review returned `PASS` with no
blocking findings. It confirmed that the second launcher invocation was a
non-blocking preflight rejection caused by the intentionally retained panel
backup and made no runtime change. The Target State is complete; rollback
artifacts remain intentionally retained.
