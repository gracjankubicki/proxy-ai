---
kind: plan
id: cliproxyapi-v8.0.42-upgrade
status: active
version: 2
---

# Upgrade CLIProxyAPI v8.0.35 -> v8.0.42 (bez restartu do zgody "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-10-24 "tak"). Zastepuje niewdrozonego kandydata v8.0.38 (docs/implementation-plans/cliproxyapi-v8.0.38-upgrade.md, review READY) i zawiera wszystkie jego zmiany lokalne bez zmian merytorycznych. Produkcja bez zmian zachowania poza zmianami upstream v8.0.39-v8.0.42.

## Zmiany wzgledem kandydata v8.0.38

| Obszar | Zmiana | Dowod |
|---|---|---|
| Przeniesienie latek | stash latek v8.0.38 nalozony na v8.0.42 bez konfliktow (11 plikow wspolnych z upstreamem, merge automatyczny); backup local-patch-v8.0.38.tgz, stash "local patches on v8.0.38 before v8.0.42" | patch-before-merge.diff |
| Nakladanie z upstream | upstream c2dfec28/d495e24c/43f27e3a mapuje model_context_window_exceeded w chat/responses; nasze lokalne TS1 dotycza innych sciezek (legacy /v1/completions, WebSocket response.failed - PR #6818 nadal OPEN), wiec nic nie usunieto. df860eb9 (deferred web search przez tool outputs) dziala na itemach bez wynikow - nasz restore wynikow web search nie dotyka itemow bez wpisu w cache. Compaction w translatorze nadal tylko lokalnie | testy translatora i handlerow w core-full-check.log |
| d946c4fb (SIWC) | nie dotyczy: zadne konto codex nie ma use_siwc ani siwc | sprawdzenie plikow auth (bez wypisywania sekretow) |
| Wtyczka replay | go.mod: dyrektywa go 1.26.0 -> 1.26.10 (go mod tidy po podbiciu Go w upstream 633a294f; jedyna roznica); przebudowana 6aa5be82, w configu nadal wylaczona | plugin-build.log, plugin-go.mod.before |
| Config | bez zmian (config.example.yaml zmienil tylko komentarz cloak_mode) | config-base.sha256 = 55c33325 = produkcja |
| Compose | runtime/docker-compose.yml -> cliproxyapi-local:v8.0.42, build args VERSION v8.0.42, COMMIT bc064340, BUILD_DATE 2026-10-24T19:26:04Z (P2 review); kopia do rollbacku nadal runtime/backups/docker-compose.yml.before-v8.0.36.20261021T063033Z (v8.0.35) | test-rollout.log |

## Dowody

runtime/logs/upgrade-v8.0.42/:

- core-full-check.log: Go 1.26.10, build 0, test 0 (103 pakiety ok, zero FAIL; flaky TestResponsesInterruptStopsHTTPUpstream i test Home przeszly). GOFMT_EXIT=1 i VET_EXIT=1 identyczne na czystym archiwum v8.0.42 (clean-baseline-fmt-vet.log): gofmt 2 pliki testow upstream, vet internal/home/cluster_balance_regression_test.go (Home nieuzywany). Pusty fingerprint w logu (wywolanie bez listy plikow, P3 review) uzupelnia core-patch-manifest.txt: 69 plikow, git diff sha 690136af, najnowszy mtime 19:21:45Z sprzed startu testow 19:22:32Z.
- image-provenance.log: c8fc67c0, revision bc064340.
- isolated-run.out GATE_EXIT=1 wylacznie przez verify-candidate.log FAILS=3: claude-1/claude-opus-5 429 (cooldown konta), or-glm-5.3 route+stream 401 "User not found" (klucz OpenRouter). prod-route-compare.log: te same wyniki na produkcji v8.0.35 (429, 401), claude-2 200. Pozostale bramki 0: compaction e2e x2, codex shape, kolejnosc web search, deferred e2e x3, Antigravity 4/4, TS3 live, clear-block 200/503, modele 79=79, config niezmieniony, 0 panic, replay_unavailable 0.
- test-rollout.log: 24/24.

Rollback: v8.0.35, Compose z kopii powyzej, wtyczki .rollback-v8.0.35-8395ce4e (zgodne z aktywnymi).

Rollout: `bash runtime/logs/upgrade-v8.0.42/rollout.sh` wylacznie po "restartuj". Skutek jednorazowy jak w v8.0.38: miss cache wynikow web search dla starego klucza.

## Review

task_reviewer: runda 1 NOT READY (P2 build args Compose z v8.0.38, P3 pusty fingerprint) - obie poprawione; delta READY.

## Aktywacja

2026-10-24 19:35:54Z ROLLOUT_OK (obraz c8fc67c0, replay 6aa5be82, 79 modeli). prod-smoke.log: 7 tras 200; claude-1 429 cooldown i or-glm-5.3 401 jak przed upgradem. Pliki stanu zaladowane po restarcie, 0 panic, 0 error.
