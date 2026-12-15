---
kind: plan
id: cliproxyapi-v8.1.4-upgrade
status: superseded-by-cliproxyapi-v8.1.13-upgrade
version: 1
---

# Upgrade CLIProxyAPI v8.0.75-account-discovery -> v8.1.4 (bez restartu do "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda użytkownika 2026-11-25 „tak” na przygotowanie).
Produkcja: `cliproxyapi-local:v8.0.75-account-discovery` (commit `245de7bc`), działa od 2026-11-17.
Produkcji nie restartowano. Konfiguracja, panel, pluginy i katalog Codexa bez zmian.

## Co wnosi v8.0.76–v8.1.4 (303 commity upstreamu)

Codex: obsługa błędów SSE/WebSocket i `Retry-After` (v8.0.76), usuwanie `uniqueItems` ze schematów
narzędzi (v8.0.79), bazowy model z widocznego szablonu (v8.0.80), atomowy zapis plików auth (v8.1.0).
Claude: odroczenie odświeżania OAuth przy wybudzeniach macOS (v8.0.78), usuwanie obcych bloków advisora po
zmianie konta (v8.0.80, `ClaudeAdvisorOwnerStore`), zachowanie `max_tokens` i ograniczeń generowania (v8.1.3).
Nowy dostawca GitHub Copilot (v8.1.0), dużo poprawek Antigravity/Gemini, regexy w regułach payload
(v8.0.77). v8.1.4 usuwa statyczny wpis GPT-6.1 Terra — u nas model nadal jest publikowany z discovery konta.

## Przeniesienie łatek

Worktree: `runtime/candidates/v8.1.4-upgrade/core`, gałąź `codex/v8.1.4-preserve-local`, commit
`68f280ff05e79a2eb526b03cc257fadc79073c6b` = upstream `v8.1.4` (`38fe9295`) + 4 lokalne commity (cherry-pick).

| Obszar | Rozwiązanie |
|---|---|
| `claude_executor.go` | oba pola (`advisorOwners` z upstreamu, `reasoningReplay` nasze); `NewClaudeExecutor(cfg, reasoningReplay...)` inicjuje też store advisora; `WithConfig` kopiuje strukturę, więc zachowuje oba |
| `claude_executor_execute.go` / `_stream.go` | upstreamowe `stripForeignClaudeAdvisorBlocksDoc` + rejestracja advisora oraz nasze `replayAttempt.observe` i `webSearchOutcomes.Observe` obok siebie |
| translator Responses→Claude | nowa sygnatura `appendReasoning(part, responseID, blockIndex, hasOrigin)` z upstreamu + nasze `hadReasoningInput` i obsługa `compaction`; nowe funkcje tool-output upstreamu bez zmian |
| `models_test.go` | tabelaryczny test display name upstreamu zastąpił nasz stary; nasz test Astra zachowany |
| `service_models.go` | upstream przeniósł `applyExcludedModels` za `switch`; nasz wczesny `publishAccountModels` dla codex/claude zostaje (sam stosuje wykluczenia) |
| `rpc_client_error_test.go`, `wstunnel/hub_auth_test.go` | upstream sam naprawił oba testy (Retry-After=10 s, oczekiwanie na serwery) — nasze wersje porzucone, pliki identyczne z upstreamem |

Ścieżki łatki: 97 -> 95 (dwie powyższe wypadły). Range-diff: `local-patch-range-diff.txt`.

## Dowody (`runtime/logs/upgrade-v8.1.4/`)

- `go build ./...` OK; gofmt czysty; `go vet`: dwa znane wpisy upstreamu (`host_test.go:1684`, `interactions_claude_response.go:237`).
- `core-full-check-run1.log`: `go test ./... -count=1` — **112 pakietów ok, TEST_EXIT=0** (pierwszy przebieg).
- `targeted-race.log`: `-race` dla accountmodels/registry/sdk/cliproxy/management + executor (replay, advisor, web search, image limits) x3 — PASS.
- Obraz `cliproxyapi-local:v8.1.4-candidate`, ID `sha256:606d38e0…13ccc0`, arm64, label revision = `68f280ff`.
- `isolated-verify.log` / `isolated-results.json`: **59/59 PASS** na izolowanym kontenerze z kopią auth **bez
  refresh_token** (kandydat nie może zrotować tokenów produkcji): 22 modele = produkcja, oba pluginy, 3 konta
  discovery bez błędów (dwa konta Claude po 15 modeli, Codex 12), Claude/GPT non-stream i SSE, signed reasoning + tool-loop,
  `apply_patch`, web search w historii Codexa, dwuturowy WebSocket, restart kandydata (KV, session affinity,
  wyniki search), produkcja nietknięta.
- Log kontenera: 0 panic/fatal; jedyne ostrzeżenia to oczekiwane 401 oraz zamknięcie WS przez sondę (to samo co przy v8.0.75).

## Uwaga do rolloutu

v8.1 przy pierwszym starcie dopisuje do `config.yaml` stały `server.server-id` (UUID). Poza tym config bez zmian.
v8.0.75 odrzuca nieznane klucze, więc rollback przywraca też poprzedni config.

## Rollout (wyłącznie po „restartuj”)

`python3 runtime/logs/upgrade-v8.1.4/activate_prepared.py` (najlepiej jako jednorazowe zadanie launchd, jak przy v8.0.75):
preflight (proweniencja obrazu, sumy dowodów, baseline produkcji — dry-run preflightu przeszedł), przełączenie
compose na `v8.1.4-candidate`, gałąź `codex/runtime-v8.1.4` w `core/`, readiness (22 modele, pluginy, konta),
smoke Claude + GPT. Przy błędzie: automatyczny powrót compose, configu i gałęzi; obraz rollbacku
`cliproxyapi-local:rollback-before-v8.1.4-20261125` (= obecny `adba5b7c…`).

Po rolloucie: alias `codex-models-up`, aktualizacja README i `core-source.json`, push gałęzi do forka.

Poza zakresem: panel Management Center (u nas commit z czasów v1.22.9, upstream v1.29.2) — osobna decyzja.
