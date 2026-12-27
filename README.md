# proxy-ai

Trwały lokalny workspace dla zmodyfikowanego CLIProxyAPI i pluginu
`claude-responses-replay`.

## Pobranie na drugi komputer

Projekt składa się z dwóch repozytoriów. `proxy-ai` zawiera panel, skrypty,
źródła pluginu, Compose i dokumentację; `core/` to osobny checkout forka
CLIProxyAPI z lokalnymi poprawkami. Dokładna wersja core jest zapisana
w `core-source.json`.

```bash
git clone https://github.com/gracjankubicki/proxy-ai.git
cd proxy-ai
git clone --branch codex/runtime-v8.1.39 --single-branch \
  https://github.com/gracjankubicki/CLIProxyAPI.git core
git -C core checkout --detach 4c5c0c1fe516c98a215777294931ed7f512ec8e7
```

Te komendy pobierają kod wersji uruchomionej 2026-12-27. Ścieżki w Compose
są względne, więc katalog projektu może znajdować się w innym miejscu.
Samo pobranie kodu nie uruchamia proxy i nie wymaga dostępu do danych tego Maca.

Klucze, tokeny OAuth, prywatny config, bazy, cache, lokalny katalog modeli
i binarne pluginy nie są publikowane w Git. Na nowej instalacji trzeba utworzyć
własny `runtime/config.yaml` na podstawie `runtime/config.example.yaml`,
uzupełnić klucze, przygotować panel/pluginy i zalogować konta OAuth.
Compose buduje serwer z `core/`. Pluginy muszą odpowiadać architekturze obrazu;
obecny `scripts/build-plugin.sh` przygotowuje Linux ARM64 i wymaga dostępnych
artefaktów `cpa-apply-patch` oraz `codex-token-usage`. Skrypty recreate i historyczne
rollouty wymagają istniejącego runtime'u — nie są instalatorem na pustej maszynie.
Alias zsh `codex-models-up` i ustawienia klienta w `~/.codex/config.toml` są
lokalnymi ustawieniami komputera; na nowej maszynie należy je ustawić ponownie.

## Aktualny status — 2026-12-27

Aktywnie działa `cliproxyapi-local:v8.1.39-codex-0.180-images` (wersja `v8.1.39-account-discovery`), zbudowane na
commicie `4c5c0c1fe516c98a215777294931ed7f512ec8e7`: upstream `v8.1.39` z przeniesionymi lokalnymi
poprawkami i discovery modeli kont. Panel to Management Center `v1.29.9` z lokalnymi dodatkami
(zdejmowanie lokalnej blokady konta, synchronizacja modeli kont); źródła w `management-center/`.
Produkcję i panel przełączono 2026-12-27 o 13:50:24 czasu Warszawy po zgodzie użytkownika.
Główny checkout `core/` jest na gałęzi `codex/runtime-v8.1.39`. Proxy udostępnia 25 modeli czatu
i 8 modeli obrazowych.
Oba konta Claude działają. Konto `claude@helpfind.pl` nie ma dostępu do Fable 5.2 (Anthropic wymaga dodatkowych
kredytów), więc proxy obsługuje ten model drugim kontem.
Szczegóły i dowody: `docs/implementation-plans/cliproxyapi-v8.1.39-upgrade.md`. Rollback:
`cliproxyapi-local:rollback-before-v8.1.39-20261227` (v8.1.27) i stary panel w
`runtime/backups/upgrade-v8.1.39/management.html.v8.1.27`.

### Obsługa funkcji Codexa 0.180.0 — wdrożona 2026-12-27

Zmiany w `core/` względem commita `fcc31ecc`:

- Discovery modeli kont przedstawia się OpenAI jako Codex `0.180.0` zamiast `0.169.0`. Dzięki temu
  GPT-6.3 Astra dostaje tryb Persistent i dźwięk na wejściu.
- Discovery zachowuje modele `gpt-image-*`. Wcześniej je gubiło i `/v1/images/generations` zwracało
  `unknown provider for model gpt-image-2`.

Numer wersji Codexa jest wpisany na stałe w `internal/accountmodels/catalog.go` (`ClientVersion`) oraz
w `user-agent` w `runtime/config.yaml`. Po aktualizacji Codexa trzeba podnieść oba.

Prywatny `runtime/config.yaml` ma dodatkowo poniższe ustawienia. Nie ma ich w `config.example.yaml`:

```yaml
oauth:
  providers:
    codex:
      header-defaults:
        user-agent: "codex-tui/0.180.0 (Mac OS 27.2.1; arm64) iTerm.app/3.6.11 (codex-tui; 0.180.0)"
upstream:
  codex:
    upstream-request-compression: true
    orphan-delegation-compatibility: true
  claude:
    upstream-request-compression: true
```

Konto Codex ma włączone `websockets: true`, więc proxy łączy się z OpenAI przez WebSocket.

Konfiguracja klienta w `~/.codex/config.toml` zastępuje opisaną niżej wersję z 2026-11-16. Dwa pierwsze
klucze muszą stać przed pierwszą sekcją. Klucz proxy jest teraz zapisany w tym pliku, a sekcji
`[model_providers.proxy_ai.auth]` nie wolno łączyć z `requires_openai_auth`:

