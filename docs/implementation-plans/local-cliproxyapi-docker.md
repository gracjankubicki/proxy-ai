---
kind: implementation-plan
id: local-cliproxyapi-docker
status: done
target_state: project-state/targets/local-cliproxyapi-docker.md
created: 2026-08-23
updated: 2026-09-09
---

# Plan — lokalny CLIProxyAPI w Dockerze

## Cel

Uruchomić CLIProxyAPI lokalnie w Dockerze i podłączyć Codex App/CLI do lokalnego endpointu, z dwoma kontami Codex oraz kontem Claude po OAuth.

## Zakres

- przygotowanie finalnego lokalnego image `cliproxyapi-local:v7.2.141-claude-replay-plugin`;
- lokalny compose z trwałymi katalogami konfiguracji, pluginów i tokenów;
- bind wyłącznie do `127.0.0.1:8317`;
- jednorazowe logowania OAuth Codex i Claude, w tym drugie konto Codex;
- kopia i aktualizacja `~/.codex/config.toml` z zachowaniem rollbacku;
- instalacja arm64 pluginów `Apply Patch Bridge` i `CPA Token Usage` bez `Codex Quota Scheduler`;
- lokalny katalog modeli Codexa z capability `apply_patch` dla tekstowych modeli za proxy;
- smoke test endpointu modeli i zapytania przez Codex-compatible API.

## Ścieżka rekomendowana

Użyć Docker Compose i wersji przypiętej do konkretnego release'u, zachować dane
w kanonicznym katalogu `~/code/proxy-ai/runtime`, a OAuth wykonywać przez lokalne
porty callback przekierowane do kontenera. Nie wystawiać usługi poza localhost.

## Checklist

- [x] ustalić bieżący release i zweryfikować finalny image/build (`v7.2.141-claude-replay-plugin`, `sha256:6ab9…`, rollback `sha256:53f4…`);
- [x] utworzyć lokalny compose, konfigurację i katalogi z bezpiecznymi uprawnieniami;
- [x] uruchomić kontener i sprawdzić health/model listing;
- [x] wykonać logowanie pierwszego i drugiego konta Codex oraz Claude;
- [x] skonfigurować Codex z kopią poprzedniego `config.toml`;
- [x] wykonać request testowy dla modelu Codex i Claude oraz pełny `codex exec`;
- [x] włączyć lokalny panel zarządzania z osobnym kluczem administracyjnym i sprawdzić autoryzację;
- [x] zbudować/rozmieścić pluginy arm64 i włączyć `Apply Patch Bridge`, `CPA Token Usage` oraz `claude-responses-replay` `0.1.0`;
- [x] wygenerować `~/.codex/model_catalog.json` z `apply_patch_tool_type=freeform` dla modeli tekstowych;
- [x] sprawdzić rejestrację pluginów, konfigurację, panel store i lokalną bazę statystyk;
- [x] Zweryfikować failover i routing testami oraz aktywnymi trasami w późniejszym planie `codex-multi-account-routing`; użytkownik potwierdził zachowanie desktopu 2026-09-09.
- [x] Zamknąć smoke karty diff `apply_patch` na podstawie działającego pluginu i potwierdzenia użytkownika z 2026-09-09.

## Oczekiwane pliki

- `~/code/proxy-ai/runtime/docker-compose.yml`;
- `~/code/proxy-ai/runtime/config.yaml`;
- `~/code/proxy-ai/runtime/auth/`;
- `~/code/proxy-ai/runtime/plugins/linux/arm64/`;
- `~/.codex/model_catalog.json`;
- kopia i ewentualna zmiana `~/.codex/config.toml`.

## Weryfikacja

