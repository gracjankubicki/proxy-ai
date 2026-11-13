---
kind: plan
id: claude-web-search-outcome-log
status: superseded-by-apply-patch-upstream-log
version: 1
---

# Logowanie wynikow web search Claude (diagnostyka pustych wyszukiwan)

Kontrakt (zgoda uzytkownika 2026-10-24 "tak" na propozycje): przy kazdej odpowiedzi Claude zawierajacej serwerowy web search proxy zapisuje jedna linie info: dla kazdego wyszukiwania sufiks id (8 znakow) i wynik `results=N`, `error:<error_code>`, `empty` albo `missing` (server_tool_use bez bloku wyniku), plus stop_reason i czy strumien doszedl do message_stop. Bez zapytan, URL-i i tresci. Zachowanie odpowiedzi bez zmian. Cel: przy nastepnym pustym wyszukiwaniu w Codexie rozroznic pusty/brakujacy wynik od Anthropic od zgubienia wyniku w proxy.

Tlo: 2026-10-24 dwa wyszukiwania w rozmowie (claude-opus-5-5) zwrocily do Codexa pusty wynik; restore cache pokazuje missing=2 (nic nie zapisano), te same zapytania powtorzone pozniej daja 9-10 wynikow (runtime/logs/websearch-empty-2026-10-24/repro.log). Ten sam objaw w innej sesji o 22:17.

## Zmiana

| Plik | Zmiana |
|---|---|
| core/internal/runtime/executor/helps/claude_web_search_outcome.go | nowy tracker ClaudeWebSearchOutcomes (Observe dla calej odpowiedzi lub linii SSE, Log) |
| core/internal/runtime/executor/claude_executor_stream.go | sciezka z translacja (Codex/Responses): Observe kazdej linii obok RecordClaudeWebSearchResultsContext, Log w defer z upstreamCompleted |
| core/internal/runtime/executor/claude_executor_execute.go | non-stream: Observe + Log obok RecordClaudeWebSearchResultsContext |
| core/.../claude_web_search_outcome_test.go | testy: results/error/empty/missing, web_fetch pominiety, stop_reason, non-stream, brak wyszukiwan = brak linii, nil-safe |

Poza zakresem: sciezka passthrough Claude->Claude (nie zapisuje tez cache; Codex jej nie uzywa).

## Rollout

Obraz cliproxyapi-local:v8.0.42-wsdiag (d6bca724), pluginy i config bez zmian. `bash runtime/logs/upgrade-v8.0.42-wsdiag/rollout.sh` wylacznie po "restartuj". Rollback: obraz v8.0.42, Compose runtime/backups/docker-compose.yml.before-v8.0.42-wsdiag.*, wtyczki .rollback-v8.0.42-6aa5be82 (nowy snapshot z aktywnych, manifest z realnych sum).

## Dowody

runtime/logs/websearch-empty-2026-10-24/: targeted-test.log, core-full-check.log (build 0, test 0, 103 pakiety; gofmt/vet jak baseline v8.0.42), image-provenance.log. runtime/logs/upgrade-v8.0.42-wsdiag/: test-rollout.log 24/24, isolated-live.log (modele 80=80, non-stream i stream: linia `results=9`, 0 error/panic).

## Review

task_reviewer: READY bez findings (runda 1).