```toml
experimental_realtime_webrtc_call_base_url = "http://127.0.0.1:8317/v1"
experimental_realtime_ws_base_url = "http://127.0.0.1:8317/v1"

[model_providers.proxy_ai]
name = "OpenAI"
base_url = "http://127.0.0.1:8317/v1"
wire_api = "responses"
requires_openai_auth = true
supports_websockets = true
supports_standalone_web_search = true
http_headers = { "X-Api-Key" = "KLUCZ_Z_runtime/api-key.txt" }
```

Sprawdzone w `codex-cli 0.180.0`: tworzenie obrazu i skracanie rozmowy (GPT-6 Luna, Claude Haiku 5.5) oraz
`apply_patch`, terminal, web search i MCP (GPT-6.3 Astra). Pełne `go test ./...` przeszło. Nie sprawdzono głosu,
zadania w trybie Persistent ani aplikacji desktopowej.

Rollback: obraz `cliproxyapi-local:rollback-before-codex-0.180-20261227` oraz kopie Compose i obu konfiguracji
w `runtime/backups/codex-0.180/`.

### Stan z 2026-11-17 (historyczny)

Aktywnie działa `cliproxyapi-local:v8.0.75-account-discovery`, zbudowane na
commicie `245de7bc1a4fe20b136506eb70f7c7c64f4082df` (upstream `v8.0.75`,
wcześniejsze lokalne poprawki i discovery modeli/parametrów kont). Po zgodzie
użytkownika przełączono produkcję 2026-11-17 o 21:20:34 czasu Warszawy.
Główny checkout `core/` jest na tym samym commicie, na gałęzi
`codex/runtime-account-discovery`. Pierwszą instalację wykonano 2026-11-13 na v8.0.69.

- API: `http://127.0.0.1:8317/v1`.
- Panel: `http://127.0.0.1:8317/management.html`; lokalny build przeszedł
  437 testów, lint, typecheck i build.
- Oddzielne klucze: `runtime/api-key.txt` oraz `runtime/management-key.txt`
  (oba z uprawnieniami `0600`, wykluczone z Git).
- Aktywne pluginy Linux ARM64: `cpa-apply-patch` `0.4.4` (build z tagu
  `v0.4.4`, testy PASS) i `codex-token-usage` `0.1.43` (zweryfikowana suma
  SHA-256 oficjalnego archiwum). Replay pozostaje wyłączony zgodnie z szablonem.
- Aktywne są trzy konta OAuth: jedno Codex i dwa Claude. Katalog Codexa
  udostępnia 20 widocznych modeli czatu, w tym GPT-6.2 Sol i GPT-6.2 Astra.
  Kontrola produkcyjna `/v1/responses` potwierdziła odpowiedzi `OK` dla
  Claude Haiku 5.5 i GPT-6.2 Sol, zarówno zwykłe, jak i strumieniowe.
  Lokalny katalog Codexa został zsynchronizowany z aktywnym serwerem.

Stan kontenera:

```bash
docker compose -p cliproxyapi -f runtime/docker-compose.yml ps
```

Sekcje opisują stan na wskazaną datę. Wcześniejsze obrazy i wyniki testów
zachowano w opisach historycznych. Do pierwszego startu nie użyto
`recreate-proxy.sh`, który wymaga istniejącego runtime'u i artefaktów rollbacku.

### Katalogi kont i parametry modeli — wdrożone 2026-11-17

Źródła lokalnej zmiany są w worktree
`runtime/candidates/account-model-discovery/core` na gałęzi
`codex/account-model-discovery`, z zachowaniem poprawek v8.0.75. Nie jest to
aktualizacja upstreamu do v8.0.76.

Proxy pobiera oficjalny katalog osobno dla każdego aktywnego konta OAuth
Codex/OpenAI i Claude. Wspólna lista zawiera unikalne identyfikatory, a routing
zachowuje powiązanie modelu z kontami, na których ten model występuje. Zachowane
są wykluczenia, aliasy, ustawienia modeli, pluginy i stany cooldownów.

Dane źródłowe obejmują kontekst domyślny i maksymalny, limit odpowiedzi, poziomy
rozumowania, jego domyślny poziom oraz modalności i deklarowane możliwości.
Panel pokazuje parametry każdego konta. Brak wartości w odpowiedzi dostawcy
jest oznaczony `—`; nie jest zastępowany zmyślonym limitem. Wspólne metadane
stosują najmniejsze znane limity i część wspólną dostępnych poziomów rozumowania.
Ręczne ustawienia użytkownika nadal obowiązują.

Zweryfikowane dane konta: GPT-6.2 Sol ma kontekst `500000` / `872000`,
a GPT-6.2 Astra `272000` / `872000`. OpenAI nie podało limitu odpowiedzi.
Oba modele obsługują `low`, `medium`, `high`, `xhigh`, `max`, `ultra`, domyślnie
`low`. Limity Claude są pobierane z `max_input_tokens` i `max_tokens`.

