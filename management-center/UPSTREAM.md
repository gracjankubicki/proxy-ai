# Upstream source

This directory is a source archive of CLI Proxy API Management Center. It is
kept without Git metadata so `proxy-ai` remains a plain local workspace rather
than another repository.

- Repository: https://github.com/router-for-me/Cli-Proxy-API-Management-Center
- Commit: `d249ff008e0bc2803deb23fb3e2c62418a1e8d17`
- Release available at intake: `v1.22.9`
- Archive URL: https://codeload.github.com/router-for-me/Cli-Proxy-API-Management-Center/tar.gz/d249ff008e0bc2803deb23fb3e2c62418a1e8d17
- Package manager contract: Bun `1.3.14`, as declared by upstream `package.json`

Build and verify the local panel from the workspace root:

```bash
./scripts/build-management-center.sh
```

The script runs the complete upstream verification suite in a pinned Bun
container and atomically stages the single-file output as
`runtime/static/management.html`.

For a controlled upstream update, download a new exact commit into a temporary
directory, compare it with this source, reapply the local clear-block change,
run the full build script, and update the commit above. Never replace this
directory from a moving branch without recording the exact commit.
