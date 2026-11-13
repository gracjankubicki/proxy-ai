## Problem

`TestAntigravityBlockedHintPersistenceDoesNotBlockPublicationOrOtherAccounts` fails intermittently on `dev` (9 of 400 runs on v8.0.31, always at the same assertion):

```
antigravity_models_registration_test.go:827: authB models were not published while authA persistence was stalled
```

The test waits on `authBProbed`, which the test server signals when it has answered authB's probe, not when authB's models are published. It then runs a foreground `manager.Update` that changes authB's prefix. If authB's probe result has not been applied yet, `applyAntigravityModelHints` (via `executeAntigravityModelRefresh` → `probeAndRegisterAntigravityModels`) correctly discards it, because `antigravityAuthModelSettingsEqual` compares the prefix and the auth changed after the probe started. The test calls `manager.Update` directly and never runs the service's own update handling, so nothing registers authB again, and the final check fails.

## Change

Test only. After `authBProbed`, wait for `ClientSupportsModel(authB.ID, "gemini-3-flash")` with the same one-second budget before the update. This is the property the test name describes (authA's stalled persistence must not block authB's publication), and it orders the publication before the prefix change.

## Tests

`go test -count=400 -run '^TestAntigravityBlockedHintPersistenceDoesNotBlockPublicationOrOtherAccounts$' ./sdk/cliproxy`: 9 failures before, 0 after; 50 runs with `-race` pass. `gofmt`, `go build ./cmd/server`, `go vet ./...` and `go test ./...` pass on Go 1.26.
