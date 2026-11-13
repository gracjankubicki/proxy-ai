# Target State: replay cache przetrwa tury zakonczone tekstem

Status: zrealizowany 2026-09-12.
Zgoda: uzytkownik napisal "oki, wdrazaj" po propozycji obejmujacej czerwony test,
zmiane `classifyReplayContent`, przebudowe pluginu i restart kontenera.

## Problem

Plugin `claude-responses-replay` kasowal caly wpis sesji z cache, gdy odpowiedz
asystenta nie zawierala `tool_use`. W turze agentowej Codexa taka odpowiedz
wystepuje w srodku tury, a `exactReplayRequirements` skanuje input dopiero od
ostatniej wiadomosci `user` i nadal wymaga podpisanych blokow dla wczesniejszych
`function_call` tej samej tury. Skutek: HTTP 400 `Claude thinking replay is
unavailable for this Responses turn`.

Trzy awarie live 2026-09-12: 23:07:16 (przepiecie konta po 429), 23:10:41 oraz
23:21:03 (destrukcyjny clear, bez przepiecia konta i bez 429).

## Kontrakt Anthropic

Dokumentacja Claude extended thinking (AWS Bedrock) rozstrzyga trzy rzeczy:

1. W trakcie tool use bloki thinking sa obowiazkowe i musza wrocic w komplecie,
   bez modyfikacji.
2. Nadmiarowe bloki sa nieszkodliwe. API samo je filtruje, uzywa tylko istotnych
   i rozlicza wylacznie te faktycznie pokazane modelowi.
3. Stare bloki traca waznosc dopiero, gdy w inpucie pojawi sie non-tool-result
   user block, czyli na granicy tury. Nie przy odpowiedzi bez `tool_use`.

Wniosek: profilaktyczne kasowanie cache po odpowiedzi tekstowej nie ma oparcia w
kontrakcie, a szkodzi turom agentowym.

## Rezultaty

1. Odpowiedz zakonczona zwyklym tekstem nie kasuje zgromadzonych podpisanych
   blokow, wiec kolejne zadanie tej samej tury nadal odtwarza replay.
2. Kasowanie po zakonczonej kompakcji pozostaje, bo kompakcja przepisuje historie
   rozmowy. Czyszczenie wpisu po odrzuceniu replay przez upstream (400/422 przy
   `replayApplied`) rowniez pozostaje bez zmian.
   Wyjatek: kompakcja wystepujaca razem z `tool_use` nie kasuje wpisu, bo trwajace
   wywolanie narzedzia nadal wymaga podpisanych blokow.
3. Czerwony test odtwarza awarie agentowa i przechodzi po poprawce; caly pakiet
   testow pluginu jest zielony, takze pod `-race`.
4. Przebudowany plugin jest effective w dzialajacym runtime, bez zmian obrazu,
   katalogu modeli i tras.

## Poza zakresem

Mechanizm przepiecia konta po 429 nie jest tu naprawiany. Adresuja go prefiksowane
trasy `claude-1/` i `claude-2/`, ktore wymagaja wyboru trasy po stronie klienta.
