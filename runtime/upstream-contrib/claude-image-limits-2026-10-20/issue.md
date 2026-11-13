## Summary

Requests to Claude that carry large images fail with a 400 from Anthropic, and the whole turn is lost. The proxy forwards image blocks as they are, so one oversized screenshot or a long history of images breaks the conversation. A fix is ready in a PR that follows.

Reference: [Vision, request limits](https://platform.claude.com/docs/en/build-with-claude/vision).

## Limits measured against the API (2026-10-20, `claude-opus-5-5` and `claude-haiku-4-5`)

| Request | Result |
|---|---|
| 1 PNG, 8100 px wide | 400 `At least one of the image dimensions exceed max allowed size: 8000 pixels` |
| 1 PNG, 15 MB of base64 | 400 `image exceeds 10 MB maximum` |
| 21 PNGs at 2048, 2500 and 3000 px | 200 |
| 21 PNGs at 3001 px | 400 `exceed max allowed size for many-image requests: 3000 pixels` |
| 20 PNGs at 4000 px | 200 |

The docs give 2000 px for requests with more than 20 images; the API enforces 3000 px. Every image counts toward the 20, including history and `tool_result` images, so a long session with screenshots starts failing at the 21st image.

Through the proxy on `dev`, 21 images at 3001 px fail on both `/v1/messages` and `/v1/chat/completions` with the many-image 400.
