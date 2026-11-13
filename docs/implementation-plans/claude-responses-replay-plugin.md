---
kind: implementation-plan
id: claude-responses-replay-plugin
status: done
target_state: project-state/targets/claude-responses-replay-plugin.md
created: 2026-08-25
updated: 2026-08-25
---

# Plan: plugin Claude Responses replay

## Cel

Przenieść lokalny exact replay Claude Responses z rozproszonego diffa executora do osobnego pluginu, pozostawiając w CLIProxyAPI mały i stabilny punkt rozszerzenia.

## Zakres

- rozszerzenie pluginowego kontraktu execution lifecycle o tożsamość credentialu, stabilną sesję, request po translacji i surową odpowiedź upstreamu;
- plugin `claude-responses-replay` obsługujący exact replay, stream, non-stream, cache i kontrolowany miss;
- migracja istniejącego cache bez ujawniania ani przepisywania signed thinking do logów;
- usunięcie przeniesionej logiki z executora przy zachowaniu wymaganych zmian translatora;
- konfiguracja i artefakt pluginu dla obrazu Linux używanego przez lokalny Docker;
- testy kontraktu core, pluginu, integracji i braku regresji po wyłączeniu pluginu.

## Rekomendowana ścieżka

1. Zamrozić obecne zachowanie testami kontraktowymi obejmującymi aktywny tool loop, terminalną odpowiedź i restart cache.
2. Dodać jeden pluginowy seam wywoływany po wyborze auth i translacji requestu oraz przed translacją surowej odpowiedzi upstreamu, ze wspólnym lifecycle dla stream i non-stream.
3. Przenieść politykę exact replayu i trwały cache do osobnego źródła pluginu poza checkoutem upstreamu.
4. Zastąpić bezpośrednie wywołania replayu w executorze adapterem do seam; pozostawić w core tylko dane i wywołanie wymagane przez dowolny adapter replayu.
5. Zbudować plugin jako linuxowe `.so` w trybie `c-shared`, zwalidować Linux ARM64, CGO i symbol ABI, a wynik zapisać jako staged `.so.next` bez podmiany aktywnego artefaktu.
6. Uruchomić testy, build core i pluginu oraz zbudować nowy obraz; wykonać izolowany smoke nowego image i staged pluginu bez zmiany działającego kontenera.
7. Po osobnej zgodzie uruchomić detached recreate, atomowo zainstalować staged plugin, potwierdzić root i management readiness, oczekiwany image ID, rejestrację pluginu, endpointy, modele, cache i kontrolowany failure mode oraz wykonać live E2E miss/hit/persistence; przy błędzie odtworzyć plugin i image, zachowując candidate do kolejnej próby.

## Zadania

- [x] Testy kontraktowe zapisują obecne poprawne zachowanie i failure mode.
- [x] Pluginowe typy i ABI przenoszą wymagany kontekst bez credential secrets.
- [x] Host wywołuje hook w prawidłowej kolejności dla stream i non-stream.
- [x] Plugin implementuje exact replay i prywatny cache z TTL, limitami oraz trybem `0600`.
- [x] Plugin izoluje stan przez auth ID, model i stabilną sesję oraz działa z fill-first/failover.
- [x] Brak cache zwraca kontrolowany `400` przed Anthropic.
- [x] Wyłączenie pluginu przywraca zachowanie upstreamu i nie wpływa na Kimi ani innych providerów.
- [x] Stary cache ma bezpieczną ścieżkę migracji albo zgodny format odczytu.
- [x] Rozpoznano i naprawiono regresję, w której downstream `Responses stream=false` dostarczał upstream Claude SSE: hook otrzymuje efektywny `upstreamStream`, a native Claude non-stream nadal zachowuje `false`.
- [x] Artefakt Linux jest budowany jako `c-shared`, staged `.so.next` ma zweryfikowane metadane Linux ARM64/CGO/ABI, a aktywny `.so` pozostaje niezmieniony do recreate.
- [x] Nowy image i staged plugin przechodzą izolowany smoke bez błędów ładowania; lokalny Compose jest gotowy do detached recreate.
- [x] `Execute` i `ExecuteStream` normalizują stream przed i po hooku, a completion przez `context.WithoutCancel` nie wycieka anulowanymi attemptami do outcome `canceled`; payload-rule oraz success/cancel/error: PASS.
- [x] Detached recreate ma management readiness, expected image ID, atomowy plugin install, rollback pluginu i image, candidate preservation/cleanup oraz `0600` curl config bez klucza w argv; fake harness success/fail+rollback/rollback-fail/no-staged: PASS.
- [x] Drugi review nie wykazał P0/P1; ostatni P2 dotyczący tag cleanup został naprawiony.
- [x] Aktywacja staged pluginu w działającym `cliproxyapi-local` oraz live E2E miss/hit/persistence: PASS. Pierwszy turn, active replay, controlled miss i replay w nowym procesie mają potwierdzone wyniki HTTP.
- [x] Testy, build, self-review, macierz dowodów i knowledge handoff pokrywają Target State; pełny suite ma dokładnie trzy niezwiązane fingerprint failures OPEN, które nie są acceptance criterion tego planu.

