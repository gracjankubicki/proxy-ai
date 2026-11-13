---
kind: implementation-plan
id: durable-proxy-ai-workspace
status: done
target_state: project-state/targets/durable-proxy-ai-workspace.md
created: 2026-08-25
updated: 2026-08-25
---

# Plan: trwały workspace `~/code/proxy-ai`

## Cel

Przenieść cały lokalny projekt CLIProxyAPI do trwałego katalogu `~/code/proxy-ai` bez utraty źródeł, sekretów, cache ani działających sesji oraz pozostawić kompletną ścieżkę odtworzenia środowiska.

## Zakres

- źródła zmodyfikowanego CLIProxyAPI wraz z historią i lokalnym diffem;
- źródła i linuxowy artefakt pluginu `claude-responses-replay`;
- Compose, konfiguracja, auth, cache, logi i pozostały runtime state;
- Target State, plany i README operacyjne;
- późniejsze przełączenie bind mountów kontenera na nową lokalizację;
- nadrzędny katalog pozostaje bez własnego repozytorium Git; `core/.git` zachowuje
  upstreamowy checkout (utworzenie repozytorium dla workspace'u zostało usunięte
  z zakresu decyzją użytkownika).

## Twarde bramki

- Przyszłego restartu/recreate aktywującego staged image/plugin nie wykonywać
  interaktywnie; uruchomić go wyłącznie jako detached proces w uzgodnionym oknie,
  bo `cliproxyapi-local` jest transportem sesji Codexa.
- Nie wykonywać `git init`, nie tworzyć repozytorium nadrzędnego ani nie dodawać
  remote; użytkownik jawnie usunął ten zakres decyzjami „nie twórz repo” i „nie
  inicjalizuj mojego gita”.
- Nie usuwać ani nie nadpisywać starego katalogu bez osobnej zgody po zakończonym runtime smoke.

## Rekomendowana ścieżka

1. Utworzyć zwykły katalog `~/code/proxy-ai` bez `.git` i przygotować czytelny układ `core/`, `plugins/`, `runtime/` oraz `docs/`.
2. Skopiować źródła, istniejące metadane Git core, lokalny diff, plugin, deployment i dokumentację z zachowaniem uprawnień; na tym etapie nie usuwać oryginałów.
3. Skopiować auth, cache i logi jako wstępny snapshot oraz zweryfikować kompletność przez listę plików, rozmiary i sumy kontrolne bez odczytywania lub logowania sekretów.
4. Dostosować wyłącznie kopię Compose i ścieżki build context do nowego układu; sprawdzić `docker compose config` bez uruchamiania kontenera.
5. Uruchomić testy core/pluginu i build obrazu z nowej lokalizacji, nadal bez zmiany aktywnego runtime.
6. W osobno zatwierdzonym oknie zatrzymać kontener, wykonać finalną synchronizację zmiennego runtime state i odtworzyć kontener z Compose pod `~/code/proxy-ai` — finalny sync, przełączenie mountów i migracyjny runtime smoke zostały wykonane.
7. Potwierdzić osobno aktywny image, staged plugin, root i management readiness, oczekiwany image ID, endpointy, modele, cache i realny Claude tool loop; recreate musi mieć rollback pluginu i image, zachować candidate do kolejnej próby i usuwać go dopiero po sukcesie. Aktywny kontener ma nowe mounty, image `sha256:6ab9…`, plugin `63c460…`, a live E2E miss/hit/persistence przeszedł.
8. Nie tworzyć nadrzędnego repozytorium Git ani nie obejmować workspace'u nowym wersjonowaniem — zakres usunięty decyzją użytkownika; `core/.git` upstreamu zachować.
9. Dopiero po pełnej weryfikacji i osobnej zgodzie usunąć lub zarchiwizować stary katalog.

## Zadania

- [x] Docelowy układ katalogów jest przygotowany bez nadrzędnego repozytorium Git.
- [x] Wszystkie źródła i dokumentacja są skopiowane oraz zweryfikowane.
- [x] Snapshot oraz finalny sync auth, cache, logów i artefaktów wykonano z zachowaniem uprawnień.
- [x] Compose z nowej lokalizacji przechodzi walidację bez restartu.
- [x] Core, plugin i obraz budują się z `~/code/proxy-ai`.
- [x] Po osobnej zgodzie wykonano finalny sync i przełączenie bind mountów kontenera.
- [x] Migracyjny runtime smoke potwierdza nowe bind mounty, działający kontener, `RestartCount=0` i `unless-stopped`.
- [x] Detached recreate ma management readiness, expected image ID, rollback pluginu i image, candidate preservation/cleanup oraz `0600` curl config bez klucza w argv; fake harness success/fail+rollback/rollback-fail/no-staged: PASS.
- [x] Drugi review nie wykazał P0/P1; ostatni P2 dotyczący tag cleanup został naprawiony.
- [x] Aktywacja nowego image/staged pluginu oraz live Claude E2E miss/hit/persistence: PASS po detached recreate.
- [x] Zakres nadrzędnego repozytorium Git usunięto decyzją użytkownika; nie wykonywać.
- [x] Stary katalog pozostaje zachowany do osobnej decyzji o cleanupie.