Synchronizacja działa przy uruchomieniu, przy dołączeniu konta, co trzy godziny
i po ręcznym żądaniu. Cache jest utrwalony w lokalnym KV. Błąd sieci lub
autoryzacji zachowuje ostatni poprawny katalog; poprawna pusta lista wycofuje
modele konta. Nowy lub zmieniony model wymaga sprawdzenia strumieniowania,
wywołania funkcji i kontynuacji po jej wyniku. Wynik jest zapisywany wraz
z zakresem, datą i fingerprintem; zmiana parametrów unieważnia wynik testu.
Modele odziedziczone z istniejącej definicji mają status `known`, który sam
w sobie nie oznacza testu inferencji. Konta w cooldownie nie są testowane.

Ręczne odświeżanie:

- Panel: **Management Center Info → Available Models → Sync account models**.
  Rozwijana sekcja pod przyciskiem pokazuje parametry i weryfikację per konto.
- Terminal: istniejący alias `codex-models-up`. Najpierw odświeża katalogi kont,
  następnie pobiera katalog klienta i testuje nowe/zmienione modele w prawdziwym
  Codexie: `apply_patch`, terminal, web search i MCP. Niezmienione modele korzystają
  z poprzednich wyników. Katalog jest publikowany atomowo po powodzeniu kontroli.
  Testy korzystają z tymczasowych repozytoriów i generują zapytania do dostawców.
- API administracyjne: `POST /v8/management/models/accounts/refresh` oraz
  `GET /v8/management/models/accounts`; te same ścieżki istnieją pod `/v0/management`.

Przycisk odświeża katalog serwera. Lokalny plik katalogu Codexa aktualizuje alias.
Po jego zmianie należy ponownie uruchomić klienta Codex, aby załadował metadane.
Nie wymaga to restartu komputera.

Walidacja kandydata: pełne testy Go, testy `-race` discovery/rejestru/integracji
serwisu, 437 testów panelu wraz z lint/typecheck/build i pięć testów skryptu.
Prawdziwy klient `codex-cli 0.169.0` potwierdził 20/20 widocznych modeli;
ponowny sync wykorzystał wszystkie 20 zapisanych wyników. Przycisk i parametry
sprawdzono w przeglądarce. Nie jest to gwarancja działania każdej funkcji,
poziomu reasoning lub rozmiaru kontekstu — limity pochodzą z metadanych dostawcy.

Dowody: `runtime/candidates/account-model-discovery/validation-summary.json`
oraz `runtime/logs/codex-proxy-integration/20261117T192525Z/results.json`.

Wdrożenie po zgodzie użytkownika potwierdziło trzy aktywne konta bez błędów,
20 modeli czatu, poprawne parametry nowych GPT, oba pluginy oraz zgodność
lokalnego katalogu. Synchronizacja wykorzystała wszystkie 20 zapisanych wyników
testów Codexa. Porty, mounty i klucze pozostały zachowane; produkcyjnych kont
ani KV nie zastępowano kopiami testowymi. Kontener kandydata zatrzymano,
a jednorazowe zadanie launchd usunięto po sukcesie.
Raporty: `runtime/logs/account-model-discovery/activation-result.json` i
`production-check.json`. Backup:
`runtime/backups/account-model-discovery-20261117T202034Z/`.
Obraz rollbacku: `cliproxyapi-local:rollback-before-account-discovery-20261117`.

### Upgrade do v8.0.75 — wdrożony 2026-11-16

Po tym wdrożeniu proxy korzystało z wcześniej przetestowanego obrazu
`cliproxyapi-local:v8.0.75`, zbudowanego z upstreamu `c19787b2` i lokalnych poprawek na commicie
`bb9274f8ae462af57987017e412f089fc80ae6d3`. Źródła są w osobnym worktree
`runtime/candidates/v8.0.75-upgrade/core`, na gałęzi
`codex/v8.0.75-preserve-local`; główny checkout `core/` również przełączono
na przetestowany commit. Wszystkie 73 ścieżki oryginalnego patcha zachowano.
Dodatkowa zmiana dotyczy testu `Retry-After`, którego stare oczekiwanie
odtworzono jako błędne także na czystym upstreamie; test sprawdza teraz
zgodność nagłówka z faktycznym terminem odzyskania puli. Kod cooldownu nie
został zmieniony.

Końcowa walidacja: build serwera i obrazu, pełne `go test ./... -count=1`
(106 pakietów PASS), plugin replay wraz z `-race`, panel (437 testów, lint,
typecheck, build) i 58 kontroli na izolowanym kontenerze. Testy live obejmują
Claude i Codex, SSE, dwuturowy WebSocket, signed reasoning i tool-loop,
`apply_patch`, historię web search w formacie Codexa oraz odtworzenie wyników
wyszukiwania po restarcie kandydata. Przy domyślnym lokalnym KV wyniki search
są przechowywane w `auth/kv.db`; plik JSON jest ścieżką zapasową. Katalog
kandydata zachowuje wszystkie 28 aktywnych modeli.

Pierwszy pełny przebieg miał również pojedyncze niepowodzenie testu WebSocket.
Później sam test przeszedł 20 powtórzeń, cały pakiet i końcowy pełny zestaw
przeszły, a dwie tury prawdziwego WebSocket sprawdzono osobno. Nie zmieniano
z tego powodu logiki WebSocket.

