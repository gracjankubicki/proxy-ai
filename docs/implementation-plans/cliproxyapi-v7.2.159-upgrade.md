# Plan: CLIProxyAPI v7.2.159 upgrade

Target State: `project-state/targets/cliproxyapi-v7.2.159-upgrade.md`.
Baza: v7.2.157 (`09a29bd3`) -> v7.2.159 (`ac02da6c`).

## Rozpoznanie

Delta obejmuje 33 commity non-merge (35 lacznie z merge'ami), 152 pliki,
+14841/-513. Przeciecie z lokalnym patchem wzroslo z 2 do 17 plikow.

Zweryfikowane przed rozpoczeciem:

| Ryzyko | Ustalenie |
| --- | --- |
| ABI pluginu | `ABIVersion` pozostaje 1, `SchemaVersionReasoningReplay` pozostaje 5; diff nie rusza tych stalych |
| Kontrakt `pluginapi` | Zmiany addytywne: `QuotaProvider` i pole `BaseURL`; nasz plugin implementuje `ReasoningReplay` |
| Prefiksy kont | `synthesizer/file.go` zmienia sie tylko w obszarze `plan_type` Codeksa; odczyt pola `prefix` nietkniety |
| Walidacja podpisow CAQS | Wywolywana wylacznie przez translator Antigravity, poza sciezka Claude replay |
| Konfiguracja | `config.example.yaml` zmienia tylko komentarze; brak nowych kluczy |
| Nazwy plikow poswiadczen | Nowy `internal/auth/claude/filename.go` wprowadza hash organizacji; migracja scala metadane, wiec `prefix` przetrwa, ale zmiana nazwy zmienia `auth.ID` i jednorazowo uniewaznia cache replay. Migracja uruchamia sie przy zapisie poswiadczen, nie przy starcie |

## Przebieg

Patch przeniesiony przez `git stash` na tag v7.2.159. Z 17 kolizji git scalil 16
automatycznie.

Jeden realny konflikt: `internal/client/codex/models/models.go`. Upstream w commicie
`8f23ad02` zaimplementowal wlasna, szersza wersje naszego mechanizmu wyboru szablonu
dla prefiksowanych ID: `codexClientMetadataModelID` rozwiazuje ID przez
`MetadataModelID` z rejestru i obsluguje segment po ukosniku, a dodatkowo dochodzi
`applyCodexClientModelCapabilities`. Przyjeto wersje upstreamu i usunieto lokalna
`codexClientTemplateForID`, uzywana tylko w tym jednym miejscu. Niezmiennik
potwierdzony przez smoke: dwie trasy prefiksowane, zero wspolnej Astry.

## Testy

`go build ./...` exit 0, `go vet ./...` czysty.

Piec testow z nowego pliku `sdk/cliproxy/service_auth_sync_test.go` (1044 linie,
nowy w v7.2.159) poczatkowo padalo na naszym patchu, a przechodzilo na czystym
v7.2.159. Przyczyna: testy uzywaja nieprefiksowanej `gpt-6-astra` jako modelu
nosnika, a lokalny patch celowo nie wystawia wspolnej trasy. Dostosowano je do
`gpt-5.6-sol`; Astra jest jedynym modelem z `RequireModelPrefix`, co zweryfikowano
w `model_definitions.go`.

Po review wzmocniono te testy: doprecyzowano nazewnictwo, usunieto powtorzony wpis
na liscie modeli zespolowych i dodano jawna asercje, ze wspolna trasa `gpt-6-astra`
nie moze sie pojawic po ponownym wlaczeniu poswiadczenia. Niezmiennik jest teraz
sprawdzany wprost, a nie tylko posrednio przez smoke.

## Dowod na niezmiennosc konfiguracji

Upgrade obejmowal wylacznie `core/` i plugin. `runtime/config.yaml` ma czas
modyfikacji `2026-09-12T23:07:13Z`, podczas gdy prace zaczely sie
`2026-09-13T12:39:28Z`, a artefakty kandydata powstaly o `12:49:20Z`. Plik nie byl
wiec dotykany w trakcie upgrade'u. Roznica wobec starszych backupow (TTL replay
`1h` wobec obecnych `4h`) pochodzi z wczesniejszej sesji diagnostycznej z 12 wrzesnia.
Aktualne wartosci potwierdzaja niezmienniki: `routing.strategy: round-robin`,
`routing.session-affinity: true`, `optimize-multi-agent-v2: true`, a
`model-level-cooling` pozostaje nieobecne.

