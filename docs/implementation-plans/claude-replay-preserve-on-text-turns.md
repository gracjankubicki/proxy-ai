# Plan: replay cache przetrwa tury zakonczone tekstem

Target State: `project-state/targets/claude-replay-preserve-on-text-turns.md`.
Zakres: wylacznie `plugins/claude-responses-replay`. Bez zmian w `core/`,
konfiguracji, routingu i prefiksach kont.

## Mapa zmiany

| Plik | Zmiana |
| --- | --- |
| `plugins/claude-responses-replay/replay.go` | `classifyReplayContent` zwraca `replayContentClear` tylko dla zakonczonej kompakcji bez `tool_use`; kazda inna tresc bez `tool_use`, w tym zwykly tekst i tresc nieparsowalna, daje `replayContentPreserve` |
| `plugins/claude-responses-replay/replay_test.go` | nowy `TestReplayRuntimeTextOnlyResponseKeepsSignedBlocksForPendingToolCalls`; `TestReplayRuntimeStreamLifecycleAndTerminalClear` przemianowany na `...TerminalTextPreservesCache` z odwrocona asercja |

Wersja pluginu pozostaje `0.2.0`. Bump wymusilby zmiany w czterech skryptach i ich
testach, a dowodem aktywacji jest suma SHA-256, ktora `recreate-proxy.sh` waliduje.

## Zachowania utrzymane

- Kompakcja po `message_stop` nadal kasuje wpis (`TestStreamCompactionClearsReplayOnlyAfterMessageStop`).
- Kompakcja wystepujaca razem z `tool_use` nie kasuje wpisu, bo trwajace wywolanie
  narzedzia nadal wymaga podpisanych blokow. Stad warunek `compaction && !toolUse`,
  a nie samo `compaction`.
- Odrzucenie replay przez upstream z 400/422 nadal kasuje wpis (`TestReplayRuntimeClearsAppliedEntryAfterUpstreamValidationError`).
- Przerwany, niekompletny stream nadal nie rusza cache.
- `appendReplayContent` tylko dopisuje i deduplikuje, wiec kolejnosc blokow
  pozostaje zgodna z wymogiem Anthropic o niezmienionej sekwencji.

Ten plan swiadomie nadpisuje regule z wczesniejszego handoffu
`claude-responses-thinking-replay-compaction.md`, ktory zaklada, ze kazda terminalna
odpowiedz bez `tool_use` czysci cache. Dla zwyklego tekstu ta regula byla bledna.

## Macierz wymaganie-dowod

| Rezultat | Dowod | Status |
| --- | --- | --- |
| Tura tekstowa nie kasuje podpisow | Czerwony test przed poprawka: `signed blocks dropped after text-only response: entries=0`; po poprawce PASS | PASS |
| Kompakcja i 400/422 nadal kasuja | `TestStreamCompactionClearsReplayOnlyAfterMessageStop` i `TestReplayRuntimeClearsAppliedEntryAfterUpstreamValidationError` PASS | PASS |
| Przypadki graniczne klasyfikacji | `TestClassifyReplayContentBoundaries`, 9 przypadkow: append, kompakcja, kompakcja z `tool_use`, tekst, thinking bez podpisu, `tool_use` bez id, pusta tablica, obiekt, niepoprawny JSON | PASS |
| Strumien zakonczony tekstem | `TestReplayRuntimeCompletedTextStreamKeepsSignedBlocks` PASS | PASS |
| Pakiet testow zielony | `go vet` czysty, `go test -count=1` ok, `go test -race` ok 1.047s | PASS |
| Plugin effective w runtime | rollout exit 0, `readiness passed all_plugins=true`; aktywny sha256 `f885332e…` zgodny z manifestem kandydata; trzy pluginy effective bez `load_error` | PASS |
| Brak regresji routingu | 53 modele, trasy `claude-1/` i `claude-2/` obecne, dokladnie dwie prefiksowane Astry, obraz `sha256:9f9e2724` bez zmian | PASS |
| Dowod funkcjonalny | Wpis cache dla konta `gracjan` osiagnal 35 blokow o 23:47:25, zamiast oscylowac miedzy 2 a 6 jak przed poprawka | PASS |

## Aktywacja

Jednorazowy `scripts/recreate-proxy.sh`, exit 0, `stable_rollback_retained=true`,
`panel_backup_retained=true`. Obraz i panel bez zmian; wymieniony zostal wylacznie
plugin. Nowy snapshot rollbacku: `.rollback-v7.2.157-replay-preserve/`.

Role snapshotow sa rozne i nie nalezy ich mylic:

- `.rollback-v7.2.157-replay-preserve/` zawiera plugin `f885332e…`, czyli stan
  AKTYWNY po tej zmianie. Guard `recreate-proxy.sh` porownuje snapshot z aktywnymi
  pluginami przed jakakolwiek mutacja, wiec ten katalog jest wejsciem wymaganym
  przy NASTEPNYM rollout i punktem powrotu, gdy przyszly kandydat zawiedzie.
