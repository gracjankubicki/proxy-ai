---
kind: plan
id: cliproxyapi-v8.0.58-upgrade
status: superseded
version: 1
---

# Upgrade CLIProxyAPI v8.0.57 -> v8.0.58 (bez restartu do zgody "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-11-06 "tak"). Produkcja v8.0.57. Config bez zmian.

## Zmiany

| Obszar | Zmiana | Dowod |
|---|---|---|
| Przeniesienie latek | stash -u latek z v8.0.57 na v8.0.58, apply bez konfliktow; tresc patcha identyczna (diff bez index/@@ pusty) | patch-before-merge.diff, patch-after-merge.diff, PATCH_CONTENT_SAME, untracked 24/24 |
| Upstream v8.0.58 | 28 plikow: cooldown Claude z czasem ponowienia, terminal responses w conductor_execution, Claude<->Gemini tool results, odrzucanie nieobslugiwanych hosted image, gpt-6-chat-thinking w katalogu. Wspolny z latkami tylko config.example.yaml; API wtyczek bez zmian | pluginhost ok |
| Plugin replay | przebudowany, w configu wylaczony; pozostale identyczne | plugin-build.log 0 |
| Modele | 97 = produkcja 97 (produkcja ma juz gpt-6-chat-thinking z odswiezenia katalogu upstream; konta codex-1/2 go oficjalnie nie maja - raport katalogu unverified) | verify-candidate.log missing=[] extra=[] |

## Dowody

runtime/logs/upgrade-v8.0.58/:

- core-full-check.log (sumy plikow, komenda .cmd): gofmt 0, build 0, VET_EXIT=1, TEST_EXIT=1, 102 pakiety ok.
  FAIL: TestInPlaceByteWritesAreReviewed (znany upstream, bolt_store.go) oraz TestSessionCache_GetAndRefresh.
- baseline-clean.log / baseline-cand.log (pelne -v, x50, ten sam obraz Go, HEAD, sha staged, load), baseline-summary.log:
  - vet sync.Once i bolt_store invariant: oba drzewa;
  - TestSessionCache_GetAndRefresh x50: 50/50 PASS w obu drzewach. Pojedyncza porazka w pelnym przebiegu
    ("after 60ms = '', false") to test czasowy (TTL 100 ms, sleep 60 ms, t.Parallel) przy load average 6-8
    na hoscie. auth-pkg-x5-{clean,cand}.log: pelny pakiet sdk/cliproxy/auth 5x ok w obu drzewach.
    Nasza latka session_cache.go dodaje tylko zapis do pliku stanu (markDirtyLocked, writer); upstream nie zmienil
    session_cache w v8.0.58. Przyczyna pojedynczej porazki: obciazenie (hipoteza, niepotwierdzona).
  - TestServerResponsesWebsocketReauthorizesEachTurn: czysty 25/50, kandydat 15/50 FAIL, wylacznie TempDir cleanup;
  - TestResponsesInterruptStopsHTTPUpstream: czysty 13/50, kandydat 2/50, "http upstream was not canceled" (upstream flaky).
- image-provenance.log: 64bf5ed8, revision e5e6ad1e; staged-diff-sha.txt dcd01f44.
- izolowany kandydat: GATE_EXIT=0. Compaction x2, codex shape, web search order, deferred e2e x3, TS3 live, trasy,
  modele 97=97, config bez zmian, 0 panic.
- test-rollout.log: 24/24.

Stan produkcji przed upgradem (2026-11-06): restart kontenera 07:33Z wynikal z restartu hosta (uptime); 29x HTTP 500
o 16:07 i 17:14 lokalnie: DNS w kontenerze (`lookup chatgpt.com on 127.0.0.11:53: no such host`); 21:16 przejsciowe
503 po PROTOCOL_ERROR od OpenAI na codex-1. Nie dotyczy kodu proxy.

Rollback: v8.0.57, Compose z compose-backup-path.txt, wtyczki .rollback-v8.0.57-1a78fae0.
runtime/docker-compose.yml wskazuje v8.0.58.

Rollout: `bash runtime/logs/upgrade-v8.0.58/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer (codex-2/gpt-6.1-sol/medium): READY w rundzie 1, brak findings.

## Status

Zastapiony przez v8.0.59 (2026-11-07), niewdrozony.
