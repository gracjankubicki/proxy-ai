---
kind: plan
id: claude-image-limits
target: project-state/targets/claude-image-limits.md
cairn_target: 6E19E287-978A-4D3C-AD43-7D51ACCB310B
status: delivered
version: 6
---

# Plan / mapa zmiany - TS3 (obrazy w limitach Anthropic)

Baza: `core` HEAD e7d4c731 + lokalne latki (niezacommitowane, m.in. TS1 i trwala pamiec). Zmiany TS3:

| Plik | Zmiana |
|---|---|
| `internal/runtime/executor/helps/claude_image_limits.go` (nowy; v2: przeniesiony z executor/ wg core/AGENTS.md) | `LimitClaudeRequestImages`: zbior blokow image (content i tool_result, kolejnosc wiadomosci); R1 (8000 px, 10 MB base64), R2 (>20 blokow -> dluzszy bok <= 3000 px, aneks), R3 (v4, aneks a: budzet = dokladnie 32 MiB, bez zapasu, liczony na calym body bez pola `stream` (v5, aneks c) - jedynego pola roznego miedzy Messages i count_tokens w tym miejscu - jedynych pol top-level rozniacych Messages i count_tokens w tym miejscu: najpierw JPEG 1024 px od najstarszego, potem placeholder od najstarszego bez najnowszego, z logiem pozycji); podmiana blokow jednym przejsciem po offsetach gjson. Skalowanie srednia obszaru z premultiplikacja alfa, PNG zostaje PNG (gdy nadal >10 MB -> JPEG), JPEG q85 z bialym tlem. Obraz o liczbie pikseli > 64 mln nie jest dekodowany (v6, review bota PR #6803: szczyt wejscie+wyjscie ok. 512 MB) - zostaje bez zmian i odrzuca go walidacja (>8000 px); przetwarzanie obrazow po jednym naraz w procesie (kanal-semafor). Limit 10 MB base64 w walidacji dla kazdego formatu (v6). `ValidateClaudeImageLimits`: finalne body (32 MB, 8000 px, 10 MB, 3000 px przy >20) -> 400 request-scoped bez wywolania upstream. |
| `claude_executor_execute.go`, `claude_executor_stream.go` | redukcja po przywroceniu wynikow web search (przed replay, cloakingiem i regulami payloadu); walidacja na finalnym body po podpisie CCH, przed wyslaniem. |
| `claude_executor_tokens.go` | redukcja w obu sciezkach CountTokens (lokalny estymator i upstream) w tym samym miejscu; walidacja w obu sciezkach (v2, P2 review): przed lokalna estymacja i przed wysylka. |
| `helps/claude_image_limits_test.go`, `claude_image_limits_test.go` (nowe) | testy jednostkowe w helps, testy sciezek wykonawcy w executor. |

Decyzje glownego: (1) decyzja R3 liczona na calym body bez `stream` (aneks c), wiec Execute/Stream/CountTokens dochodza do tych samych blokow (R6); bez zapasu (aneks a): pola doklejone pozniej moga przebic limit -> U1. (6) Granica dekodowania 64 mln pikseli (aneks b w wersji z 2026-10-20 wieczor) i jeden kodowany obraz naraz: obrazy wieksze nie sa redukowane, odrzuca je U1. (7) PNG kodowany domyslna kompresja (BestCompression dawal 7,8 s na raster 8100x8100, domyslna 3,2 s). (2) Bloki GIF/WebP/url nie sa mierzone; w R3 krok 2 moga zostac zastapione placeholderem (sa obrazami, licza sie do rozmiaru). (3) Placeholder zachowuje `cache_control` bloku. (4) Obraz nieczytelny (zly base64) zostaje bez zmian. (5) Bez nowych zaleznosci (stdlib image/png, image/jpeg, image/draw).

## Macierz wymaganie - dowod

| Wymaganie | Dowod | Status |
|---|---|---|
| R1 >8000 px, >10 MB, JPEG | `OverDimensionPNGIsScaledAndStaysPNG`, `OverTenMegabytesIsReencodedUnderLimit`, `JPEGInputStaysJPEG`, `RasterTooLargeToDecodeIsLeftForValidation` | PASS |
| R2 >20 obrazow (3000 px), tool_result | `ManyImagesCapLongSideAt3000IncludingToolResults`, `TwentyImagesAndOtherTypesUntouched` (w tym 21 x 3000 px bajt w bajt) | PASS |
| R3 degradacja / placeholder / kolejne tury | `OversizeBodyShrinksOldestFirst`, `OversizeBodyOmitsOldestButNeverNewest` (cache_control, stabilnosc), `OversizeHistoryGrowsAcrossTurns` (wzrost historii, nowy najnowszy obraz zostaje, placeholder w tool_result) | PASS |
| U1 po regulach payloadu, 32 MB | `ImageLimitErrorsLocallyAfterPayloadRules` (regula dodaje PNG 9000 px, 21. obraz; body >32 MB; upstream niewywolany; Execute, Stream, CountTokens upstream i lokalny), `ValidateClaudeImageLimits_Boundaries` (granica 32 MB, 400 request-scoped, rozmiar i limit w komunikacie) | PASS |
| R4 determinizm | `IsDeterministic` | PASS |
| R5 GIF/url bez zmian, przezroczystosc, bajt w bajt | `TwentyImagesAndOtherTypesUntouched`, `TransparentPNGToJPEGGetsWhiteBackground`, `ImagesInLimitsAreSentByteForByte` | PASS |
| R6 sciezki, natywne i tlumaczone, CountTokens = Execute | `ImageLimitsOnEveryPathNativeAndTranslated` (6 kombinacji), `CountTokensReachesSameImagesAsExecuteAtBudgetBoundary` (v4: przeglad 13 rozmiarow od -4096 do +4096 B wokol 32 MiB bez cloakingu; obie strony maja te same zrodla obrazow; gdzie Execute konczy sie U1 (aneks a), CountTokens musi zachowac wszystkie obrazy - pominiecie obrazu 32 MiB zostawiloby Execute daleko pod limitem) | PASS |
| R3 prog | `R3BoundaryStartsOnlyAboveLimit` (v5: dla stream brak/true/false, fixture z niezaleznym len(payload): -1 i 0 B - bez zmian; +dlugosc pola stream - bez zmian i U1; +1 B wiecej - najstarszy obraz zastapiony, najnowszy zostaje) | PASS |
| RED | `runtime/logs/ts3-image-limits-2026-10-20/red.log`: bez wpiecia w wykonawcy testy sciezek padaja (GO_TEST_EXIT=1) | PASS |
| Wydajnosc (v3, raster 8100x8100 - przy granicy v6 juz nie dekodowany; aktualny pomiar: wiersz Testy celowane v6) | `targeted-tests-v3.log`: raster 8100x8100 3,36 s/op, 550 MB alokacji; ten sam raster w body 30 MiB 3,38 s/op, 614 MB alokacji; szczyt pamieci procesu testow (oba benchmarki w jednym przebiegu) 1250 MB. Pomiar pojedynczego zadania, bez wspolbieznosci | PASS |
| Testy celowane v6 | `targeted-tests-v6.log`: GO_TEST_EXIT=0, -race dla helps 0; nowe: `Base64LimitAppliesToEveryFormat` (GIF/WebP 11 MB -> U1, 10 MB dokladnie - ok), `ReencodeWaitsForTheProcessSlot`, `RasterTooLargeToDecode...` dla 10000 i 30000 px; testy granicy R3/R6 przebudowane na obrazy < 10 MB; benchmark 8100x7900: 2,97 s/op, 537 MB alokacji | PASS |
| Pelna kontrola v6 | `full-check-7.log`: build/vet/test 0, 103 pakiety ok, gofmt tylko 2 pliki baseline | PASS |
| Pelna kontrola v1 | `full-check-2.log`: build/vet 0, 102 pakiety ok, gofmt tylko 2 pliki baseline; jedyny FAIL `TestResponsesInterruptStopsHTTPUpstream` (znany flake, PR #6676); `rerun-handlers.log`: pakiet handlerow `-count=1` ok, sam flake `-count=5` nadal pada niezaleznie od TS3 | PASS z uwaga |
| Live | `live-baseline.log` (obraz produkcyjny v8.0.34): 21 x 3001 px -> 400 "many-image requests: 3000 pixels" na /v1/messages i /v1/chat/completions; `live.log` (kandydat `cliproxyapi-local:v8.0.34-state-ts1-ts3`, `image-id.txt`): oba 200, model widzi 21 obrazow; `limits-probe.log`: pomiar progow | PASS |
| R7a obraz kandydata | v6 w obrazie upgrade'u `cliproxyapi-local:v8.0.35` (sha256 1664d84c, core v8.0.35 ae3ee3be + latki lokalne); `runtime/logs/upgrade-v8.0.35/ts3-live-candidate.log`: 21 x 3001 px -> 200/200 w przebiegu izolowanym (bramka GATE_EXIT=0) | PASS |
| R7b PR upstream | NIEAKTUALNE: upstream odrzucil (issue #6802 not planned), PR #6803 zamkniety przez nas. Wczesniej: issue #6802, PR #6803 (gracjankubicki:fix/claude-image-limits, e523a7a1, baza dev 9cd0de36; placeholder po angielsku). `runtime/upstream-contrib/claude-image-limits-2026-10-20/full-check-upstream.log`: build/vet/test 0, 102 pakiety, gofmt tylko 2 pliki baseline. CI: build, ensure-no-translator-changes, close-when-agents-md-changed - pass | PASS |
| Review | task_reviewer (codex-2/gpt-6.1-sol medium): runda 1 NOT READY (P1 pamiec, 2x P2, P3), delty v2-v4 NOT READY (granica R3), v5 READY; v6 READY z 4 x P3 (komentarze/dokumenty - poprawione: komentarz pamieci 16-bit PNG, komentarz testu R6, odsylacze w TS, wiersze planu) | PASS |
| R7c aktywacja | AKTYWNE 2026-10-20 19:41Z: produkcja cliproxyapi-local:v8.0.35 (f7cc6e9f), rollout.sh ROLLOUT_OK; prod-smoke.log: 21 x 3001 px 200/200 na /v1/messages i /v1/chat/completions | PASS |