## Oczekiwane pliki i moduły

- `sdk/pluginapi/`, `sdk/pluginabi/` oraz `internal/pluginhost/` dla małego kontraktu core;
- punkty wywołania w `internal/runtime/executor/` i ścieżkach translacji odpowiedzi;
- osobne źródło `plugins/claude-responses-replay/`;
- artefakt runtime pod `runtime/plugins/linux/<arch>/`;
- testy pluginhost, executora, translatora i pluginu;
- `runtime/config.yaml` oraz build context wyłącznie w zakresie rejestracji pluginu.

## Testy i weryfikacja

- ABI/RPC round-trip wymaganych pól i kompatybilność pluginów starszego schema version;
- stream/non-stream z surowym Claude thinking, tool use bez nowego thinking i odpowiedzią terminalną;
- cache hit/miss, restart, TTL, limity, uszkodzony plik i izolacja dwóch authów;
- plugin enabled/disabled oraz brak regresji Kimi i pozostałych providerów;
- `go test` dla zmienionych pakietów, `go test ./...`, `go test -race` dla cache;
- `gofmt`, `git diff --check`, build core oraz linuxowego pluginu;
- build osobnego obrazu i izolowany smoke pluginu bez przełączania działającego kontenera; aktywny runtime smoke po odrębnej zgodzie na restart.
- regresja: downstream `stream=false` z upstream Claude SSE musi użyć efektywnego `upstreamStream`; native Claude non-stream pozostaje `false`;
- `Execute` i `ExecuteStream` muszą normalizować stream przed i po hooku; completion musi użyć `context.WithoutCancel`, aby anulowane attempty nie wyciekały do outcome `canceled`;
- fake harness recreate: success, fail+rollback, rollback-fail i no-staged;
- po recreate: live E2E miss/hit/persistence na aktywnym kontenerze.

## Ryzyka

- Zbyt szeroki hook utrwali szczegóły executora w publicznym ABI i utrudni przyszłe aktualizacje.
- Downstream `stream=false` nie opisuje transportu upstreamu: Claude może zwrócić SSE, dlatego stream hook musi korzystać z efektywnego `upstreamStream`; obserwacja przetłumaczonych chunków nie wystarczy.
- Migracja cache dotyka signed thinking, więc nie może logować zawartości ani obniżać uprawnień pliku.
- Pełny suite ma trzy znane fingerprint failures MacOS/Linux, które pozostają poza tym zakresem i będą raportowane jako OPEN.
- Aktywny kontener działa na image `sha256:6ab9…` i pluginie `63c460…`; rollback export/import zachował `cliproxyapi-local:rollback-a5a3` / `sha256:53f4…`. Przyszłe recreate nadal uruchamiać detached, aby nie odciąć sesji Codexa.
- Rollback musi chronić zarówno image, jak i plugin; candidate tag nie może zostać usunięty przed zdrowym readiness, a po sukcesie jego cleanup musi być weryfikowany.

