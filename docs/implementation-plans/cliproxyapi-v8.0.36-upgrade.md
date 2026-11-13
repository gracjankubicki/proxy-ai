---
kind: plan
id: cliproxyapi-v8.0.36-upgrade
status: ready-pending-restart
version: 1
---

# Upgrade CLIProxyAPI v8.0.35 -> v8.0.36 (bez restartu do zgody "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zachowanie produkcji bez zmian poza zmianami upstream), plus decyzja uzytkownika 2026-10-21 ("1."): przed przyjeciem cddc9bb8 sprawdzic na zywo, czy wyniki web search sa przenaszalne miedzy kontami; jesli tak - utrzymac lokalna latke bez podzialu na konta.

## Zmiany lokalne wzgledem v8.0.36

| Obszar | Zmiana | Dowod |
|---|---|---|
| TS1 | upstream aadb34f9 przyjety; lokalnie zostaje: legacy /v1/completions przepuszcza chunk bledu i konczy strumien na nim (takze pierwszy chunk), WebSocket konczy ture na response.failed (PR #6818) | TestCompletionsStreamTerminalErrorChunkIsTheOnlyError (4 przypadki), legacy-red.log, handlers-after-fix.log |
| Prefill | wersja upstream (zachowuje pauze server tool) + wyjatek dla bloku compaction | testy translatora Responses, core-full-check-2.log |
| parallel_tool_calls | tylko mechanizm upstream (lokalny duplikat usuniety, P3 review) | testy translatora |
| Cache wynikow web search | zakres = organizacja Claude (organization_uuid), fallback upstream per konto | cross-account-live.log (konta A i B w org 1308a060: wynik z A przyjety i odczytany przez B), TestClaudeExecutor_WebSearchResultCacheSharedWithinOrganization |
| TS3, trwala pamiec, autoban, replay plugin API | bez zmian merytorycznych | isolated-run.out |

Skutek jednorazowy: wpisy w pliku stanu wynikow web search zapisane pod starym kluczem nie trafia w nowy klucz (miss do wygasniecia TTL).

## Dowody

runtime/logs/upgrade-v8.0.36/: core-full-check-2.log (build/vet/test 0, 103 pakiety), interrupt-flake.log (TestResponsesInterruptStopsHTTPUpstream niestabilny takze na czystym v8.0.36), image-provenance.log, isolated-run.out, test-rollout.log, cross-account-live.log.

## Review

task_reviewer: runda 1 NOT READY (P2 legacy /v1/completions pierwszy chunk bledu, P3 duplikat parallel_tool_calls), delta READY. Obraz kandydata 4e652fe9 (zastapiony przez 3604bdbf, patrz delta). Restart tylko po "restartuj" (rollout: runtime/logs/upgrade-v8.0.36/rollout.sh).

## Delta 2026-10-21 (PR #6818 review bota P1)

WebSocket: blad strumienia po terminalu response.failed nie ginie (nieblokujacy odczyt errs przy zamknieciu data). task_reviewer READY. Dowody: runtime/upstream-contrib/ws-response-failed-2026-10-20/bot2-red.log, bot2-green.log; core-full-check-3.log (build/vet/test 0, 103 pakiety). Obraz kandydata przebudowany: 3604bdbf; isolated-run.out GATE_EXIT=0.
