# Upstream source

This directory is a source archive of CLI Proxy API Management Center. It is
kept without Git metadata so `proxy-ai` remains a plain local workspace rather
than another repository.

- Repository: https://github.com/router-for-me/Cli-Proxy-API-Management-Center
- Commit: `98adea3111c90721ad458d7c9b547376e2829b9e`
- Release available at intake: `v1.29.9`
- Archive URL: https://codeload.github.com/router-for-me/Cli-Proxy-API-Management-Center/tar.gz/98adea3111c90721ad458d7c9b547376e2829b9e
- Package manager contract: Bun `1.4.3`, as declared by upstream `package.json`

Build and verify the local panel from the workspace root:

```bash
./scripts/build-management-center.sh
```

The script runs the complete upstream verification suite in a pinned Bun
container and atomically stages the single-file output as
`runtime/static/management.html`.

For a controlled upstream update, download a new exact commit into a temporary
directory, compare it with this source, reapply the local clear-block and account-models changes,
run the full build script, and update the commit above. Never replace this
directory from a moving branch without recording the exact commit.

## Local changes (v1.29.9, 2026-12-27)

- Quota page: "Clear local block" button calling `/codex-autoban/clear` (clears the
  codex-token-usage plugin block and the core cooldown).
- System page: "Sync account models" button and per-account model parameter table
  backed by the local core endpoints `/models/accounts` and `/models/accounts/refresh`.
- Translations for the clear-block button in every shipped locale (en, ru, zh-CN,
  zh-TW, vi, ko, tr). The patch is kept in
  `runtime/logs/upgrade-v8.1.39/panel-local-patch.diff`.
