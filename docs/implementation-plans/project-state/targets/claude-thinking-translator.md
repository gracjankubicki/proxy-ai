---
kind: target-state
id: claude-thinking-translator
status: done
source: rozmowa użytkownika z 2026-08-24 oraz oficjalna dokumentacja Anthropic Thinking/Tool Workflows/Context Editing/Compaction
created: 2026-08-24
updated: 2026-08-24
plan: ../../claude-thinking-translator.md
---

# Target State — Claude thinking translator

## Rezultaty po wejściu na produkcję

1. Żądania OpenAI Responses kierowane do Claude zachowują oryginalne `thinking` i `redacted_thinking`, zamiast odbudowywać podpisane bloki z `summary`.
2. Wieloturowe rozmowy z narzędziami działają w trybie stream i non-stream bez błędu Anthropic o zmodyfikowanym `thinking`.
3. Odtworzenie podpisanych bloków jest lokalne, ograniczone do właściwej sesji/modelu/konta i działa po restarcie kontenera z ustalonym TTL oraz limitami.
4. Context editing i compaction nie powodują cichego usunięcia lub zmiany bloków wymaganych przez Anthropic.
5. Pozostałe trasy dostawców i istniejące zachowanie, które nie dotyczy tego translatora, pozostają bez zmian.

## Użytkownik i flow

Codex przez lokalny CLIProxyAPI → OpenAI Responses → translator Claude → Anthropic Messages.

## Wymagania i niezmienniki

- Bloki podpisane są przekazywane dokładnie albo bezpiecznie odtwarzane z lokalnego replay cache; nie wolno syntetyzować tekstu `thinking` z `summary`.
- Kolejność `thinking`/`redacted_thinking`/`tool_use`/`tool_result` pozostaje niezmieniona.
- Proxy nie wysyła dodatkowej kopii danych poza żądaniem, które i tak obsługuje.

## Zakres

Translator Claude↔Responses, wspólny replay cache, executor Claude, testy regresji i lokalna persystencja cache.

## Poza zakresem

Zmiana modeli, OAuth, polityki subagentów, konfiguracji OpenRouter i innych providerów.

## Dowód sukcesu

Testy jednostkowe i integracyjne dla historii wieloturowej, tool loop, stream/non-stream, restartu cache oraz smoke requestu przez lokalny Docker.

## Status realizacji

approved → in_progress → verified → done

## Aneksy

- 2026-08-24: replay matching compares caller-visible `text`/`tool_use` fields and ignores provider transport metadata such as `caller` and `cache_control`.
- 2026-08-24: OpenAI Responses replay prefers stable payload/header identities; a downstream WebSocket never falls back to its ephemeral execution UUID when no stable identity is present.
- 2026-08-24: legacy `claude-thinking-replay.json` remains excluded from auth-directory watcher events; canonicalny pluginowy cache to `claude-responses-replay-plugin.json`, więc atomiczne zapisy nie wywołują reload noise.
- 2026-08-25: finalny E2E potwierdził first turn, active replay, controlled miss i new-process persistence; aktywny runtime działa na image `sha256:6ab9…` i pluginie `63c460…`, a rollback export/import zachowuje `sha256:53f4…`.

## Zamknięcie

Wszystkie rezultaty Target State mają dowód. Dokładnie trzy unrelated
fingerprint failures pozostają OPEN poza acceptance criterion; Target State
zamknięto jako `done`.
