---
kind: target-state
id: cliproxyapi-v7.2.159-upgrade
status: approved
source: rozmowa 2026-09-13, prosba o upgrade po wydaniu nowych wersji upstreamu
created: 2026-09-13
updated: 2026-09-13
plan: ../../cliproxyapi-v7.2.159-upgrade.md
---

# Target State — CLIProxyAPI v7.2.159 upgrade

Upgrade z v7.2.157 do v7.2.159 z pominieciem v7.2.158. Delta: 33 commity
non-merge (35 lacznie z merge'ami), 152 pliki, +14841/-513.

## Scenariusze i rezultaty po wdrozeniu

| ID | Warunki | Czynnosc | Oczekiwany wynik |
|---|---|---|---|
| AC-01 | Osobno autoryzowana aktywacja | Rollout kandydata | Runtime dziala na obrazie z dokladnego upstreamu v7.2.159 |
| AC-02 | Patch przeniesiony przez 17 kolizji | Odczyt katalogu modeli | Poprawka replay, prefiksy Claude, dokladnie dwie prefiksowane Astry i zero wspolnej trasy Astra |
| AC-03 | Plugin przebudowany przeciwko v7.2.159 | Odczyt `/v0/management/plugins` | Trzy pluginy registered, enabled, effective, bez `load_error` |
| AC-04 | Zrodla na v7.2.159 | Testy zrodel | Nowe zachowania upstreamu obecne; cooldowny 520-526, czyszczenie cooldownow przy zmianie poswiadczen |
| AC-05 | Konfiguracja nietknieta | Porownanie `runtime/config.yaml` | Routing, session affinity, optimize-multi-agent-v2 i wylaczone `model-level-cooling` bez zmian |
| AC-06 | Po aktywacji | Readback runtime | Poswiadczenia z prefiksami, stan replay, mounty, loopback-only, `unless-stopped` i rollback do v7.2.157 nienaruszone |
| AC-07 | Przed aktywacja | Testy i smoke kandydata | Pakiet zrodel, testy pluginu i izolowany smoke przechodza |

## Wymagania i niezmienniki

Astra pozostaje dostepna wylacznie przez trasy prefiksowane; wspolna trasa
`gpt-6-astra` nie moze sie pojawic. Prefiksy kont Claude (`claude-1`, `claude-2`)
musza przetrwac upgrade. Konfiguracja runtime nie zmienia sie, poniewaz delta nie
wprowadza nowych kluczy. Plugin wiaze sie z `core/` przez `replace`, wiec kazdy
upgrade wymaga jego przebudowy.

Aktywacja runtime pozostaje osobna decyzja uzytkownika i nie jest objeta zgoda na
realizacje.

## Zakres i wylaczenia

Poza zakresem: naprawa trzech znanych, potwierdzonych znalezisk audytu pluginu
(guard zalezny od tekstu `summary`, `redacted_thinking` poza exact replayem, cichy
konflikt CAS przy wspolbieznosci) oraz czterech znalezisk w `core/`. Poza zakresem
jest rowniez naprawa bledu upstreamu opisanego w planie.

## Dowod sukcesu

Automatyczna weryfikacja: `go build`, `go vet` i pakiet testow zrodel, testy pluginu,
izolowany candidate smoke sprawdzajacy trasy Astry i stan pluginow. Po aktywacji
readback obrazu, pluginow, katalogu modeli, mountow i portow.

## Akceptacja

Uzytkownik 2026-09-13: „Oki wdrażaj” po przedstawionym drafcie. Zgoda obejmuje
realizacje; aktywacja runtime wymaga osobnej decyzji.

## Status realizacji

done — aktywowane 2026-09-13 po osobnej zgodzie uzytkownika. Runtime dziala na
obrazie `sha256:3f5e8eab…` z labelami `v7.2.159` / `ac02da6c`. Wszystkie siedem
rezultatow ma dowod PASS.
