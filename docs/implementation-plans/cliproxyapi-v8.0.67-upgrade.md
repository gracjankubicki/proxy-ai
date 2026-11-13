---
kind: plan
id: cliproxyapi-v8.0.67-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.0.63 -> v8.0.67 (zastepuje niewdrozony v8.0.64; bez restartu do "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-11-12 "tak przygotuj"). Produkcja v8.0.63
(wdrozona 2026-11-10 11:16Z). Zakres v8.0.63 -> v8.0.64 zrecenzowany READY (cliproxyapi-v8.0.64-upgrade.md).
Config bez zmian.

## Co wnosi v8.0.65 - v8.0.67

Claude: server-side fallback domyslnie wylaczony (`server-side-fallback: false`, nowa opcja; u nas brak w configu, wiec
wylaczony), raportowanie modelu faktycznie obslugujacego; naglowki anthropic-ratelimit-unified przy lokalnych 429; ustawienia
cloak z Home. Auth: zachowanie rund retry po odrzuceniu przez plugin schedulera, sprawiedliwosc duzych pul wazonych,
przenoszenie stanu wazonego selektora przez reload configu. Rejestr: przywracanie modeli po wygasnieciu cooldownu, Gemini 4
Carbon. Inne: sensitive-words-replace, xAI klasyfikacja bledow strumienia, logi bledow, prompt_cache_retention dla Meta.

## Przeniesienie latek

| Obszar | Zmiana | Dowod |
|---|---|---|
| Wspolne pliki (13) | 11 scalonych automatycznie; konflikty w 2 | git stash apply |
| Konflikt sdk/cliproxy/service_config.go | upstream: `newRoutingSelectorWithExisting` (zachowanie WeightedRoundRobinSelector przez reload, issue 7431); nasze: `newRoutingSelectorWithCache` (wspolny trwaly cache affinity). Rozwiazanie: `newRoutingSelectorWithExisting` i reload w applyManagerConfig wolaja nowe `newRoutingSelectorWithCacheAndExisting(state, cache, existing)`; `fallbackSelector` reuzywa istniejacy selektor wazony przez `UnwrapWeightedRoundRobinSelector` | patch-content-delta.diff |
| sdk/cliproxy/service_state_persistence.go (nasz nieśledzony) | dodane `newRoutingSelectorWithCacheAndExisting`, `fallbackSelector(state, existing)`; `newRoutingSelectorWithCache` deleguje z existing=nil. Jedyny zmieniony plik nieśledzony; pozostale 23 identyczne z archiwum | local-patch-v8.0.64.tgz |
| Konflikt test translatora Responses | oba bloki zachowane: 3 nowe testy fallback upstreamu + nasz TestConvertClaudeResponseToOpenAIResponses_CompactionDeltaOwnsReusedBuffer (64 = 58 upstream + 6 nasze, jak 61 = 55 + 6 na v8.0.64) | grep -c '^func Test' |
| Pozostala tresc latek | bez zmian (delta tylko w kontekscie i powyzszych liniach) | patch-content-delta.diff (26 linii) |
| Plugin replay | przebudowany, suma identyczna z aktywnym (80c2529a), w configu wylaczony | plugin-build.log 0 |

## Dowody

runtime/logs/upgrade-v8.0.67/:

- core-full-check.log (sumy, .cmd; bez rownoleglej budowy obrazu): build 0, 102 pakiety ok.
  GOFMT_EXIT=1: te same dwa pliki testow upstreamu co w v8.0.63/64. VET_EXIT=1: host_test.go:1637 (znany).
  TEST_EXIT=1 przez dwa testy:
  - TestInPlaceByteWritesAreReviewed (internal/util): niezrecenzowane `copy` w sdk/cliproxy/auth/selector_weighted.go z
    upstream 9d7d012b; plik poza latkami. nocopy-{clean,cand}.log: identyczny FAIL na czystym v8.0.67 (klon /tmp). Blad
    upstreamu (brak wpisu w reviewedInPlaceByteWrites), deterministyczny.
  - TestServiceHeartbeatFailoverDoesNotDrainBlockingScope: heartbeat-x50-{clean,cand}.log czysty 6/50 FAIL, kandydat 5/50
    (znany flake z v8.0.63).
- cliproxy-targeted-cand.log: sdk/cliproxy -run Issue7431|StatePersistence|LocalStatePersistence|RoutingSelector|SessionAffinity
  -count=3: EXIT=0, 8 testow PASS (w tym upstream TestIssue7431_ServiceApplyManagerConfigPreservesWeightedSelectorAcrossAffinityReload
  i nasz TestLocalStatePersistenceSurvivesRestartAndHotReload).
- image-provenance.log: f43d6188, revision 8bba7a77 (v8.0.67); staged-diff-sha.txt 4d8b0088.
- izolowany kandydat: GATE_EXIT=0, modele 101=101 (produkcja doszla gemini-3.8-flash-tiered z katalogu kont na v8.0.63),
  compaction x2, codex shape, web search order, deferred e2e x3, TS3 live, trasy, clear-block, config bez zmian, 0 panic,
  0 replay_unavailable.
- test-rollout.log: 24/24.
- Produkcja: routing round-robin + session-affinity (rebind quota); sciezka selektora wazonego nieuzywana, ale scalona.

Rollback: v8.0.63, Compose z compose-backup-path.txt (kopia z image v8.0.63; obecny Compose rozni sie tylko tagiem),
wtyczki .rollback-v8.0.63-80c2529a (identyczne z aktywnymi). runtime/docker-compose.yml wskazuje v8.0.67.

Rollout: `bash runtime/logs/upgrade-v8.0.67/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer (oczekiwane codex-2/gpt-6.1-sol/medium wg ~/.codex/agents/task-reviewer.toml; potwierdzone w turn_context
sesji 01a1cf91: model codex-2/gpt-6.1-sol, reasoning_effort medium): READY w rundzie 1, brak findings.

## Wdrozenie

2026-11-12 13:29Z (polecenie "restartuj", po READY): ROLLOUT_OK, image f43d6188, replay 80c2529a (wylaczony), 2 pluginy, 101 modeli.
prod-smoke.log 10/10 completed (9 standardowych + claude-fable-5-2), kazdy obsluzony przez zamowiony model (bez fallbacku);
lista modeli = kandydat. prod-live.log: search_order, deferred e2e, compaction endpoint - 0. Po smoke: 32 HTTP 200, 0 bledow
4xx/5xx, panic 0, replay_unavailable 0, restarts 0. Stan wczytany: session-affinity loaded=2 kept=2 (2 wygasle pominiete);
web search loaded=0. Plik claude-web-search-results.state byl pusty (`entries: []`) juz przed restartem: ostatni zapis
2026-11-11 14:58 lokalnie przez dzialajacy v8.0.63, czyli przed rolloutem. Najbardziej prawdopodobne: wpisy wygasly (TTL 168h)
i od tamtej pory nie bylo rozmow Codexa z wyszukiwaniem Claude. Testy live nie wysylaja klucza sesji, wiec nie zapisuja
wpisow. Tresci sprzed nadpisania nie da sie juz odczytac, wiec przyczyna nie jest w pelni potwierdzona.
