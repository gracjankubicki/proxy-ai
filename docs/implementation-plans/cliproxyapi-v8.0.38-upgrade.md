---
kind: plan
id: cliproxyapi-v8.0.38-upgrade
status: ready-pending-restart
version: 2
---

# Upgrade CLIProxyAPI v8.0.35 -> v8.0.38 (bez restartu do zgody "restartuj")

Kontrakt: rutynowy upgrade wg wzorca poprzednich; zastepuje niewdrozonego kandydata v8.0.36 (docs/implementation-plans/cliproxyapi-v8.0.36-upgrade.md, review READY) i zawiera wszystkie jego zmiany lokalne. Produkcja bez zmian zachowania poza zmianami upstream v8.0.36-v8.0.38.

## Zmiany wzgledem kandydata v8.0.36

| Obszar | Zmiana | Dowod |
|---|---|---|
| Przeniesienie latek | trzy porcje latek (v8.0.34, v8.0.35, v8.0.36) na v8.0.38; jedyny konflikt: sdk/cliproxy/auth/session_cache.go (upstream 2f6f2924 dodal binding sesji dla przegladow guardian, nasz writer trwalej pamieci) - oba pola zachowane | patch-before-merge.diff, patch-after-merge.diff |
| Trwala pamiec przypisan | plik stanu session-affinity zapisuje binding (binding_session, binding_provider, binding_sequence); kolejnosc wyborow niezalezna od eviction (Touch nie zmienia najnowszego), licznik po restarcie podniesiony do maksimum; pliki bez tych pol laduja sie jak dotad (bez bindingu) | binding-order-red.log, binding-order-green.log, TestSessionCachePersistenceKeepsSelectionBindingOrder, TestSessionCachePersistenceLoadsFileWithoutBinding |
| Wtyczka replay | przebudowana pod nowe API wtyczek (sdk/pluginapi, pluginabi zmienione w v8.0.37/38); w configu nadal wylaczona | plugin-build.log (796100009d15) |
| Config | bez zmian (config.example.yaml zmienil tylko komentarze) | config-base.sha256 |

## Dowody

runtime/logs/upgrade-v8.0.38/: core-full-check-2.log (build/vet 0, 102 pakiety ok; jedyny FAIL TestClusterBalanceBlockedRPCDoesNotDelayHeartbeatExpiry), home-flake.log (ten test 10/10 FAIL na naszym drzewie i na czystym archiwum v8.0.38 - funkcja klastra Home nieuzywana u nas; TestHomeInFlightPublisher... 50/50 PASS na obu), image-provenance.log (a4e7a544), isolated-run.out (GATE_EXIT=0), test-rollout.log (24/24, w tym bramka kopii Compose z v8.0.35). Rollback: v8.0.35, Compose runtime/backups/docker-compose.yml.before-v8.0.36.20261021T063033Z, wtyczki .rollback-v8.0.35-8395ce4e.

## Review

task_reviewer: runda 1 NOT READY (P2 kolejnosc bindingu po restarcie, P2 kopia Compose do rollbacku wskazywala v8.0.36), delta READY (P3 dokumentacyjne - ten plik, poprawione).
