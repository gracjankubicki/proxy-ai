---
kind: plan
id: cliproxyapi-v8.0.59-upgrade
status: superseded
version: 1
---

# Upgrade CLIProxyAPI v8.0.57 -> v8.0.59 (zastepuje niewdrozony kandydat v8.0.58; bez restartu do "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-11-07 "tak"). Produkcja v8.0.57.
Zakres v8.0.57->v8.0.58 zrecenzowany READY w docs/implementation-plans/cliproxyapi-v8.0.58-upgrade.md. Config bez zmian.

## Zmiany wzgledem kandydata v8.0.58

| Obszar | Zmiana | Dowod |
|---|---|---|
| Przeniesienie latek | stash -u z v8.0.58 na v8.0.59, apply bez konfliktow; tresc patcha identyczna | PATCH_CONTENT_SAME, untracked 24/24 |
| Wspolne pliki (5) | claude_executor.go/_execute/_stream/_tokens, claude_openai-responses_request.go scalone automatycznie. Upstream dodal tylko pinResponsesSystemItemPlacement (ustawienie kontekstu przed tlumaczeniem) i umieszczanie srodkowych system items w miejscu; nasze LimitClaudeRequestImages przed NewDoc, prepareReasoningReplayPluginDoc, ValidateClaudeImageLimits na koncowych bajtach i compaction (rola nie-systemowa) pozostaja na swoich miejscach | rg w plikach; testy executor/translator ok |
| Plugin replay | przebudowany, w configu wylaczony | plugin-build.log 0 |

## Dowody

runtime/logs/upgrade-v8.0.59/:

- core-full-check.log (sumy plikow, .cmd): gofmt 0, build 0, TEST_EXIT=0 (104 pakiety), VET_EXIT=1 wylacznie host_test.go:1637
  kopia sync.Once - ten sam komunikat na czystym v8.0.59 (clean-vet.log VET_EXIT=1).
- image-provenance.log: 445efc2b, revision c5251b57; staged-diff-sha.txt 5554b340.
- izolowany kandydat: GATE_EXIT=0, modele 97=97 missing=[] extra=[], compaction x2, codex shape, web search order,
  deferred e2e x3, TS3 live, trasy, config bez zmian, 0 panic.
- test-rollout.log: 24/24.

Rollback: v8.0.57, Compose z compose-backup-path.txt (image v8.0.57), wtyczki .rollback-v8.0.57-1a78fae0 (zgodne z aktywnymi).
runtime/docker-compose.yml wskazuje v8.0.59.

Rollout: `bash runtime/logs/upgrade-v8.0.59/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer (codex-2/gpt-6.1-sol/medium): READY w rundzie 1, brak findings.

## Status

Zastapiony przez v8.0.60 (2026-11-08), niewdrozony.
