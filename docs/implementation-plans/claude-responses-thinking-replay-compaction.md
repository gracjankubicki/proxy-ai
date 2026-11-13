---
kind: implementation-plan
id: claude-responses-thinking-replay-compaction
status: done
target_state: project-state/targets/claude-responses-thinking-replay-compaction.md
created: 2026-08-25
updated: 2026-08-25
---

# Plan — Claude Responses thinking replay i compaction

## Cel

Doprowadzić cały rozpoczęty diff Claude do kontraktu zgodnego z aktualnym API Anthropic i zamknąć regresję wieloturowych rozmów Responses bez osłabiania exact replayu w aktywnej pętli narzędzi.

## Zakres

- round-trip `thinking`, `signature` i `redacted_thinking` między Claude i Responses;
- rozpoznanie granic aktywnej pętli tool use i replay tylko wymaganych bloków;
- trwały cache z TTL, limitami i izolacją sesji, modelu oraz konta;
- poprawna konfiguracja thinking dla Claude Opus 5 i pozostałych modeli;
- streaming i non-streaming, w tym `signature_delta` i `compaction_delta`;
- wspólne helpery replayu bez regresji Kimi;
- testy regresyjne, build i lokalny smoke kontenera.

## Rekomendowana ścieżka

1. Zbudować red-capable test prawdziwego trzyturowego Responses flow: odpowiedź z thinking i tool use, tool result w aktywnej pętli, a następnie nowa tura po jej zamknięciu.
2. Rozdzielić dwa przypadki: exact replay bieżącej pętli oraz historyczne reasoning, które Anthropic pozwala pominąć po zakończeniu pętli.
3. Zachować pełne bloki Claude jako jedyne źródło replayu, uzupełnić trwałość i izolację cache oraz kontrolowany błąd tylko wtedy, gdy bieżąca pętla rzeczywiście wymaga brakującego bloku.
4. Ujednolicić stream i non-stream. W streamingu składać compaction z `compaction_delta`, a sygnaturę thinking z `signature_delta`.
5. Ustawić thinking przez aktualny kontrakt modelu: adaptive albo brak jawnej konfiguracji tam, gdzie model ma thinking domyślnie; nie emitować nieobsługiwanego `enabled` dla Opus 5.
6. Uruchomić testy targetowane, pełne testy z oddzielnym raportem istniejących fingerprint failures, wymagany build oraz przebudowę i smoke `cliproxyapi-local`.

## Zadania

- [x] Test trzyturowego flow odtwarza obecny fałszywy błąd replayu.
- [x] Translator request pomija zakończone historyczne reasoning i zachowuje dokładne bloki wymagane w aktywnej pętli.
- [x] Translator response zachowuje thinking, signature i redacted thinking w stream/non-stream.
- [x] Cache przeżywa restart, respektuje TTL/limity i izoluje sesję, model oraz konto.
- [x] Executor zwraca kontrolowany błąd wyłącznie dla brakującego replayu aktywnej pętli.
- [x] Konfiguracja thinking jest zgodna z bieżącym API wszystkich obsługiwanych modeli Claude.
- [x] Streaming compaction obsługuje `compaction_delta`; non-stream zachowuje ten sam wynik.
- [x] Wspólne helpery i ścieżka Kimi nie mają regresji.
- [x] Targetowane testy, pełny test suite, build oraz Docker smoke mają zapisany wynik PASS/OPEN.
- [x] Diff przechodzi self-review, a macierz wymaganie–dowód pokrywa każdy rezultat Target State.

## Oczekiwane pliki i moduły

- `internal/translator/claude/openai/responses/`
- `internal/runtime/executor/claude_*` i współdzielone helpery replayu
- `internal/cache/claude_thinking_replay_cache*`
- `internal/watcher/`
- testy tych modułów

## Testy i weryfikacja

- targetowany trzyturowy request translation/executor flow;
- stream/non-stream fixtures dla thinking, redacted thinking, `signature_delta` i `compaction_delta`;
- cache hit/miss, restart, TTL, limity i izolacja;
- testy Kimi i watchera;
- `go test` dla zmienionych pakietów i `go test ./...`;
- `gofmt`, `git diff --check` i wymagany `go build -o test-output ./cmd/server`;
- `docker compose build`, recreate i smoke lokalnego endpointu bez ujawniania credentiali.

## Ryzyka

- Responses nie gwarantuje odzyskania pełnego thinking z samego `summary`, więc aktywna pętla bez exact bloku musi nadal failować lokalnie.
- Błędne rozpoznanie granicy tool loop może albo przepuścić niepoprawną historię do Anthropic, albo ponownie blokować zakończone rozmowy.
- Compaction ma inny kontrakt zdarzeń niż thinking; test oparty tylko na `content_block_start` da fałszywy wynik.
- Pełny suite ma trzy znane, niezwiązane awarie fingerprintu MacOS/Linux. Zostaną raportowane oddzielnie, bez maskowania i bez poszerzania zakresu.

## Pytania blokujące

Brak. Zakres i dowód sukcesu zostały potwierdzone przez użytkownika.

## Decyzje i odstępstwa

