---
kind: plan
id: cliproxyapi-v8.0.57-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.0.53 -> v8.0.57 (zastepuje niewdrozony kandydat v8.0.56)

Kontrakt: rutynowy upgrade wg wzorca poprzednich. Zgoda uzytkownika 2026-11-05: "przygotuj, a potem zrob restart"
(restart po READY reviewera). Produkcja v8.0.53. Kandydat v8.0.56 (READY) zastapiony; plan v8.0.56 opisuje
zmiany v8.0.53 -> v8.0.56 i pozostaje waznym zrodlem dla tego zakresu. Config bez zmian.

## Zmiany wzgledem kandydata v8.0.56

| Obszar | Zmiana | Dowod |
|---|---|---|
| Przeniesienie latek | stash -u latek z v8.0.56 na v8.0.57, apply bez konfliktow; tresc patcha identyczna (diff bez linii index/@@ pusty) | patch-before-merge.diff, patch-after-merge.diff, PATCH_CONTENT_SAME, untracked 24/24 |
| Upstream v8.0.57 | 26 plikow: kolejka usage, Responses-Lite image_generation, count_tokens 501 neutralne dla dostepnosci, Devin/Meta. Wspolne z latkami tylko pluginabi/types.go i pluginhost/rpc_client.go (scalone automatycznie) | pluginhost ok |
| Plugin replay | przebudowany (pluginabi +8 linii), w configu wylaczony; pozostale identyczne | plugin-build.log 0 |
| Dockerfile | nasza zmiana dolaczona do indeksu (po pierwszym `git add` zostala poza indeksem; tresc bez zmian) | staged-diff-sha.txt |

## Dowody

runtime/logs/upgrade-v8.0.57/:

- core-full-check.log (sumy plikow, komenda core-full-check.cmd): gofmt 0, build 0, VET_EXIT=1, TEST_EXIT=1, 100 pakietow ok.
- baseline-clean.log i baseline-cand.log (pelne -v, ten sam obraz Go, naglowki z HEAD i sha staged), podsumowanie
  baseline-summary.log:
  - vet: kopia sync.Once w host_test.go - oba drzewa (upstream, znane z v8.0.56);
  - TestInPlaceByteWritesAreReviewed: kvstore/bolt_store.go - oba drzewa (upstream, znane);
  - TestServerResponsesWebsocketReauthorizesEachTurn x50: czysty 28 FAIL, kandydat 28 FAIL, wylacznie TempDir RemoveAll cleanup;
  - TestResponsesInterruptStopsHTTPUpstream x50: czysty 7 FAIL ("http upstream was not canceled"), kandydat 0 FAIL;
    pojedyncza porazka w pelnym przebiegu kandydata = ten sam flaky upstreamu;
  - TestEnsureClientsWaitsForPreviousTargetClose (tryb home, nieuzywany) x50: 50/50 PASS w obu drzewach; pojedyncza
    porazka w pelnym przebiegu nie powtorzyla sie (przyczyna nieustalona, test upstreamu, kod home bez naszych latek).
- image-provenance.log: 040c90b8, revision c2f402b4; staged-diff-sha.txt 0e50d3ca.
- izolowany kandydat: GATE_EXIT=1 wylacznie przez 9 nowych gpt-image-2.6 (missing=[]), jak w v8.0.56; lista modeli identyczna
  z kandydatem v8.0.56. Pozostale bramki 0: compaction x2, codex shape, web search order, deferred e2e x3, TS3 live, trasy,
  config bez zmian, 0 panic.
- test-rollout.log: 24/24.

Rollback: v8.0.53, Compose z compose-backup-path.txt (image v8.0.53), wtyczki .rollback-v8.0.53-2012aa43.
runtime/docker-compose.yml wskazuje v8.0.57.

Rollout: `bash runtime/logs/upgrade-v8.0.57/rollout.sh` po READY.

## Review

task_reviewer (codex-2/gpt-6.1-sol/medium): READY w rundzie 1, brak findings.

## Wdrozenie

2026-11-05 16:40Z (polecenie "przygotuj, a potem zrob restart", po READY): ROLLOUT_OK, image 040c90b8, replay 1a78fae0 (wylaczony), 2 pluginy, 94 modele (85 + 9 gpt-image-2.6). prod-smoke.log 9/9 completed, lista modeli = kandydat. prod-live.log: search_order, deferred e2e, compaction endpoint - 0. Pierwsze 10 min: 30/30 HTTP 200, panic 0, replay_unavailable 0. Stan wczytany: web search loaded=10, session-affinity loaded=4 (2 wygasle pominiete).
