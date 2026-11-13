---
kind: plan
id: apply-patch-upstream-log
status: ready-pending-restart
version: 1
---

# Logowanie odrzucen argumentow narzedzi od upstreamu (+ web search outcome)

Kontrakt (zgoda uzytkownika 2026-10-25 "Oki dołóż"): gdy model zwroci argumenty narzedzia niestandardowego (freeform apply_patch albo narzedzie shell), ktorych proxy nie potrafi sparsowac w poprawne wywolanie, zapisz jedna linie warn z provider, model i faza. Bez tekstu patcha, komendy i JSON-a upstreamu. Cel: zmierzyc, jak czesto konkretny model (np. or-deepseek-v4.1-flash-1017) psuje format narzedzia i wywoluje 502. Kandydat zawiera tez wczesniejsze logowanie web search outcome (plan claude-web-search-outcome-log, niewdrozony - ten kandydat go zastepuje).

Tlo: sesja 01a16faa (2026-10-24/25, model or-deepseek-v4.1-flash-1017) zapetlila sie i zakonczyla bledem proxy 502 "Invalid apply_patch tool arguments received from upstream" po 10m50s (conductor_execution.go:1982). Przyczyna po stronie modelu (slaby model, dryf, pospsuty format apply_patch po dlugiej turze), nie proxy. Logowanie ma dac twardy licznik na przyszlosc.

## Zmiana

| Plik | Zmiana |
|---|---|
| core/internal/runtime/executor/helps/apply_patch.go | nowa funkcja LogUpstreamToolInputRejected(provider, model, phase) - jedna linia warn "upstream tool arguments rejected", bez tresci; import logrus. Komunikat celowo ogolny: ToolInputError() obejmuje apply_patch i shell, wiec nie przypisujemy falszywie do apply_patch (P2 review) |
| core/internal/runtime/executor/openai_compat_executor.go | wywolanie w 3 miejscach sciezki openai-compat (OpenRouter/DeepSeek): non-stream (faza "non-stream"), stream przy ApplyPatchTranslationError ("stream"), stream zakonczony przed protokolem ("stream-ended-early") |
| core/.../helps/apply_patch_log_test.go | test: jedna linia, zawiera provider/model/phase, bez wielu linii |
| (z poprzedniego kandydata) claude_web_search_outcome.go + _test, hunki w claude_executor_stream.go/execute.go | logowanie wynikow web search (results/error/empty/missing) |

Zakres celowo waski: tylko executor openai-compat, bo to sciezka raportowanego modelu. Inne providery maja te sama komunikacje bledu, ale bez dodatkowego logu (poza zakresem). Rozroznienia apply_patch vs shell swiadomie nie robimy: oba to realne odrzucenie argumentow narzedzia, ktore zrywa ture; licznik mierzy jedno i drugie bez falszywej etykiety apply_patch.

## Rollout

Obraz cliproxyapi-local:v8.0.42-wsdiag2 (1183d9d4), pluginy i config bez zmian. `bash runtime/logs/upgrade-v8.0.42-wsdiag2/rollout.sh` wylacznie po "restartuj". Rollback: obraz v8.0.42, Compose runtime/backups/docker-compose.yml.before-v8.0.42-wsdiag.20261024T211255Z (image v8.0.42), wtyczki .rollback-v8.0.42-6aa5be82.

## Dowody

runtime/logs/apply-patch-log-2026-10-25/: targeted-test.log (go test LogUpstreamToolInputRejected|ApplyPatch, TARGETED_EXIT=0), core-full-check.log (build 0; TEST_EXIT=1 tylko przez flaky TestResponsesInterruptStopsHTTPUpstream w sdk/api/handlers/openai - pakiet nietkniety ta zmiana; interrupt-flake.log 3/3 PASS na powtorce; gofmt/vet jak baseline v8.0.42), image-provenance.log (1183d9d4). runtime/logs/upgrade-v8.0.42-wsdiag2/: test-rollout.log 24/24, isolated-live.log (obraz 1183d9d4, modele 80=80, deepseek 200, no-false-positive=0, 0 error/panic), core-patch-manifest.txt. Log tool-input potwierdzony testem jednostkowym; nie wyzwalany na zywo (wymaga wadliwych argumentow narzedzia od modelu).

## Review

task_reviewer: runda 1 NOT READY (P2: log nazwany apply_patch, a ToolInputError lapie tez shell -> falszywy licznik). Poprawka: log i helper przemianowane na ogolne "upstream tool arguments rejected"; delta READY (runda 2).
