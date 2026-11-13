Fixes #ISSUE.

## Problem

Anthropic rejects a whole request when one image breaks its limits: more than 8000 px on a side, more than 10 MB of base64, more than 3000 px on a side once the request has more than 20 images (the docs say 2000 px; the issue has the measurements), or a body over 32 MB. The proxy forwards image blocks unchanged, so a long session with screenshots fails with a 400 at the 21st image or when the history grows past 32 MB.

## Change

New `helps.LimitClaudeRequestImages`, run on every Claude path (Execute, ExecuteStream, CountTokens with and without upstream count_tokens) right after the request is translated, before cloaking and payload rules:

- Base64 PNG and JPEG images over 8000 px or 10 MB are scaled down to fit (area average, PNG stays PNG unless it is still too large, JPEG quality 85, white background for transparent pixels).
- With more than 20 image blocks (content and `tool_result`), each PNG/JPEG long side is capped at 3000 px.
- If the body is over 32 MB, the oldest images are re-encoded as 1024 px JPEG until it fits, then the oldest are replaced with a short text note. The newest image is never replaced. The note keeps the block's `cache_control`.
- GIF, WebP and URL images are never re-encoded; they count toward the 20 and the body size.
- Images within the limits are sent byte for byte, and the same input gives the same bytes.
- A raster over 100 million pixels is not decoded (it would need several hundred MB to GB of memory) and is left for the validation below; such an image is always over 8000 px.

New `helps.ValidateClaudeImageLimits` checks the final body after payload rules and CCH signing. A request that still breaks a limit gets a local request-scoped 400 with the size and the limit, without an upstream call or a retry on another credential.

The size decision uses the body without its `stream` field, the only field that differs between the Messages and count_tokens paths at that point, so CountTokens reports tokens for the same images Execute sends.

## Tests

- `helps/claude_image_limits_test.go`: over 8000 px (PNG and JPEG), over 10 MB, more than 20 images including `tool_result`, 21 images at exactly 3000 px unchanged, GIF/URL unchanged, determinism, transparent PNG to JPEG, oversize body (shrink oldest first, omit oldest but never newest, growing history across turns), exact 32 MB boundary with and without `stream`, raster too large to decode, benchmarks for an 8100 x 8100 raster alone and in a 30 MB body (about 3.4 s per request).
- `claude_image_limits_test.go`: every path with native and translated (Chat Completions) input; payload rules that add a 9000 px image or a 21st image and a body over 32 MB fail locally on all four paths without an upstream call; Execute and CountTokens send the same images across a sweep of sizes around 32 MB.
- The executor tests fail without the wiring. With it, `go build`, `go vet ./...` and `go test ./...` pass on `dev` (`9cd0de36`), Go 1.26.9. `gofmt -l` lists only `claude_thinking_replay_test.go` and `codex_stream_bootstrap_buffering_test.go`, which are unformatted on `dev` already.

Live through an isolated proxy against `api.anthropic.com`: 21 images at 3001 px return 400 on the current build and 200 with this change, on `/v1/messages` and `/v1/chat/completions`.
