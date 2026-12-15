---
kind: plan
id: cliproxyapi-v8.1.13-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.0.75-account-discovery -> v8.1.13 (bez restartu do "restartuj")

Kontrakt: zgoda użytkownika 2026-12-03 „tak przygotuj” na przygotowanie v8.1.13 zamiast v8.1.4.
Zastępuje `cliproxyapi-v8.1.4-upgrade.md` (niewdrożony). Produkcja: `cliproxyapi-local:v8.0.75-account-discovery`
(commit `245de7bc`). Produkcji nie restartowano; config, panel, pluginy i katalog Codexa bez zmian.

## Co wnosi v8.1.5–v8.1.13 (198 commitów ponad v8.1.4)

Codex: odnawianie terminu odczytu WebSocket przy heartbeatach i nowych turach (v8.1.6), failover przy błędzie limitu
w trakcie strumienia (v8.1.8), szacowanie tokenów dla GPT-6 (v8.1.13), błędy przeciążenia i ramka 1013 na WebSocket
(v8.1.12). Claude: pełniejsze nagłówki/bety pierwszej strony (v8.1.13), metadane planu OAuth (v8.1.12).
Routing: `session-affinity-rebind-on-models` (v8.1.11), przebudowane powiązania sesji z kontami (callerScope,
aliasy, cross-account). Reszta głównie Antigravity/Gemini/Copilot.

## Przeniesienie łatek

Worktree `runtime/candidates/v8.1.13-upgrade/core`, gałąź `codex/v8.1.13-preserve-local`, commit
`08c2126294381d84585bab01afd0feef3b679a00` = `v8.1.13` (`2609fdf2`) + 4 przeniesione commity + 2 nowe.

| Obszar | Rozwiązanie |
|---|---|
| konfiguracja (`config_types.go`, `config.example.yaml`) | obie opcje: upstreamowe `session-affinity-rebind-on-models` i nasze `session-affinity-state-file` |
| `pluginhost/host.go` | oba pola: przeładowania schedulera z upstreamu i właściciele reasoning replay |
| `selector.go` | upstreamowe `RebindOnModels` + nasz współdzielony cache (`Cache`, `sharedCache`); ustawienie `protectModel` na współdzielonym cache pod blokadą |
| `service_config.go` | upstreamowa ścieżka szybkiej zmiany listy modeli bez przebudowy selektora; przebudowa używa `newRoutingSelectorWithCacheAndExisting` z naszym cache; `RebindOnModels` przekazane do selektora |
| `session_cache.go` + zapis stanu | pola upstreamu + nasz `writer`; plik stanu zapisuje i odtwarza nowe pola powiązania (callerScope, aliasy, mapy kluczy, cross-account); stare pliki wczytują się jak dotąd |
| translator Claude->Responses | upstreamowe kończenie elementów przy błędzie strumienia + nasze `compaction`: przy błędzie zamyka compaction jako `incomplete`, końcowa odpowiedź zawiera elementy compaction |
| `model_registry.go` | nowa logika upstreamu (`InfoByProvider`, web search) przez nasze `accountModelInfoLocked` |
| `rpc_client.go` | dostosowanie zwrotu do nowej sygnatury rejestracji pluginów |

Nowy test: `TestSessionCachePersistenceRoundTripKeepsV81BindingOwnership` (mutacja — pominięcie callerScope przy zapisie — daje FAIL).
Ścieżki łatki 97 -> 95 (te same dwa testy co przy v8.1.4 są już naprawione w upstreamie). Range-diff: `local-patch-range-diff.txt`.

## Dowody (`runtime/logs/upgrade-v8.1.13/`)

- build OK, gofmt czysty; `go vet`: dwa wpisy w testach upstreamu (`host_test.go:1684`, `antigravity_failover_e2e_test.go:156`).
- `core-full-check-run1.log`: `go test ./...` — 115 pakietów ok, TEST_EXIT=0.
- `core-full-check.log` (po dopisaniu testu): 114 ok, 1 FAIL — niestabilny test WebSocket upstreamu.
- Niestabilne testy upstreamu, odtworzone na czystym `v8.1.13` bez łatek (`upstream-clean`):
  `TestAntigravityExecutorResolveWebSearchGroundingURLsUsesAuthenticatedRewriteURI` (`flaky-clean.log`),
  `TestResponsesWebsocketUpstream502OverloadExposesErrorRetryAfterAndCloseFrame` (`overload-x40-clean.log`).
  `TestResponsesWebsocketSameSessionLaterCreate429DoesNotReplayAfterDownstreamCommit`: 1 FAIL w pełnym przebiegu, 20/20 PASS osobno na obu drzewach.
- `targeted-race.log`: `-race` dla accountmodels/registry/sdk/cliproxy/auth/management/translator Claude — PASS.
- Obraz `cliproxyapi-local:v8.1.13-candidate`, ID `sha256:94d15ba5…a29f3e`, arm64, revision `08c21262`.
- `isolated-verify.log`: 60/60 PASS na izolowanym kontenerze z kopią auth bez refresh_token: 22 modele = produkcja,
  plik powiązań sesji z produkcji (format v8.0.75) wczytany (2/2), discovery 3 kont bez błędów, Claude/GPT
  non-stream i SSE, signed reasoning + tool-loop, `apply_patch`, web search w historii Codexa, WebSocket dwie tury,
  restart kandydata, produkcja nietknięta. Log kontenera: 0 panic/fatal.

## Rollout (wyłącznie po „restartuj”)

`python3 runtime/logs/upgrade-v8.1.13/activate_prepared.py` jako jednorazowe zadanie launchd. Dry-run preflightu przeszedł.
v8.1 dopisze do `config.yaml` jedną linię `server.server-id`; skrypt na to pozwala i przy wycofaniu przywraca stary config.
Obraz rollbacku: `cliproxyapi-local:rollback-before-v8.1.13-20261203` (= obecny `adba5b7c…`).

Po rolloucie: `codex-models-up`, README, `core-source.json`, push gałęzi do forka. Panel Management Center poza zakresem.

## Wdrożenie — 2026-12-15

Zgoda użytkownika „wdroz”. Przed wdrożeniem odświeżono baseline produkcji (restart kontenera 2026-12-15, nowy model
gpt-6.3-astra z discovery, 23 modele) i powtórzono izolowany test: 60/60. Konto Claude `claude@helpfind.pl` ma w
produkcji unieważniony refresh token (`invalid_grant` od 2026-12-13); test dopuszcza ten sam błąd co w produkcji.
Rollout launchd o 12:10:30Z: `ROLLOUT_OK`, 23 modele, oba pluginy, smoke Claude/GPT non-stream i SSE, RestartCount 0,
config zyskał tylko `server-id`. `core/` na gałęzi `codex/runtime-v8.1.13`. Wynik: `activation-result.json`.
