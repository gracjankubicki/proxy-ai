---
kind: implementation-plan
id: claude-thinking-translator
status: done
target_state: project-state/targets/claude-thinking-translator.md
created: 2026-08-24
updated: 2026-08-24
---

# Plan — Claude thinking translator

## Cel

Usunąć źródło błędu Anthropic `thinking or redacted_thinking blocks ... cannot be modified` w przepływie OpenAI Responses → Claude, zachowując pełne bloki podpisanego rozumowania oraz bezpieczny lokalny replay.

## Zakres

- naprawa konwersji Responses reasoning do Claude thinking bez rekonstrukcji podpisanego tekstu z `summary`;
- wspólna identyfikacja i odtwarzanie exact block sequence dla sesji/modelu/konta;
- obsługa `thinking`, `redacted_thinking`, `tool_use`, context editing i compaction w stream/non-stream;
- testy regresji i weryfikacja lokalnego kontenera.

## Rekomendowana ścieżka

1. Zmapować istniejące nośniki sygnatur, cache i granice sesji.
2. Wprowadzić kanoniczny replay payload przechowujący dokładne bloki Claude oraz bezpieczny fingerprint tury; `summary` pozostawić wyłącznie jako prezentację Responses.
3. Odtwarzać bloki przed wysłaniem do Anthropic, z walidacją kolejności i bez fallbacku do syntetycznego tekstu; dla braku danych używać tylko udokumentowanego trybu omitted albo zwracać kontrolowany błąd, nigdy fałszywego podpisu.
4. Ujednolicić ścieżki stream/non-stream i uwzględnić granice context editing/compaction.
5. Dodać fixtures i testy regresyjne, uruchomić build/test oraz Docker smoke.

## Pliki/moduły oczekiwane

- `internal/translator/claude/openai/responses/`
- `internal/runtime/executor/`
- `internal/cache/`
- odpowiadające testy translatora, executora i cache

## Weryfikacja

- test dokładnego round-trip `thinking` i `redacted_thinking`;
- tool loop wieloturowy stream/non-stream;
- cache hit/miss, TTL, limity i restart procesu/kontenera;
- `go test ./...`, `gofmt`, `go build -o test-output ./cmd/server`;
- lokalny smoke request przez uruchomiony Docker bez retransmisji danych do upstreamu poza testowym żądaniem.

## Ryzyka i otwarte kwestie

- podpis nie pozwala odzyskać tekstu summarized thinking bez lokalnego cache;
- po compaction identyfikacja tury musi uwzględniać nowy blok compaction;
- istniejące testy oczekujące rekonstrukcji z `summary` wymagają zmiany na kontrakt exact-preservation.

## Checklist

- [x] model danych exact replay i fingerprint
- [x] translator Responses → Claude
- [x] translator Claude → Responses i zapis cache
- [x] executor/context editing/compaction
- [x] testy regresyjne stream/non-stream/tool loop
- [x] testy persystencji/restartu/limitów
- [x] build i Docker smoke
- [x] stabilny scope Responses/WebSocket i odporność na metadane transportowe
- [x] wyciszenie watchera dla pliku lokalnego replay cache
- [x] pełne testy: wynik OPEN przez dokładnie trzy istniejące, niezwiązane testy fingerprintu w `internal/runtime/executor` oczekujące `X-Stainless-Os=Linux`, przy wspólnym profilu `MacOS`; nie dotykają ścieżki replayu i nie są acceptance criterion tego planu
- [x] macierz wymaganie–dowód i knowledge handoff

## Weryfikacja wykonana

