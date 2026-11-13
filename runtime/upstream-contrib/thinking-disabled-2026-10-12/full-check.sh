#!/usr/bin/env bash
# Full gofmt/build/vet/test of a CLIProxyAPI checkout in golang:1.26-bookworm.
# Usage: full-check.sh <repo-dir> <log-file> [file-to-fingerprint...]
# The log keeps the complete stdout/stderr of every step plus exit codes.
set -u
REPO=$1 LOG=$2
shift 2
{
  echo "=== $(date -u +%FT%TZ) repo=$REPO"
  git -C "$REPO" log -1 --format='HEAD=%H %s'
  echo "DIFF_STAT (uncommitted):"; git -C "$REPO" status --short
  echo "SHA256:"; (cd "$REPO" && shasum -a 256 "$@")
} > "$LOG"
docker run --rm -v "$REPO":/src -w /src \
  -v proxy-ai-go-mod-cache:/go/pkg/mod -v proxy-ai-go-build-cache:/root/.cache/go-build \
  golang:1.26-bookworm bash -c '
    go version
    echo "--- gofmt -l"; out=$(gofmt -l ./internal ./sdk ./cmd); echo "$out"; [ -z "$out" ]; echo "GOFMT_EXIT=$?"
    echo "--- go build ./cmd/server"; go build -o /tmp/server ./cmd/server; echo "BUILD_EXIT=$?"
    echo "--- go vet ./..."; go vet ./...; echo "VET_EXIT=$?"
    echo "--- go test ./..."; go test ./... ; echo "TEST_EXIT=$?"
  ' >> "$LOG" 2>&1
echo "DOCKER_EXIT=$?" >> "$LOG"
grep -E '_EXIT=|^FAIL|^go version' "$LOG"
echo "OK_PACKAGES=$(grep -c '^ok' "$LOG")"