- 2026-08-25: plan zastępuje wcześniejsze, zbyt szerokie założenie, że każdy historyczny element Responses `reasoning` wymaga lokalnego exact replayu.
- 2026-08-25: użytkownik zaakceptował rekomendowaną ścieżkę poleceniem `wdrazaj`.
- 2026-08-25: oficjalny Anthropic ufa replayowi tylko wtedy, gdy cache dopasował parę `signature + tool_call_id`; kompatybilne gatewaye nadal mogą zachować własny summary-based thinking.
- 2026-08-25: pluginowy plik replayu jest zapisywany jako `runtime/auth/.cliproxy-state/claude-responses-replay-plugin.json` z trybem `0600`; po pierwszym turnie miał rozmiar `5712` i `1` wpis.
- 2026-08-25: Fable 5 jest modelowany jako adaptive-only (`dynamic_allowed=true`, `zero_allowed=false`, bez budżetu manualnego).
- 2026-08-25: odpowiedź Claude z kolejnym `tool_use`, ale bez nowego podpisanego `thinking`, zachowuje istniejący cache aktywnej pętli; dopiero odpowiedź terminalna bez `tool_use` go czyści.
- 2026-08-25: przed recreate lokalna baza została podniesiona fast-forwardem z `v7.2.140` do `v7.2.141`; upstream nie zmieniał żadnego pliku lokalnego diffu Claude, więc aktualizacja nie wymagała stashowania ani rozwiązywania konfliktów.

## Wynik weryfikacji 2026-08-25

| Kryterium | Dowód | Status |
|---|---|---|
| Exact replay bieżącej pętli, zakończona historia i kontrolowany miss | Wszystkie testy `TestClaude*Replay*`, w tym `TestClaudeExecutorResponsesReplayPreservesCacheWhenNextToolUseHasNoThinking`, trzyturowy flow, stream/non-stream, OAuth, izolacja i stary cache hit | PASS |
| Thinking API modeli | Wire-level test Opus 5, Fable 5, Haiku 4.5 i legacy Opus 4 | PASS |
| `thinking`, `redacted_thinking`, `signature_delta`, `compaction_delta` | Pełny pakiet `internal/translator/claude/openai/responses` | PASS |
| Cache, restart procesu, TTL/limity i watcher | Pełne pakiety `internal/cache` i `internal/watcher` | PASS |
| Kimi i pozostała logika executora | `go test ./internal/runtime/executor -skip <3 znane fingerprint tests>` | PASS |
| Pełny suite | `go test ./...`: dokładnie trzy znane awarie `X-Stainless-Os = MacOS, want Linux`, niezwiązane z tym planem i poza jego acceptance criterion | OPEN — unrelated |
| Build | `go build -o /tmp/cli-proxy-api ./cmd/server` w `golang:1.26-bookworm` | PASS |
| Format i diff | `gofmt` oraz `git diff --check` | PASS |
| Upstream `v7.2.141` | `HEAD=dc3c3b1ec3ed`; testy xAI, Gemini/Antigravity oraz wszystkie lokalnie zmienione pakiety przeszły; pełny suite nie ma nowych awarii | PASS |
| Lokalny Docker | Finalny image `cliproxyapi-local:v7.2.141-claude-replay-plugin` `sha256:6ab9…`, aktywny plugin `63c460…`, `running`, `RestartCount=0`; rollback export/import `cliproxyapi-local:rollback-a5a3` / `sha256:53f4…`; izolowany smoke cleanup wykonany | PASS |
| Lokalny failure-mode smoke | `/v1/responses` bez cache aktywnej pętli zwraca 400 i komunikat `Claude thinking replay is unavailable...` | PASS |
| Prawdziwy upstream Anthropic przez restart kontenera | Pierwszy turn HTTP 200 z `reasoning`, `message`, `function_call` (`reasoning=1`, `function_call=1`, opaque signature length `3476` bez zapisu wartości); active replay HTTP 200 terminal `message`; fake miss HTTP 400; new-process persistence HTTP 200 terminal `message` | PASS |

## Knowledge handoff

- Responses `summary` jest wyłącznie tekstem prezentacyjnym. Exact Claude `thinking` pochodzi tylko z pełnego bloku zapisanego po odpowiedzi upstreamu.
- Granicą aktywnej pętli jest ostatnia nowa wiadomość `role=user`; wcześniejsze zakończone pętle nie wymagają replayu.
- Cache jest izolowany przez konto Claude, model, caller i stabilny identyfikator sesji. Dla websocketu brak stabilnej tożsamości wyłącza replay zamiast współdzielić dane.
- Guard oficjalnego Anthropic wymaga jednocześnie końcowego exact bloku i cache matchu tej samej pary `signature + tool_call_id`.
- Odpowiedź z podpisanym `thinking` i `tool_use` dopisuje pełny blok do cache; kolejny `tool_use` bez nowego podpisanego `thinking` zachowuje wcześniejsze bloki; odpowiedź terminalna bez `tool_use` czyści cache. Błąd 400/422 po zastosowanym replayu nadal usuwa podejrzany wpis.
- Lokalny obraz bazuje na upstream `v7.2.141`; finalny tag to `v7.2.141-claude-replay-plugin`, a rollback export/import zachowuje osobny image `sha256:53f4…`.
- Compaction jest niezależnym typem output item; w streamie treść pochodzi z pełnego `compaction_delta`, a translator zachowuje ją przy kolejnym request.

## Otwarty zakres

- Dokładnie trzy testy fingerprintu MacOS/Linux pozostają OPEN; są niezwiązane z tym planem, nie są jego acceptance criterion i nie zostały włączone do diffu.

## Zamknięcie

Wszystkie wymagania planu mają dowód; aktywacja runtime i finalny E2E są PASS.
Plan zamknięto w miejscu jako `done`; nie przenoszono pliku do nieistniejącego
katalogu `done/`, aby zachować istniejące ścieżki target state.
