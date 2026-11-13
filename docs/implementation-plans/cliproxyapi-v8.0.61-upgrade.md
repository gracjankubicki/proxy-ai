---
kind: plan
id: cliproxyapi-v8.0.61-upgrade
status: deployed
version: 1
---

# Upgrade CLIProxyAPI v8.0.60 -> v8.0.61 (bez restartu do "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich (zgoda uzytkownika 2026-11-09 "tak przygotuj"). Produkcja v8.0.60
(wdrozona 2026-11-08 13:13Z). Config bez zmian (kandydat = produkcja, `session-affinity-rebind-on: quota`).

## Co wnosi v8.0.61

Odnawianie logowania Codex (SIWC: zachowanie rotacji, okna odnowienia, odroczenie przy wybudzeniach macOS),
usuwanie osieroconych `function_call_output` bez `call_id` w /v1/responses, tryb `session-affinity-rebind-on: never`
(u nas nieuzywany), szczegoly modalnosci tokenow w `usage.handle` dla wtyczek, odswiezanie cache plugin-store.

## Przeniesienie latek

| Obszar | Zmiana | Dowod |
|---|---|---|
| Wspolne pliki (7) | config.example.yaml, config_types.go, rpc_schema_test.go, selector.go, service_config.go, pluginapi/types.go, types_test.go; wszystkie poza selector.go scalone automatycznie | git stash apply |
| Konflikt selector.go | `NewSessionAffinitySelectorWithConfig`: upstream `rebindMode` (quota/never) + nasz wspolny, trwaly `cfg.Cache` (SetTTL, sharedCache). Zachowane oba | patch-content-delta.diff |
| Tresc latek | roznice tylko w liniach kontekstu (komentarze rebind-on zmienione przez upstream) i w dwoch liniach rozwiazanego konfliktu | patch-content-delta.diff (16 linii) |
| Nieśledzone | 24/24 identyczne | UNTRACKED_SAME |
| Plugin replay | przebudowany (fdfae088, zmiana sdk/pluginapi), w configu wylaczony | plugin-build.log 0 |

## Dowody

runtime/logs/upgrade-v8.0.61/:

- core-full-check.log (sumy, .cmd): gofmt 0, build 0, 103 pakiety ok; VET_EXIT=1 (host_test.go:1637 sync.Once, znany upstream);
  TEST_EXIT=1 wylacznie przez TestServerResponsesWebsocketReauthorizesEachTurn (TempDir RemoveAll: auth/logs not empty).
- reauth-x100-{clean,cand}.log: ten test -count=100 na czystym v8.0.61 (klon /tmp) 44/100 FAIL, na kandydacie 7/100 FAIL,
  ten sam objaw (wyscig sprzatania katalogu logow). Plik internal/api/server_test.go nie jest objety latkami.
  Wniosek: niestabilny test upstreamu.
- image-provenance.log: 9db9bfad, revision 681ce41b (v8.0.61); staged-diff-sha.txt 1939d974.
- izolowany kandydat: GATE_EXIT=0, modele 97=97, compaction x2, codex shape, web search order, deferred e2e x3, TS3 live,
  trasy Antigravity, clear-block, config bez zmian, 0 panic, 0 replay_unavailable.
- test-rollout.log: 24/24.

Rollback: v8.0.60, Compose z compose-backup-path.txt (image v8.0.60), wtyczki .rollback-v8.0.60-1a78fae0 (identyczne z
aktywnymi). runtime/docker-compose.yml wskazuje v8.0.61.

Rollout: `bash runtime/logs/upgrade-v8.0.61/rollout.sh` wylacznie po "restartuj".

## Review

task_reviewer (codex-2/gpt-6.1-sol/medium): READY w rundzie 1, brak findings.

## Wdrozenie

2026-11-09 09:17Z (polecenie "restartik", po READY): ROLLOUT_OK, image 9db9bfad, replay fdfae088 (wylaczony), 2 pluginy, 97 modeli. prod-smoke.log 9/9 completed, lista modeli = kandydat. prod-live.log: search_order, deferred e2e, compaction endpoint - 0. Po smoke: 31 HTTP 200, 0 bledow 4xx/5xx, panic 0, replay_unavailable 0, restarts 0. Stan wczytany: web search loaded=10, session-affinity loaded=4 kept=4 (4 wygasle pominiete).