Artefakty: `runtime/candidates/v8.0.75-upgrade/manifest.json`, przygotowany
`docker-compose.prepared.yml` i dowody w `runtime/logs/upgrade-v8.0.75/`.
Kontener izolowany usunięto; potwierdzono niezmienione ID/start kontenera
produkcyjnego, obraz, porty, mounty oraz sumy konfiguracji, panelu i pluginów.
Rollback image:
`cliproxyapi-local:rollback-v8.0.69-before-v8.0.75-20261116`; kopie konfiguracji,
pluginów i panelu są w `runtime/backups/upgrade-v8.0.75/`.

Po zgodzie użytkownika „dobra restartujemy” aktywowano dokładnie przetestowany
obraz `sha256:02e5df174c51c067a287501ad59d9fdfa4bcdd209853d0a37e8859fa84c1f50b`.
Nowy kontener wystartował 2026-11-16 o 19:46:57 UTC (20:46:57 lokalnie).
Readiness i testy produkcyjne potwierdziły 28 modeli, aktywne konta Codex i
Claude, oba aktywne pluginy, odpowiedzi non-stream oraz SSE obu dostawców,
`RestartCount=0` i zachowane porty/mounty. Konfiguracja, panel i aktywne pluginy
zachowały wcześniejsze sumy SHA-256. Rollout wykonano jednorazowym zadaniem
launchd z `KeepAlive=false`; zadanie usunięto po potwierdzeniu sukcesu.
Dowody: `activation-result.json`, `activation.log` i
`production-stream-check.json` w `runtime/logs/upgrade-v8.0.75/`.

### Codex przez lokalne proxy — 2026-11-16

Właściwa konfiguracja użytkownika `/Users/taqie/.codex/config.toml` wybiera
provider `proxy_ai` pod `http://127.0.0.1:8317/v1`, protokół Responses oraz
WebSocket dla modeli, które go obsługują. Domyślny model to nadal
`gpt-6.1-sol`, reasoning `xhigh`; pozostałe wcześniejsze ustawienia zachowano.
Autoryzacja odczytuje istniejący `runtime/api-key.txt` poleceniem `/bin/cat`;
klucz nie jest zapisany w konfiguracji Codexa.

W proxy włączono `client.codex.enable-apply-patch: true` przez hot reload.
Wszystkie 18 widocznych modeli czatu (8 GPT i 10 Claude) reklamuje natywne
`apply_patch` w formacie freeform. Modele obrazowe pozostają poza listą czatu.

Codex korzysta z katalogu `runtime/model-catalog/codex-models.json`.
W zainstalowanym `codex-cli 0.169.0-alpha.11.1` tryb Responses Lite pomijał
narzędzia w żądaniach GPT: rzeczywisty test web search kończył się informacją
o braku narzędzia. Katalog zachowuje metadane proxy, ale ustawia
`use_responses_lite=false`; porównanie żądań potwierdziło przywrócenie schematów
narzędzi, a wyszukiwanie GPT zaczęło działać. Nie zmieniono `tool_mode`.
Lokalny katalog ma pierwszeństwo przed automatycznym pobieraniem katalogu.
Po zmianie modeli lub aktualizacji klienta należy odświeżyć go i ponownie
uruchomić Codexa:

```bash
python3 scripts/sync-codex-model-catalog.py
```

Skrypt pobiera katalog z aktywnego proxy z wersją zainstalowanego klienta,
sprawdza unikalność modeli i dostępność `apply_patch`, a plik publikuje atomowo.
W razie błędu poprzedni katalog pozostaje dostępny. Powtarzalny test prawdziwego
klienta Codex działa w tymczasowych repozytoriach:

```bash
python3 scripts/test-codex-proxy-integration.py --web-search
python3 scripts/test-codex-proxy-integration.py --mcp
```

Końcowy wynik: 18/18 modeli wykonało natywny patch, zwróciło dokładne
`AFTER\n` przez terminal, użyło natywnego web search i obsłużyło MCP wraz
z powrotem wyniku do modelu. MCP sprawdzono na izolowanym narzędziu tylko do
odczytu, jawnie dopuszczonym w konfiguracji testu; ustawienia uprawnień
użytkownika pozostały bez zmian. Zbiorczy raport:
`runtime/logs/codex-proxy-integration/validation-summary.json`.
To weryfikacja wskazanych operacji w prawdziwym kliencie CLI; nie obejmuje
wszystkich poziomów reasoning, compaction, obrazów ani interfejsu desktopowego.

Kopie konfiguracji sprzed integracji są w
`runtime/backups/codex-proxy-integration-20261116T195616Z/`.
Dowody testów i odczytu właściwej konfiguracji klienta są w
`runtime/logs/codex-proxy-integration/`. Nowy proces klienta odczytuje ustawienia;
otwarta aplikacja desktopowa wymaga ponownego uruchomienia. Nie zamykano jej
w trakcie aktywnej rozmowy.

## Historia poprzedniej instalacji

