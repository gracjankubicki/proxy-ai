#!/usr/bin/env python3
"""Porownuje katalog modeli Codexa z oficjalnymi zrodlami i zapisuje zaakceptowane zmiany.

Target State: docs/implementation-plans/project-state/targets/codex-model-catalog-sync.md

  report        raport roznic (katalog bez zmian)
  apply         zapis zaakceptowanych decyzji (kopia, zapis atomowy, kontrola, przywrocenie)
  verify-codex  sprawdza, czy izolowany Codex wczytuje katalog

Wartosci okna i poziomow rozumowania pochodza wylacznie ze zrodel oficjalnych albo z jawnych
nadpisan uzytkownika. Proxy dostarcza tylko liste identyfikatorow modeli.
Tokeny kont sa czytane z runtime/auth, wysylane tylko do hosta dostawcy i nigdzie nie zapisywane.
"""

import argparse
import contextlib
import copy
import datetime
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request

FIELDS = ("context_window", "max_context_window", "supported_reasoning_levels", "default_reasoning_level")
LEVEL_ORDER = ["none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"]
ACCOUNTS = ("codex-1", "codex-2")
ACCOUNT_PREFIX_RE = re.compile(r"^(codex-\d+|claude-\d+)/(.+)$")
SKIP_RE = re.compile(r"^gpt-image-")

OPENAI_CATALOG_URL = "https://chatgpt.com/backend-api/codex/models?client_version={version}"
ANTHROPIC_MODELS_URL = "https://api.anthropic.com/v1/models?limit=1000"
ANTHROPIC_EFFORT_DOC_URL = "https://platform.claude.com/docs/en/build-with-claude/effort.md"
GOOGLE_MODEL_DOC_URL = "https://ai.google.dev/gemini-api/docs/models/{id}.md.txt"
GOOGLE_THINKING_DOC_URL = "https://ai.google.dev/gemini-api/docs/thinking.md.txt"
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"

STATUS_GROUP = {
    "new": "new",
    "removed": "removed",
    "update": "changed",
    "classify": "changed",
    "conflict": "conflicts",
    "account_diff": "conflicts",
    "missing_official": "conflicts",
    "unverified": "unverified",
    "blocked": "unverified",
}


class ToolError(Exception):
    pass


class SourceError(Exception):
    pass


# ---------------------------------------------------------------- paths / io

def default_paths():
    workspace = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    codex_home = os.path.expanduser("~/.codex")
    base = os.path.join(workspace, "runtime", "model-catalog")
    return {
        "workspace": workspace,
        "catalog": os.path.join(codex_home, "model_catalog.json"),
        "codex_config": os.path.join(codex_home, "config.toml"),
        "backups": os.path.join(codex_home, "backups"),
        "state": os.path.join(base, "state.json"),
        "mapping": os.path.join(base, "mapping.json"),
        "reports": os.path.join(base, "reports"),
        "lock": os.path.join(base, ".lock"),
        "auth": os.path.join(workspace, "runtime", "auth"),
    }


def file_sha256(path):
    if not os.path.exists(path):
        return "absent"
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def load_json(path, default=None):
    if not os.path.exists(path):
        if default is not None:
            return copy.deepcopy(default)
        raise ToolError("brak pliku: %s" % path)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_json_with_sha(path, default=None):
    """Tresc i suma liczona z tych samych bajtow (raport nie moze sparowac starej tresci z nowa suma)."""
    if not os.path.exists(path):
        if default is not None:
            return copy.deepcopy(default), "absent"
        raise ToolError("brak pliku: %s" % path)
    with open(path, "rb") as fh:
        raw = fh.read()
    return json.loads(raw.decode("utf-8")), hashlib.sha256(raw).hexdigest()


def read_snapshot(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def restore_snapshot(path, snapshot, mode=0o644):
    if snapshot is None:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)
    else:
        atomic_write(path, snapshot, mode)


def dump_catalog(catalog):
    # Ten sam format co dotychczasowy plik: indent 2, UTF-8, koncowa nowa linia.
    return json.dumps(catalog, indent=2, ensure_ascii=False) + "\n"


def atomic_write(path, text, mode=0o644):
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