## Znany blad upstreamu

`TestOpenAICompatExecutorToolResultContentByInputModalities` nie przechodzi.
Zweryfikowano przez tymczasowe odlozenie calego patcha, ze **pada rowniez na czystym
v7.2.159**, wiec nie jest to nasza regresja. Test istnial juz w v7.2.157 i nie
zostal zmieniony przez delte, natomiast commit `4cd17293` zmienil zachowanie tak, ze
obrazy z wynikow narzedzi trafiaja do osobnej wiadomosci `user` zamiast tablicy w
tresci narzedzia. Implementacja odpowiada intencji commita; nieaktualny jest test.
Swiadomie nie naprawiany lokalnie, aby nie poszerzac patcha o cudzy blad i nie
tworzyc kolejnego punktu konfliktu przy nastepnym upgradzie.

## Artefakty

Obraz kandydata `cliproxyapi-local:v7.2.159-claude-replay-plugin-astra`
(`sha256:c7d0c747…`). Plugin przebudowany do sumy `7a61eb7d…`.

Candidate smoke exit 0: trzy pluginy registered/enabled/effective bez `load_error`,
`astra_routes` zawiera dwie trasy prefiksowane, `shared_astra` puste. Smoke
potwierdza, ze prekompilowane `cpa-apply-patch` i `codex-token-usage`, budowane
jeszcze przeciwko v7.2.157, laduja sie z nowym rdzeniem.

Snapshot rollbacku `.rollback-v7.2.157-replay-limits/` odwzorowuje aktywny stan
sprzed aktywacji, z trybami `0644` dla pluginu replay i `0755` dla pozostalych.
Backup patcha: `runtime/backups/patch-before-v7.2.159-*/`.

## Ryzyka

Restart czysci bindingi affinity i cache replay, wiec pierwsze tury istniejacych
sesji moga dac jednorazowy miss. Ponowne logowanie Claude uruchomi migracje nazw
plikow poswiadczen, co zmieni `auth.ID` i jednorazowo uniewazni cache replay;
prefiksy przetrwaja, bo metadane sa scalane.

## Aktywacja

Pierwsza proba rolloutu nie przeszla i zostala poprawnie wycofana. Przyczyna lezala
poza aplikacja: `recreate-proxy.sh` uruchamia `docker compose up` bez przekazania
obrazu, wiec compose bral wersje zahardkodowana w `runtime/docker-compose.yml`,
czyli v7.2.157. Zmienna `CLIPROXY_IMAGE` sluzy wylacznie do walidacji i do
porownania `running_image_id` z `expected_image_id` w readiness. Startowal wiec
stary obraz przy oczekiwaniu nowego i readiness konsekwentnie zwracal falsz, mimo ze
aplikacja dzialala. Rollback przeszedl czysto i przywrocil v7.2.157.

Diagnoza: izolowany kontener na innym porcie, z kopia poswiadczen i konfiguracji,
potwierdzil ze obraz v7.2.159 wstaje, laduje trzy pluginy i zwraca 200 na root,
panel, plugins i models z 58 modelami.

Naprawa: aktualizacja `runtime/docker-compose.yml` (pole `image` oraz `build.args`)
i przebudowa obrazu z argumentami wersji, aby labele OCI odpowiadaly konwencji
poprzednich wydan. Poprzednie dwa rollouty tego nie wymagaly, bo zmienialy wylacznie
plugin przy niezmienionym obrazie.

Readback po udanej aktywacji: obraz `sha256:3f5e8eab…` z labelami `v7.2.159` i
`ac02da6c`, kontener `running`, `RestartCount=0`, `unless-stopped`. Trzy pluginy
effective bez `load_error`. Katalog 58 modeli, dwie prefiksowane Astry, zero
wspolnej trasy, 12 tras `claude-1/` i `claude-2/`. Pliki poswiadczen zachowaly nazwy
i pola `prefix`. Piec mountow ze `static` read-only, porty loopback-only.
