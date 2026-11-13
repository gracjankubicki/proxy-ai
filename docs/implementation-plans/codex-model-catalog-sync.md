---
kind: plan
id: codex-model-catalog-sync
target: project-state/targets/codex-model-catalog-sync.md
cairn_target: B3B7DC39-E8A9-423B-B427-79B843D28014
status: done
version: 1
---

# Plan - katalog modeli Codexa z oficjalnych zrodel

## Przeplyw

```text
report: proxy /v1/models (tylko identyfikatory)  ->  mapowanie aliasow (mapping.json)
        zrodla oficjalne (OpenAI codex/models per konto, Anthropic /v1/models + docs effort,
        Google docs modelu + tabela thinking, OpenRouter /api/v1/models)
        + ~/.codex/model_catalog.json + state.json (pochodzenie, nadpisania)
        -> runtime/model-catalog/reports/<id>/report.json + report.md   (katalog bez zmian)
apply:  report.json + decisions.json -> kontrola sum (katalog, state) -> nowy katalog w pamieci
        -> walidacja struktury -> kopia ~/.codex/backups -> zapis atomowy -> readback R10(1)
        -> izolowany CODEX_HOME + app-server model/list R10(2) -> state.json
        blad na dowolnym etapie po zapisie -> przywrocenie kopii
```

## Pliki

- `scripts/codex_model_catalog.py` - narzedzie (stdlib).
- `scripts/test_codex_model_catalog.py` - testy unittest na fixture'ach bez tokenow.
- `runtime/model-catalog/mapping.json` - jawne mapowanie aliasow (antigravity, OpenRouter, wyjatki).
- `runtime/model-catalog/state.json` - pochodzenie pol i nadpisania (tworzony przez apply).

## Kontrakty i decyzje

- Porownywane pola: `context_window`, `max_context_window`, `supported_reasoning_levels` (lista effortow), `default_reasoning_level`. Pozostale metadane wpisu nie sa porownywane.
- Mapowanie: prefiksy `codex-N/`, `claude-N/` usuwane; `owned_by=openai` -> OpenAI, ten sam slug; `owned_by=anthropic` -> Anthropic, to samo ID; inne tylko przez `mapping.json`; brak lub niejednoznacznosc -> `blocked`.
- Warianty: OpenAI - `codex-1/`, `codex-2/` (dostepnosc = obecny w katalogu oficjalnym konta i w proxy z prefiksem) + wspolny; rozne wartosci kont -> `account_diff` (U1). Pozostali - tylko wspolny; warianty `claude-N/` w proxy sa pomijane (D5).
- Pierwsze uruchomienie (pole bez wpisu w state): rozbieznosc -> `classify`; akceptacja = aktualizacja, wyjatek `keep` = nadpisanie (R4).
- Nowy wpis: OpenAI - wpis z katalogu oficjalnego konta; inni - klon istniejacego wpisu tego samego dostawcy z katalogu; nazwy/opisy/priorytet wedlug konwencji katalogu.
- Decyzje (U3): `{"models": {"<base>": {"action": "accept|reject|remove|exclude|include", "only": ["<slug>"], "keep": [pola], "variants": {"<slug>": "reject"}, "set": {"<slug>": {pole: wartosc}}}}}`.
- Tokeny: odczyt z `runtime/auth/*.json` po prefiksie; tylko do hosta dostawcy; komunikaty bledow bez naglowkow i tresci; brak odswiezania.

## Macierz AC -> dowod

Dowody (wersja koncowa, skrypt 681604bc, testy 0e5c0dab): `runtime/logs/codex-model-catalog-2026-10-20/` - unittest-2.log (32 testy, exit=0), verify-codex-live-catalog-2.log (exit=0), verify-codex-apply-on-copy.log (52 modele, exit=0), sha256-2.txt, apply-on-copy/. Raport live: `runtime/model-catalog/reports/20261020T083510573154Z`. Pierwsze logi (unittest.log, sha256.txt) dotycza wersji sprzed review.

