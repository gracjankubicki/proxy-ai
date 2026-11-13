---
kind: plan
id: cliproxyapi-v8.0.64-upgrade
status: superseded
version: 1
---

# Upgrade CLIProxyAPI v8.0.63 -> v8.0.64 (bez restartu do "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-11-10 "Przygotuj upgradzie"). Produkcja v8.0.63
(wdrozona 2026-11-10 11:16Z). Config bez zmian.

## Co wnosi v8.0.64

Narzedzia Claude z odrzucanymi nazwami wlasciwosci (NormalizeClaudeToolPropertyNamesDoc, schemat w opisie), lokalna
kompakcja dla zgodnych endpointow Responses, usuwanie text.format i configuration_update z zadan podsumowania,
thinking.display w podsumowaniach, keepalive WebSocket /v1/responses po upgrade, placeholder reasoning_content dla
wywolan narzedzi Claude przez compat OpenAI, x-app cli-bg jako natywny Claude Code, klasyfikacja bledow w usage.

## Przeniesienie latek

| Obszar | Zmiana | Dowod |
|---|---|---|
| Wspolne pliki (7) | config.example.yaml, config_types.go, claude_executor_execute.go, claude_executor_stream.go, claude_executor_tokens.go, openai_responses_websocket_forward.go, openai_responses_websocket_test.go; scalone automatycznie | git stash apply bez konfliktow |
| Wykonawca Claude | upstream dodaje tylko `helps.NormalizeClaudeToolPropertyNamesDoc(doc)` (4 miejsca); nasze haki replay/TS3 na miejscach (11 trafien rg) | git diff v8.0.63 v8.0.64 |
| Tresc latek | identyczna | PATCH_CONTENT_SAME |
| Nieśledzone | 24/24 identyczne | UNTRACKED_SAME |
| Plugin replay | przebudowany, suma identyczna z aktywnym (80c2529a), w configu wylaczony | plugin-build.log 0 |

## Dowody

runtime/logs/upgrade-v8.0.64/:

- core-full-check.log (sumy, .cmd): build 0, 103 pakiety ok.
  GOFMT_EXIT=1: te same dwa pliki testow upstreamu co w v8.0.63 (claude_thinking_replay_test.go,
  codex_stream_bootstrap_buffering_test.go), poza latkami. VET_EXIT=1: host_test.go:1637 (znany upstream).
  TEST_EXIT=1 wylacznie przez TestClaudeExecutor_ExecuteStream_Translated_ClientDisconnectAfterTerminalEventIsNotFailed
  (InputTokens 5 zamiast 100, OutputTokens 3 zamiast 15). Pelny suite szedl rownolegle z docker build obrazu.
- disconnect-x200-{clean,cand}.log: sam test -count=200: czysty 200/200, kandydat 200/200.
- executor-pkg-x5-{clean,cand}.log: caly pakiet internal/runtime/executor -count=1, 5 przebiegow: czysty 5/5 ok,
  kandydat 5/5 ok.
- Ocena: test nie jest objety latkami (plik upstreamu z v8.0.62). Wartosci 5/3 pochodza z innych testow pakietu
  (glownie upstreamowych; jeden nasz: claude_executor_web_search_results_test.go). Test rejestruje globalny plugin usage
  i czyta pierwszy rekord z kanalu, wiec przy obciazeniu moze odebrac rekord innego testu. Jednorazowy objaw pod
  obciazeniem, niepowtorzony w 200 + 5 przebiegach na obu drzewach. Klasyfikacja: niestabilnosc testu, nie regresja.
- image-provenance.log: f9b46efb, revision 905637da (v8.0.64); staged-diff-sha.txt 4061df7b.
- izolowany kandydat: GATE_EXIT=0, modele 100=100, compaction x2, codex shape, web search order, deferred e2e x3, TS3 live,
  trasy, clear-block, config bez zmian, 0 panic, 0 replay_unavailable.
- test-rollout.log: 24/24.

Rollback: v8.0.63, Compose z compose-backup-path.txt (image v8.0.63), wtyczki .rollback-v8.0.63-80c2529a (identyczne z
aktywnymi; manifest sprawdzony wzgledem sum, rozmiarow i trybow). runtime/docker-compose.yml wskazuje v8.0.64.

Rollout: `bash runtime/logs/upgrade-v8.0.64/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer (oczekiwane codex-2/gpt-6.1-sol/medium wg ~/.codex/agents/task-reviewer.toml; potwierdzone w turn_context
sesji 01a1c7bb: model codex-2/gpt-6.1-sol, reasoning_effort medium): READY w rundzie 1, brak findings. Reviewer potwierdzil
w kodzie mechanizm niestabilnosci testu disconnect (dispatch usage do wszystkich pluginow, capture bierze pierwszy rekord).

## Status

Zastapiony przez v8.0.67 (2026-11-12), niewdrozony.