- `gofmt` na wszystkich zmienionych plikach — PASS.
- `go test ./internal/cache ./internal/translator/claude/openai/responses` — PASS.
- Skupione testy replayu Claude OAuth Responses stream/non-stream, kompatybilnego replayu i Kimi — PASS.
- Testy stabilnego scope Responses, blokady ephemeralnego scope WebSocket, ignorowania metadanych `caller`/`cache_control`, kompletności historii i wyciszenia watchera — PASS.
- `go test ./internal/runtime/executor` — PASS dla nowych testów; cały pakiet ma trzy niezależne, istniejące błędy `X-Stainless-Os` w `TestApplyClaudeHeaders_DisableDeviceProfileStabilization`, `TestApplyClaudeHeaders_LegacyModePreservesConfiguredUserAgentOverrideForClaudeClients` i `TestClaudeExecutor_NonClaudeRequestUsesClaudeCode220CLIFingerprint`.
- `go test ./...` — wszystkie pozostałe pakiety przechodzą; wynik globalny pozostaje OPEN wyłącznie przez te same trzy testy profilu urządzenia.
- `go build -buildvcs=false -o /tmp/CLIProxyAPI ./cmd/server/` — PASS.
- `docker compose build` oraz `docker compose up -d --force-recreate` — PASS; `/` i `/management.html` na `127.0.0.1:8317` odpowiadają `200`.
- Syntetyczny lokalny `POST /v1/responses` z reasoning bez replayu — PASS: kontrolowany `400` z komunikatem replayu, bez wywołania upstreamu.
- Finalny E2E potwierdza pierwszy turn HTTP 200 z `reasoning`, `message`, `function_call` (`reasoning=1`, `function_call=1`, opaque signature length `3476` bez zapisu wartości), active replay HTTP 200 terminal `message`, fake miss HTTP 400 oraz new-process persistence HTTP 200 terminal `message`.
- Pluginowy cache `claude-responses-replay-plugin.json` po pierwszym turnie ma tryb `0600`, rozmiar `5712` i `1` wpis; aktywny runtime działa na image `sha256:6ab9…` i pluginie `63c460…`, a rollback export/import zachowuje `sha256:53f4…`.

## Macierz wymaganie–dowód

| Wymaganie | Dowód |
| --- | --- |
| Nie syntetyzować `thinking` z Responses `summary` | Testy translatora `ReasoningSummaryIsNotThinking`, `SummaryIsNotSynthesizedFromReasoningContent` i kontrolowany błąd przy braku exact replayu |
| Exact `thinking`/`redacted_thinking` w obu trybach | Testy OAuth Responses stream/non-stream oraz round-trip translatora |
| Wieloturowy tool loop | Testy executor replayu z `function_call`/`tool_use` i cache CAS |
| Restart procesu/kontenera | Lokalny cache z atomowym zapisem, TTL/limity i test reloadu pliku |
| Compaction/context editing | Testy request/response stream/non-stream i istniejące testy context management |
| Lokalna instalacja | Build obrazu, recreate kontenera, `200` dla root/management i poprawne logi startowe |
| Finalny replay i persystencja | First turn, active replay, controlled miss oraz new-process persistence z wynikami HTTP opisanymi wyżej |

## Knowledge handoff

- Cache pluginu przechowuje kompletne tablice `messages[].content` z podpisanym blokiem, jest ograniczony per sesja i TTL, a canonicalny plik to `/root/.cli-proxy-api/.cliproxy-state/claude-responses-replay-plugin.json`; legacy `claude-thinking-replay.json` pozostaje tylko ścieżką zgodności.
- Dla OpenAI Responses `summary`/`content` reasoning jest tylko prezentacją. Jeśli nie ma lokalnego exact replayu, proxy zwraca kontrolowany `400` i nie wysyła fałszywego podpisu do Anthropic.
- `compaction` jest przenoszony jako blok danych przez obie strony translatora.
- Znany OPEN: trzy testy fingerprintu urządzenia wymagają osobnego uporządkowania wspólnego profilu/cache; nie zmieniałem ich, bo leżą poza zakresem translatora.
- Dla Responses przez WebSocket stabilny `client_metadata.x-codex-window-id`/nagłówek jest preferowany przed metadanymi wykonania; bez stabilnego identyfikatora replay pozostaje wyłączony zamiast wiązać się z UUID połączenia.
- Porównanie historii ignoruje wyłącznie metadane transportowe dostawcy; identyfikator, nazwa i wejście narzędzia nadal muszą odpowiadać exact cache.

## Zamknięcie

Wszystkie wymagania planu mają dowód. Dokładnie trzy unrelated fingerprint
failures pozostają OPEN poza acceptance criterion; plan zamknięto jako `done` w
istniejącej lokalizacji.