2026-09-11 źródła `core/` przeniesiono na dokładny upstreamowy tag `v7.2.157`
(`09a29bd345bc44c473abe7fd07859e32df2ea543`) i połączono z pełnym lokalnym
patchem: Claude replay/compaction, late-cancel, Kimi/OpenRouter, multi-agent
compatibility, prefiksami kont, Astrą oraz plugin API/ABI. Wszystkie 33 tracked
i sześć untracked ścieżek jest zachowanych, reaplikacja stasha nie dała żadnego
konfliktu, a nazwany stash
`cliproxyapi-v7.2.156-local-before-v7.2.157-upgrade-20260911` pozostaje jako
recovery source.

Delta upstreamu to 8 commitów i 33 ścieżki. Z lokalnym patchem przecinają się
dokładnie dwa pliki, `claude_executor_execute.go` i `claude_executor_stream.go`,
w sąsiadujących i nienakładających się hunkach; w obu zachowano zarówno nową
logikę `subagent1h`, jak i lokalne wstrzyknięcie replay.

Pełny `go test ./... -count=1`, kompilacja i smoke binarki, testy pakietów
krytycznych, pluginowe `go test -race ./...`, rollout harness `439/439`, cleanup
harness `8/8` oraz Management Center `437/437` z lint, typecheck i build
przechodzą. `codex.model-level-cooling` pozostaje niewłączone.

Kandydat `cliproxyapi-local:v7.2.157-claude-replay-plugin-astra`
(`sha256:9f9e27247161b766c807d7de75cbe7492671288d1310ab6615de79ae2b747075`)
ma zweryfikowane OCI metadata dla `v7.2.157`. Izolowany smoke potwierdził root,
Management Center, modele, wszystkie trzy pluginy oraz dokładnie dwie
prefiksowane trasy Astry bez wspólnej trasy. Kontener testowy został usunięty.

Upstreamowy commit `dde250f1` rozszerza klasyfikację model-not-found o HTTP 404.
Ten 12h cooldown zapisuje się w stanie per-model wewnątrz gałęzi `modelKey != ""`,
więc 404 na jednej prefiksowanej trasie Astry chłodzi ten model na tym koncie i
przełącza ruch na drugie konto, zamiast wyłączać całe poświadczenie.

Kod i stan runtime są utrzymywane w tym katalogu. Działający kontener ma
wyłącznie bind mounty z `/Users/taqie/code/proxy-ai/runtime`.

Po osobnej zgodzie na restart aktywny runtime wskazuje image `v7.2.157`
(`sha256:9f9e27247161b766c807d7de75cbe7492671288d1310ab6615de79ae2b747075`).
Działa z `restart: unless-stopped`, ma `RestartCount=0`, pięć oczekiwanych
mountów i wyłącznie loopbackowe porty. Root, Management Center, uwierzytelniony
endpoint pluginów i katalog modeli zwracają HTTP 200. Wszystkie trzy pluginy są
effective, a katalog ma 46 modeli i dwie prefiksowane trasy Astry bez wspólnej
trasy. Jawny rollback tag
`cliproxyapi-local:rollback-v7.2.156-before-v7.2.157-20260911`, snapshot
pluginów `.rollback-v7.2.156-d1a024e/` i backup panelu sprzed aktywacji
pozostają dostępne. Codex nie wysłał requestu inference do Astry.

Katalog Codexa ustawia GPT-5.6, auto-review i Astrę na `context_window=272000`
oraz `max_context_window=872000`. Limity aliasów OpenRouter pozostają jawne:
GLM i Kimi `1048576`, Grok `500000`, Fable `1000000`.

OpenRouter udostępnia również `z-ai/glm-5.3-flash` pod lokalnym aliasem
`or-glm-5.3-flash`. Codex kataloguje go jako `GLM 5.3 Flash (OpenRouter)` z
poziomami `low`, `high` i `max`. Wszystkie trzy poziomy zwróciły poprawne
odpowiedzi, a test `low` potwierdził także wywołanie narzędzia. Zmiana weszła
przez hot reload bez restartu kontenera.

GPT-6 Astra ma dwie niezależne pozycje selektora:
`codex-1/gpt-6-astra` dla konta Codex 1 i
`codex-2/gpt-6-astra` dla konta Codex 2. Obie wystawiają reasoning
`low`, `medium`, `high`, `xhigh`, `max` i `ultra`. Izolowany kandydat udostępnia
dokładnie te dwie trasy i nie tworzy wspólnego `gpt-6-astra`. Runtime `v7.2.157`
został aktywowany 2026-09-12 i udostępnia obie trasy. Użytkownik potwierdził
2026-09-05, że ręczna walidacja live Astry przechodzi. Codex nie wykonywał tych
requestów i nie zapisał ich treści.

Management Center `v1.22.9` jest zachowany jako źródła bez `.git` w
`management-center/`. Lokalny panel dodaje do Quota Management akcję
`Clear local block`, która korzysta z istniejącego, credential-scoped
`POST /v0/management/reset-quota`. Pełna weryfikacja frontendowa przechodzi, a
pojedynczy artefakt działa z `runtime/static/management.html` w aktywnym
kontenerze.

Nie uruchamiaj `docker compose up`, `restart`, `stop` ani `down` z tego katalogu
bez uzgodnionego okna przełączenia.

