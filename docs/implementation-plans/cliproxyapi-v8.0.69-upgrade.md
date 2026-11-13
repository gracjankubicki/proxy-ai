---
kind: plan
id: cliproxyapi-v8.0.69-upgrade
status: ready-pending-restart
version: 1
---

# Upgrade CLIProxyAPI v8.0.67 -> v8.0.69 (bez restartu do "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-11-13 "tak przygotuj"). Produkcja v8.0.67
(wdrozona 2026-11-12 13:29Z). Config bez zmian. Nowa opcja `server.shutdown-timeout` (v8.0.69) NIE wlaczona: decyzja
uzytkownika otwarta.

## Co wnosi v8.0.68 + v8.0.69

Claude: profile beta zachowane przez tury watku (`ClaudeThreadBetaStore`, executor reuzywany przy reloadzie przez
`WithConfig`); typowane czesci thinking w translatorze Responses. Codex: zwalnianie claimow odswiezania przy bledach przed
wyslaniem, odroczenie przy wybudzeniach macOS; backoff odrzuconych odswiezen. Gemini: podpisy mysli przez rundy narzedzi.
Walidacja poziomow rozumowania, MAX_TOKENS -> finish_reason length, Devin, tunel WebSocket /v1/tunnel, exit code przy
bledach startu. v8.0.69: opcjonalny `server.shutdown-timeout` (domyslnie wylaczony).

## Przeniesienie latek

| Obszar | Zmiana | Dowod |
|---|---|---|
| Wspolne pliki (5) | config.example.yaml, claude_executor.go, claude_executor_execute.go, claude_executor_stream.go, service_executors.go; konflikty w claude_executor.go i service_executors.go | git stash apply |
| Konflikt claude_executor.go | oba importy (cliproxysession, pluginapi), oba pola (`threadBetas`, `reasoningReplay`); `NewClaudeExecutor(cfg, reasoningReplay...)` z naszej latki inicjuje tez `threadBetas`; upstreamowe `prepareClaudeThreadBetas` i `WithConfig` bez zmian | patch-content-delta.diff |
| Konflikt service_executors.go | upstream: przy reloadzie reuzycie istniejacego executora Claude przez `previous.WithConfig(cfg)`; nasze: `NewClaudeExecutor(cfg, s.pluginHost)` dla nowego. `WithConfig` kopiuje strukture, wiec zachowuje host replay; jedyne miejsce konstrukcji przekazuje `s.pluginHost` (rg) | patch-content-delta.diff |
| Nowy test (nasz nieśledzony claude_reasoning_replay_plugin_test.go) | TestClaudeExecutorWithConfigKeepsReasoningReplayHost: WithConfig zachowuje host replay i wspolny store beta | withconfig-cand.log (PASS x3; mutacja `e.reasoningReplay = nil` w WithConfig -> FAIL) |
| Pozostala tresc latek | bez zmian (delta: kontekst + komentarz w service_executors.go) | patch-content-delta.diff (31 linii) |
| Nieśledzone | zbior 24/24 ten sam; zmieniony tylko plik testu powyzej | untracked-before.txt, local-patch-v8.0.67.tgz |
| Plugin replay | przebudowany, suma identyczna z aktywnym (80c2529a), w configu wylaczony | plugin-build.log 0 |

## Dowody

runtime/logs/upgrade-v8.0.69/:

- core-full-check.log (aktualne sumy, po dopisaniu testu): gofmt: te same dwa pliki testow upstreamu; build 0; vet: znany
  host_test.go:1637; **TEST_EXIT=0, 105 pakietow ok**.
- core-full-check-run1.log (przed dopisaniem testu): TEST_EXIT=1 przez nowy pakiet upstreamu internal/wstunnel (3 testy).
  wstunnel-x20-{clean,cand}.log: pakiet pada w -count=20 na obu drzewach, za kazdym razem na innym tescie (czysty:
  CloseAndRevoke..., kandydat: UnknownWebSocketOpcode...). Pakiet poza latkami, tunel nieuzywany. Flake upstreamu.
