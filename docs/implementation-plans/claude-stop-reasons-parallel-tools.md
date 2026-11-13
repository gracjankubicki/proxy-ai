---
kind: plan
id: claude-stop-reasons-parallel-tools
target: project-state/targets/claude-stop-reasons-parallel-tools.md
cairn_target: 9A156A16-0925-4750-8D31-057B357A4B71
status: in_review
version: 1
---

# Plan / mapa zmiany - TS1

Baza: `core` HEAD e7d4c731 + lokalne latki (niezacommitowane). Zmiany TS1 w plikach:

| Plik | Zmiana |
|---|---|
| `internal/translator/claude/openai/responses/claude_openai-responses_response.go` | `refusal` -> incomplete/content_filter; `model_context_window_exceeded` -> `response.failed` + `error.code`; `pause_turn` -> completed + `end_turn:false`, wyszukiwanie bez wyniku `status: in_progress`; wynik wyszukiwania bez `server_tool_use` w tej samej odpowiedzi (kontynuacja) -> `web_search_call` pod tym samym id (stream i non-stream). |
| `.../claude_openai-responses_web_search.go` | `scanResponsesWebSearchHistory`: pauza na koncu historii -> sam `server_tool_use` (bez wyniku); pozniejsze wystapienie tego samego id -> wczesniejsze pominiete, para emitowana przy pozniejszym z zapytaniem z wczesniejszego; pauza przed tura uzytkownika -> dotychczasowa para. |
| `.../claude_openai-responses_request.go` | uzycie skanu historii; `parallel_tool_calls:false` -> `disable_parallel_tool_use` (bez flagi przy `none`, braku narzedzi, odfiltrowanym wymuszonym narzedziu). |
| `internal/translator/claude/openai/chat-completions/claude_openai_response.go` | `model_context_window_exceeded`: stream -> chunk `error` bez finish/usage; non-stream -> body bledu. |
| `sdk/api/handlers/openai/openai_handlers.go` | `chunkHasFinishReason`: chunk z bledem terminalnym (bez choices) konczy strumien - brak drugiego, syntetycznego bledu. |
| `internal/runtime/executor/claude_executor_execute.go` | Chat non-stream z bledem `context_length_exceeded` -> `statusErr` 400 (request fault, bez failoveru). |

Decyzja techniczna: R3 opiera sie na mechanizmie Codexa `end_turn:false -> needs_follow_up` (codex-rs/core/src/session/turn.rs:3177). Wynik kontynuacji trafia do cache wynikow proxy przez `RecordClaudeWebSearchResults` (po `tool_use_id`), wiec historia bez `results` odtwarza go przy kolejnych turach.

## Macierz dowodow

Logi: `runtime/logs/ts1-stop-reasons-2026-10-20/`.

| Wymaganie | Dowod | Status |
|---|---|---|
| R1 refusal (Responses stream/non-stream, Chat) | TestClaudeResponsesServerToolStopReason/refusal, TestStopReasonErrorsKeepOutputEmittedBeforeTerminal/refusal, TestChatRefusalKeepsContentFilterAndUsage, TestClaudeExecutorChatRefusalStaysSuccessful | PASS |
| R2 context window (Responses stream/non-stream, Chat stream/non-stream 400; jeden blad w strumieniu Chat) | TestChatCompletionsStreamTerminalErrorChunkIsTheOnlyError; ServerToolStopReason/model_context_window_exceeded, TestContextWindowExceededNonStreamIsFailedWithError, TestChatContextWindowExceeded*, TestClaudeExecutorChatContextWindowExceededIsHTTP400 | PASS |
| R3 pause_turn (aneks 3a: wyniki z cache) | TestClaudeExecutorPauseTurnContinuationRestoresFinishedSearchAndKeepsPausedOne (stream/non-stream, cache), TestRepeatedWebSearchIDsAcrossTurnsAreNotMerged, TestPausedSearchContinuationRequiresSameAssistantRun; | ServerToolStopReason/pause_turn, TestPauseTurnRoundTrip*, TestPauseTurnContinuation*, TestPauseTurnTwice*, TestPausedSearchFollowedByUserTurnKeepsLegacyPair, TestWebSearchResultWithoutMatchingUseKeepsContinuationResult; live: pause_turn nie wystapil (14 i 30 wyszukiwan bez pauzy, live.log, live-2.log) - **nie potwierdzone na zywo** (D4) | PASS (testy) |
| R4 parallel_tool_calls | TestResponsesParallelToolCallsFalseMapsToDisableParallelToolUse (10 przypadkow); live: false -> 1 wywolanie, true -> 3 (live.log, live-2.log) | PASS |
| R5 regresje | max_tokens/end_turn/tool_use/stop_sequence w ServerToolStopReason; TestChatMaxTokensUnchanged; full-check-1.log: build/vet 0, 102 pakiety ok | PASS |
| RED | red.log (Responses), red-chat-executor-handler.log (Chat, wykonawca, handler) | PASS |
| Pelna kontrola | full-check-2.log: build/vet/test 0, 103 pakiety ok, GOFMT_EXIT=1 tylko 2 pliki spoza zakresu (jak baseline). Wczesniej full-check-1.log: GOFMT_EXIT=1 tylko dla 2 plikow sprzed zmiany (claude_thinking_replay_test.go, codex_stream_bootstrap_buffering_test.go, identycznie jak w state-persistence full-check-3); jedyny FAIL TestResponsesInterruptStopsHTTPUpstream = znany flake upstream (naprawiany w PR #6676), rerun-interrupt-flake.log -count=3 ok | PASS z uwaga |
| R6a obraz kandydata | cliproxyapi-local:v8.0.34-state-ts1 (image-id.txt), zawiera tez latke trwalej pamieci 5FEC5F5B | PASS |
| R6a' obraz upgrade'u | TS1 w `cliproxyapi-local:v8.0.35` (sha256 1664d84c); przebieg izolowany upgrade-v8.0.35 GATE_EXIT=0 | PASS |
| R6c aktywacja | AKTYWNE 2026-10-20 19:41Z w cliproxyapi-local:v8.0.35 (f7cc6e9f). Upstream: #6800 zamkniete commitem maintainera aadb34f9, PR #6801 zamkniety jako zastapiony; poprawka WebSocket response.failed jako PR #6818 | PASS |
| R6b PR upstream | issue #6800, PR #6801 (gracjankubicki:fix/claude-stop-reasons-parallel-tools, 9318207c, baza dev 9cd0de36). Port uzupelniony o zachowanie koncowej wiadomosci asystenta z blokami protokolu w dropUnsupportedClaudeAssistantPrefill (bez tego test kontynuacji pause_turn padal na upstream). runtime/upstream-contrib/claude-stop-reasons-2026-10-20/full-check-upstream-2.log: build/vet/test 0, 102 pakiety ok, gofmt tylko 2 pliki baseline. CI: build pass; ensure-no-translator-changes fail z zalozenia (guard translatora) | PASS |
| review | task_reviewer | OPEN |
