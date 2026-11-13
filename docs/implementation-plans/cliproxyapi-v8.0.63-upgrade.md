---
kind: plan
id: cliproxyapi-v8.0.63-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.0.61 -> v8.0.63 (obejmuje v8.0.62; bez restartu do "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-11-10 "tak przygotuj"). Produkcja v8.0.61
(wdrozona 2026-11-09 09:17Z). Config bez zmian.

## Co wnosi v8.0.62 + v8.0.63

v8.0.62: wycofanie ponownego uzycia polaczen Claude i drenazu po message_stop (z v8.0.60), wspolne blokady modeli
dla rownowaznych zapisow nazwy, rozpoznawanie rozszerzen user-agent Claude Code, materializacja top-level cache_control,
kompensacja wazonego routingu dla sticky sesji, stabilizacja testow Codex refresh/websocket.
v8.0.63: modele claude-fable-5-2 i gemini-omni-1.2-flash w rejestrze, baseline Claude Code CLI 2.1.321, preserved thinking
dla Fable 5.2, image_generation bez reasoning, -login-proxy, watcher auth-dir.

## Przeniesienie latek

| Obszar | Zmiana | Dowod |
|---|---|---|
| Wspolne pliki (7) | config.example.yaml, pluginhost/rpc_client.go, claude_executor_stream.go, openai_responses_websocket_forward.go, selector.go, pluginabi/types.go, types_test.go; wszystkie scalone automatycznie | git stash apply bez konfliktow |
| Tresc latek | identyczna | PATCH_CONTENT_SAME |
| claude_executor_stream.go | upstream wraca do ctx zadania i `defer close(out)` przed zamknieciem body (stan sprzed v8.0.60); nasze LimitClaudeRequestImages, prepareReasoningReplayPluginDoc, replayAttempt.observe/complete, wrapClaudeReasoningReplayCompletion na miejscach | rg w pliku |
| Nieśledzone | 24/24 identyczne | UNTRACKED_SAME |
| Plugin replay | przebudowany (80c2529a), w configu wylaczony | plugin-build.log 0 |

## Dowody

runtime/logs/upgrade-v8.0.63/:

- core-full-check.log (sumy, .cmd): build 0, 103 pakiety ok.
  GOFMT_EXIT=1: claude_thinking_replay_test.go i codex_stream_bootstrap_buffering_test.go - pliki upstreamu poza latkami;
  gofmt -l na czystym v8.0.63 (klon /tmp, clean-dir.txt) zwraca te same dwa pliki.
  VET_EXIT=1: host_test.go:1637 sync.Once (znany upstream).
  TEST_EXIT=1 wylacznie przez TestServiceHeartbeatFailoverDoesNotDrainBlockingScope (sdk/cliproxy).
- heartbeat-x50-{clean,cand}.log: ten test -count=50: czysty 3/50 FAIL, kandydat 4/50 FAIL, ten sam komunikat
  (service_executionregistry_test.go:1454). Plik testu nie jest objety latkami. Wniosek: niestabilny test upstreamu.
- image-provenance.log: cb3fa48b, revision 6db7d4b8 (v8.0.63); staged-diff-sha.txt 9a0d0046.
- izolowany kandydat (powtorzony po przerwanym pierwszym przebiegu; kontener i katalog przerwanego usuniete):
  GATE_EXIT=0, modele 100=100, compaction x2, codex shape, web search order, deferred e2e x3, TS3 live, trasy,
  clear-block, config bez zmian, 0 panic, 0 replay_unavailable.
- Lista modeli produkcji urosla 97 -> 100 przed upgradem: claude-fable-5-2 (wspolny, claude-1, claude-2) pochodzi z
  katalogu kont na v8.0.61; kandydat ma te same 100.
- test-rollout.log: 24/24.

Rollback: v8.0.61, Compose z compose-backup-path.txt (image v8.0.61), wtyczki .rollback-v8.0.61-fdfae088 (identyczne z
aktywnymi; manifest wygenerowany i sprawdzony wzgledem sum, rozmiarow i trybow). runtime/docker-compose.yml wskazuje v8.0.63.

Rollout: `bash runtime/logs/upgrade-v8.0.63/rollout.sh` wylacznie po "restartuj".

## Aneks: claude-fable-5-2 w katalogu Codexa (2026-11-10, polecenie "tak dodaj go")

- Na produkcji v8.0.61 zapytanie do claude-fable-5-2 konczy sie bledem upstreamu: "Claude Code 2.1.280 does not support
  this model; version 2.1.290 or newer is required". v8.0.63 podnosi baseline Claude Code do 2.1.321.
- fable-5-2-candidate.log: izolowany kandydat v8.0.63 (osobny kontener, kopia auth, usuniety po tescie):
  claude-fable-5-2, claude-1/claude-fable-5-2, claude-2/claude-fable-5-2 -> completed, tekst "OK".
- Katalog: raport 20261110T111508229396Z (zrodla ok), decyzja runtime/model-catalog/decisions/2026-11-10-claude-fable-5-2.json.
  Tylko wpis wspolny (bez wariantow kont, jak pozostale modele Claude). Okno 1 000 000 i poziomy low..max z
  Anthropic /v1/models; domyslnie medium (nadpisanie jak claude-fable-5 i 5-1, oficjalnie high).
  catalog-fable-5-2-apply.log: Codex wczytal 46 modeli, kopia ~/.codex/backups/model_catalog.json.20261110T121623.bak.
- Model zadziala w Codexie dopiero po restarcie proxy na v8.0.63 i restarcie Codexa.

## Wdrozenie

2026-11-10 11:16Z (polecenie "restartuj", po READY): ROLLOUT_OK, image cb3fa48b, replay 80c2529a (wylaczony), 2 pluginy, 100 modeli. prod-smoke.log 10/10 completed (9 standardowych + claude-fable-5-2), lista modeli = kandydat. prod-live.log: search_order, deferred e2e, compaction endpoint - 0. Po smoke: 32 HTTP 200, 0 bledow 4xx/5xx, panic 0, replay_unavailable 0, restarts 0. Stan wczytany: web search loaded=10, session-affinity loaded=10 kept=10 (2 wygasle pominiete). Pozostaje restart Codexa przez uzytkownika, aby katalog z claude-fable-5-2 zostal wczytany.

## Review

task_reviewer (oczekiwane codex-2/gpt-6.1-sol/medium wg ~/.codex/agents/task-reviewer.toml; potwierdzone w turn_context
sesji 01a1c515: model codex-2/gpt-6.1-sol, reasoning_effort medium): READY w rundzie 1, brak findings.