@contextlib.contextmanager
def exclusive_lock(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ToolError("inne uruchomienie trzyma blokade %s" % path)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


# ---------------------------------------------------------------- helpers

def split_slug(slug):
    match = ACCOUNT_PREFIX_RE.match(slug)
    if match:
        return match.group(1), match.group(2)
    return None, slug


def efforts(levels):
    out = []
    for item in levels or []:
        out.append(item.get("effort") if isinstance(item, dict) else item)
    return out


def sort_levels(levels):
    return sorted(set(levels), key=lambda lvl: LEVEL_ORDER.index(lvl) if lvl in LEVEL_ORDER else 99)


def current_fields(entry):
    return {
        "context_window": entry.get("context_window"),
        "max_context_window": entry.get("max_context_window"),
        "supported_reasoning_levels": efforts(entry.get("supported_reasoning_levels")),
        "default_reasoning_level": entry.get("default_reasoning_level"),
    }


def official(value, source):
    return {"value": value, "source": source}


def missing(source, reason):
    return {"value": None, "missing": True, "source": source, "reason": reason}


# ---------------------------------------------------------------- live sources

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # Przekierowanie mogloby wyslac naglowek Authorization na inny host.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SourceError("przekierowanie HTTP %s zablokowane" % code)


_OPENER = urllib.request.build_opener(_NoRedirect)
# Publiczne strony dokumentacji odrzucaja domyslny User-Agent Pythona (HTTP 403).
DOC_HEADERS = {"User-Agent": "curl/8.7.1", "Accept": "text/plain, text/markdown, */*"}


def http_get(url, headers=None, allowed_host=None, timeout=30):
    host = urllib.parse.urlparse(url).hostname
    if allowed_host and host != allowed_host:
        raise SourceError("niedozwolony host %s" % host)
    request = urllib.request.Request(url, headers=headers or DOC_HEADERS)
    for attempt in (1, 2):
        try:
            with _OPENER.open(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as err:
            # Tylko kod statusu: tresc odpowiedzi i naglowki moga zawierac dane konta.
            err.close()
            raise SourceError("HTTP %s" % err.code) from None
        except SourceError:
            raise
        except Exception as err:  # noqa: BLE001 - zrodlo traktujemy jako niesprawdzone
            # Jedno ponowienie przy bledzie sieci (np. przerwany TLS); bez odswiezania tokenow.
            if attempt == 2:
                raise SourceError(type(err).__name__) from None
            time.sleep(1)


def http_get_json(url, headers=None, allowed_host=None):
    body = http_get(url, headers, allowed_host)
    try:
        return json.loads(body)
    except ValueError:
        raise SourceError("niepoprawny JSON") from None


def load_auth(auth_dir):
    accounts = []
    if not os.path.isdir(auth_dir):
        return accounts
    for name in sorted(os.listdir(auth_dir)):
        if not name.endswith(".json"):
            continue
        try:
            data = load_json(os.path.join(auth_dir, name))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(data, dict) or data.get("disabled"):
            continue
        tokens = data.get("tokens") or {}
        accounts.append({
            "prefix": data.get("prefix"),
            "type": data.get("type"),
            "email": data.get("email"),
            "access_token": data.get("access_token") or tokens.get("access_token"),
            "account_id": data.get("account_id") or tokens.get("account_id"),
        })
    return accounts


def codex_client_version():
    try:
        out = subprocess.run(["codex", "--version"], capture_output=True, text=True, timeout=20).stdout
        match = re.search(r"(\d+\.\d+\.\d+)", out)
        if match:
            return match.group(1)
    except Exception:  # noqa: BLE001
        pass
    return "0.163.0"


def fetch_proxy(paths):
    try:
        cfg = tomllib.load(open(paths["codex_config"], "rb"))
        provider = cfg["model_providers"][cfg.get("model_provider", "cliproxyapi")]
        base_url = provider["base_url"].rstrip("/")
        key = provider.get("experimental_bearer_token")
        host = urllib.parse.urlparse(base_url).hostname
        data = http_get_json(base_url + "/models", {"Authorization": "Bearer " + key}, allowed_host=host)
        models = [{"id": m["id"], "owned_by": m.get("owned_by")} for m in data.get("data", [])]
        return {"status": "ok", "models": models}
    except (SourceError, KeyError, OSError, ValueError) as err:
        return {"status": "error", "error": "proxy: %s" % (err if isinstance(err, SourceError) else type(err).__name__)}


def fetch_openai(auth, version):
    result = {}
    for prefix in ACCOUNTS:
        acct = next((a for a in auth if a["prefix"] == prefix and a["type"] == "codex"), None)
        if not acct or not acct["access_token"]:
            result[prefix] = {"status": "error", "error": "brak pliku konta lub tokenu"}
            continue
        headers = {
            "Authorization": "Bearer " + acct["access_token"],
            "Chatgpt-Account-Id": acct["account_id"] or "",
            "Originator": "codex_cli_rs",
            "User-Agent": "codex_cli_rs/" + version,
            "Accept": "application/json",
        }
        try:
            data = http_get_json(OPENAI_CATALOG_URL.format(version=version), headers, "chatgpt.com")
            result[prefix] = {"status": "ok", "email": acct["email"],
                              "models": {m["slug"]: m for m in data.get("models", [])}}
        except SourceError as err:
            result[prefix] = {"status": "error", "error": str(err)}
    return result


def parse_anthropic_defaults(doc, display_to_id):
    match = re.search(r"Most Claude models default to (\w+) effort[^;.]*; (.+?) defaults? to (\w+)\.", doc)
    if not match:
        return None
    general, names, special = match.group(1), match.group(2), match.group(3)
    special_ids = set()
    for name in re.split(r",\s*|\s+and\s+", names):
        name = name.strip()
        if name in display_to_id:
            special_ids.add(display_to_id[name])
    return {"general": general, "special": special, "special_ids": sorted(special_ids)}


def fetch_anthropic(auth):
    candidates = [a for a in auth if a["type"] == "claude" and a["access_token"]]
    last_error = "brak konta Claude"
    for acct in candidates:
        headers = {
            "Authorization": "Bearer " + acct["access_token"],
            "anthropic-version": "2023-06-01",
            "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": "claude-cli/2.1.0 (external, cli)",
        }
        try:
            data = http_get_json(ANTHROPIC_MODELS_URL, headers, "api.anthropic.com")
        except SourceError as err:
            last_error = str(err)
            continue
        models = {}
        for m in data.get("data", []):
            effort = (m.get("capabilities") or {}).get("effort") or {}
            levels = [lvl for lvl in ("low", "medium", "high", "xhigh", "max")
                      if (effort.get(lvl) or {}).get("supported")]
            models[m["id"]] = {"max_input_tokens": m.get("max_input_tokens"),
                               "levels": levels, "display_name": m.get("display_name")}
        out = {"status": "ok", "models": models, "defaults": None}
        try:
            doc = http_get(ANTHROPIC_EFFORT_DOC_URL, allowed_host="platform.claude.com").decode("utf-8", "replace")
            out["defaults"] = parse_anthropic_defaults(
                doc, {v["display_name"]: k for k, v in models.items() if v.get("display_name")})
        except SourceError as err:
            # Awaria pobrania dokumentacji (nie brak opublikowanej wartosci) -> modele niesprawdzone (R3).
            out["defaults_fetch_error"] = str(err)
        return out
    return {"status": "error", "error": last_error}


def parse_google_thinking(doc):
    table = {}
    for line in doc.splitlines():
        match = re.match(r"^\|\s*([a-z0-9][a-z0-9.\-]+)\s*\|\s*(On|Off)(?:\s*\((\w+)\))?\s*\|\s*([a-z, ]+)\|", line)
        if match:
            table[match.group(1)] = {
                "default": match.group(3),
                "levels": [lvl.strip() for lvl in match.group(4).split(",") if lvl.strip()],
            }
    return table


def parse_google_input_limit(doc):
    match = re.search(r"\*\*Input token limit\*\*\s*([\d,]+)", doc)
    return int(match.group(1).replace(",", "")) if match else None


def fetch_google(ids):
    out = {"status": "ok", "models": {}}
    try:
        thinking = parse_google_thinking(
            http_get(GOOGLE_THINKING_DOC_URL, allowed_host="ai.google.dev").decode("utf-8", "replace"))
    except SourceError as err:
        thinking = None
        out["thinking_error"] = str(err)
    for model_id in sorted(set(ids)):
        try:
            doc = http_get(GOOGLE_MODEL_DOC_URL.format(id=model_id), allowed_host="ai.google.dev")
            limit = parse_google_input_limit(doc.decode("utf-8", "replace"))
        except SourceError as err:
            out["models"][model_id] = {"status": "error", "error": str(err)}
            continue
        row = (thinking or {}).get(model_id)
        out["models"][model_id] = {
            "status": "ok",
            "input_token_limit": limit,
            "levels": row["levels"] if row else None,
            "default": row["default"] if row else None,
        }
    return out


def fetch_openrouter():
    try:
        data = http_get_json(OPENROUTER_MODELS_URL, allowed_host="openrouter.ai")
        return {"status": "ok", "models": {m["id"]: {"context_length": m.get("context_length")}
                                            for m in data.get("data", [])}}
    except SourceError as err:
        return {"status": "error", "error": str(err)}


def fetch_sources(paths, mapping):
    auth = load_auth(paths["auth"])
    google_ids = [v["id"] for v in mapping.get("aliases", {}).values()
                  if v.get("provider") == "google" and isinstance(v.get("id"), str)]
    return {
        "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "proxy": fetch_proxy(paths),
        "openai": fetch_openai(auth, codex_client_version()),
        "anthropic": fetch_anthropic(auth),
        "google": fetch_google(google_ids),
        "openrouter": fetch_openrouter(),
    }


# ---------------------------------------------------------------- official values

def resolve_mapping(base, owned_by, mapping):
    alias = mapping.get("aliases", {}).get(base)
    if alias:
        if alias.get("ambiguous") or not isinstance(alias.get("id"), str):
            return None, "niejednoznaczne mapowanie w mapping.json"
        return {"provider": alias["provider"], "id": alias["id"]}, None
    if owned_by == "openai":
        return {"provider": "openai", "id": base}, None
    if owned_by == "anthropic":
        return {"provider": "anthropic", "id": base}, None
    return None, "brak mapowania w mapping.json (owned_by=%s)" % owned_by


def official_openai_entry(entry, account):
    src = "openai:%s:" % account
    out = {}
    for field in FIELDS:
        # Brak pola w katalogu oficjalnym to brak danych, nie oficjalna pusta wartosc.
        if field not in entry:
            out[field] = missing(src + field, "pole nieobecne w katalogu oficjalnym")
        elif field == "supported_reasoning_levels":
            out[field] = official(efforts(entry[field]), src + field)
        else:
            out[field] = official(entry[field], src + field)
    return out


def official_single_limit(limit, source):
    # U4: dostawca z jednym limitem wejscia zasila oba pola okna.
    if limit:
        return official(limit, source), official(limit, source)
    return missing(source, "brak limitu w zrodle"), missing(source, "brak limitu w zrodle")


def official_anthropic(sources, model_id):
    src = sources.get("anthropic") or {}
    if src.get("status") != "ok":
        return None, "anthropic: %s" % src.get("error", "brak danych")
    if src.get("defaults_fetch_error"):
        return None, "anthropic docs/effort: %s" % src["defaults_fetch_error"]
    model = src["models"].get(model_id)
    if not model:
        return None, "anthropic: brak %s w /v1/models" % model_id
    cw, mcw = official_single_limit(model.get("max_input_tokens"), "anthropic:/v1/models:max_input_tokens")
    levels = model.get("levels") or []
    defaults = src.get("defaults")
    if not levels:
        default = official(None, "anthropic:/v1/models:capabilities.effort")
    elif defaults:
        value = defaults["special"] if model_id in defaults["special_ids"] else defaults["general"]
        default = official(value, "anthropic:docs/effort")
    else:
        default = missing("anthropic:docs/effort", "nie znaleziono w dokumentacji")
    return {
        "context_window": cw,
        "max_context_window": mcw,
        "supported_reasoning_levels": official(levels, "anthropic:/v1/models:capabilities.effort"),
        "default_reasoning_level": default,
    }, None


def official_google(sources, model_id):
    src = (sources.get("google") or {})
    model = (src.get("models") or {}).get(model_id)
    if src.get("status") != "ok" or not model or model.get("status") != "ok":
        return None, "google: %s" % ((model or {}).get("error") or src.get("error") or "brak strony modelu")
    if src.get("thinking_error"):
        return None, "google docs/thinking: %s" % src["thinking_error"]
    cw, mcw = official_single_limit(model.get("input_token_limit"), "google:docs/models:input_token_limit")
    if model.get("levels"):
        levels = official(sort_levels(model["levels"]), "google:docs/thinking")
        default = (official(model["default"], "google:docs/thinking") if model.get("default")
                   else missing("google:docs/thinking", "brak domyslnego poziomu"))
    else:
        reason = "brak modelu w tabeli thinking"
        levels = missing("google:docs/thinking", reason)
        default = missing("google:docs/thinking", reason)
    return {"context_window": cw, "max_context_window": mcw,
            "supported_reasoning_levels": levels, "default_reasoning_level": default}, None


def official_openrouter(sources, model_id):
    src = sources.get("openrouter") or {}
    if src.get("status") != "ok":
        return None, "openrouter: %s" % src.get("error", "brak danych")
    model = src["models"].get(model_id)
    if not model:
        return None, "openrouter: brak %s w /api/v1/models" % model_id
    cw, mcw = official_single_limit(model.get("context_length"), "openrouter:/api/v1/models:context_length")
    reason = "OpenRouter nie publikuje poziomow rozumowania"
    return {"context_window": cw, "max_context_window": mcw,
            "supported_reasoning_levels": missing("openrouter", reason),
            "default_reasoning_level": missing("openrouter", reason)}, None


def merge_accounts(per_account):
    """Wartosc wariantu wspolnego z wartosci kont (U1: rozne -> decyzja uzytkownika)."""
    merged = {}
    for field in FIELDS:
        absent = [acct for acct, data in per_account.items() if data[field].get("missing")]
        if absent:
            merged[field] = missing("openai:%s" % field, "pole nieobecne w katalogu oficjalnym: %s"
                                    % ", ".join(sorted(absent)))
            continue
        values = {acct: data[field]["value"] for acct, data in per_account.items()}
        distinct = {json.dumps(v, sort_keys=True) for v in values.values()}
        if len(distinct) == 1:
            merged[field] = official(next(iter(values.values())), "openai:%s:%s" % ("+".join(sorted(values)), field))
        else:
            merged[field] = {"value": None, "account_diff": values, "source": "openai:%s" % field}
    return merged


# ---------------------------------------------------------------- report

def field_status(cur, off, prov, is_new):
    if off.get("missing"):
        if prov and prov.get("origin") == "override":
            return "override_kept"
        return "missing_official"
    if "account_diff" in off:
        if prov and prov.get("origin") == "override" and prov.get("official_last_seen") == off["account_diff"]:
            return "override_kept"
        return "account_diff"
    if is_new:
        return "new"
    if not prov:
        return "same" if cur == off["value"] else "classify"
    if prov.get("origin") == "override":
        return "override_kept" if prov.get("official_last_seen") == off["value"] else "conflict"
    return "same" if cur == off["value"] else "update"


def official_seen(off):
    if "account_diff" in off:
        return off["account_diff"]
    return None if off.get("missing") else off["value"]


def find_template(catalog_entries, provider):
    prefixes = {"anthropic": "claude-", "google": "gemini-", "openrouter": "or-"}
    prefix = prefixes.get(provider)
    for entry in catalog_entries:
        slug = entry["slug"]
        if prefix and slug.startswith(prefix) and "/" not in slug:
            return slug
    return None


def build_report(sources, catalog, state, mapping):
    entries = catalog["models"]
    by_slug = {e["slug"]: e for e in entries}
    state_fields = state.get("fields", {})
    excluded = set(state.get("excluded", []))  # R11: wykluczone warianty nie wracaja w raportach
    excluded_models = set(state.get("excluded_models", []))  # R11: caly model, takze przyszle warianty
    proxy = sources.get("proxy") or {}
    if proxy.get("status") != "ok":
        raise ToolError("lista modeli z proxy niedostepna: %s" % proxy.get("error"))

    proxy_shared, proxy_accounts, owned = set(), {a: set() for a in ACCOUNTS}, {}
    for m in proxy["models"]:
        prefix, base = split_slug(m["id"])
        if SKIP_RE.match(base) or (prefix and prefix.startswith("claude-")):
            continue
        owned.setdefault(base, m.get("owned_by"))
        if prefix in proxy_accounts:
            proxy_accounts[prefix].add(base)
        elif prefix is None:
            proxy_shared.add(base)

    catalog_bases = {}
    for e in entries:
        prefix, base = split_slug(e["slug"])
        if not SKIP_RE.match(base):
            catalog_bases.setdefault(base, set()).add(prefix)

    openai = sources.get("openai") or {}
    items = []
    for base in sorted(set(owned) | set(catalog_bases)):
        if base in excluded_models:
            continue
        in_proxy = base in owned
        provider_info, map_error = (resolve_mapping(base, owned.get(base), mapping) if in_proxy else (None, None))
        item = {"base": base, "mapping": provider_info, "variants": {}, "notes": []}

        # Ktore warianty istnieja lub powinny istniec.
        expected = {}
        if provider_info and provider_info["provider"] == "openai":
            if base in proxy_shared:
                expected[base] = None
            for acct in ACCOUNTS:
                if base in proxy_accounts[acct]:
                    expected["%s/%s" % (acct, base)] = acct
        elif in_proxy:
            expected[base] = None
        catalog_variants = [("%s/%s" % (p, base)) if p else base for p in catalog_bases.get(base, set())]

        # Wartosci oficjalne.
        per_variant_official, unverified_reason = {}, {}
        if map_error:
            item["notes"].append(map_error)
        elif provider_info and provider_info["provider"] == "openai":
            off_id = provider_info["id"]
            acct_values, failed = {}, []
            for acct in ACCOUNTS:
                src = openai.get(acct) or {}
                if src.get("status") != "ok":
                    failed.append("%s: %s" % (acct, src.get("error", "brak danych")))
                    continue
                if off_id in src["models"]:
                    acct_values[acct] = official_openai_entry(src["models"][off_id], acct)
            for slug, acct in expected.items():
                if acct:
                    src = openai.get(acct) or {}
                    if src.get("status") != "ok":
                        unverified_reason[slug] = "%s: %s" % (acct, src.get("error", "brak danych"))
                    elif acct not in acct_values:
                        unverified_reason[slug] = "%s: model niedostepny w katalogu oficjalnym konta" % acct
                    else:
                        per_variant_official[slug] = acct_values[acct]
                else:
                    if failed:
                        unverified_reason[slug] = "; ".join(failed)
                    elif not acct_values:
                        unverified_reason[slug] = "brak modelu w katalogach oficjalnych kont"
                    else:
                        per_variant_official[slug] = merge_accounts(acct_values)
                        if len(acct_values) == 1:
                            item["notes"].append("model dostepny tylko na koncie %s" % next(iter(acct_values)))
        elif provider_info:
            getter = {"anthropic": official_anthropic, "google": official_google,
                      "openrouter": official_openrouter}.get(provider_info["provider"])
            if getter is None:
                map_error = "nieznany dostawca %s" % provider_info["provider"]
                item["notes"].append(map_error)
            else:
                off, err = getter(sources, provider_info["id"])
                for slug in expected:
                    if off:
                        per_variant_official[slug] = off
                    else:
                        unverified_reason[slug] = err

        for slug in sorted(set(expected) | set(catalog_variants)):
            if slug in excluded:
                continue
            in_catalog = slug in by_slug
            variant = {"slug": slug, "in_catalog": in_catalog, "available": slug in expected, "fields": {}}
            if in_catalog:
                variant["current"] = current_fields(by_slug[slug])
            if not variant["available"]:
                variant["status"] = "removed"
            elif map_error:
                variant["status"] = "blocked"
                variant["reason"] = map_error
            elif slug in unverified_reason:
                variant["status"] = "unverified"
                variant["reason"] = unverified_reason[slug]
            else:
                off = per_variant_official[slug]
                statuses = []
                for field in FIELDS:
                    prov = state_fields.get(slug, {}).get(field)
                    cur = variant.get("current", {}).get(field)
                    st = field_status(cur, off[field], prov, not in_catalog)
                    if not in_catalog and ("account_diff" in off[field] or off[field].get("missing")):
                        st = "account_diff" if "account_diff" in off[field] else "missing_official"
                    variant["fields"][field] = {"current": cur, "official": off[field], "status": st,
                                                "origin": (prov or {}).get("origin")}
                    statuses.append(st)
                if not in_catalog:
                    variant["status"] = "new"
                    if provider_info["provider"] == "openai":
                        src_acct = variant_source_account(slug, openai, provider_info["id"])
                        variant["template"] = "openai:%s" % src_acct if src_acct else None
                    else:
                        variant["template"] = find_template(entries, provider_info["provider"])
                    if not variant["template"]:
                        variant["status"] = "blocked"
                        variant["reason"] = "brak szablonu wpisu dla dostawcy"
                else:
                    order = ["conflict", "account_diff", "classify", "update", "missing_official", "override_kept", "same"]
                    variant["status"] = next((s for s in order if s in statuses), "same")
            item["variants"][slug] = variant
        if not item["variants"]:
            continue
        statuses = {v["status"] for v in item["variants"].values()}
        for v in item["variants"].values():
            if v["status"] not in ("new", "removed", "unverified", "blocked"):
                statuses |= {f["status"] for f in v["fields"].values()}
        item["groups"] = sorted({STATUS_GROUP[s] for s in statuses if s in STATUS_GROUP})
        items.append(item)
    return items


def variant_source_account(slug, openai, off_id):
    acct, _ = split_slug(slug)
    candidates = [acct] if acct else list(ACCOUNTS)
    for name in candidates:
        src = openai.get(name) or {}
        if src.get("status") == "ok" and off_id in src.get("models", {}):
            return name
    return None


def fmt(value):
    if isinstance(value, list):
        return ",".join(value) if value else "-"
    if isinstance(value, dict):
        return " / ".join("%s=%s" % (k, fmt(v)) for k, v in sorted(value.items()))
    return "-" if value is None else str(value)


def render_markdown(report):
    lines = ["# Raport katalogu modeli Codexa %s" % report["report_id"], "",
             "Katalog: `%s` (sha256 `%s`)" % (report["catalog_path"], report["catalog_sha256"][:16]), ""]
    lines.append("Zrodla: " + ", ".join("%s=%s" % (k, v) for k, v in report["source_status"].items()))
    titles = [("new", "Nowe modele"), ("removed", "Modele, ktorych proxy juz nie ma"),
              ("changed", "Zmienione wartosci (update/classify)"),
              ("conflicts", "Konflikty i decyzje (nadpisania, roznice kont, brak wartosci oficjalnej)"),
              ("unverified", "Niesprawdzone i zablokowane")]
    for group, title in titles:
        rows = [i for i in report["items"] if group in i["groups"]]
        lines += ["", "## %s (%d)" % (title, len(rows)), ""]
        if not rows:
            lines.append("brak")
            continue
        lines.append("| Model / wariant | Mapowanie | Pole | Obecnie | Oficjalnie | Zrodlo | Status |")
        lines.append("|---|---|---|---|---|---|---|")
        for item in rows:
            mapping = ("%s:%s" % (item["mapping"]["provider"], item["mapping"]["id"])) if item["mapping"] else "-"
            for slug, v in item["variants"].items():
                if STATUS_GROUP.get(v["status"]) != group and not any(
                        STATUS_GROUP.get(f["status"]) == group for f in v["fields"].values()):
                    continue
                if v["status"] in ("removed", "unverified", "blocked"):
                    lines.append("| `%s` | %s | - | - | - | - | %s: %s |" % (
                        slug, mapping, v["status"], v.get("reason", "brak w liscie proxy")))
                    continue
                for field, f in v["fields"].items():
                    if v["status"] != "new" and STATUS_GROUP.get(f["status"]) != group:
                        continue
                    off = f["official"]
                    shown = fmt(off.get("account_diff")) if "account_diff" in off else (
                        "brak (%s)" % off.get("reason") if off.get("missing") else fmt(off["value"]))
                    lines.append("| `%s` | %s | %s | %s | %s | %s | %s |" % (
                        slug, mapping, field, fmt(f["current"]), shown, off.get("source"), f["status"]))
            for note in item["notes"]:
                lines.append("| `%s` | %s | uwaga | | | | %s |" % (item["base"], mapping, note))
    excluded = ["`%s` (caly model)" % s for s in report.get("excluded_models") or []] + \
        ["`%s`" % s for s in report.get("excluded") or []]
    lines += ["", "## Wykluczone (%d)" % len(excluded), "", ", ".join(excluded) or "brak"]
    return "\n".join(lines) + "\n"


def source_status(sources):
    out = {"proxy": sources["proxy"]["status"]}
    for acct in ACCOUNTS:
        out["openai:" + acct] = (sources.get("openai") or {}).get(acct, {}).get("status", "error")
    for name in ("anthropic", "google", "openrouter"):
        out[name] = (sources.get(name) or {}).get("status", "error")
    return out


def cmd_report(args, paths):
    mapping = load_json(paths["mapping"], {"aliases": {}})
    catalog, catalog_sha = load_json_with_sha(paths["catalog"])
    state, state_sha = load_json_with_sha(paths["state"], {"version": 1, "fields": {}})
    sources = load_json(args.sources_file) if args.sources_file else fetch_sources(paths, mapping)
    items = build_report(sources, catalog, state, mapping)
    report_id = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    report = {
        "report_id": report_id,
        "catalog_path": paths["catalog"],
        "catalog_sha256": catalog_sha,
        "state_sha256": state_sha,
        "mapping_sha256": file_sha256(paths["mapping"]),
        "source_status": source_status(sources),
        "items": items,
        "excluded": sorted(state.get("excluded", [])),
        "excluded_models": sorted(state.get("excluded_models", [])),
    }
    out_dir = os.path.join(paths["reports"], report_id)
    os.makedirs(out_dir, exist_ok=True)
    atomic_write(os.path.join(out_dir, "report.json"), json.dumps(report, indent=2, ensure_ascii=False) + "\n", 0o600)
    atomic_write(os.path.join(out_dir, "sources.json"), json.dumps(sources, ensure_ascii=False) + "\n", 0o600)
    atomic_write(os.path.join(out_dir, "report.md"), render_markdown(report), 0o600)
    counts = {g: sum(1 for i in items if g in i["groups"]) for g in ("new", "removed", "changed", "conflicts", "unverified")}
    print("raport: %s" % out_dir)
    print("zrodla: %s" % json.dumps(report["source_status"]))
    print("grupy: %s" % json.dumps(counts))
    return report


# ---------------------------------------------------------------- apply

def level_objects(levels, descriptions):
    return [{"effort": lvl, "description": descriptions.get(lvl, lvl)} for lvl in levels]


def validate_field(field, value):
    if field in ("context_window", "max_context_window"):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ToolError("%s musi byc dodatnia liczba calkowita" % field)
    elif field == "supported_reasoning_levels":
        if not isinstance(value, list) or any(lvl not in LEVEL_ORDER for lvl in value):
            raise ToolError("niepoprawne poziomy: %r" % (value,))
    elif field == "default_reasoning_level":
        if value is not None and value not in LEVEL_ORDER:
            raise ToolError("niepoprawny poziom domyslny: %r" % (value,))


def validate_catalog(catalog):
    seen = set()
    for entry in catalog["models"]:
        slug = entry.get("slug")
        if not slug or slug in seen:
            raise ToolError("pusty lub zdublowany slug: %r" % slug)
        seen.add(slug)
        template = (entry.get("model_messages") or {}).get("instructions_template") or entry.get("base_instructions")
        if not template:
            raise ToolError("%s: brak model_messages.instructions_template" % slug)
        fields = current_fields(entry)
        for field in FIELDS:
            validate_field(field, fields[field])
        if fields["context_window"] > fields["max_context_window"]:
            raise ToolError("%s: context_window > max_context_window" % slug)
        levels = fields["supported_reasoning_levels"]
        if levels and fields["default_reasoning_level"] not in levels:
            raise ToolError("%s: domyslny poziom spoza listy poziomow" % slug)


def build_new_entry(variant, base, item, catalog_entries, sources, emails):
    template = variant["template"]
    prefix, _ = split_slug(variant["slug"])
    if template.startswith("openai:"):
        acct = template.split(":", 1)[1]
        entry = copy.deepcopy(sources["openai"][acct]["models"][item["mapping"]["id"]])
        display = entry.get("display_name") or base
        if prefix:
            entry["display_name"] = "%s [%s]" % (display, emails.get(prefix) or prefix)
            entry["description"] = "%s via %s." % (display, prefix)
        else:
            entry["description"] = "%s, shared route balanced across codex-1 and codex-2." % display
    else:
        entry = copy.deepcopy(next(e for e in catalog_entries if e["slug"] == template))
        display = base
        if item["mapping"]["provider"] == "anthropic":
            display = ((sources.get("anthropic") or {}).get("models", {}).get(item["mapping"]["id"], {})
                       .get("display_name") or base)
        entry["display_name"] = display
        entry["description"] = display
    entry["slug"] = variant["slug"]
    return entry


def apply_decisions(report, decisions, catalog, state, sources):
    """Zwraca (nowy katalog, nowy stan, lista zmian). Bledne decyzje -> ToolError przed zapisem."""
    if decisions.get("report_id") != report["report_id"]:
        raise ToolError("decyzje dotycza raportu %r, a nie %r" % (decisions.get("report_id"), report["report_id"]))
    items = {i["base"]: i for i in report["items"]}
    report_excluded = set(report.get("excluded", []))
    excluded_bases = {split_slug(s)[1] for s in report_excluded} | set(report.get("excluded_models", []))
    unknown = set(decisions.get("models", {})) - set(items) - excluded_bases
    if unknown:
        raise ToolError("decyzje dla modeli spoza raportu: %s" % ", ".join(sorted(unknown)))

    catalog = copy.deepcopy(catalog)
    state = copy.deepcopy(state)
    state.setdefault("fields", {})
    state_excluded = set(state.get("excluded", []))
    state_excluded_models = set(state.get("excluded_models", []))
    report_excluded_models = set(report.get("excluded_models", []))
    entries = catalog["models"]
    by_slug = {e["slug"]: e for e in entries}
    descriptions = {}
    for e in entries:
        for lvl in e.get("supported_reasoning_levels") or []:
            if isinstance(lvl, dict):
                descriptions.setdefault(lvl["effort"], lvl.get("description", lvl["effort"]))
    emails = {a: (sources.get("openai") or {}).get(a, {}).get("email") for a in ACCOUNTS}
    priority = max([e.get("priority") or 0 for e in entries] + [0])
    changes, expected = [], {}

    for base, decision in sorted(decisions.get("models", {}).items()):
        action = decision.get("action")
        if action not in ("accept", "reject", "remove", "exclude", "include"):
            raise ToolError("%s: nieznana akcja %r" % (base, action))
        only = decision.get("only")
        if only is not None and (not isinstance(only, list) or not only):
            raise ToolError("%s: only musi byc niepusta lista wariantow" % base)
        if action == "include":
            mine = {s for s in report_excluded if split_slug(s)[1] == base}
            if base in report_excluded_models:
                if only:
                    raise ToolError("%s: wykluczony jest caly model; include bez only" % base)
                state_excluded_models.discard(base)
                state_excluded -= mine
                changes.append("cofnieto wykluczenie modelu %s (wroci w nastepnym raporcie)" % base)
                continue
            targets = set(only) if only else mine
            if not targets or targets - mine:
                raise ToolError("%s: include dotyczy tylko wykluczonych wariantow: %s" % (base, sorted(mine)))
            state_excluded -= targets
            changes.append("cofnieto wykluczenie %s (wroca w nastepnym raporcie)" % ", ".join(sorted(targets)))
            continue
        if base not in items:
            raise ToolError("%s: model jest wykluczony; dozwolone tylko include" % base)
        item = items[base]
        if action == "exclude":
            targets = set(only) if only else set(item["variants"])
            if targets - set(item["variants"]):
                raise ToolError("%s: wariantow %s nie ma w raporcie" % (base, sorted(targets - set(item["variants"]))))
            for slug in sorted(targets):
                if slug in by_slug:
                    entries.remove(by_slug.pop(slug))
                    changes.append("usunieto %s (wykluczony)" % slug)
                else:
                    changes.append("wykluczono %s" % slug)
                state["fields"].pop(slug, None)
            if only:
                state_excluded |= targets
            else:
                state_excluded_models.add(base)
                state_excluded -= {s for s in state_excluded if split_slug(s)[1] == base}
            continue
        if only is not None:
            raise ToolError("%s: only dotyczy tylko exclude/include" % base)
        keep = set(decision.get("keep", []))
        if keep - set(FIELDS):
            raise ToolError("%s: nieznane pola w keep: %s" % (base, sorted(keep - set(FIELDS))))
        rejected = {s for s, a in decision.get("variants", {}).items() if a == "reject"}
        bad_variant = {s: a for s, a in decision.get("variants", {}).items() if a != "reject"}
        if bad_variant:
            raise ToolError("%s: nieznana decyzja wariantu %r (dozwolone: reject)" % (base, bad_variant))
        sets = decision.get("set", {})
        for slug, values in sets.items():
            if not isinstance(values, dict) or set(values) - set(FIELDS):
                raise ToolError("%s: niepoprawne pola w set dla %s" % (base, slug))
        for slug in list(sets) + list(decision.get("variants", {})):
            if slug not in item["variants"]:
                raise ToolError("%s: wariant %s nie wystepuje w raporcie" % (base, slug))
        if action == "reject":
            continue
        if action == "remove":
            for slug, variant in item["variants"].items():
                if variant["status"] == "removed" and slug in by_slug and slug not in rejected:
                    entries.remove(by_slug.pop(slug))
                    state["fields"].pop(slug, None)
                    changes.append("usunieto %s" % slug)
            continue

        for slug, variant in item["variants"].items():
            if slug in rejected or variant["status"] in ("removed", "unverified", "blocked"):
                continue
            user_set = sets.get(slug, {})
            final, prov = {}, {}
            for field in FIELDS:
                f = variant["fields"][field]
                off = f["official"]
                seen = official_seen(off)
                old_prov = state["fields"].get(slug, {}).get(field)
                if field in user_set:
                    validate_field(field, user_set[field])
                    final[field], prov[field] = user_set[field], {"origin": "override", "official_last_seen": seen}
                elif field in keep:
                    if not variant["in_catalog"]:
                        raise ToolError("%s: keep %s dla nowego wpisu wymaga wartosci w set" % (slug, field))
                    final[field], prov[field] = f["current"], {"origin": "override", "official_last_seen": seen}
                elif f["status"] in ("same", "update", "classify", "conflict", "new"):
                    final[field], prov[field] = off["value"], {"origin": "official", "official_last_seen": seen}
                elif f["status"] == "override_kept":
                    final[field], prov[field] = f["current"], old_prov
                else:
                    # account_diff / missing_official: wymagany wybor uzytkownika (U1/U2), takze dla istniejacych.
                    raise ToolError("%s: pole %s wymaga decyzji: set, keep albo odrzucenie wariantu (%s)"
                                    % (slug, field, f["status"]))
            if final["context_window"] > final["max_context_window"]:
                raise ToolError("%s: context_window > max_context_window" % slug)
            if final["supported_reasoning_levels"] and final["default_reasoning_level"] not in final["supported_reasoning_levels"]:
                raise ToolError("%s: domyslny poziom %r spoza %r" % (
                    slug, final["default_reasoning_level"], final["supported_reasoning_levels"]))

            if variant["in_catalog"]:
                entry = by_slug[slug]
            else:
                entry = build_new_entry(variant, base, item, entries, sources, emails)
                priority += 10
                entry["priority"] = priority
                entries.append(entry)
                by_slug[slug] = entry
                changes.append("dodano %s" % slug)
            before = current_fields(entry)
            entry["context_window"] = final["context_window"]
            entry["max_context_window"] = final["max_context_window"]
            if before["supported_reasoning_levels"] != final["supported_reasoning_levels"]:
                own = {lvl["effort"]: lvl.get("description") for lvl in entry.get("supported_reasoning_levels") or []
                       if isinstance(lvl, dict)}
                entry["supported_reasoning_levels"] = level_objects(final["supported_reasoning_levels"],
                                                                    {**descriptions, **own})
            entry["default_reasoning_level"] = final["default_reasoning_level"]
            for field in FIELDS:
                if variant["in_catalog"] and before[field] != final[field]:
                    changes.append("%s.%s: %s -> %s" % (slug, field, fmt(before[field]), fmt(final[field])))
                if prov[field] is not None:
                    state["fields"].setdefault(slug, {})[field] = prov[field]
                elif slug in state["fields"]:
                    state["fields"][slug].pop(field, None)
            expected[slug] = final
    if state_excluded:
        state["excluded"] = sorted(state_excluded)
    else:
        state.pop("excluded", None)
    if state_excluded_models:
        state["excluded_models"] = sorted(state_excluded_models)
    else:
        state.pop("excluded_models", None)
    validate_catalog(catalog)
    return catalog, state, changes, expected


def readback_check(path, expected):
    data = load_json(path)
    validate_catalog(data)
    by_slug = {e["slug"]: e for e in data["models"]}
    for slug, final in expected.items():
        if slug not in by_slug:
            raise ToolError("readback: brak %s" % slug)
        if current_fields(by_slug[slug]) != final:
            raise ToolError("readback: %s rozni sie od zaakceptowanych wartosci" % slug)


def codex_model_list(catalog_path, timeout=120):
    """Uruchamia izolowany `codex app-server` z model_catalog_json i zwraca wynik model/list."""
    home = tempfile.mkdtemp(prefix="codex-catalog-check-")
    try:
        with open(os.path.join(home, "config.toml"), "w") as fh:
            fh.write("model_catalog_json = %s\n" % json.dumps(os.path.abspath(catalog_path)))
        env = dict(os.environ, CODEX_HOME=home, RUST_LOG="error")
        proc = subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, env=env, text=True, bufsize=1)
        responses = {}
        done = threading.Event()

        def reader():
            for line in proc.stdout:
                with contextlib.suppress(ValueError):
                    msg = json.loads(line)
                    if "id" in msg:
                        responses[msg["id"]] = msg
                        done.set()

        threading.Thread(target=reader, daemon=True).start()

        def call(i, method, params):
            done.clear()
            proc.stdin.write(json.dumps({"id": i, "method": method, "params": params}) + "\n")
            proc.stdin.flush()
            deadline = time.time() + timeout
            while i not in responses:
                if time.time() > deadline:
                    raise ToolError("codex app-server: brak odpowiedzi na %s" % method)
                done.wait(1)
            if "error" in responses[i]:
                raise ToolError("codex app-server %s: %s" % (method, json.dumps(responses[i]["error"])[:300]))
            return responses[i]["result"]

        try:
            call(1, "initialize", {"clientInfo": {"name": "codex-model-catalog", "version": "1"}})
            proc.stdin.write(json.dumps({"method": "initialized"}) + "\n")
            proc.stdin.flush()
            models, cursor, i = [], None, 2
            while True:
                result = call(i, "model/list", {"includeHidden": True, "limit": 500, "cursor": cursor})
                models += result.get("data", [])
                cursor = result.get("nextCursor")
                i += 1
                if not cursor:
                    return models
        finally:
            proc.terminate()
            with contextlib.suppress(Exception):
                proc.wait(10)
    finally:
        shutil.rmtree(home, ignore_errors=True)


def codex_check(catalog_path, list_models=None):
    data = load_json(catalog_path)
    listed = {m["model"]: m for m in (list_models or codex_model_list)(catalog_path)}
    # Izolowany Codex nie ma logowania ChatGPT (nie kopiujemy danych logowania), a wtedy
    # model/list ukrywa wpisy z supported_in_api=false (codex-rs/protocol/src/openai_models.rs).
    api_hidden = [e["slug"] for e in data["models"]
                  if e["slug"] not in listed and e.get("supported_in_api") is False]
    missing_ids = [e["slug"] for e in data["models"] if e["slug"] not in listed and e["slug"] not in api_hidden]
    if missing_ids:
        raise ToolError("Codex nie wczytal modeli: %s" % ", ".join(missing_ids[:10]))
    if api_hidden:
        print("uwaga: bez logowania ChatGPT Codex ukrywa %s (supported_in_api=false); sprawdzono tylko format"
              % ", ".join(api_hidden))
    for e in data["models"]:
        if e["slug"] in api_hidden:
            continue
        got = listed[e["slug"]]
        levels = [o.get("reasoningEffort") for o in got.get("supportedReasoningEfforts", [])]
        if levels != efforts(e.get("supported_reasoning_levels")):
            raise ToolError("Codex: %s poziomy %r != %r" % (e["slug"], levels, efforts(e.get("supported_reasoning_levels"))))
        if efforts(e.get("supported_reasoning_levels")) and got.get("defaultReasoningEffort") != e.get("default_reasoning_level"):
            raise ToolError("Codex: %s domyslny poziom %r != %r" % (
                e["slug"], got.get("defaultReasoningEffort"), e.get("default_reasoning_level")))
    return len(listed)


def cmd_apply(args, paths, list_models=None):
    report_dir = args.report
    report = load_json(os.path.join(report_dir, "report.json"))
    sources = load_json(os.path.join(report_dir, "sources.json"))
    decisions = load_json(args.decisions)
    with exclusive_lock(paths["lock"]):
        if file_sha256(paths["catalog"]) != report["catalog_sha256"] or \
                file_sha256(paths["state"]) != report["state_sha256"]:
            raise ToolError("katalog lub state.json zmienil sie po raporcie %s; uruchom report ponownie"
                            % report["report_id"])
        catalog = load_json(paths["catalog"])
        state = load_json(paths["state"], {"version": 1, "fields": {}})
        new_catalog, new_state, changes, expected = apply_decisions(report, decisions, catalog, state, sources)
        if not changes and new_state == state:
            print("brak zmian do zapisania")
            return None
        for change in changes:
            print(change)
        if args.dry_run:
            print("dry-run: nic nie zapisano")
            return None
        os.makedirs(paths["backups"], exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
        backup = os.path.join(paths["backups"], "model_catalog.json.%s.bak" % stamp)
        shutil.copy2(paths["catalog"], backup)
        old_catalog = read_snapshot(paths["catalog"])
        old_state = read_snapshot(paths["state"])
        atomic_write(paths["catalog"], dump_catalog(new_catalog))
        try:
            readback_check(paths["catalog"], expected)
            if not args.skip_codex_check:
                count = codex_check(paths["catalog"], list_models)
                print("Codex wczytal %d modeli" % count)
            atomic_write(paths["state"],
                         json.dumps(new_state, indent=2, ensure_ascii=False, sort_keys=True) + "\n", 0o600)
        except Exception as err:
            # Katalog i state.json wracaja razem do stanu sprzed apply (R8).
            restore_snapshot(paths["catalog"], old_catalog)
            restore_snapshot(paths["state"], old_state, 0o600)
            raise ToolError("zapis lub kontrola nie przeszly (%s); przywrocono katalog z %s i poprzedni state.json"
                            % (err, backup)) from None
        print("zapisano %s" % paths["catalog"])
        print("kopia: %s" % backup)
        print("przywrocenie: cp %s %s  (oraz restart Codexa)" % (backup, paths["catalog"]))
        print("nowa lista zadziala po restarcie Codexa")
        return backup


def cmd_verify_codex(args, paths):
    count = codex_check(args.verify_file or paths["catalog"])
    print("OK: Codex wczytal %d modeli, poziomy i domyslne zgodne z plikiem" % count)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--catalog")
    parser.add_argument("--state")
    parser.add_argument("--mapping")
    parser.add_argument("--reports-dir")
    parser.add_argument("--backups-dir")
    sub = parser.add_subparsers(dest="command", required=True)
    rep = sub.add_parser("report")
    rep.add_argument("--sources-file", help="zapisane zrodla zamiast pobierania na zywo")
    app = sub.add_parser("apply")
    app.add_argument("--report", required=True, help="katalog raportu")
    app.add_argument("--decisions", required=True)
    app.add_argument("--dry-run", action="store_true")
    app.add_argument("--skip-codex-check", action="store_true")
    ver = sub.add_parser("verify-codex")
    ver.add_argument("--file", dest="verify_file")
    args = parser.parse_args(argv)

    paths = default_paths()
    for key, value in (("catalog", args.catalog), ("state", args.state), ("mapping", args.mapping),
                       ("reports", args.reports_dir), ("backups", args.backups_dir)):
        if value:
            paths[key] = os.path.abspath(value)
    if args.state:
        paths["lock"] = os.path.join(os.path.dirname(paths["state"]), ".lock")
    try:
        if args.command == "report":
            cmd_report(args, paths)
        elif args.command == "apply":
            cmd_apply(args, paths)
        else:
            cmd_verify_codex(args, paths)
    except ToolError as err:
        print("blad: %s" % err, file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
