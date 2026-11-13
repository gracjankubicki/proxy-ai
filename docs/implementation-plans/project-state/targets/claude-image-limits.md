---
kind: target-state
id: claude-image-limits
status: approved
source: rozmowa 2026-10-20 (porownanie kodu proxy z docs Anthropic, punkt 3 - obrazy)
created: 2026-10-20
updated: 2026-10-20
plan: ../../claude-image-limits.md
---

# Target State - obrazy PNG/JPEG w zadaniach do Claude w limitach rozmiaru Anthropic

Definicje: rozmiar zadania = bajty finalnego JSON body wysylanego do Anthropic. Progi: 33 554 432 B (zadanie), 10 485 760 B (base64 jednego obrazu), 8000 px (wymiar), 2000 px (dluzszy bok przy >20 blokach image w calym zadaniu, wlacznie z historia i tool_result). Zrodlo: docs Anthropic vision (Request limits).

Kolejnosc w wykonawcy: redukcja obrazow -> reguly payloadu z configu (ostatnie slowo) -> walidacja koncowa finalnego body.

## Scenariusze i rezultaty

| ID | Oczekiwany wynik |
|---|---|
| R1 | Blok image base64 PNG/JPEG > 8000 px w dowolnym wymiarze lub > 10 MB base64 jest zmniejszany proporcjonalnie (i w razie potrzeby przekodowany) do limitow. |
| R2 | Przy > 20 blokach image kazdy PNG/JPEG o dluzszym boku > 2000 px jest zmniejszany do maksymalnie 2000 px. |
| R3 | Gdy body przekroczyloby 32 MB: najpierw redukcja od najstarszego do najnowszego obrazu (dluzszy bok maksymalnie 1024 px, JPEG, bez powiekszania); potem zastepowanie od najstarszego (bez najnowszego) blokiem tekstowym "[obraz pominiety przez proxy: zadanie przekroczyloby limit 32 MB Anthropic; jesli jest potrzebny, otworz plik ponownie]" z logiem liczby i pozycji; potem U1. Najnowszy obraz moze byc zredukowany, nigdy pominiety. |
| U1 | Gdy po redukcjach albo po regulach payloadu body narusza R1, R2 lub 32 MB: jawny blad lokalny z kodem i komunikatem (rozmiar body i limit), bez modyfikacji regul i bez wywolania Anthropic. |
| R4 | Identyczne wejscie daje identyczne bajty wyjscia. Miedzy turami prefiks moze sie zmienic przy przekroczeniu progu 20 obrazow oraz w trybie R3 przy dalszym wzroscie historii (zaakceptowane utraty cache). |
| R5 | Pojedyncze bloki GIF/WebP/image url bez zmian; proxy nie mierzy ich wymiarow ani rozmiaru (url nie jest pobierany); licza sie do progu 20 blokow i rozmiaru body. Przezroczysty PNG przekodowany do JPEG dostaje biale tlo. (Rozmiar base64 GIF/WebP: zastapione aneksem z 2026-10-20 wieczor - limit 10 MB sprawdzany lokalnie.) R2/R3 maja pierwszenstwo przed zasada zachowania bajtow; PNG/JPEG nieobjety R1-R3 przechodzi bajt w bajt. |
| R6 | Zakres: wszystkie zadania wykonawcy Claude (Execute, ExecuteStream, CountTokens), wejscie natywne i tlumaczone, obrazy w content i w tool_result. CountTokens podejmuje decyzje R1-R3 na tym samym zbiorze blokow image i w tej samej kolejnosci co odpowiadajaca wysylka (identyczne wynikowe bloki image dla tego samego wejscia). Wylaczenia: limit liczby obrazow 100/600; limity obrazow tool_result computer use/browser use. |
| R7 | Wdrozenie: lokalna latka z testami aktywna przy najblizszym restarcie proxy; PR na dev upstream po review. |

## Dowod sukcesu

