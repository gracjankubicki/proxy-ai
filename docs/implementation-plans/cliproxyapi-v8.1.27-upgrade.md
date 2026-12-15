---
kind: plan
id: cliproxyapi-v8.1.27-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.1.13 -> v8.1.27 (bez restartu do "restartuj")

Kontrakt: zgoda użytkownika 2026-12-15 „o dorazu po tm przygotuj kolejna nowa wersje” (po wdrożeniu v8.1.13).
Produkcja: `cliproxyapi-local:v8.1.13-candidate` (commit `08c21262`, wdrożona 2026-12-15 13:10). Produkcji nie restartowano.

## Co wnosi v8.1.14–v8.1.27 (210 commitów)

Codex: tryby persistent i ultra (v8.1.23), limit współdzielonej subskrypcji jako limit konta 429 (v8.1.18),
obsługa przeciążenia i Retry-After na WebSocket, rozróżnienie natywnych narzędzi gramatycznych od mostka `apply_patch`
(v8.1.26). Claude: stabilność cache promptów (v8.1.15–v8.1.26), nagłówki zgodne z Claude Code, nagłówki limitów przy
429 (v8.1.14), automatyczne wyłączanie kont `account_on_hold` (v8.1.16), opcjonalna kompresja gzip (v8.1.25).
Pluginy: kompakcja przez pluginy, opcja pomijania treści żądań w interceptorach.

## Przeniesienie łatek

Worktree `runtime/candidates/v8.1.27-upgrade/core`, gałąź `codex/v8.1.27-preserve-local`, commit
`b4bbdd4055cd92ccb411fb6944c2b27faf94260e` = `v8.1.27` (`466d4c96`) + 5 przeniesionych commitów z `codex/runtime-v8.1.13`.

| Obszar | Rozwiązanie |
|---|---|
| `rpc_schema.go`, `rpc_client.go`, `pluginapi/types.go` | nowe pola i typy upstreamu (kompakcja, opcje pomijania treści) + nasz `ReasoningReplayPlugin` |
| `selector.go` | nowy typ listy modeli bez przepinania z upstreamu + nasz `sharedCache` |
| `openai_responses_websocket_forward.go` | upstream kieruje błędy limitów/cooldown z `response.failed` do obsługi błędów; pozostałe `response.failed` (np. przekroczenie kontekstu Claude) nadal według naszej łatki kończą turę bez zamykania połączenia klienta i bez `previous_response_id` |
| `config_v8.go` | nasz klucz `account-model-discovery` w nowej strukturze ścieżek |
| `service_models.go` | upstreamowy `CodexModelsForPlan` + nasz wczesny `publishAccountModels` |
| `service_executionregistry_test.go` | upstream wydłużył timeout testu do 5 s; nasza zmiana porzucona (95 -> 94 ścieżki) |

Range-diff: `runtime/logs/upgrade-v8.1.27/local-patch-range-diff.txt`.

## Dowody (`runtime/logs/upgrade-v8.1.27/`)

- build OK, gofmt czysty; `go vet`: jeden znany wpis w teście upstreamu (`host_test.go:1684`).
- `core-full-check-run1.log`: `go test ./...` — 118 pakietów ok, TEST_EXIT=0.
- `targeted-race.log`: `-race` dla accountmodels/registry/sdk/cliproxy/auth/management/translator Claude/pluginhost — PASS;
  pakiet handlerów OpenAI (WebSocket) 5/5 PASS. Executor: znany niestabilny test Antigravity, pada też na czystym
  `v8.1.27` (`flaky-clean.log`, 2 z 5).
- Obraz `cliproxyapi-local:v8.1.27-candidate`, ID `sha256:7174a60e…452c90`, arm64, revision `b4bbdd40`.
- `isolated-verify.log`: 60/60 PASS na izolowanym kontenerze z kopią auth bez refresh_token: 23 modele = produkcja,
  plik powiązań sesji zapisany przez v8.1.13 wczytany (2/2), discovery jak w produkcji (konto `claude@helpfind.pl`
  ma ten sam błąd 401 co produkcja), Claude/GPT non-stream i SSE, signed reasoning + tool-loop, `apply_patch`,
  web search, WebSocket dwie tury, restart kandydata, config bez zmian, produkcja nietknięta. 0 panic/fatal.

## Rollout (wyłącznie po „restartuj”)

`runtime/logs/upgrade-v8.1.27/activate_prepared.py` jako jednorazowe zadanie launchd. Dry-run preflightu przeszedł.
Obraz rollbacku: `cliproxyapi-local:rollback-before-v8.1.27-20261215` (= obecny v8.1.13 `94d15ba5…`).
Po rolloucie: README, `core-source.json`, push gałęzi `codex/runtime-v8.1.27`, commit proxy-ai.

## Wdrożenie — 2026-12-15

Zgoda użytkownika „restaruj”. Baseline produkcji niezmieniony, dry-run preflightu OK. Rollout launchd o 12:24:37Z:
`ROLLOUT_OK`, 23 modele, oba pluginy, smoke Claude/GPT non-stream i SSE, RestartCount 0, config bez zmian.
`core/` na gałęzi `codex/runtime-v8.1.27`. Wynik: `runtime/logs/upgrade-v8.1.27/activation-result.json`.
