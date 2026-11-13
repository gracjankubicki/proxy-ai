---
kind: plan
id: cliproxyapi-v8.0.44-upgrade
status: ready-pending-restart
version: 1
---

# Upgrade CLIProxyAPI v8.0.42 -> v8.0.44 (bez restartu do zgody "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-10-26 "mozesz przygotowac upgrade"). Produkcja v8.0.42; zawiera nasze lokalne logi (web search outcome + tool-input rejected z niewdrozonego kandydata v8.0.42-wsdiag2) na bazie v8.0.44. Zachowanie produkcji bez zmian poza zmianami upstream v8.0.43-v8.0.44.

## Zmiany wzgledem v8.0.42

| Obszar | Zmiana | Dowod |
|---|---|---|
| Przeniesienie latek | stash latek v8.0.42 (+ logi wsdiag2) na v8.0.44; 4 konflikty rozwiazane | patch-before-merge.diff, patch-after-merge.diff |
| rpc_schema.go/types_test.go/rpc_schema_test.go | upstream v8.0.44 dodal schema v7 (RequestInterceptorOmitBody) i test selection_id; nasz ReasoningReplayPlugin/SchemaVersionReasoningReplay zachowany obok - oba pola i oba testy | core-full-check.log (pakiet pluginhost/pluginabi ok) |
| WebSocket response.failed (TS1, nasz PR #6818/#6676) | upstream v8.0.44 sam przejal strukture (helper handleErr + generyczny drain zbuforowanego bledu przez PendingStreamError pod `duplex \|\| !completed`). Wziety upstream; dolozone TYLKO nasze unikalne: response.failed konczy ture (completed=true, failedTerminal), reset na response.created, oraz jawny drain bledu po response.failed (bo completed=true pomija generyczny drain) | testy ./sdk/api/handlers/openai Websocket/Interrupt/Duplex ok 8.7s |
| vet | upstream v8.0.43 (2bb6ac6f) naprawil lostcancel z v8.0.42 - VET_EXIT=0 (bylo 1) | core-full-check.log |
| Flaky interrupt | upstream v8.0.43 (84e83441) naprawil wyscigi testow websocket - TestResponsesInterruptStopsHTTPUpstream przechodzi, 103 pakiety 0 FAIL | core-full-check.log |
| Wtyczka replay | go.mod go 1.26.10 (bez zmian vs v8.0.42); przebudowana 4fcc2e3b, w configu wylaczona | plugin-build.log |
| Config | bez zmian (config.example.yaml tylko deprecacja discovery) | config-base.sha256 = produkcja |

## Dowody

runtime/logs/upgrade-v8.0.44/:

- core-full-check.log: Go 1.26.10, build 0, vet 0, test 0 (103 pakiety, zero FAIL). GOFMT_EXIT=1 tylko 2 pliki testow upstream (baseline, jak w v8.0.42).
- image-provenance.log: 23429c9b, revision 1f917e77.
- isolated-run.out GATE_EXIT=1 wylacznie przez verify-candidate.log FAILS=1: claude-1/claude-opus-5 429 (cooldown konta); prod-route-compare.log pokazuje to samo 429 na produkcji v8.0.42, claude-2 200. Pozostale bramki 0: compaction x2, codex shape, web search order, deferred e2e x3, TS3 live, clear-block 200/503, modele 80=80, config niezmieniony, 0 panic, replay_unavailable 0. or-glm-5.3 juz dziala (nowy klucz).
- test-rollout.log: 24/24.

Rollback: v8.0.42, Compose runtime/backups/docker-compose.yml.before-v8.0.42-wsdiag.20261024T211255Z (image v8.0.42), wtyczki .rollback-v8.0.42-6aa5be82 (zgodne z aktywnymi).

Rollout: `bash runtime/logs/upgrade-v8.0.44/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer: READY (runda 1), P3 nieblokujace (odcisk staged diffa dopisany: staged-diff-sha.txt).
