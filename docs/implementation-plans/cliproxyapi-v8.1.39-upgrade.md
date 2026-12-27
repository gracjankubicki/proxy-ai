---
kind: plan
id: cliproxyapi-v8.1.39-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.1.27 -> v8.1.39 i panelu -> v1.29.9 (bez restartu do "restartuj")

Kontrakt: użytkownik 2026-12-27 „przygotuj upgrady oraz zrob update panelu tez”. Produkcja: v8.1.27 (`b4bbdd40`),
panel z commita `d249ff0` (okres v1.22.9). Produkcji nie restartowano, panelu nie podmieniono.

## Core: przeniesienie łatek

Worktree `runtime/candidates/v8.1.39-upgrade/core`, gałąź `codex/v8.1.39-preserve-local`, commit `fcc31ecc` =
`v8.1.39` (`3fd0027d`) + 5 przeniesionych commitów + 2 nowe.

| Obszar | Rozwiązanie |
|---|---|
| `pluginhost/host.go`, `rpc_client.go` | pola i metody przywracania powiązań sesji przez pluginy (upstream) + nasz reasoning replay |
| `session_cache.go`, `selector.go` | nowe pola upstreamu + nasz `writer` i `sharedCache`; pola powiązania bez zmian, zapis stanu działa jak dotąd |
| `service_models.go` -> `modelcatalog/publication/routes.go` | upstream przeniósł `applyExcludedModels`/`applyModelPrefixes` do pakietu `publication`; nasza reguła `RequireModelPrefix` przeniesiona tam |
| `model_registry.go` | `cloneModelInfo` -> `CloneModelInfo`; nasze `accountModelInfoLocked` w nowej liście modeli |
| `openai_compat_executor.go` | upstreamowe `deliverTranslated` + diagnostyka `apply_patch`; nasze logowanie odrzuconych argumentów narzędzi z fazą |
| `claude_executor_stream.go` | **zmiana zachowania łatki**: pole `stream` wymuszane tylko przy aktywnym pluginie replay (nowy test upstreamu #9360 wymaga, by natywne żądania sdk-cli bez `stream` go nie dostawały). Nowy test `TestClaudeExecutorExecuteStreamReplayPluginSeesAndKeepsStreamWhenClientOmitsIt` (mutacja: usunięcie wymuszenia -> FAIL) |
| `service_lifecycle.go` | upstream usunął `usage.StopDefault()`; nasz flush stanu i zatrzymanie cache zostają |

Upstreamowe przywracanie powiązań sesji po restarcie (v8.1.30) działa tylko z pluginem `session_binding_restorer`;
takiego nie mamy, więc nasz zapis do pliku nadal jest potrzebny i nie dubluje się.

## Panel: v1.29.9 + lokalne zmiany

Źródło: `runtime/candidates/v8.1.39-upgrade/management-center` (upstream `98adea31`, v1.29.9). Patch lokalny:
`runtime/logs/upgrade-v8.1.39/panel-local-patch.diff`. Przeniesione na nowy kod: przycisk „Clear local block” na stronie
limitów (`/codex-autoban/clear`) i sekcja „Sync account models” z tabelą parametrów kont na stronie systemowej.
Dodane tłumaczenia przycisku dla nowych języków vi, ko, tr. Bun 1.4.3 (wymóg upstreamu).

## Dowody (`runtime/logs/upgrade-v8.1.39/`)

- Core: build OK, gofmt czysty, vet: jeden znany wpis w teście upstreamu. `core-full-check.log`: 126 pakietów ok, TEST_EXIT=0.
  `targeted-race.log`: -race PASS; handlery OpenAI/WebSocket 3/3. Znany niestabilny test Antigravity pada też na czystym
  `v8.1.39` (`flaky-clean.log`, 5/6).
- Panel: `panel-verify.log` — 2595 pass, 9 skip, 0 fail; lint 0 błędów (1 ostrzeżenie w pliku upstreamu); build OK.
  `static/management.html` sha256 `70631e8a…738394`.
- Obraz `cliproxyapi-local:v8.1.39-candidate`, ID `sha256:47ea5a63…98ca7e`, arm64, revision `fcc31ecc`.
- `isolated-verify.log`: 61/61 PASS z nowym panelem: serwowany panel = kandydat, trasa przycisku blokady istnieje,
  25 modeli = produkcja, plik powiązań sesji wczytany (3/3), discovery 3 kont, Claude/GPT, tool-loop, `apply_patch`,
  web search, WebSocket, restart, config bez zmian, produkcja nietknięta.

Obserwacja: kandydat obsłużył zapytania przez konto `claude@helpfind.pl` (refresh token unieważniony od 2026-12-13);
produkcja od ≥3 dni nie kieruje do niego zapytań, a jej katalog konta ma stary błąd 401 z 2026-12-11.

## Rollout (wyłącznie po „restartuj”)

`runtime/logs/upgrade-v8.1.39/activate_prepared.py` jako jednorazowe zadanie launchd (dry-run preflightu OK). Podmienia
compose i `runtime/static/management.html`, sprawdza serwowany panel. Rollback: obraz
`cliproxyapi-local:rollback-before-v8.1.39-20261227` (v8.1.27), stary panel w
`runtime/backups/upgrade-v8.1.39/management.html.v8.1.27`.
Po rolloucie: podmiana źródeł `management-center/` + `UPSTREAM.md`, README, `core-source.json`, push gałęzi, commit.

## Wdrożenie — 2026-12-27

Zgoda użytkownika „tak restartuj”. Baseline produkcji niezmieniony, dry-run preflightu OK. Rollout launchd o 12:50:24Z:
`ROLLOUT_OK`, serwowany panel = v1.29.9 (sha256 zgodny), 25 modeli, oba pluginy, smoke Claude/GPT non-stream i SSE,
RestartCount 0. `core/` na gałęzi `codex/runtime-v8.1.39`. Źródła `management-center/` podmienione na v1.29.9 z lokalnym
patchem; `scripts/build-management-center.sh` domyślnie Bun 1.4.3. Wynik: `runtime/logs/upgrade-v8.1.39/activation-result.json`.