## Oczekiwane miejsca

- `~/code/proxy-ai/core/` — checkout CLIProxyAPI z lokalnymi zmianami i historią upstreamu;
- `~/code/proxy-ai/plugins/claude-responses-replay/` — źródło pluginu;
- `~/code/proxy-ai/runtime/` — Compose, config, auth, cache, logi i artefakty pluginów;
- `~/code/proxy-ai/docs/` — README, Target State i plany.

## Testy i weryfikacja

- porównanie list plików, rozmiarów oraz sum kontrolnych źródeł i artefaktów;
- kontrola trybów katalogów i plików zawierających auth/cache bez ujawnienia treści;
- `git status` przeniesionego checkoutu potwierdzający identyczny lokalny diff i HEAD;
- `docker compose config --quiet` z nowej lokalizacji;
- testy core i pluginu, build serwera, `.so` oraz obrazu;
- po osobnej zgodzie readback `docker inspect`, rejestracja pluginu, HTTP smoke i Claude Responses tool loop;
- po detached recreate readback aktywnego image/staged `.so` oraz live E2E miss/hit/persistence;
- readiness managementu z expected image ID, rollback pluginu/image, candidate preservation/cleanup, `0600` curl config bez key w argv oraz fake harness czterech scenariuszy.

## Ryzyka

- Przed przełączeniem aktywny kontener zapisywał do starego runtime state; finalny sync wykonano po jego zatrzymaniu. Kolejne sync/recreate muszą nadal respektować tę bramkę.
- Finalny sync, przełączenie bind mountów i aktywacja artefaktów są wykonane; aktywny kontener wskazuje image `sha256:6ab9…` i plugin `63c460…`. Przyszłe recreate nadal uruchamiać detached.
- Auth i cache zawierają sekrety lub podpisane thinking, więc nie mogą trafić do Git ani do logów walidacyjnych.
- Checkout core jest na detached HEAD z lokalnym diffem; historia i stan `.git` muszą zostać zachowane dokładnie.
- Codex korzysta z tego proxy jako transportu; interaktywny `docker stop` może zerwać sesję przed następną komendą.
- Recreate musi traktować management readiness i expected image ID jako warunek sukcesu; przy błędzie rollback obu artefaktów i candidate preservation są wymagane.

## Pytania blokujące

Brak. Osobna bramka aktywacji staged image/pluginu i live E2E została
zaakceptowana i wykorzystana; tworzenie nadrzędnego Git zostało z zakresu
usunięte.

## Decyzje i odstępstwa

- 2026-08-25: `~/code/proxy-ai` nie ma własnego `.git`; `core/.git` skopiowano 1:1 z oryginalnego checkoutu CLIProxyAPI wraz z remote, detached HEAD i lokalnym diffem, bez `git init`.
- 2026-08-25: plugin ma jedno kanoniczne źródło pod `plugins/claude-responses-replay`; pustego historycznego katalogu `cliproxyapi-plugins/claude-responses-replay` nie duplikowano.
- 2026-08-25: finalny sync zmiennego runtime state, przełączenie bind mountów i migracyjny runtime smoke zostały wykonane; aktywny kontener jest `running`, ma `RestartCount=0`, `unless-stopped` i mounty wyłącznie z `~/code/proxy-ai/runtime`.
- 2026-08-25: aktywny kontener działa na image `sha256:6ab9…` i aktywnym/staged pluginie `.so` `63c460…`; rollback export/import zachował `cliproxyapi-local:rollback-a5a3` / `sha256:53f4…` oraz tar `/tmp/cliproxy-rollback.rZ7pE4/rootfs.tar` (`214652928` bajtów, mode `0600`).
- 2026-08-25: recreate ma management readiness, expected image ID, rollback pluginu/image, candidate preservation/cleanup i `0600` curl config bez klucza w argv; fake harness success/fail+rollback/rollback-fail/no-staged przechodzi, drugi review nie wykazał P0/P1 (P2 tag cleanup naprawiony), a izolowany kontener cleanup wykonano.
- 2026-08-25: finalny E2E potwierdził first turn HTTP 200 z `reasoning`, `message`, `function_call`, active replay HTTP 200, fake miss HTTP 400 i new-process persistence HTTP 200; cache po first turnie ma mode `0600`, size `5712`, entries `1`.
- 2026-08-25: utworzenie nadrzędnego repozytorium Git oraz „inicjalizowanie mojego gita” zostało usunięte przez użytkownika z zakresu; `core/.git` upstreamu pozostaje zachowany, a starego katalogu nie usuwano.
- 2026-09-04: `recreate-proxy.sh` jest jednorazową operacją i nie wolno rejestrować go w supervisorze restartującym proces po wyjściu; `launchctl submit` implikuje `KeepAlive=true` i wywołał pętlę `--force-recreate` co ~10 s. Zadania `com.taqie.cliproxyapi-v72151-recreate` i `-recreate-2` usunięto, a skrypt dostał lock jednej instancji (`runtime/.recreate-proxy.lock`), guard konwergencji i rate limit (`runtime/.recreate-proxy.last`, `CLIPROXY_MIN_RECREATE_INTERVAL`, domyślnie 60 s) z bypassem `CLIPROXY_FORCE_RECREATE=1`. Regresję pokrywa `scripts/test-recreate-proxy.sh` (11 scenariuszy, 32 asercje, PASS) oraz odtworzenie warunku awarii na żywym runtime z prawdziwym `launchctl submit`.