| AC | Test / komenda | Dowod | Status |
|---|---|---|---|
| R1 | test_report_does_not_touch_catalog, test_new_model, test_removed_model_stays_until_decision; report na zywo: sha256 katalogu przed/po `67c4e0c2...` | unittest.log, sha256.txt | PASS |
| R2 | test_sources_and_single_limit_fills_both_fields, test_missing_official_field, test_anthropic_defaults, test_google_* | unittest.log; raport live: pole `Zrodlo` dla kazdej wartosci | PASS |
| R3 | test_unavailable_source_existing_and_new, test_auth_failure_marks_source_unverified_without_token; live: pierwszy raport z SSLError codex-2 dal `unverified` bez zmian katalogu | unittest.log | PASS |
| R4 | test_first_run_classify_then_override_conflict; apply-on-copy: ponowny raport -> `override_kept` dla 500k/100k | unittest.log, apply-on-copy/reports | PASS |
| R5 | test_removed_model_stays_until_decision; live: 5 modeli `removed` | unittest.log, raport live | PASS |
| R6 | test_account_diff_requires_user_choice, test_single_account_model; live: `gpt-6.1-sol`/`gpt-5.6-sol` account_diff | unittest.log, raport live | PASS |
| R7 | test_ambiguous_and_missing_mapping_block; mapping.json | unittest.log | PASS |
| R8 | test_accept_with_field_exception_and_variant_reject, test_catalog_changed_after_report, test_failed_codex_check_restores_catalog, test_failed_write_keeps_catalog, test_wrong_report_id_rejected, test_apply_success_output_and_format | unittest.log | PASS |
| R9 | report live `runtime/model-catalog/reports/20261020T083510573154Z` (wszystkie zrodla ok); zawiera Claude 4.6, gemini-3.1-flash-image 131072, minimal w Gemini Flash, 3.8 medium, ultra w Solach | report.md | PASS |
| R10 | test_failed_codex_check_restores_catalog, test_codex_check_tolerates_only_api_hidden_models; verify-codex na obecnym katalogu (48/49, spark ukryty przez supported_in_api=false bez logowania); apply-on-copy: Codex wczytal 52 modele | verify-codex-live-catalog.log, apply-on-copy | PASS |
| R11 | test_exclude_model_available_in_proxy_and_hide_in_next_reports, test_exclude_only_account_variants_keeps_shared, test_exclude_new_model_then_include_brings_it_back, test_exclude_validation | unittest-3.log | PASS |
| review | task_reviewer (codex-2/gpt-6.1-sol, medium): runda 1 NOT READY (1xP1, 5xP2, 1xP3), runda 2 READY, 0 otwartych | raport w rozmowie 2026-10-20 | PASS |
| regresje review | test_state_write_failure_restores_catalog_and_state, test_report_sha_matches_content_read, test_doc_fetch_failure_marks_unverified, test_existing_account_diff_requires_decision, test_markdown_shows_field_decisions_hidden_by_variant_status, test_openai_absent_field_is_missing_not_empty, test_unknown_variant_decision_and_set_field_rejected | unittest-2.log | PASS |

## Decyzje techniczne podczas realizacji

- `verify-codex` uruchamia `codex app-server` bez kopiowania danych logowania; Codex ukrywa wtedy modele z `supported_in_api=false` (`openai_models.rs:1032`). Takie wpisy sa raportowane jako "sprawdzono tylko format", pozostale musza byc na liscie z poprawnymi poziomami.
- Dokumentacja Google/Anthropic odrzuca User-Agent Pythona (HTTP 403) - zapytania do dokumentacji ida z neutralnym User-Agentem; jedno ponowienie przy bledzie sieci (SSLError w pierwszym przebiegu live).
- Domyslny poziom Claude: zdanie z `effort.md` ("Most Claude models default to high ... Opus 5.5 and Haiku 5.5 default to medium"). Gdy wzorzec przestanie pasowac -> `missing_official`, decyzja uzytkownika.
- `gemini-3.1-flash-lite` i `gemini-3.1-flash-image` nie wystepuja w tabeli thinking Google -> poziomy `missing_official`.

## Uzycie

```bash
python3 scripts/codex_model_catalog.py report                       # raport, katalog bez zmian
python3 scripts/codex_model_catalog.py apply --report runtime/model-catalog/reports/<id> --decisions <plik> [--dry-run]
python3 scripts/codex_model_catalog.py verify-codex                 # kontrola wczytania obecnego katalogu
python3 scripts/test_codex_model_catalog.py                         # testy
```

Plik decyzji: `{"report_id": "<id>", "models": {"<model>": {"action": "accept|reject|remove|exclude|include", "only": ["<slug>"], "keep": ["pole"], "variants": {"<slug>": "reject"}, "set": {"<slug>": {"pole": wartosc}}}}}`. `keep` i `set` zapisuja nadpisanie w `runtime/model-catalog/state.json`.

## Pierwsze uruchomienie (2026-10-20)

- Decyzje uzytkownika z rozmowy (grupy 1-4 + aneks R11): `runtime/model-catalog/decisions/2026-10-20-first-run.json`, raport `20261020T084856217857Z`.
- Review delt R11/P3: task_reviewer READY (kod a1f336e8, testy 7189dbd4); P2 (opus-4-7/4-8) rozstrzygniete przez uzytkownika: exclude.
- Apply: `runtime/logs/codex-model-catalog-2026-10-20/first-run-apply.log` exit=0, Codex wczytal 39 modeli; katalog 67c4e0c2 -> 1bfba6a9; kopia `~/.codex/backups/model_catalog.json.20261020T105450.bak`.
- Raport po zapisie `20261020T085503674687Z`: 0 zmian we wszystkich grupach. Modele z config.toml i rol agentow obecne w katalogu.
- Nowa lista zadziala po restarcie Codexa (osobna decyzja).
