---
kind: plan
id: cliproxyapi-v8.0.60-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.0.57 -> v8.0.60 (zastepuje niewdrozone kandydaty v8.0.58 i v8.0.59; bez restartu do "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-11-08 "tak"). Produkcja v8.0.57.
Zakresy v8.0.57->v8.0.58 i v8.0.58->v8.0.59 zrecenzowane READY (plany cliproxyapi-v8.0.58-upgrade.md,
cliproxyapi-v8.0.59-upgrade.md). Config bez zmian.

## Zmiany wzgledem kandydata v8.0.59

| Obszar | Zmiana | Dowod |
|---|---|---|
| Przeniesienie latek | stash -u z v8.0.59 na v8.0.60, apply bez konfliktow; tresc patcha identyczna | PATCH_CONTENT_SAME, untracked 24/24 |
| Wspolne pliki (3) | claude_executor_stream.go: upstream odlacza zadanie upstream po message_stop i doczytuje body (pula polaczen); nasze LimitClaudeRequestImages, prepareReasoningReplayPluginDoc, replayAttempt.observe/complete i wrapClaudeReasoningReplayCompletion pozostaja na miejscach (wrap konsumuje kanal out niezaleznie od drenazu po close(out)); selector.go i test websocket scalone automatycznie | rg w pliku; testy executor ok w powtorzeniach |
| Plugin replay | przebudowany, w configu wylaczony | plugin-build.log 0 |

## Dowody

runtime/logs/upgrade-v8.0.60/:

- core-full-check.log (sumy, .cmd): gofmt 0, build 0, 103 pakiety ok; VET_EXIT=1 (host_test.go sync.Once, znany upstream);
  TEST_EXIT=1 wylacznie przez TestCodexWebsockets_KeepalivePingDuringUpload_NonstreamSessionless.
- keepalive: pliki codex_websockets* nie sa objete latkami. keepalive-all-x200-{clean,cand}.log (200 przebiegow wszystkich 3
  testow keepalive, ten sam obraz Go, naglowki z HEAD/sha/load): czysty 2/200 FAIL, kandydat 2/200 FAIL, te same testy
  (_Sessionless, _WithSession) i ten sam `panic: close of closed channel` z haka testu
  (codex_websockets_executor_test.go:2647 zamyka inWriteHook przy ponownym zapisie). keepalive-x200-*: wariant
  _NonstreamSessionless 0/200 w obu. baseline-{clean,cand}.log: przerwana seria -count=50 na kandydacie przez ten panic.
  Wniosek: flaky test upstreamu.
- image-provenance.log: 177b4de8, revision 91e0dee8; staged-diff-sha.txt cdeb67cb.
- izolowany kandydat: GATE_EXIT=0, modele 97=97, compaction x2, codex shape, web search order, deferred e2e x3, TS3 live,
  trasy, config bez zmian, 0 panic.
- test-rollout.log: 24/24.

Rollback: v8.0.57, Compose z compose-backup-path.txt (image v8.0.57), wtyczki .rollback-v8.0.57-1a78fae0.
runtime/docker-compose.yml wskazuje v8.0.60.

Rollout: `bash runtime/logs/upgrade-v8.0.60/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer (codex-2/gpt-6.1-sol/medium): READY w rundzie 1, brak findings.

## Wdrozenie

2026-11-08 13:13Z (polecenie "restartuj", po READY): ROLLOUT_OK, image 177b4de8, replay 1a78fae0 (wylaczony), 2 pluginy, 97 modeli. prod-smoke.log 9/9 completed, lista modeli = kandydat. prod-live.log: search_order, deferred e2e, compaction endpoint - 0. Po smoke: 32 HTTP 200, 0 bledow 4xx/5xx, panic 0, replay_unavailable 0, restarts 0. Stan wczytany: web search loaded=10, session-affinity loaded=2.