Ten katalog nie jest repozytorium Git. `core/` zachowuje istniejące metadane Git
upstreamowego checkoutu, ale nie wykonano `git init`, nie dodano remote i nie
utworzono nowego repozytorium.

### Incydent 2026-09-04: pętla recreate

Proxy zrywało połączenia co ~10 sekund. Przyczyną nie był restart kontenera
(`RestartCount` pozostawał `0`), lecz pełny `docker compose up --force-recreate`
wykonywany w pętli. W `launchd` wisiały dwa zadania utworzone przez
`launchctl submit`: `com.taqie.cliproxyapi-v72151-recreate` (PATH bez Homebrew,
kończyło się `required command is missing: docker`, exit `1`, 86 przebiegów) i
`com.taqie.cliproxyapi-v72151-recreate-2` (poprawny PATH, pełny recreate, exit
`0`, 81 przebiegów). `launchctl submit` implikuje `KeepAlive=true`, więc
launchd restartował jednorazowy skrypt po każdym normalnym wyjściu.

Usunięto oba zadania (`launchctl remove`). Kontener został na obrazie
`sha256:0bd2d24e…` z pluginem `f770ab…`. Pętla zdążyła wygenerować 98 kopii
`claude-responses-replay.so.rollback.*` (657 MB) i 26 osieroconych tagów
`cliproxyapi-local:retry-*`; zachowano po jednej kopii na unikalną sumę SHA-256
(4 pliki, 53 MB), tagi `retry-*` usunięto. Skrypt dostał lock jednej instancji i
guard konwergencji opisane niżej.

## Układ

- `core/` — CLIProxyAPI v7.2.157 z lokalnym seamem pluginowym i testami;
- `plugins/claude-responses-replay/` — źródło exact signed-thinking replay;
- `management-center/` — przypięte źródła własnego panelu bez metadanych Git;
- `runtime/` — Compose, prywatna konfiguracja, auth, cache, logi i linuxowe `.so`;
- `docs/implementation-plans/` — Target State, plany oraz zebrane dowody;
- `docs/outputs/` — pozostałe artefakty robocze.

## Walidacja bez zmiany runtime

```bash
cd ~/code/proxy-ai
docker compose -f runtime/docker-compose.yml config --quiet

docker run --rm -v "$PWD:/workspace" -w /workspace/core \
  golang:1.26-bookworm \
  go test ./sdk/pluginapi ./sdk/pluginabi ./internal/pluginhost

docker run --rm -v "$PWD:/workspace" -w /workspace/plugins/claude-responses-replay \
  golang:1.26-bookworm \
  sh -c 'go test ./... && go test -race ./...'

./scripts/build-plugin.sh

# Pełne testy, lint, build i atomowe przygotowanie management.html.
./scripts/build-management-center.sh
```

Pełne `go test ./... -count=1` core oraz targetowane testy
executor/pluginhost/ABI, pluginu i build serwera przechodzą. Test
regresyjny dla downstream `Responses stream=false` jest RED przed poprawką i
GREEN po przekazaniu efektywnego `upstreamStream`: upstream Claude nadal zwraca
SSE, więc plugin parsuje go jako stream. Native Claude non-stream zachowuje
`false`.

`build-plugin.sh` buduje plugin jako `c-shared`, sprawdza Linux ARM64, CGO oraz
symbol ABI `cliproxy_plugin_init` i zapisuje wynik atomowo jako `.so.next`.
Aktywny `.so` nie jest podmieniany przez sam build.

`Execute` i `ExecuteStream` normalizują flagę stream przed hookiem i po hooku.
Completion korzysta z `context.WithoutCancel`, dzięki czemu anulowane attempty
docierają do pluginu. Nilowy terminalny błąd pozostaje teraz `succeeded` mimo
późniejszego anulowania kontekstu; jawny terminalny `context.Canceled` nadal
pozostaje `canceled`. Test regresyjny był RED przed poprawką i GREEN po niej,
a testy payload-rule oraz success/cancel/error przechodzą.

Claude Responses odkłada finalizację aktywnego `compaction` do następnego bloku
albo `message_stop`. Dzięki temu `max_tokens` nadaje ostatniemu compaction status
`incomplete`, a brak `content_block_stop` nie usuwa poprawnie odebranego bloku z
wyniku. Testy obejmują streaming, non-streaming i przejście do kolejnego bloku.

## Build obrazu bez uruchamiania kontenera

```bash
cd ~/code/proxy-ai
docker compose -f runtime/docker-compose.yml build
```

Build nie przełącza działającego kontenera. `docker compose up` jest osobną,
kontrolowaną operacją i wymaga okna restartowego.

Nowy image został zbudowany jako
`cliproxyapi-local:v7.2.141-claude-replay-plugin` (`sha256:6ab9…`; pełny ID:
`sha256:6ab9cf99988fdc3f2bc8eebb77e876313a0418d068002b29be8e62f2cdd80205`). Izolowany
smoke na nowym image i staged pluginie potwierdził HTTP 200 dla `/` i endpointu
managementu, a plugin `claude-responses-replay` `0.1.0` był
`configured/registered/enabled/effective` bez błędów ładowania. Następnie
detached recreate aktywował ten image i plugin; izolowany kontener smoke został
posprzątany.