## Pytania blokujące

Brak. Restart działającego kontenera pozostaje osobną bramką zgody.

## Decyzje i odstępstwa

- 2026-08-25: użytkownik zaakceptował plan poleceniem `oki wdrazaj`.
- 2026-08-25: seam działa po pełnej translacji requestu i przed translacją surowej odpowiedzi; dzięki temu plugin nie kopiuje executora ani translatora Claude.
- 2026-08-25: źródło pluginu znajduje się pod `plugins/claude-responses-replay/`, poza checkoutem upstreamu i obok artefaktów lokalnego wdrożenia.
- 2026-08-25: root cause braku cache to `opts.Stream=false` przy downstream Responses, mimo że upstream Claude zwracał SSE; plugin parsował SSE jak JSON. Przekazanie efektywnego `upstreamStream` jest GREEN, a native Claude non-stream nadal ma `false`.
- 2026-08-25: build pluginu przełączono na `-buildmode=c-shared`; aktywny i staged `.so` mają po recreate SHA-256 `63c460…`, a metadane Linux ARM64/CGO/ABI przechodzą.
- 2026-08-25: `Execute` i `ExecuteStream` normalizują stream przed i po hooku, a completion używa `context.WithoutCancel`; payload-rule oraz success/cancel/error przechodzą.
- 2026-08-25: izolowany smoke nowego image (`sha256:6ab9…`) i staged pluginu potwierdził HTTP 200 dla `/` i managementu oraz plugin `0.1.0` jako `configured/registered/enabled/effective`, bez load errors; następnie detached recreate aktywował image i plugin.
- 2026-08-25: recreate ma management readiness, expected image ID, rollback pluginu i image, candidate preservation/cleanup oraz `0600` curl config bez klucza w argv; fake harness success/fail+rollback/rollback-fail/no-staged przechodzi.
- 2026-08-25: drugi review nie wykazał P0/P1; ostatni P2 dotyczący tag cleanup został naprawiony.
- 2026-08-25: rollback export/import zachował `cliproxyapi-local:rollback-a5a3` (`sha256:53f4…`), a izolowany kontener smoke został posprzątany.
- 2026-08-25: finalny E2E: pierwszy turn HTTP 200 z `reasoning`, `message`, `function_call` (`reasoning=1`, `function_call=1`, opaque signature length `3476` bez zapisu wartości); cache `claude-responses-replay-plugin.json` mode `0600`, size `5712`, entries `1`; active replay HTTP 200 terminal `message`; fake miss HTTP 400 z kontrolowanym komunikatem; new-process persistence HTTP 200 terminal `message`.

## Weryfikacja

- `go test ./...` pluginu: PASS.
- `go test -race ./...` pluginu: PASS.
- `go test ./sdk/pluginapi ./sdk/pluginabi ./internal/pluginhost`: PASS.
- targetowane testy Claude executora/pluginhost/ABI i `go build ./cmd/server`: PASS.
- test regresyjny stream: RED przed przekazaniem efektywnego `upstreamStream`, GREEN po poprawce; native Claude non-stream pozostaje `false`.
- `Execute`/`ExecuteStream` stream normalization, completion `context.WithoutCancel`, payload-rule oraz success/cancel/error: PASS.
- recreate fake harness success/fail+rollback/rollback-fail/no-staged: PASS; drugi review: brak P0/P1, P2 tag cleanup naprawiony.
- pełne `go test ./...`: OPEN przez dokładnie trzy znane testy fingerprintu `X-Stainless-Os` (`MacOS` vs `Linux`), niezwiązane z planem i niebędące jego acceptance criterion.
- artefakt `linux/arm64` jako `c-shared` z CGO i symbolem `cliproxy_plugin_init`: PASS; aktywny/staged SHA-256 `63c460…`.
- osobny obraz `cliproxyapi-local:v7.2.141-claude-replay-plugin` (`sha256:6ab9…`) i izolowany smoke pluginu: PASS; `/` i management 200, plugin `0.1.0` configured/registered/enabled/effective, brak load errors.
- aktywny `cliproxyapi-local`: running, `RestartCount=0`, `unless-stopped`, mounty wyłącznie z `~/code/proxy-ai/runtime`, image `sha256:6ab9…`, aktywny/staged plugin `63c460…`.
- rollback export/import: `cliproxyapi-local:rollback-a5a3` / `sha256:53f4…`, tar `/tmp/cliproxy-rollback.rZ7pE4/rootfs.tar` (`214652928` bajtów, mode `0600`); izolowany kontener smoke cleanup: PASS.
- finalny Anthropic E2E miss/hit/persistence: PASS według first-turn, active-replay, controlled-miss i new-process persistence evidence.