Testy: >8000 px, >10 MB, 21 obrazow 2048 px, obraz w tool_result, zadanie mieszane PNG+GIF+url, granice finalnego body, R3 z degradacja / placeholderem / kolejne tury, U1, reguly payloadu dodajace PNG 9000 px i 21. obraz, determinizm bajtow, PNG z przezroczystoscia, obrazy w limicie bajt w bajt, test graniczny CountTokens vs Execute; sciezki Execute/ExecuteStream/CountTokens, wejscie natywne i tlumaczone; live na izolowanym kontenerze: 21+ obrazow 2048 px bez bledu "many-image requests"; review task_reviewer; CI PR.

## Akceptacja

Szkic: task_reviewer (codex-2/gpt-6.1-sol, medium) READY po 3 rundach. Uzytkownik 2026-10-20: "co do ts3 ok z rekomendacja" (U1 blad lokalny, U2 utraty cache akceptowane, U3 wylaczenia). Decyzja glownego w granicach intencji: najnowszy obraz moze byc zredukowany, nie pominiety (zgloszona uzytkownikowi). Obejmuje realizacje w tle i publikacje PR; restart osobno.

## Aneksy

- 2026-10-20 (akceptacja uzytkownika: "1"): R2 i U1 uzywaja progu **3000 px** zamiast 2000 px z dokumentacji. Pomiar na zywo (`runtime/logs/ts3-image-limits-2026-10-20/limits-probe.log`, claude-opus-5-5 i claude-haiku-4-5): 21 obrazow po 2048, 2500 i 3000 px - 200; 21 po 3001 px - 400 "exceed max allowed size for many-image requests: 3000 pixels"; 20 po 4000 px - 200. Limity 8000 px i 10 MB potwierdzone 400. Test live z Dowodu sukcesu zmieniony na 21 obrazow po 3001 px (21 x 2048 przechodzi tez bez poprawki, wiec nie rozroznial).

- 2026-10-20 (akceptacja uzytkownika: "Tak" na propozycje po review bota w PR #6803): aneks (b) zmieniony - granica dekodowania 64 mln pikseli zamiast 100 mln (szczyt jednego przetwarzania ok. 512 MB: wejscie 256 MB + wyjscie 8000x8000 256 MB); przetwarzanie obrazow po jednym naraz w procesie; limit 10 MB base64 sprawdzany lokalnie dla kazdego formatu (takze GIF/WebP, ktorych proxy nie przekodowuje). R7b (PR upstream) nieaktualne - zmiana tylko lokalna.

## Status realizacji

wdrozone lokalnie; upstream odrzucil (issue #6802 zamkniete jako not planned przez maintainera 2026-10-20 17:48: limity obrazow poza zakresem CLIProxyAPI), PR #6803 zamkniety przez nas - latka zostaje wylacznie lokalna. Aktywne od 2026-10-20 19:41Z (v8.0.35).
- 2026-10-20 (akceptacja uzytkownika: "A, tak akceptuje"): (a) R3 uruchamia sie dopiero, gdy zadanie przekracza 32 MiB (bez zapasu na pola dodawane pozniej); jesli pola doklejone pozniej (cloaking, metadata) przebija limit, obowiazuje U1 - lokalny blad z rozmiarem. (b) [zastapione aneksem z 2026-10-20 wieczor: granica 64 mln pikseli] Obraz o liczbie pikseli > 100 mln (zawsze bok > 8000 px) nie jest dekodowany ani zmniejszany - ochrona pamieci procesu; odrzuca go U1 lokalnie zamiast R1.
- 2026-10-20 (akceptacja uzytkownika: "A"): rozmiar dla R3 liczony bez pola `stream` (jedynej roznicy miedzy Messages i count_tokens w punkcie redukcji), wiec obie sciezki decyduja tak samo (R6), a zadanie mieszczace sie w 32 MiB nigdy nie jest zmniejszane. Zadanie przekraczajace limit najwyzej o dlugosc pola `stream` (do ok. 14 B) nie jest zmniejszane - obowiazuje U1 (lokalny blad z rozmiarem).
