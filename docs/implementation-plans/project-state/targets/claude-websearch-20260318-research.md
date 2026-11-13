---
kind: target-state
id: claude-websearch-20260318-research
status: approved
source: rozmowa 2026-10-20 (porownanie kodu proxy z docs Anthropic, punkt 2 - nowsza wersja web search)
created: 2026-10-20
updated: 2026-10-20
plan: not-required (badanie; raport jest wynikiem)
---

# Target State - pomiar i sciezka przejscia web search Claude na web_search_20260318 (badanie)

Cel uzytkownika: przejscie na najnowsza wersje `web_search_20260318`. To zadanie konczy sie raportem i szkicem TS wdrozenia do akceptacji; bez wdrazania.

Warunki stale: model `claude-opus-5-5` (zapis rzeczywistej nazwy upstream); 5 zamrozonych pytan w kategoriach: fakt, porownanie wielu zrodel, aktualnosci, dokumentacja techniczna, pytanie wymagajace >5 wyszukiwan; jeden zamrozony follow-up na pytanie; effort medium, staly max_tokens, brak user_location; izolowany pusty cache wynikow; osobna kopia auth (wylaczona z dowodow); dane tylko w `runtime/logs/websearch-dynamic-filtering-2026-10-20/` i w izolowanym klonie kodu. Produkcja, `runtime/config.yaml`, `~/.codex` nietkniete. Wspolny limit konta zuzywany (zaakceptowane).

| ID | Rezultat |
|---|---|
| R1 | Pomiar bezposredni (Anthropic API, konto OAuth, bez translatora): A `20250305`, B `20260318`, C `20260318` + `response_inclusion: excluded`. Bledy B/C zachowane z pelna trescia; obejscia (allowed_callers direct, naglowek beta, `20260209`) jako osobne warianty diagnostyczne D1..Dn, nie zastepuja B/C; klasyfikacja przyczyny tylko z dowodu (dopuszczalne "nierozstrzygniete"). |
| R2 | Per request: oczyszczony payload upstream, surowe SSE, typy blokow (server_tool_use z caller, code execution, container), usage per request i suma logicznej tury, czas do pierwszego tekstu i calkowity, zrodla. |
| R3 | Follow-up z ta sama definicja narzedzi i `tool_choice: none` (koszt historii, 0 wyszukiwan); awaryjny follow-up z `max_uses: 1` oznaczony osobno jako nieporownywalny. |
| R4 | Przez proxy w izolowanym kontenerze: (a) obecny translator (A), (b)/(c) eksperymentalny diff dla B/C zapisany dokladnie; SSE Claude i SSE dla Codexa; kolejna tura WYLACZNIE z danych zwroconych Codexowi - czy bez 400 i czy informacja przetrwala; jedna proba wywolania pause_turn (jesli brak - "niesprawdzone"). |
| R5 | Budzet 100 wyszukiwan: R1 pytania 1-3 x A/B/C max_uses 2, dwa powtorzenia (36); pytanie 4 x A/B/C max_uses 3 (9); pytanie >5 wyszukiwan x A/B/C max_uses 8 (24; <6 wykonanych = "niezaobserwowany"); follow-upy 0; R4 6; pause_turn 8; diagnostyka 12; rezerwa 5. Licznik po kazdym requescie (nieznane usage = max_uses), przesuniecia tylko z rezerwy/diagnostyki, nigdy ponad 100; proby uciete budzetem oznaczone. |
| R6 | Jakosc: rubryka 0-2 trafnosc i 0-2 zrodla per pytanie i wariant, surowe odpowiedzi zachowane; wynik rozpoznawczy. |
| R7 | Raport (usage, czasy, jakosc, przyczyny bledow, lista elementow proxy do zmiany: translator request/response, cache wynikow, reconcile, pause_turn) + szkic TS wdrozenia `20260318` albo uzasadnienie, dlaczego teraz niemozliwe. |

## Dowod sukcesu

Raport, surowe dane w katalogu badania, wersja obrazu/klonu i diff eksperymentalny, licznik budzetu; review task_reviewer raportu.

## Akceptacja

Szkic: task_reviewer READY po 3 rundach (2 x P3 do uwzglednienia w wykonaniu). Uzytkownik 2026-10-20: cel 20260318, odpowiedzi "oki" (pause_turn niegwarantowany, zuzycie limitu konta), budzet podniesiony do 100. Obejmuje wykonanie badania w tle; wdrozenie wymaga osobnej akceptacji.

## Status realizacji

closed - 2026-10-20, decyzja uzytkownika ("oki, dokladnie"): zamkniete raportem bez TS wdrozenia i bez wlaczania platnego zuzycia ponad plan. Wynik: na kontach OAuth subskrypcji wykonywanie kodu po stronie Anthropic zwraca `too_many_requests` (kontener nie powstaje, limity 5h/7d wolne), wiec `20260209`/`20260318` z filtrowaniem nie wyszukuja; `20260318` z `allowed_callers: ["direct"]` dziala jak obecne `20250305`. Proxy zostaje przy `20250305` (tak jak Claude Code). Raport i dane: `runtime/logs/websearch-dynamic-filtering-2026-10-20/REPORT.md`; budzet 22/100. Zakres niewykonany za zgoda: R4 przez proxy, proba pause_turn, pelna rubryka R6, review raportu.
