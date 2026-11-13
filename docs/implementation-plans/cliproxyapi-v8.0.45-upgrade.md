---
kind: plan
id: cliproxyapi-v8.0.45-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.0.44 -> v8.0.45 (bez restartu do zgody "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-10-28 "tak przygotujmy").
Produkcja v8.0.44 (aktywna od 2026-10-27 23:05Z). Zachowanie produkcji bez zmian poza zmianami
upstream v8.0.45 oraz poprawka wyscigu w naszej latce /v1/completions.

## Zmiany wzgledem v8.0.44

| Obszar | Zmiana | Dowod |
|---|---|---|
| Przeniesienie latek | stash -u latek v8.0.44 na v8.0.45, `stash apply --index` bez konfliktow (49 plikow staged, 24 nowe) | patch-before-merge.diff, patch-after-merge.diff (po 3139 linii), local-patch-v8.0.44.tgz |
| Wspolne pliki z upstreamem | openai_compat_executor.go, openai_responses_websocket_forward.go (upstream dodal tylko error.event_id), executor/types.go, service_models.go: polaczone automatycznie | core-full-check.log (build/vet 0) |
| Wyscig /v1/completions (nasza latka TS1) | test TestCompletionsStreamTerminalErrorChunkIsTheOnlyError/after_content_then_transport_error padal ok. 1/4 w pelnym pakiecie: select w ForwardStream wybieral losowo miedzy chunkiem bledu a bledem transportu. Poprawka: bledy przechodza przez ten sam przekaznik po ostatnim chunku (relayedErrs w openai_handlers.go) | completions-race-fix.log: -race x50 ok, 6 przebiegow pakietu bez tego testu w FAIL |
| Pluginy | API wtyczek bez zmian (sdk/pluginabi, sdk/pluginapi, internal/pluginhost, go.mod: pusty diff); pluginy identyczne z aktywnymi, replay 4fcc2e3b wylaczony w configu | sumy w candidates/v8.0.45-upgrade/plugins |
| Config | bez zmian (= produkcja) | config-base.sha256 |

## Testy upstream padajace takze na czystym v8.0.45 (baseline, nieblokujace)

clean-baseline-tests.log (klon v8.0.45 bez naszych latek) ma te same FAIL co kandydat:
TestModelsMultiAgentClientConfigAndReload, TestCodexClientModelsResponse* (4), TestCodexConfigurationUpdateCapability
(katalog nie ma juz gpt-5.5, testy go oczekuja), TestInPlaceByteWritesAreReviewed (nowy plik
vertex_partial_args.go bez wpisu w liscie reviewed), TestCodexClientModelsResponseMultiAgentV2FollowsConfig.
TestResponsesInterruptStopsHTTPUpstream flaky: 15/200 na czystym, 16/200 na kandydacie (interrupt-flake-x200.log).
GOFMT_EXIT=1 jak w baseline v8.0.44.

## Dowody

runtime/logs/upgrade-v8.0.45/:

- core-full-check.log: Go 1.26.10, build 0, vet 0, 98 pakietow ok, FAIL tylko baseline powyzej.
- image-provenance.log: fcd8dabb, revision ad8bdd3f (v8.0.45); staged-diff-sha.txt fc2e167d.
- izolowany kandydat (isolated-run.out, gate.log): compaction x2, codex shape, web search order, deferred e2e x3,
  TS3 live, Antigravity 4/4, clear-block 200/503, modele 83=83, rebind quota, cache web search 168h/8192 - wszystko 0.
  GATE_EXIT=1 wylacznie przez codex-2/gpt-6-sol i codex-2/gpt-6-astra HTTP 503: limit tygodniowy codex-2
  wyczerpany do 2026-11-02 07:12; prod-route-compare.log pokazuje ten sam 503 na produkcji v8.0.44, codex-1 200.
- test-rollout.log: 24/24.

Rollback: v8.0.44, Compose z compose-backup-path.txt (image v8.0.44), wtyczki .rollback-v8.0.44-4fcc2e3b
(zgodne z aktywnymi, manifest z sumami).

Rollout: `bash runtime/logs/upgrade-v8.0.45/rollout.sh` wylacznie po "restartuj". runtime/docker-compose.yml
wskazuje juz v8.0.45.

## Review

Oczekuje: task_reviewer (codex-2/gpt-6.1-sol) niedostepny do 2026-11-02 z powodu limitu konta; decyzja uzytkownika.

## Wdrozenie

2026-10-28 07:05Z na polecenie uzytkownika "wybieram upgrade do najnowszej wersji teraz", bez review task_reviewer (codex-2 bez limitu; uzytkownik nie czekal). Pierwsza proba odrzucona przez recreate-proxy.sh przed zmiana kontenera: brak candidate-plugin-manifest.json i management.manifest.json w katalogu kandydata; skopiowane z v8.0.44 (sumy zgodne). Druga proba ROLLOUT_OK, image fcd8dabb, 83 modele, 2 pluginy. prod-smoke.log: 6/6 completed, 0 panic.