- targeted-cand.log: executor (ThreadBeta|ReasoningReplay|ClaudeThinkingReplay|WithConfig) i sdk/cliproxy
  (Executor|Claude|Reload|StatePersistence) -count=3: EXIT 0/0.
- image-provenance.log: 3f021cb1, revision f7ae8fee (v8.0.69); staged-diff-sha.txt 3587aac9.
- Izolowany kandydat - trzy przebiegi:
  - failed-run1/ (07:34:58Z start): GATE_EXIT=1. /v1/models po 8 s zwrocil pusta liste, management config pusty,
    verify/codex_shape/compaction: `RemoteDisconnected`; search_order: T1 HTTP 400 x3, potem 200; e2e x3, TS3 i trasy ok;
    restarts=0, panic=0. Logi kontenera usuniete przez skrypt, `docker events` nie przechowuje tego okna.
    **Przyczyna nieustalona.** Load hosta w tym czasie wysoki (15-21 przy wczesniejszych krokach).
  - run2/ (07:38:45Z) i biezace pliki (run3): GATE_EXIT=0, modele 101=101, compaction x2, codex shape, web search order,
    deferred e2e x3, TS3 live, trasy, clear-block, config bez zmian, 0 panic, 0 replay_unavailable. Logi kontenera
    zachowane: isolated-container-run2.log, isolated-container-run3.log (w run3 brak nieoczekiwanych 4xx/5xx; jedyne
    503 to oczekiwany drugi `codex-autoban/clear` z testu idempotencji clear-block).
  - startup-timing.log: 4 osobne starty obrazu na kopii auth: gotowosc /v1/models po 1,3 s (101 modeli) za kazdym razem;
    pierwsze zapytanie Claude completed (3/3).
  - startup-probe.log + startup-follow.log (zalecenie reviewera, load ~8,6): 60 probek co ~1,3 s (07:55:25-07:56:43Z,
    ok. 78 s), `curl --noproxy '*'`: probka 1 - brak polaczenia z oboma endpointami; probka 2 - `/v1/models` brak
    polaczenia, management 200; probki 3-60 - `/v1/models` 200 ze 101 modelami i management 200. Claude po zakonczeniu
    probkowania (ok. 80 s od startu) completed; restarts=0; pelny log kontenera z timestampami: 137 linii, 0 error/panic/fatal.
    Objaw run1 (pusty katalog i zerwane polaczenia po ~8 s i dluzej) nie powtorzyl sie.
- test-rollout.log: 24/24.

Ryzyko szczatkowe: jednorazowa, niewyjasniona niedostepnosc kandydata w pierwszej minucie run1. Nie powtorzyla sie w 2
pelnych przebiegach i 4 startach. Po restarcie produkcji smoke 10 modeli i testy live wykryja taki stan; rollback gotowy.

Rollback: v8.0.67, Compose z compose-backup-path.txt (image v8.0.67), wtyczki .rollback-v8.0.67-80c2529a (identyczne z
aktywnymi; manifest sprawdzony). runtime/docker-compose.yml wskazuje v8.0.69.

Rollout: `bash runtime/logs/upgrade-v8.0.69/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer (oczekiwane codex-2/gpt-6.1-sol/medium; potwierdzone w turn_context sesji 01a1d3e0: model codex-2/gpt-6.1-sol,
reasoning_effort medium): runda 1 READY, 0 blokujacych, 1 P3 (opis 4xx/5xx w run3) + zalecenie nieblokujacej sondy
pierwszej minuty. Runda 2 (ta sama instancja, delta: poprawka P3 + startup-probe/startup-follow): P3 zamkniete, READY;
drobne doprecyzowanie opisu sondy (probki vs sekundy) naniesione bez zmiany znaczenia dowodow. Uwaga reviewera: sciezka
SDK `WithCoreAuthManager` z executorem Claude zarejestrowanym bez hosta zachowalaby brak hosta po WithConfig; nie wystepuje
w ocenianym obrazie. Przyczyna run1 nieustalona.