Nowszy image late-cancel ma ID
`sha256:37153e22cfe0875b246a12df921176a68508d30dc98b6223d9570a361873266b`.
Izolowany i aktywny smoke potwierdziły root HTTP 200 oraz plugin
`claude-responses-replay` `0.1.0` jako `registered/enabled/effective`; aktywny
kontener działa na `sha256:37153e…` z `RestartCount=0`. Live E2E potwierdził
signed `reasoning + function_call`, trwały zapis cache i terminalny następny turn.

Aktualny image Kimi/OpenRouter + Claude replay dla `v7.2.143` ma ID
`sha256:3db3ed1f2dc495bdfef04b0315691ffc18b13fc5629b55c6c3c65893b6107891`.
Izolowany i aktywny smoke potwierdziły root/management/models `200`, plugin
`claude-responses-replay` `0.1.0` jako effective, aktywny 20-wynikowy flow Kimi
oraz dwuturowy tool-loop Claude. Aktywny i staged plugin mają wspólny SHA-256
`e5f8dd605b167a8132b3fa90341d1215d348f9720d52be656309392e38782fdd`.

Aktywny upgrade `v7.2.145` ma ID
`sha256:200718b28a4e4e7a795c2edeb9ee8f6c9993acc7e130a87de97f0a7fac3dd25e`.
Izolowany smoke potwierdził root HTTP 200 oraz plugin `0.2.0` jako
configured/registered/enabled/effective; aktywny readback potwierdził ten sam
stan po detached recreate.
Rollback tag `cliproxyapi-local:rollback-v7.2.143-before-v7.2.145-20260828`
wskazuje `sha256:32b0117097d362a7f6d3e1eb480a8a8554674e7a85a1c935c3e0991d8b868396`.

Kandydat `v7.2.149` ma ID
`sha256:e77888b1088ff70f608dda9bef5d1d942eaf0d507fa7a03714211e5d6e8227f2`.
Izolowany smoke potwierdził root, management i modele z HTTP 200, plugin `0.2.0`
oraz dokładnie dwie prefiksowane trasy Astry. Rollback
`cliproxyapi-local:rollback-v7.2.145-before-v7.2.149-20260904` wskazuje
`sha256:200718b28a4e4e7a795c2edeb9ee8f6c9993acc7e130a87de97f0a7fac3dd25e`.

Finalny kandydat `v7.2.151` ma ID
`sha256:0bd2d24ee083989c214a89b1a0c0c6919f3acc657be6ce428e6dce00216e3364`.
Izolowany smoke potwierdził root, Management Center, pluginy, zwykły katalog i
katalog klienta Codex z HTTP 200. Plugin `0.2.0` był effective, model inventory
zawierał 43 pozycje, dokładnie dwie prefiksowane Astry i zero wspólnych tras.
Obie Astry reklamowały `272000/872000`, `max_tokens=128000` i reasoning `ultra`.

## Ostatni runtime readback

`cliproxyapi-local` jest `running`, ma `RestartCount=0` i `restart:
unless-stopped`, a wszystkie mounty wskazują `~/code/proxy-ai/runtime`. Aktywny
image to `sha256:0bd2d24e…`. Root i Management Center zwracają HTTP 200, a
uwierzytelniony endpoint pluginów zwraca HTTP 200 i raportuje
`claude-responses-replay` `0.2.0` jako registered, enabled i effective. Aktywny
`.so` i staged `.so.next` mają SHA-256 `f770ab…`. Porty pozostają wystawione
wyłącznie na loopback. Live requesty do Astry nie należały do tego readbacku.

## Przełączenie runtime

Runtime został przełączony na `~/code/proxy-ai/runtime`, a detached recreate
aktywował finalny image i staged plugin. Codex korzysta z tego proxy jako transportu,
dlatego nie wolno wykonywać restartu jako sekwencji `docker stop`, a dopiero
potem `docker compose up` z aktywnej sesji Codexa — po pierwszej komendzie sesja
traci połączenie i nie wykona drugiej. Historyczny live E2E miss/hit/persistence
dla poprzedniego obrazu przeszedł. Po aktywacji `v7.2.145` ponowny hit/miss jest
OPEN do resetu limitu Claude; stan obrazu, pluginu i lokalnych endpointów jest
potwierdzony osobno.

Przyszły recreate należy uruchomić jako odłączony proces lokalny:

```bash
nohup ~/code/proxy-ai/scripts/recreate-proxy.sh \
  >/dev/null 2>&1 </dev/null &
```

Powyższe `nohup` należy uruchomić w zwykłym terminalu hosta, poza runnerem
komend Codexa. Runner Codexa kończy własne procesy potomne po zakończeniu
komendy, więc uruchomiony przez niego `nohup` nie jest trwałym mechanizmem
przełączenia.

`recreate-proxy.sh` jest operacją jednorazową, a nie usługą. Nie wolno rejestrować
go w żadnym supervisorze, który restartuje proces po jego zakończeniu — w
szczególności `launchctl submit`, które domyślnie implikuje `KeepAlive=true`.
Taki supervisor traktuje normalne wyjście skryptu jako awarię usługi i uruchamia
recreate w kółko.

