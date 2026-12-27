#!/usr/bin/env bash
# Run a Go command against the v8.1.4 candidate tree in the pinned toolchain.
set -euo pipefail
exec docker run --rm -v /Users/taqie/code/proxy-ai/runtime/candidates/v8.1.39-upgrade/upstream-clean:/workspace \
  -v proxy-ai-go-mod-cache:/go/pkg/mod -v proxy-ai-go-build-cache:/root/.cache/go-build \
  -e GOFLAGS=-buildvcs=false -w /workspace golang:1.26-bookworm "$@"
