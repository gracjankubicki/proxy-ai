---
kind: target-state
id: claude-responses-replay-plugin
status: done
source: rozmowa użytkownika z 2026-08-25
created: 2026-08-25
updated: 2026-08-25
plan: ../../claude-responses-replay-plugin.md
---

# Target State: plugin Claude Responses replay

## Rezultaty po wejściu na produkcję

1. Replay `signed thinking` dla `OpenAI Responses -> Claude OAuth` działa przez osobny plugin, zachowując obecne zachowanie stream, non-stream i tool loop.
2. Plugin izoluje cache według sesji, modelu i konkretnego credentialu, bez mieszania danych podczas failoveru.
3. Brak exact replayu kończy żądanie kontrolowanym `400` przed wysłaniem go do Anthropic.
4. Aktualizacja CLIProxyAPI wymaga utrzymania małego, stabilnego punktu rozszerzenia zamiast obecnego dużego diffa w executorze.
5. Wyłączenie pluginu przywraca standardowe zachowanie upstreamu bez wpływu na innych providerów.

## Użytkownik i flow

Codex przez lokalny CLIProxyAPI -> OpenAI Responses -> plugin replayu -> Claude OAuth -> Anthropic Messages.

## Zakres

Hook w core, osobny plugin, migracja obecnej logiki replayu, cache, testy regresyjne i zbudowanie obrazu.

## Poza zakresem

Publikacja zmian upstreamowi oraz restart działającego kontenera bez osobnej zgody użytkownika.

## Dowód sukcesu

Testy kontraktowe pluginu, stream/non-stream, wieloturowy tool loop, izolacja
credentiali, restart cache, pełny build, aktywny runtime smoke i finalny E2E
miss/hit/persistence.

## Status realizacji

approved -> in_progress -> verified -> done

## Aneksy

- 2026-08-25: użytkownik zaakceptował Target State poleceniem `oki, wdrazaj`.
- 2026-08-25: użytkownik zaakceptował plan i rozpoczęcie implementacji poleceniem `oki wdrazaj`.
- 2026-08-25: aktywny `cliproxyapi-local` działa na image `sha256:6ab9…`, pluginie `63c460…`, z `RestartCount=0`; rollback export/import zachował `cliproxyapi-local:rollback-a5a3` / `sha256:53f4…`.
- 2026-08-25: finalny E2E potwierdził pierwszy turn HTTP 200 z `reasoning`, `message`, `function_call`, active replay HTTP 200, controlled miss HTTP 400 oraz new-process persistence HTTP 200; podpis o długości `3476` nie został zapisany, a cache ma mode `0600`, size `5712`, entries `1`.

## Zamknięcie

Wszystkie rezultaty Target State mają dowód. Dokładnie trzy unrelated
fingerprint failures pozostają OPEN poza acceptance criterion; Target State
zamknięto jako `done` w istniejącej lokalizacji.