Skrypt ma trzy zabezpieczenia przed taką pętlą:

- **lock jednej instancji** — katalog `runtime/.recreate-proxy.lock` z PID-em
  właściciela. Równoległy bieg loguje `another recreate is already running` i
  kończy się `0` bez zmian; lock po martwym procesie jest czyszczony
  automatycznie;
- **guard konwergencji** — jeśli kontener działa na kanonicznym obrazie, aktywny
  plugin ma tę samą sumę SHA-256 co staged, a root zwraca `200`, skrypt loguje
  `runtime already converged; skipping recreate` i kończy się `0` bez dotykania
  kontenera. `CLIPROXY_FORCE_RECREATE=1` wymusza recreate mimo konwergencji.
- **rate limit** — guard nie może zadziałać, gdy kontener jest niezdrowy, więc
  supervisor plus crash-loop nadal dawałby sztorm recreate'ów. Znacznik
  `runtime/.recreate-proxy.last` wymusza minimalny odstęp
  `CLIPROXY_MIN_RECREATE_INTERVAL` (domyślnie `60` sekund); wcześniejszy bieg
  loguje `recreate rate limited` i kończy się `0`. `0` wyłącza limit,
  `CLIPROXY_FORCE_RECREATE=1` go omija.

Skrypt domyślnie aktywuje wariant `v7.2.157` z Astrą i oczekuje pluginu `0.2.0`. Najpierw
waliduje Compose, obecność obrazu i staged plugin (`c-shared`,
Linux ARM64, CGO, ABI), następnie atomowo instaluje `.so.next`, wykonuje recreate
w jednym lokalnym procesie i czeka na readiness root oraz managementu (`200`),
rejestrację/włączenie pluginu i oczekiwany image ID. Klucz managementu trafia
wyłącznie do tymczasowego pliku konfiguracji curl z trybem `0600`, więc nie jest
przekazywany w argv. Wersja pluginu dla rollbacku jest odczytywana z aktywnego
management API przed instalacją staged artefaktu. Skrypt zachowuje candidate image, ma rollback pluginu i
image oraz pozostawia pomocniczy tag `retry-*`. Taki tag nie wpływa na aktywny
kontener ani rollback i może zostać usunięty w osobnym cleanupie. Działa dalej również wtedy, gdy sesja Codexa
chwilowo straci połączenie. Skrypt nie powinien być uruchamiany interaktywnie
przez sesję korzystającą z tego proxy.

Fake harness dla success, fail+rollback, rollback-fail i no-staged przechodzi.
`scripts/test-recreate-proxy.sh` to fake harness regresyjny dla lock/guard/rate
limit. Każdy scenariusz uruchamia prawdziwy skrypt w jednorazowym workspace z
podmienionymi `docker`, `curl`, `file` i `nm`, więc żaden test nie dotyka
żywego proxy:

```bash
sh ~/code/proxy-ai/scripts/test-recreate-proxy.sh
```

Jedenaście scenariuszy, 32 asercje: pętla supervisora na skonwergowanym runtime
(0 recreate'ów na 20 przebiegów), pętla przy niezdrowym runtime (ograniczona do
jednego cyklu rollout+rollback, 19 przebiegów rate limited), pięć równoległych
biegów pod force (dokładnie jeden recreate), czyszczenie martwego locka,
respektowanie żywego locka, realny rollout obrazu, realny rollout pluginu, rate
limit i jego override, `CLIPROXY_MIN_RECREATE_INTERVAL=0` oraz odrzucenie
niepoprawnej wartości interwału. Wynik: PASS.

Weryfikacja na żywym runtime: dziesięć kolejnych biegów skryptu dało dziesięć
no-opów bez zmiany `.Created` i `.StartedAt` kontenera. Odtworzono też sam
warunek awarii — `launchctl submit` z `KeepAlive` uruchomił skrypt pięć razy w
45 sekundach, każdy bieg zakończył się `already converged`, a kontener nie
został ruszony ani razu; zadanie testowe usunięto.
Rollback export/import oraz cleanup izolowanego kontenera zostały wykonane;
candidate i backupy pozostają zachowane zgodnie z runbookiem.
Finalna walidacja targetowanych pakietów, pluginu (w tym race), build core/pluginu
oraz drugi review: PASS; review nie wykazał P0/P1, a ostatni P2 dotyczący tag
cleanup został naprawiony.

Do ręcznego przełączenia awaryjnego należy:

1. zatrzymać `cliproxyapi-local` poza sesją korzystającą z proxy;
2. uruchomić Compose z `~/code/proxy-ai/runtime/docker-compose.yml` i projektem `cliproxyapi`;
3. potwierdzić obraz, bind mounty, plugin i endpointy.

Ręczna ścieżka wymaga operatora poza sesją korzystającą z tego proxy.

## Sekrety

`runtime/config.yaml`, `runtime/management-key.txt`, `runtime/auth/`, cache, logi
i zbudowane pluginy są stanem lokalnym. Nie wolno publikować ich ani dodawać do
przyszłego repozytorium. `.gitignore` przygotowuje te wykluczenia, ale sam nie
tworzy repozytorium.
