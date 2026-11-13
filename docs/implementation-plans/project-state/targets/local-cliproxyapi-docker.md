---
kind: target-state
id: local-cliproxyapi-docker
status: done
source: user request in Codex conversation, 2026-08-23
created: 2026-08-23
updated: 2026-09-09
plan: ../../local-cliproxyapi-docker.md
---

# Target State — lokalny CLIProxyAPI w Dockerze

## Rezultaty po wdrożeniu

1. CLIProxyAPI działa lokalnie w Dockerze na `127.0.0.1:8317` i uruchamia się ponownie z zachowaniem konfiguracji.
2. Proxy obsługuje dwa konta Codex oraz konto Claude po jednorazowym logowaniu OAuth użytkownika.
3. Codex korzysta z lokalnego proxy i może kierować żądania do modeli Codex albo Claude bez ręcznego przepinania kont.
4. Dotychczasowy `~/.codex/config.toml` pozostaje możliwy do odtworzenia z kopii zapasowej.

## Użytkownik i flow

Użytkownik uruchamia kontener, wykonuje logowanie OAuth w przeglądarce, a następnie korzysta z Codexa przez lokalny adres proxy.

## Niezmienniki i zakres

Tokeny i konfiguracja pozostają lokalne; usługa nie jest wystawiona do LAN ani internetu. Zakres nie obejmuje publicznego deployu ani udostępniania kont innym osobom.

## Dowód sukcesu

Readback konfiguracji, status kontenera, odpowiedź `/v1/models`, smoke request przez lokalne API oraz potwierdzenie zachowania kopii `config.toml`.

## Status realizacji

approved → in_progress → done

CLIProxyAPI, oba konta Codex, konto Claude i lokalny Codex CLI są zweryfikowane (w tym zapytanie `codex exec` do Claude). Proces desktopowy ChatGPT nie został jeszcze w tej sesji zamknięty i ponownie uruchomiony; failover między kontami nie był wymuszany sztuczną awarią.

## Aneksy

- 2026-08-23: Na prośbę użytkownika włączono panel `management.html`; ponieważ CLIProxyAPI nie obsługuje panelu bez klucza, użyto losowego klucza lokalnego, a dostęp zewnętrzny pozostawiono zablokowany mapowaniem portów do loopbacka.
- 2026-08-23: Na prośbę użytkownika zainstalowano i włączono `Apply Patch Bridge` v0.4.4 oraz `CPA Token Usage` v0.1.43 dla Linux/arm64; później aktywowano także `claude-responses-replay` `0.1.0` z pluginem `63c460…`. Quota trigger i account-protection pozostają wyłączone, a `Codex Quota Scheduler` nie został dodany. Zaktualizowano lokalny `model_catalog.json` dla freeform `apply_patch`. Desktopowy smoke pozostawał wtedy otwarty; użytkownik zamknął go 2026-09-09.
- 2026-08-25: Kanoniczny runtime to `~/code/proxy-ai/runtime`; aktywny image `sha256:6ab9…`, `RestartCount=0`, `unless-stopped`, rollback export/import `sha256:53f4…`. Finalny Claude E2E i persystencja replayu przeszły. Późniejszy plan multi-account zastąpił sztuczny failover bezpiecznymi testami routingu.
- 2026-09-09: Target zamknięto po wdrożeniu nowszego runtime `v7.2.151`, weryfikacji routingu i potwierdzeniu przez użytkownika zachowania desktopu. Sztuczny failover został zastąpiony bezpiecznymi testami selektora i aktywnych tras.
