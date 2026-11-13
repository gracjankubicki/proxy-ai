---
kind: plan
id: cliproxyapi-v8.0.56-upgrade
status: superseded
version: 1
---

# Upgrade CLIProxyAPI v8.0.53 -> v8.0.56 (bez restartu do zgody "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-11-05 "tak"). Produkcja v8.0.53
(od 2026-11-04 12:12Z; od restartu 586x HTTP 200, 2x 503, 0 panic). Config bez zmian.

## Zmiany wzgledem v8.0.53

| Obszar | Zmiana | Dowod |
|---|---|---|
| Przeniesienie latek | stash -u latek v8.0.53 na v8.0.56, 3-way apply; 20 wspolnych plikow, 2 konflikty | patch-before-merge.diff, patch-after-merge.diff, local-patch-v8.0.53.tgz, untracked 24/24 |
| internal/pluginhost/host.go | upstream dodal usageStates/maxPendingUsageRecords; nasze reasoningReplayMu/Owners zachowane obok (pola i inicjalizacja) | pluginhost ok |
| sdk/cliproxy/service_codex_models_test.go | nasze oczekiwanie applyModelPrefixes(defaultModels, "", false) + lista obrazow upstreamu z gpt-image-2.6 | sdk/cliproxy ok |
| Modele | nowe z upstreamu: gpt-image-2.6, -flare, -sunburst na codex-1, codex-2 i wspolnie (9 pozycji); zadnego ubytku | verify-candidate.log extra=[9], missing=[] |
| Plugin replay | przebudowany (API wtyczek: drobna zmiana), w configu wylaczony; pozostale identyczne z aktywnymi | plugin-build.log 0 |
| Config, panel | bez zmian | config-base.sha256, PANEL_SAME |

## Dowody

runtime/logs/upgrade-v8.0.56/:

- core-full-check.log (sumy 73 plikow, komenda core-full-check.cmd): gofmt 0, build 0, VET_EXIT=1, TEST_EXIT=1, 102 pakiety ok.
  Wszystkie trzy porazki wystepuja na czystym v8.0.56 bez naszych latek:
  - vet: internal/pluginhost/host_test.go:1637 kopia sync.Once (clean-vet.log VET_EXIT=1, ten sam komunikat);
  - TestInPlaceByteWritesAreReviewed: nowy upstreamowy internal/kvstore/bolt_store.go bez wpisu w liscie reviewed
    (clean-two-tests.log FAIL, cand-two-tests.log FAIL, ten sam plik);
  - TestServerResponsesWebsocketReauthorizesEachTurn: pelne logi -v x100 na obu drzewach w tym samym obrazie Go
    (reauth-v-x100-clean.log, reauth-v-x100-cand.log, z komenda, HEAD i sha staged; podsumowanie reauth-causes.log):
    czysty 58/100 FAIL, kandydat 59/100 FAIL; KAZDA porazka w obu drzewach to wylacznie `testing.go:1464: TempDir
    RemoveAll cleanup` (katalog auth/logs niepusty przy sprzataniu), zero porazek asercji reautoryzacji.
    Wczesniejszy licznik reauth-x100.log (71/82) zastapiony tym dowodem.
- image-provenance.log: c22d7657, revision 585f97de; staged-diff-sha.txt d26cfd9d.
- izolowany kandydat: GATE_EXIT=1 wylacznie przez porownanie modeli z produkcja (94 vs 85: 9 nowych gpt-image-2.6,
  missing=[]). Pozostale bramki 0: compaction x2, codex shape, web search order, deferred e2e x3, TS3 live, trasy
  (w tym claude-1, codex-1, codex-2), config bez zmian, 0 panic. Lista models-candidate.txt (94) jest wzorcem rolloutu.
- test-rollout.log: 24/24.

Rollback: v8.0.53, Compose z compose-backup-path.txt (image v8.0.53), wtyczki .rollback-v8.0.53-2012aa43.
runtime/docker-compose.yml wskazuje juz v8.0.56.

Rollout: `bash runtime/logs/upgrade-v8.0.56/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer (codex-2/gpt-6.1-sol/medium): runda 1 NOT READY (P2: brak dowodu przyczyn porazek reauth); po pelnych logach -v x100 READY, brak otwartych findings.

## Status

Zastapiony przez v8.0.57 (2026-11-05), niewdrozony.
