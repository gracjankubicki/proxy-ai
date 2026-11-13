---
kind: target-state
id: durable-proxy-ai-workspace
status: done
source: rozmowa użytkownika z 2026-08-25
created: 2026-08-25
updated: 2026-08-25
plan: ../../durable-proxy-ai-workspace.md
---

# Target State — trwały workspace `proxy-ai`

## Rezultaty po wejściu na produkcję

1. `~/code/proxy-ai` jest jedynym kanonicznym miejscem dla CLIProxyAPI, lokalnych zmian core, pluginu, Compose, konfiguracji i dokumentacji.
2. `cliproxyapi-local` korzysta wyłącznie z plików i trwałego stanu znajdujących się pod `~/code/proxy-ai`.
3. `core/.git` zachowuje historię i lokalny diff upstreamowego checkoutu; nadrzędny workspace nie ma własnego repozytorium Git, zgodnie z decyzją użytkownika. Sekrety, tokeny, cache i logi pozostają lokalnym stanem.
4. Aktualne authy, cache replayu i pozostały runtime state zostają przeniesione bez utraty działających kont i sesji.
5. README pozwala odtworzyć uruchomienie, aktualizację upstreamu, build pluginu, restart i diagnostykę.
6. Stary katalog nie zostaje usunięty przed pełnym smoke testem i osobną zgodą użytkownika.
7. Po detached recreate przygotowany image `sha256:6ab9…` i staged plugin `63c460…` są aktywne, a live Claude replay przechodzi miss/hit/persistence.

## Dowód sukcesu

Kompletność nowego katalogu, testy core i pluginu, build obrazu, runtime smoke z
nowymi mountami, aktywny image/staged plugin i live Claude replay
miss/hit/persistence. Utworzenie nadrzędnego repozytorium Git nie jest kryterium
sukcesu, bo użytkownik usunął je z zakresu.

## Status realizacji

approved -> in_progress -> verified -> done

## Aneksy

- 2026-08-25: użytkownik zaakceptował Target State poleceniem `akcpetuje`.
- 2026-08-25: restart/recreate aktywujący przygotowany image/plugin wymaga detached procesu z uwagi na transport Codexa przez proxy; migracja mountów i runtime smoke zostały wykonane.
- 2026-08-25: użytkownik jawnie usunął tworzenie nadrzędnego repozytorium Git decyzjami „nie twórz repo” i „nie inicjalizować mojego gita”; `core/.git` upstreamu pozostaje zachowany.
- 2026-08-25: rozpoczęto pierwszy etap po poleceniu `wdrażaj`; nadrzędny `~/code/proxy-ai` pozostaje zwykłym katalogiem, a `core/.git` jest kopią oryginalnego checkoutu upstream.
- 2026-08-25: aktywny kontener ma mounty wyłącznie z `~/code/proxy-ai/runtime`, działa (`RestartCount=0`, `unless-stopped`) na image `sha256:6ab9…` i pluginie `63c460…`; rollback export/import zachował `cliproxyapi-local:rollback-a5a3` / `sha256:53f4…` oraz tar `/tmp/cliproxy-rollback.rZ7pE4/rootfs.tar` (`214652928` bajtów, mode `0600`).
- 2026-08-25: finalny E2E potwierdził first turn, active replay, fake miss i new-process persistence; cache ma mode `0600`, size `5712`, entries `1`.

## Zamknięcie

Wszystkie rezultaty Target State mają dowód. Dokładnie trzy unrelated
fingerprint failures pozostają OPEN poza acceptance criterion; Target State
zamknięto jako `done`.
