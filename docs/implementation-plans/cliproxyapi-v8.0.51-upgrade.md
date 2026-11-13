---
kind: plan
id: cliproxyapi-v8.0.51-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.0.48 -> v8.0.51 (bez restartu do zgody "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-11-01 "tak przygotuj").
Produkcja v8.0.48 (od 2026-10-31 21:02Z). Zachowanie produkcji bez zmian poza zmianami upstream
v8.0.49-v8.0.51. Nowe opcje upstreamu (widoczny komentarz Claude w Codexie, pule polaczen per klucz)
pozostaja domyslnie wylaczone; config bez zmian.

## Zmiany wzgledem v8.0.48

| Obszar | Zmiana | Dowod |
|---|---|---|
| Przeniesienie latek | stash -u latek v8.0.48 na v8.0.51, 3-way apply; 22 wspolne pliki, 1 konflikt | patch-before-merge.diff, patch-after-merge.diff, local-patch-v8.0.48.tgz, untracked 24/24 |
| internal/registry/model_definitions_test.go | obie strony dopisaly testy w tym samym miejscu: zachowane testy upstreamu (xAI Video 1.5 Lite) i nasze (Astra bez prefiksu); domknieta klamra testu upstreamu | go test ./internal/registry ok |
| Plugin replay | API wtyczek zmienione (pluginabi/pluginapi); replay przebudowany, w configu wylaczony; pozostale pluginy identyczne z aktywnymi | plugin-build.log BUILD_PLUGIN_EXIT=0 |
| Bramka verify | verify_candidate.py zapisuje pelna liste ID (models-verify.txt) i brakujace/nadmiarowe ID; wniosek z review v8.0.48 | verify-candidate.log |
| Config, panel | bez zmian (= produkcja) | config-base.sha256, PANEL_SAME |

## Dowody

runtime/logs/upgrade-v8.0.51/:

- core-full-check.log: Go 1.26.10, build 0, vet 0, test 0 (103 pakiety, zero FAIL). GOFMT_EXIT=1 tylko
  claude_thinking_replay_test.go (znany baseline).
- image-provenance.log: b166cb77, revision 7cad1cb7; staged-diff-sha.txt da478a50.
- izolowany kandydat: GATE_EXIT=0. Compaction x2, codex shape, web search order, deferred e2e x3, TS3 live,
  Antigravity 4/4, clear-block 200/503, wszystkie trasy (w tym claude-1 200), modele 85=85 missing=[] extra=[],
  config bez zmian, 0 panic, replay_unavailable 0.
- test-rollout.log: 24/24.

Rollback: v8.0.48, Compose z compose-backup-path.txt (image v8.0.48), wtyczki .rollback-v8.0.48-e1d78dc6
(zgodne z aktywnymi, manifest z sumami). runtime/docker-compose.yml wskazuje juz v8.0.51.

Rollout: `bash runtime/logs/upgrade-v8.0.51/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer (codex-2/gpt-6.1-sol/medium): READY w rundzie 1, brak findings P0-P3.

## Wdrozenie

2026-11-01 22:26Z po "restartuj": ROLLOUT_OK, image b166cb77, replay 2012aa43 (wylaczony), 2 pluginy, 85 modeli. prod-smoke.log: 8/8 completed (w tym claude-1), lista modeli po smoke = kandydat (85, bez roznic), panic 0, pliki stanu zachowane.