- `.rollback-v7.2.156-d1a024e/` zawiera poprzedni plugin `8c325deb…` i to on sluzy
  do cofniecia samej tej zmiany.

Dwie pulapki wejsciowe skryptu, obie po stronie wywolujacego:

1. `CLIPROXY_ROLLBACK_IMAGE` musi rownac sie AKTYWNEMU obrazowi, nie poprzedniej
   wersji. Przy zmianie samego pluginu jest to ten sam tag co target.
2. Klucz z `runtime/config.yaml` jest w cudzyslowach. Bez `gsub(/^"|"$/,"")` do
   readiness trafia 66-znakowy ciag, `/v1/models` zwraca 401 i rollout raportuje
   `readiness failed` mimo sprawnego runtime.

## Ryzyka otwarte

- Mechanizm przepiecia konta po 429 pozostaje. Po restarcie kontenera bindingi
  affinity zaczynaja od zera, wiec pierwsza tura istniejacej sesji moze trafic na
  inne konto i dac jednorazowy miss. Zaobserwowano to raz, o 23:44:01.
- Limit `cacheMaxTurnsPerSession` podniesiony z 64 do 1024 po audycie (patrz
  nizej). `cacheMaxBytesPerSession` 8 MB pozostaje realnym zabezpieczeniem i nadal
  obcina najstarsze wpisy w skrajnie dlugich sesjach.

## Aneks 2026-09-13: audyt wzgledem dokumentacji Anthropic

Niezalezny audyt calego pluginu wzgledem dokumentacji Claude extended thinking
dal werdykt REQUIRES_CHANGES z osmioma znaleziskami. Cztery zweryfikowano w kodzie.

Naprawione i aktywowane: `cacheMaxTurnsPerSession` 64 -> 1024. Anthropic nie
definiuje limitu liczby tur, a przy zmierzonej sredniej 3,3 KB na wpis limit
bajtowy miescilby ok. 2500 wpisow, wiec licznik turowy byl ok. 40x ciasniejszy.
Przy ponad 64 wywolaniach narzedzi w JEDNEJ turze wypchniecie najstarszego wpisu
odbieralo blok nadal wymagany przez `exactReplayRequirements` i konczylo ture
lokalnym 400. Licznika nie usunieto calkiem, bo deduplikacja w
`appendReplayContent` jest liniowa; przy 1024 jeden append kosztuje ok. 7 ms.
Dowod: `TestAppendReplayContentKeepsLongAgenticTurnWithinByteBudget` (300 tur bez
utraty najstarszego podpisu). Aktywny plugin `1f90ff97…`.

Uwaga przy obnizaniu limitu: `load()` odrzuca wpisy przekraczajace
`cacheMaxTurnsPerSession`, wiec podniesienie jest bezpieczne, a obnizenie
skasowaloby istniejace sesje.

Potwierdzone jako poprawne: `appendReplayContent` deduplikuje cale tablice, nie
pojedyncze bloki, wiec nie zaburza wymaganej sekwencji; stream zachowuje kolejnosc
indeksow; executor wysyla naglowek `interleaved-thinking-2025-05-14`; fail-closed
400 jest wlasciwy, bo wymagania zbierane sa dopiero od ostatniej wiadomosci `user`,
wiec braki z wczesniejszych zamknietych tur nie powoduja bledu.

Otwarte, wymagajace osobnej decyzji: guard tworzy wymaganie tylko gdy reasoning ma
tekst w `summary` lub `content`, wiec sam podpis go omija (zaostrzenie moze dac
falszywe 400 w dzis dzialajacych przeplywach); `redacted_thinking` jest pomijany
przy zbieraniu wymagan i nie trafia do cache; `complete()` ignoruje wynik
`appendIfUnchanged`, wiec przy rownoleglych zadaniach tej samej sesji jeden zestaw
blokow moze zniknac po cichu. Cztery dalsze znaleziska dotycza `core/`.
- TTL nie jest w pelni sliding na dysku. `appendIfUnchanged` odswieza `Timestamp`
  i utrwala go, natomiast galaz `preserve` nie zapisuje niczego, a `cache.get`
  odswieza stan wylacznie w pamieci. Sesja zlozona przez ponad 4 godziny wylacznie
  z tur tekstowych moze wiec wygasnac po restarcie wedlug starszego znacznika. Nie
  jest to regresja, bo przed zmiana taka sesja i tak tracila cache przez `clear`,
  a tury agentowe niemal zawsze zawieraja `tool_use`. Decyzja, czy TTL ma byc
  absolutny czy sliding, pozostaje otwarta i wymaga osobnego ustalenia.