## Weryfikacja

- HEAD, origin i `git status` w `core/` są zgodne z oryginalnym checkoutem: PASS.
- Uprawnienia `runtime/auth`, `runtime/logs` i `runtime/plugins` pozostały `0700`: PASS.
- `docker compose -f runtime/docker-compose.yml config --quiet`: PASS.
- Testy pluginu `go test ./...` i `go test -race ./...`: PASS w `golang:1.26-bookworm`.
- `go test ./sdk/pluginapi ./sdk/pluginabi ./internal/pluginhost` oraz build core: PASS.
- Linux ARM64 `-buildmode=c-shared` z nowej lokalizacji: PASS.
- Build obrazu `cliproxyapi-local:v7.2.141-claude-replay-plugin` z nowej lokalizacji (`sha256:6ab9…`): PASS.
- Izolowany smoke nowego image i staged pluginu: PASS — `/` i management 200, plugin `0.1.0` configured/registered/enabled/effective, brak load errors.
- Targetowane testy executor/pluginhost/ABI, pluginu i race, build core/pluginu oraz testy lifecycle/recreate: PASS; full suite ma dokładnie trzy znane failures `MacOS/Linux`.
- Pełne `go test ./...`: OPEN przez trzy znane testy fingerprintu `X-Stainless-Os` (`MacOS` vs `Linux`), niezwiązane z migracją.
- Aktywny kontener: PASS dla nowych bind mountów (`~/code/proxy-ai/runtime`), `running`, `RestartCount=0`, `unless-stopped`, image `sha256:6ab9…`, aktywny/staged `.so` `63c460…`.
- Rollback export/import: PASS — image `sha256:53f4…`, tar `/tmp/cliproxy-rollback.rZ7pE4/rootfs.tar`, size `214652928`, mode `0600`; backup pozostaje zachowany.
- Aktywacja staged image/pluginu i live Claude E2E miss/hit/persistence: PASS.

## Macierz wymaganie-dowód

| Wymaganie | Dowód | Status |
|---|---|---|
| Wszystkie źródła proxy znajdują się w trwałym katalogu | `core/`, `plugins/`, `runtime/`, `docs/`, zgodny HEAD/status oraz testy z nowej lokalizacji | done |
| Nadrzędny katalog nie inicjalizuje nowego Git | brak `~/code/proxy-ai/.git`; zachowany wyłącznie oryginalny `core/.git` | done |
| Runtime state nie traci auth, cache ani uprawnień | finalny sync wykonany; readback runtime i mountów z `~/code/proxy-ai/runtime`, tryby `0700` zachowane | done |
| Kontener używa nowych mountów | `docker inspect`: wszystkie mounty z `~/code/proxy-ai/runtime`; `running`, `RestartCount=0`, `unless-stopped` | done |
| Aktywny kontener używa nowego image i staged pluginu | `running`, `RestartCount=0`, `unless-stopped`, mounty z `~/code/proxy-ai/runtime`, image `sha256:6ab9…`, aktywny/staged plugin `63c460…` | done |
| Recreate jest operacyjnie odtwarzalny i bezpieczny | management readiness, expected image ID, plugin+image rollback, candidate preservation/cleanup, `0600` curl config bez key w argv; fake harness PASS | done |
| Projekt jest odtwarzalny z nowej lokalizacji | README, Compose validation, testy, build pluginu i obrazu | done |
| Niesekretne pliki są zabezpieczone w nowym Git | użytkownik usunął tworzenie nadrzędnego repozytorium z zakresu; nie wykonywać | removed by user |
| Live Claude replay działa po przełączeniu | first turn HTTP 200, active replay HTTP 200, fake miss HTTP 400, new-process persistence HTTP 200; cache `0600`, `5712` bajtów, `1` wpis | done |
| Stary katalog pozostaje zachowany do osobnej decyzji | nie usunięto ani nie nadpisano starego katalogu | done |

## Zamknięcie

Wszystkie wymagania planu mają dowód; nadrzędny Git został usunięty z zakresu
decyzją użytkownika. Dokładnie trzy unrelated fingerprint failures pozostają
OPEN poza acceptance criterion. Plan zamknięto jako `done` w istniejącej
lokalizacji, bez usuwania backupów ani rollback tar.