## Macierz wymaganie-dowód

| Wymaganie | Dowód | Status |
|---|---|---|
| Osobny plugin obsługuje exact replay dla `OpenAI Responses -> Claude OAuth` w stream i non-stream | testy lifecycle pluginu, składania SSE i wieloturowego tool loop; `go test ./...` oraz `go test -race ./...` pluginu | done |
| Cache jest izolowany po credentialu, modelu i stabilnej sesji | `TestReplayRuntimeMissAndAuthIsolation`, zgodny legacy key oraz caller-isolated `SessionID` przekazywany przez core | done |
| Brak exact replayu daje lokalne `400` przed Anthropic | test miss pluginu i `TestClaudeExecutorReasoningReplayPluginCanRejectBeforeUpstream` | done |
| Core zachowuje mały punkt rozszerzenia zamiast polityki replayu | schema 4, trzy metody RPC i lifecycle w Claude executorze; poprzedni core cache/replay wycofany z diffa | done |
| Wyłączenie pluginu zachowuje standardowy upstream i nie wpływa na innych providerów | plugin ogranicza się do `openai-response/claude/oauth`; targetowane pakiety i cały suite poza trzema znanymi fingerprint failures | done |
| Downstream `stream=false` poprawnie obsługuje upstream Claude SSE bez zmiany native non-stream | regresja RED przed przekazaniem efektywnego `upstreamStream`, GREEN po poprawce; native Claude non-stream nadal `false` | done |
| Artefakt i osobny obraz uruchamiają się z pluginem | staged `.so.next` `63c460…`; izolowany smoke image `6ab9…`: plugin `0.1.0` configured/registered/enabled/effective, `/` i management 200, brak load errors | done |
| Lifecycle nie zmienia błędnie stream i nie przecieka anulowanymi attemptami | `Execute`/`ExecuteStream` normalizacja przed/po hooku, `context.WithoutCancel`, payload-rule oraz success/cancel/error | done |
| Recreate ma sprawdzalny readiness i rollback | management readiness, expected image ID, plugin+image rollback, candidate preservation/cleanup, `0600` curl config bez key w argv; fake harness czterech scenariuszy | done |
| Review nie pozostawia blokujących findings | drugi review: brak P0/P1; P2 tag cleanup naprawiony | done |
| Działający `cliproxyapi-local` używa nowego obrazu i staged pluginu | running, `RestartCount=0`, `unless-stopped`, mounty z `~/code/proxy-ai/runtime`, image `sha256:6ab9…`, aktywny/staged plugin `63c460…`; rollback `sha256:53f4…` | done |
| Realny tool loop z Anthropic po przełączeniu oraz miss/hit/persistence | first turn HTTP 200 (`reasoning/message/function_call`), active replay HTTP 200, fake miss HTTP 400, new-process persistence HTTP 200; signature value nie została zapisana | done |

## Zamknięcie

Wszystkie rezultaty planu mają dowód. Dokładnie trzy unrelated fingerprint
failures pozostają OPEN poza acceptance criterion; plan zamknięto jako `done` w
istniejącej lokalizacji, bez usuwania backupów ani rollback tar.
