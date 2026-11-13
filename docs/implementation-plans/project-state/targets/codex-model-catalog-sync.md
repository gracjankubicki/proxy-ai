---
kind: target-state
id: codex-model-catalog-sync
status: done
source: rozmowa 2026-10-20 (geneza: automatyczne dodawanie nowych modeli z proxy do katalogu Codexa)
created: 2026-10-20
updated: 2026-10-20
plan: ../../codex-model-catalog-sync.md
---

# Target State - katalog modeli Codexa z oficjalnych zrodel

Cel: lista modeli w Codexie (`~/.codex/model_catalog.json`) odpowiada modelom
dostepnym na kontach w proxy. Okno kontekstu i poziomy rozumowania pochodza ze
zrodel oficjalnych albo z jawnych nadpisan uzytkownika. Kazda zmiane katalogu
akceptuje uzytkownik.

## Scenariusze i rezultaty po wdrozeniu

| ID | Warunki | Czynnosc | Oczekiwany wynik |
|---|---|---|---|
| R1 | Przygotowanie upgradu proxy albo polecenie "sprawdz nowe modele" | Uruchomienie porownania | Raport: nowe modele, modele ktorych proxy nie ma, zmienione wartosci, konflikty z nadpisaniami, pozycje niesprawdzone. Katalog bez zmian |
| R2 | Raport pokazuje wartosci | Odczyt pol `context_window`, `max_context_window`, `supported_reasoning_levels`, `default_reasoning_level` | Kazde pole ma pochodzenie: zrodlo oficjalne z nazwa pola zrodlowego albo nadpisanie uzytkownika. OpenAI: oba okna z osobnych pol katalogu Codexa (na zywo, per konto). Anthropic `GET /v1/models` (na zywo) + dokumentacja Anthropic dla domyslnego poziomu; Google: dokumentacja modelu; OpenRouter: `/api/v1/models`. Jeden oficjalny limit wejsciowy zasila oba pola okna (U4). Brak wartosci oficjalnej jest raportowany; uzytkownik moze ustawic ja jako nadpisanie. Wartosci z proxy nie sa uzywane |
| R3 | Zrodlo niedostepne lub nieautoryzowane | Porownanie | Dodanie i aktualizacja dotknietych modeli zablokowane; istniejace wpisy bez zmian ze statusem "niesprawdzony" i przyczyna |
| R4 | Pole rozni sie od wartosci oficjalnej | Pierwsze uruchomienie / kolejne | Przy pierwszym uruchomieniu uzytkownik klasyfikuje rozbieznosc jako "nadpisanie" albo "do aktualizacji". Nadpisania sa zapisane z pochodzeniem i ostatnio widziana wartoscia oficjalna; pozniejsza zmiana wartosci oficjalnej daje konflikt, nadpisanie zostaje |
| R5 | Proxy nie udostepnia juz modelu z katalogu | Porownanie | Model pokazany; zostaje w katalogu do decyzji uzytkownika |
| R6 | Model OpenAI | Propozycja wpisow | Warianty `codex-1/`, `codex-2/` i wspolny; wariant konta tylko przy potwierdzonej dostepnosci na tym koncie. Roznice miedzy kontami pokazane; wartosc wspolnego wybiera uzytkownik (zapis jako nadpisanie). Model tylko na jednym koncie: propozycja wariantu konta + wspolnego. Claude, Gemini, `or-*`: tylko wspolny |
| R7 | Alias w proxy rozny od ID oficjalnego | Porownanie | Raport pokazuje oficjalny identyfikator zrodlowy (np. `claude-opus-4-6-thinking` -> `claude-opus-4-6`); niejednoznaczne mapowanie blokuje propozycje zmiany |
| R8 | Uzytkownik akceptuje raport | Zapis | Domyslnie caly model, z wyjatkami dla wartosci lub wariantu; odrzucona wartosc staje sie nadpisaniem. Akceptacja dotyczy wersji raportu i sumy kontrolnej katalogu; zmiana po raporcie wymaga ponownego porownania. Zapis atomowy po kopii; blad zapisu lub kontroli zostawia stary katalog; raport podaje kopie i sposob przywrocenia |
| R9 | Pierwsze uruchomienie | Raport | Do weryfikacji i klasyfikacji: `claude-opus-4-6-thinking`, `claude-sonnet-4-6` (1000000, low/medium/high/max), `gemini-3.1-flash-image` (131072), `gemini-3-flash` i `gemini-3.1-flash-lite` (`minimal`), `gemini-3.8-flash-high` (domyslny medium, bez minimal), `gpt-6.1-sol`/`gpt-6-sol` (`ultra`). Wpis dopiero po potwierdzeniu w zrodle i akceptacji |
| R10 | Zapisany katalog | Kontrola przed oddaniem | (1) wszystkie cztery pola R2 i warianty zgodne z zaakceptowanym wynikiem w pliku; (2) izolowany `CODEX_HOME` wczytuje katalog, `model/list` potwierdza identyfikatory i poziomy; (3) nowe wpisy maja wymagane metadane (m.in. `model_messages.instructions_template`). Nowa lista dziala po restarcie Codexa |