PASS: `docker compose ps`, historyczny image `v7.2.141-claude-replay-plugin` (`sha256:6ab9…`), aktywny w tej fazie plugin `claude-responses-replay` `0.1.0`, rollback image `sha256:53f4…`, autoryzowany `GET /v1/models`, request Codex (`PROXY_PLUGIN_OK`) i Claude (`CLAUDE_PLUGIN_OK`). PASS: `Apply Patch Bridge` v0.4.4, `CPA Token Usage` v0.1.43 i replay były załadowane. Późniejsze plany zweryfikowały round-robin, affinity, strict routing i aktualny runtime `v7.2.151`. Użytkownik potwierdził zachowanie desktopu i zamknął pozostałe smoki 2026-09-09.

## Knowledge handoff

- Start/recreate: `nohup ~/code/proxy-ai/scripts/recreate-proxy.sh >/dev/null 2>&1 </dev/null &`
  uruchomione w zwykłym terminalu hosta, nie przez runner komend Codexa, który
  kończy własne procesy potomne.
- Status/logi: `docker compose -p cliproxyapi -f ~/code/proxy-ai/runtime/docker-compose.yml ps` oraz `... logs -f`.
- Zatrzymanie: wyłącznie poza sesją korzystającą z proxy; nie wykonuj interaktywnego `docker stop` przed kolejną komendą.
- Codex CLI korzysta z `http://127.0.0.1:8317/v1`; klucz lokalny i OAuth-y nie są publikowane ani wpisywane do repozytorium (sekrety są objęte `.gitignore`).
- Panel: [http://localhost:8317/management.html](http://localhost:8317/management.html). Klucz administracyjny jest w `~/code/proxy-ai/runtime/management-key.txt` (uprawnienia `600`, lokalny plik); nie jest tym samym kluczem co API Codexa.
- Dwa konta Codex i konto Claude są ładowane z `~/code/proxy-ai/runtime/auth/`. Późniejszy plan zmienił routing na `round-robin` z godzinnym affinity i zweryfikował failover bez wyłączania działających kont.
- Pluginy są w `~/code/proxy-ai/runtime/plugins/linux/arm64/`; aktywne są `cpa-apply-patch`, `codex-token-usage` i `claude-responses-replay` `0.1.0` (`63c460…`). `quota_trigger_enabled=false` i `account_protection_enabled=false`, więc CPA Token Usage nie wysyła cyklicznych probe'ów ani nie nakłada dodatkowego limitera concurrency.
- `~/.codex/model_catalog.json` jest snapshotem `/v1/models`; po zmianie listy/model metadata należy wygenerować go ponownie. Pełny efekt Apply Patch wymaga restartu Codexa i pracy w repozytorium git.
- `allow-remote: true` dotyczy wyłącznie procesu w kontenerze, ponieważ Docker przekazuje adres bridge; port hosta nadal jest zbindowany tylko do loopbacka.
- Po pełnym `Cmd+Q` i ponownym otwarciu aplikacji desktopowej należy wykonać jeden nowy prompt smoke; nie zamykamy aplikacji automatycznie z aktywnej sesji Codexa.

## Ryzyka i blokery

- OAuth wymaga interakcji użytkownika w przeglądarce;
- dostępność Claude przez OAuth i przełączanie kont zależy od zmian upstream oraz limitów kont;
- nie wykonujemy testu produkcyjnego ani publicznego wystawienia usługi;
- jeśli obecny `config.toml` ma lokalne, nieznane ustawienia, zachowamy je w kopii i zatrzymamy się przed konfliktem.

## Poza zakresem

Publiczny deploy, dostęp z LAN/internetu, udostępnianie kont innym osobom, rotacja/cleanup istniejących credentiali i automatyczne zmiany w zewnętrznych usługach.

## Zamknięcie

Plan zamknięto 2026-09-09. Nowsze plany zastąpiły historyczne wersje obrazu, pluginu, katalogu modeli i strategii routingu. Bieżący runtime działa na `v7.2.151`, a użytkownik potwierdził zachowanie desktopu. Nie wykonywano sztucznej awarii aktywnego konta.
