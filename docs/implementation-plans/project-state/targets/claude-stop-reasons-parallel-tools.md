---
kind: target-state
id: claude-stop-reasons-parallel-tools
status: approved
source: rozmowa 2026-10-20 (porownanie kodu proxy z docs Anthropic, punkty 1 i 4 + pause_turn)
created: 2026-10-20
updated: 2026-10-20
plan: ../../claude-stop-reasons-parallel-tools.md
---

# Target State - wierne zakonczenia odpowiedzi Claude i rownolegle wywolania narzedzi

## Scenariusze i rezultaty po wdrozeniu

| ID | Warunki | Oczekiwany wynik |
|---|---|---|
| R1 | Claude `stop_reason: refusal` | Responses: stream `response.incomplete` / non-stream obiekt `status: incomplete`, `incomplete_details.reason: content_filter`, usage obecne. Codex uruchamia standardowa, ograniczona polityke ponawiania z guidance. Chat Completions: `finish_reason: content_filter` (stream: ostatni chunk; non-stream: `choices[0].finish_reason`), usage wedlug dotychczasowych zasad sciezki. |
| R2 | Claude `stop_reason: model_context_window_exceeded` | Responses stream: `response.failed` z `response.error.code: context_length_exceeded` (bez completed/incomplete); non-stream: obiekt `status: failed` z `error.code: context_length_exceeded` i usage. Codex konczy biezaca ture bledem i oznacza okno jako pelne; kompakcja przed kolejnym probkowaniem zalezy od konfiguracji Codexa. Chat Completions non-stream: HTTP 400 `{"error":{"type":"invalid_request_error","code":"context_length_exceeded","message":...}}`; stream: zdarzenie SSE z tym obiektem `error` i zakonczenie bez chunku sukcesu; bez usage. |
| R3 | Claude `stop_reason: pause_turn` (tylko Responses, tylko `web_search`) | Stream `response.completed` / non-stream `status: completed` z `end_turn: false`; Codex sam kontynuuje ture. Do nastepnego zapytania Claude proxy przekazuje wstrzymana odpowiedz semantycznie identycznie: te same bloki (text, thinking/redacted_thinking z podpisem, server_tool_use web_search, web_search_tool_result), kolejnosc i identyfikatory; server_tool_use bez wyniku pozostaje bez wyniku. Proxy nie powoduje ponownego wykonania zakonczonych wyszukiwan (nowa decyzja modelu nie jest bledem). Kolejne pause_turn obslugiwane tak samo; sukces, odmowa, limit i blad koncza kontynuacje wg wlasciwego mapowania; anulowanie skuteczne. Bez dodatkowego limitu kontynuacji. |
| R4 | Responses `parallel_tool_calls: false` | `tool_choice` auto/any/tool dostaje `disable_parallel_tool_use: true`; brak `tool_choice` przy niepustej liscie narzedzi -> `{"type":"auto","disable_parallel_tool_use":true}`; efektywny `none`, brak narzedzi lub odfiltrowane wymuszone narzedzie -> bez flagi, jak dotad. `true`/brak pola -> bez zmian. (Chat Completions juz to obsluguje.) |
| R5 | Pozostale przypadki | `max_tokens`, inne stop_reason, ich zdarzenia terminalne i usage bez zmian. |
| R6 | Wdrozenie | a) lokalna latka w `core` z testami; b) PR na `dev` upstream po review, zielone CI jako bramka po publikacji; c) aktywacja tylko przy najblizszym restarcie proxy (osobna decyzja). |

## Wymagania i niezmienniki

- R1/R2: elementy outputu przekazane przed bledem (`output_item.done`) podlegaja dotychczasowej obsludze Codexa; proxy nie zmienia kolejnosci emisji.
- Usage w Responses w obiekcie terminalnym: `input_tokens = input + cache_creation + cache_read`, `cached_tokens = cache_read`, `output_tokens` - jak dzis.

## Dowod sukcesu

Testy RED->GREEN dla kazdej wlasciwej kombinacji (stream/non-stream, Responses/Chat); test przejscia Claude SSE -> Responses -> historia klienta -> kolejne zadanie Claude dla R3 (pojedyncza i wielokrotna pauza, historia mieszana z zakonczonym i niezakonczonym wyszukiwaniem, thinking z podpisem); tekst zakonczony `output_item.done` przed bledem (R1/R2); regresje R5; pelne testy pakietow translatora; live R4 na izolowanym kontenerze; live R3 (wymuszenie >10 wyszukiwan) - jesli nieodtwarzalne, odbior na testach z oznaczeniem "nie potwierdzone na zywo"; review task_reviewer; CI PR.

## Akceptacja

Szkic: task_reviewer (codex-2/gpt-6.1-sol, medium) READY po 3 rundach. Uzytkownik 2026-10-20: "oki" po prosbie o akceptacje TS1 - obejmuje realizacje w tle (R6a, R6b); restart osobno.

## Status realizacji

approved

## Aneksy

- 2026-10-20 (akceptacja uzytkownika: "oki, 3a"): R3 - wyniki wczesniejszych (zakonczonych) wyszukiwan w odtwarzanej, wstrzymanej odpowiedzi sa przywracane z cache wynikow web search proxy (client.codex.web-search-result-cache), tak jak w kazdej innej turze; bez wlaczonego cache lub identyfikatora sesji ich tresc jest pusta (zachowanie istniejace). Powod: Codex nie przechowuje wynikow web_search_call, a encrypted_content tych elementow czysci przed wyslaniem do dostawcy innego niz OpenAI (codex-rs/core/src/client.rs ~1025-1035), wiec niezalezne od cache odtworzenie nie jest mozliwe bez obejsc.
