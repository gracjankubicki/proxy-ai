---
kind: plan
id: cliproxyapi-v8.0.53-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.0.51 -> v8.0.53 (bez restartu do zgody "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-11-03 "tak"). Produkcja v8.0.51.
v8.0.52 pominieto swiadomie (decyzja uzytkownika 2026-11-03: czekamy na wersje po migracji JSON).
Zachowanie produkcji bez zmian poza upstream v8.0.52-53. Config bez zmian.

## Glowna praca: migracja bibliotek JSON (upstream v8.0.52)

Upstream zastapil tidwall/gjson+sjson biblioteka MoeForge/moego/ojson (go.mod bez tidwall) i przeszedl
na edycje przez `ojson.Doc`. Nasze latki przeniesione:

| Obszar | Rozstrzygniecie | Dowod |
|---|---|---|
| 12 plikow latek (kod i testy) | mechaniczna zamiana gjson/sjson -> ojson (te same nazwy API: GetBytes, SetBytes, SetRawBytes, ParseBytes, Result, String/Null, ValidBytes) | build/vet 0, brak importow tidwall |
| Web search restore (7 konfliktow wykonawcy Claude, helps) | upstream v8.0.53 sam robi odtwarzanie wynikow z cache przez kontekst i Doc, plus usuwa cytaty bez wynikow. Przyjeta wersja upstream; z naszej latki zostaje tylko log diagnostyczny (info: restored/missing/dropped_citations + hash sesji) dopisany do RestoreClaudeWebSearchResultsContextDoc. Nasz RestoreClaudeWebSearchResultsLogged usuniety, test restartu przepiety na RestoreClaudeWebSearchResultsContext | testy helps ok, search-order i deferred e2e live 0 |
| TS3 limit obrazow | LimitClaudeRequestImages przed `ojson.NewDoc(body)` (execute, stream, 2x count_tokens); ValidateClaudeImageLimits na koncowych bajtach | ts3-live 0 |
| Hak pluginu replay | nowy `prepareReasoningReplayPluginDoc`: bez zarejestrowanego pluginu zwraca ten sam Doc (domyslnie plugin wylaczony); z pluginem materializuje bajty i tworzy nowy Doc. Ustawianie stream przed/po replay i przy payload barrier przez SetBoolIfDifferentDoc | testy replay ok |
| Compaction Claude <-> Responses (nasza latka, brak w upstream) | przepisana na ojson.Doc w request i response (stream + non-stream) | testy translatora, compaction e2e live x2 0 |
| Kimi OpenRouter tool links (nasza latka) | BLAD po migracji: latka edytowala `translated`, a upstream wysyla `doc.Bytes()`. Poprawka: normalizacja na `doc.Bytes()` i nowy Doc | TestOpenAICompatExecutorKimiOpenRouterToolLinks ok |
| Przeglad tej klasy bledu | wszystkie nasze edycje bajtow w kodzie (git diff HEAD) sprawdzone; pozostale dzialaja na lokalnych buforach | opis w tym planie |
| apply_patch.go | import gjson zbedny, zostal log | build 0 |

## Poprawki po review (runda 1)

| Finding | Rozstrzygniecie | Dowod |
|---|---|---|
| P2 #1 replay nadpisuje stream po payload barrier | Swiadomie bez zmian: zachowanie istnialo przed upgradem (testy ...ForcesUpstreamStream), plugin replay jest w configu wylaczony, a zmiana przeplywu replay wykracza poza rutynowy upgrade. Lokalne odstepstwo od core/AGENTS.md (payload barrier) udokumentowane; do rozstrzygniecia, jesli replay zostanie wlaczony | ten plan |
| P2 #2 brak aktywnego replay a kopia payloadu | Host.HasReasoningReplayPlugins(); prepareReasoningReplayPluginDoc pomija materializacje przy braku aktywnego pluginu i zwraca ten sam Doc takze, gdy plugin nie obsluzyl zadania | TestHasReasoningReplayPluginsReflectsActiveCapability (pusty host New()), TestPrepareReasoningReplayPluginDocKeepsDocWithoutActivePlugin |
| P2 #3 niepelny port na Doc, encoding/base64 | finalizeCompactionItem na ojson.Doc; Kimi: normalizeOpenRouterKimiToolMessageLinksDoc mutuje przekazany Doc (wrapper bajtowy tylko dla testu); moego/base64 w helperze i testach obrazow | testy Kimi, compaction, image ok |
| P2 #4 delty compaction a wejsciowy bufor | strings.Clone przy akumulacji delt; ID i nazwy narzedzi Kimi takze klonowane | TestConvertClaudeResponseToOpenAIResponses_CompactionDeltaOwnsReusedBuffer: red bez poprawki (compaction-buffer-red.log), green z poprawka |
| P3 dowody | log pelnej kontroli z sumami plikow i zapisana komenda; ostrozniejsze sformulowanie flaky | core-full-check.log, core-full-check.cmd |

Po poprawkach przebudowano obraz i powtorzono izolowany przebieg: GATE_EXIT=0, 85=85, 0 panic.

## Dowody

runtime/logs/upgrade-v8.0.53/:

- core-full-check.log (komenda: core-full-check.cmd): po poprawkach z review, Go 1.26.10, gofmt 0, build 0, vet 0,
  test 0 (103 pakiety); sumy SHA256 73 zmienionych i nieslezonych plikow w naglowku logu.
- core-full-check.run2-flaky.log: wczesniejszy przebieg z jednym FAIL testu upstreamu
  TestClaudeExecutor_ExecuteStream_Translated_ClientDisconnectAfterTerminalEventIsNotFailed (licznik tokenow).
  Ponowienia: disconnect-x100.log 0/100 i executor-pkg-x5.log 0 FAIL w 5 pelnych przebiegach pakietu, na czystym
  i kandydacie. Przyczyna pojedynczej porazki NIEUSTALONA; nie dowodzi to pochodzenia z upstreamu, a jedynie braku
  powtarzalnosci w izolacji i w pakiecie; nastepny pelny przebieg byl zielony.
- heartbeat-x60.log: TestServiceHeartbeatFailoverDoesNotDrainBlockingScope (tryb home, nieuzywany) flaky takze na czystym
  v8.0.53: 4/60 czysty, 3/60 kandydat.
- ineffassign: brak nowych ostrzezen wzgledem czystego v8.0.53.
- image-provenance.log: fae6ec82, revision 01b24f1f; staged-diff-sha.txt 4a6562cc (po poprawkach z review).
- plugin-build.log: replay przebudowany, testy pluginu ok, w configu wylaczony.
- izolowany kandydat: GATE_EXIT=0. Compaction x2, codex shape, web search order, deferred e2e x3, TS3 live, Antigravity,
  clear-block, wszystkie trasy, modele 85=85 missing=[] extra=[], config bez zmian, 0 panic.
- test-rollout.log: 24/24.

Rollback: v8.0.51, Compose z compose-backup-path.txt (image v8.0.51), wtyczki .rollback-v8.0.51-2012aa43
(zgodne z aktywnymi). runtime/docker-compose.yml wskazuje juz v8.0.53.

Rollout: `bash runtime/logs/upgrade-v8.0.53/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer (codex-2/gpt-6.1-sol/medium): runda 1 NOT READY (4x P2, 1x P3); po poprawkach READY w tej samej instancji. Otwarte swiadome odstepstwo P2 #1 (replay a payload barrier) - do rozwiazania przed wlaczeniem pluginu replay.

## Wdrozenie

2026-11-04 12:12Z po "zroby restart": ROLLOUT_OK, image fae6ec82, replay 2012aa43 (wylaczony), 2 pluginy, 85 modeli. prod-smoke.log: 9/9 completed, lista modeli = kandydat. prod-live.log na produkcji: search_order, deferred e2e (web search + kolejne tury), compaction endpoint - wszystko 0. Logi kontenera po 15 min: 30/30 zapytan HTTP 200, panic 0, replay_unavailable 0. Pliki stanu wczytane (web search loaded=5, session-affinity loaded=4) i zapisywane dalej.
Obserwacja: jedna realna sesja (a31ad378) logowala restore restored=0 missing=6 dropped_citations=0 przy kazdej turze; tury konczyly sie 200. Wynikow tej sesji nie bylo w pliku stanu (5 wpisow). Przyczyna nieustalona (logi v8.0.51 utracone przy recreate); do obserwacji.
