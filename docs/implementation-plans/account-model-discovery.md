# Discovery modeli podłączonych kont

Autoryzacja: rozmowa 2026-11-17; użytkownik zaakceptował synchronizację per konto,
sumę unikalnych modeli, zachowanie routingu i limitów oraz automatyczne testy przy
synchronizacji. Ręczne odświeżenie ma być dostępne w panelu CLIProxyAPI i przez
`codex-models-up`. Te decyzje zastępują wymóg ręcznej akceptacji każdej zmiany
katalogu z historycznego planu `codex-model-catalog-sync` w zakresie nowej integracji.

- OAuth OpenAI i Claude: katalogi z oficjalnych endpointów, osobno dla każdego konta.
- Metadane kont mają pierwszeństwo; definicje projektu uzupełniają brakujące dane.
- Rejestr kont zachowuje przypisania, wykluczenia, aliasy i stan limitów/cooldownów.
- Synchronizacja przy starcie/logowaniu, okresowo i ręcznie; sieć poza ścieżką rejestracji.
- Ostatni poprawny wynik jest utrwalony. Błąd pojedynczego konta nie usuwa jego modeli.
- Nowy model: ograniczony test generowania, wywołania funkcji i kontynuacji po wyniku.
  Wynik, zakres sprawdzenia, data i fingerprint są zapisywane. Test ten nie jest
  gwarancją zgodności każdej funkcji. Pełny test `apply_patch`, terminala i MCP wykonuje
  klient Codex podczas aktualizacji lokalnego katalogu, tylko dla nowych/zmienionych modeli.
- Status synchronizacji i testów widoczny w API/panelu; brak sekretów w raportach.
- Poprawna pusta lista wycofuje modele konta; błąd sieci zachowuje poprzednią listę.
- UI: asynchroniczne uruchomienie synchronizacji i odczyt postępu.
- Nowe modele nie przejmują tożsamości innych modeli i nie są przypisywane kontom,
  na których nie występują. Obrazy pozostają na właściwych endpointach.

Weryfikacja: testy parserów, kont o różnych modelach, duplikatów, pustych odpowiedzi,
błędów/autoryzacji, odrzucenia spóźnionej publikacji, restartu/cache i zachowania
cooldownów; test API i panelu; izolowany test live nowych modeli i klienta Codex.
Produkcyjny serwer przełączany dopiero po testach i zgodzie na restart.

## Parametry modeli i wynik implementacji

Oficjalne pola są przechowywane osobno: `context_window`, `max_context_window`,
`max_output_tokens`, poziomy/default reasoning, modalności i capabilities.
Brak danych nie oznacza limitu 0 ani domyślnego 128k. Kontekst domyślny GPT
może być mniejszy niż maksymalny i nie jest z nim zrównywany.
Wspólna definicja stosuje minimum znanych limitów; pełne parametry pozostają
w snapshotach kont. Zmiana metadanych uruchamia ponowną weryfikację, a nieudana
aktualizacja pozostawia poprzednie parametry i pokazuje oczekującą zmianę.

Kod serwera: worktree `runtime/candidates/account-model-discovery/core`.
Kod panelu i synchronizacji klienta: `management-center/` i `scripts/`.
Weryfikacja native Codex: 20/20 modeli, w tym GPT-6.2 Sol i Astra;
SSE/function-call oraz native apply_patch/shell/web search/MCP. Drugi przebieg
odtworzył wszystkie 20 wyników bez powtórzenia testów inferencji.
Sprawdzono przycisk panelu, parametry i ostrzeżenie przy wygasłym testowym tokenie;
ostatni poprawny katalog został zachowany. Dwa istniejące niestabilne testy
(zbyt krótki timeout heartbeat i asynchroniczna publikacja listy WS) poprawiono
bez zmiany odpowiadającego im kodu runtime.

Raport końcowy, obraz i przygotowane pliki wdrożenia są w katalogu kandydata.
Po zgodzie użytkownika „oki, rob restart” wdrożono przetestowany build
2026-11-17 o 21:20:34 czasu Warszawy. Kontrola produkcyjna potwierdziła
trzy konta bez błędów, 20 modeli czatu, odpowiedzi Claude i GPT-6.2 Sol
non-stream/SSE, oba pluginy i zsynchronizowany katalog Codexa. Zachowano
porty, mounty, klucze, produkcyjne konta i KV. Backup i obraz rollbacku
są zapisane; kontener kandydata zatrzymano. Raport wdrożenia znajduje się
w `runtime/logs/account-model-discovery/activation-result.json`, a niezależna
kontrola po wdrożeniu w `production-check.json` w tym samym katalogu.
