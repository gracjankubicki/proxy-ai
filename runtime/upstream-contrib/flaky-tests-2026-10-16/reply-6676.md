Good catch, fixed in COMMIT_6676. `response.failed` now closes the local interrupt window too. It carries no completed output, so this branch only calls `localInterrupt.end()` and leaves `completed`/`completedOutput` as they were; the existing end-of-stream handling for a failed turn is unchanged.

`TestForwardResponsesWebsocketClosesLocalInterruptWindowAtTerminalEvent` now has a `response.failed` case. It failed before the fix (the late interrupt was accepted) and passes after it, also with `-race -count=20`.
