---
kind: plan
id: cliproxyapi-v8.0.48-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.0.45 -> v8.0.48 (bez restartu do zgody "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-10-31 "przygotuj ten upgrade").
Produkcja v8.0.45. Zachowanie produkcji bez zmian poza zmianami upstream v8.0.46-v8.0.48.

## Zmiany wzgledem v8.0.45

| Obszar | Zmiana | Dowod |
|---|---|---|
| Przeniesienie latek | stash -u latek v8.0.45 na v8.0.48; `apply --index` odrzucone, zwykly 3-way apply: 5 konfliktow | patch-before-merge.diff, patch-after-merge.diff, local-patch-v8.0.45.tgz, untracked 24/24 |
| rpc_schema.go, host.go | upstream dodal pola schemy v8/v9 (body patch, multi-provider models); nasze ReasoningReplayPlugin i reasoningReplayMu/Owners zachowane obok | pluginhost ok |
| rpc_schema_test.go, sdk/pluginabi/types_test.go | oba nowe testy zachowane (body patch upstreamu + nasz ReasoningReplayPrepare); dopisane brakujace klamry po scaleniu | pluginhost, pluginabi ok |
| openai_responses_websocket_forward.go | upstream v8.0.46 dodal turnEnded (response.failed konczy okno interruptu). Polaczone z naszym failedTerminal. Kontrakt upstreamu przyjety: response.failed konczy ture, ale NIE ustawia completedResponseID/output (nie staje sie previous_response_id). Nasz test TreatsResponseFailedAsTerminal dostosowany do tego kontraktu | testy openai ok, w tym RejectsLocalInterruptAfterFailure |
| Plugin replay | API wtyczek schema 7 -> 9; replay przebudowany (e1d78dc6), w configu nadal wylaczony; pozostale pluginy identyczne z aktywnymi | plugin-build.log BUILD_PLUGIN_EXIT=0 |
| Config, panel | bez zmian (= produkcja) | config-base.sha256, PANEL_SAME |

## Dowody

runtime/logs/upgrade-v8.0.48/:

- core-full-check.log: Go 1.26.10, build 0, vet 0, test 0 (103 pakiety, zero FAIL). GOFMT_EXIT=1 tylko
  claude_thinking_replay_test.go (znany baseline). Bledy testow upstream z v8.0.45 naprawione w upstream.
- image-provenance.log: 9bd9fb0d, revision dbb70621; staged-diff-sha.txt f8f84b8d.
- izolowany kandydat: compaction x2, codex shape, web search order, deferred e2e x3, TS3 live, Antigravity 4/4,
  clear-block 200/503, codex-1 i codex-2 200, rebind quota, cache web search 168h/8192 - wszystko 0.
  GATE_EXIT=1 przez claude-1/claude-opus-5 (HTTP 503, body niezapisane) oraz 84 vs 85 modeli w verify
  (ID brakujacego modelu niezapisane). Konto claude-1 bylo w cooldownie limitu Anthropic (429 takze na
  produkcji v8.0.45, prod-route-compare.log).
  Diagnostyka po review (models-diag.log, models-t*.txt, claude1-response-body.json): ten sam obraz 9bd9fb0d,
  ta sama sekwencja (start, kompakcja endpoint i trigger na claude-opus-5-5, zadanie claude-1, pelny verify):
  na kazdym etapie pelna lista ID = models-expected.txt (85, `diff -u models-expected.txt models-after-quota.txt`
  pusty); claude-1 zwraca 429 model_cooldown z komunikatem Anthropic (zgodnie z isQuotaSuspension, model
  pozostaje na liscie). Roznicy 84/85 i 503 nie odtworzono; przyczyna pierwszego przebiegu NIEUSTALONA.
  Hipoteza (niepotwierdzona): przejsciowa odpowiedz Anthropic inna niz 429 (np. 5xx) na claude-1 w trakcie
  kompakcji wlaczyla krotki cooldown transient, ktory ukrywa model. Ryzyko po wdrozeniu: chwilowe ukrycie
  modelu jednego konta Claude przy bledach upstream; do obserwacji po rolloucie (lista modeli w smoke).
- test-rollout.log: 24/24.

Rollback: v8.0.45, Compose z compose-backup-path.txt (image v8.0.45), wtyczki .rollback-v8.0.45-4fcc2e3b
(zgodne z aktywnymi). runtime/docker-compose.yml wskazuje juz v8.0.48.

Rollout: `bash runtime/logs/upgrade-v8.0.48/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer (codex-2/gpt-6.1-sol/medium): runda 1 NOT READY (P2: niewyjasnione 84/85 modeli, brak ID i body 503); po delcie diagnostycznej READY, brak otwartych findings, ryzyko resztkowe jawne.

## Wdrozenie

2026-10-31 21:02Z po "restartuj": ROLLOUT_OK, image 9bd9fb0d, replay e1d78dc6 (wylaczony), 2 pluginy, 85 modeli. prod-smoke.log: 7/8 completed; claude-1/claude-opus-5 429 cooldown limitu Anthropic (jak na v8.0.45). Lista modeli po smoke = kandydat (85, bez roznic), panic 0, pliki stanu zachowane.