## Wymagania i niezmienniki

- `gpt-image-*` sa pomijane (proxy odrzuca je 503 na endpointach czatu).
- Token trafia wylacznie do oficjalnego endpointu wlasnego dostawcy; nie jest utrwalany w raportach, fixture'ach, logach ani komunikatach bledow; brak odswiezania tokenow i ponownego logowania; blad autoryzacji = zrodlo niesprawdzone.
- Narzedzie nie zmienia proxy ani jego konfiguracji.
- Decyzje: U1 wartosc wspolnego wybiera uzytkownik; U2 brak domyslnego poziomu -> dokumentacja, potem wybor uzytkownika; U3 akceptacja calym modelem z wyjatkami; U4 jeden limit wejsciowy zasila oba pola okna.

## Zakres i wylaczenia

Poza zakresem: panel w proxy i `model_catalog_url` (test 2026-10-20: limit 1 MiB, brak gzip, pusta lista przy niedostepnym serwerze; katalog 49 modeli ma 1,7 MB); restart Codexa.

## Dowod sukcesu

Testy automatyczne na zapisanych, oczyszczonych z tokenow odpowiedziach zrodel: nowy model; zniknal; konflikt z nadpisaniem; niedostepne zrodlo przy istniejacym i nowym modelu; roznica miedzy kontami; model tylko na jednym koncie; brak oficjalnego pola; niejednoznaczne mapowanie; akceptacja z wyjatkiem pola; zmiana katalogu po raporcie; nieudany zapis/kontrola zostawia stary katalog. Jedno uruchomienie na zywo bez zapisu. Kontrola R10. Koncowe review `task_reviewer`.

## Akceptacja

Szkic: review task_reviewer (codex-2/gpt-6.1-sol, medium) READY po 3 rundach (8 findings zamknietych). Uzytkownik 2026-10-20: "akceptuję Target State i realizację" - obejmuje realizacje.

## Status realizacji

done (2026-10-20): narzedzie, testy (38), review READY, pierwszy zapis katalogu wykonany po decyzjach uzytkownika; raport po zapisie czysty. Restart Codexa - osobno.

## Aneksy

- 2026-10-20 (akceptacja uzytkownika: "oki" na propozycje R11): **R11** Uzytkownik moze wykluczyc model lub wybrane warianty, takze dostepne w proxy. Wykluczenie usuwa ich wpisy z katalogu (po akceptacji), a wykluczone warianty nie pojawiaja sie w kolejnych raportach jako nowe ani zmienione; raport podaje tylko liste wykluczonych. Wykluczenie mozna cofnac (`include`). Powod: uzytkownik odrzuca modele nadal dostepne w proxy (Claude 4.6, gemini-3-flash, gemini-3.1-flash-image, gemini-3.5-flash-lite, warianty kont codex-auto-review), ktore inaczej wracalyby w kazdym raporcie.
