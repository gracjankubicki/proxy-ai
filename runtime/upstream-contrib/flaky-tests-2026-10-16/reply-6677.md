Agreed, fixed in COMMIT_6677. The sleep loop is gone. The test now installs a `ModelRegistryHook` before the refresh and waits for `OnModelsRegistered` for authB with `gemini-3-flash`. The registry calls the hook after its state is updated, so the signal is the publication itself, not a poll. The hook is reset in `t.Cleanup`.

The test passed 400 runs without `-race` and 100 runs with `-race`.
